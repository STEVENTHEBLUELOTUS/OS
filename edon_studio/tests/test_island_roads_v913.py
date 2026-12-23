"""V9.13, island loop 3: the road network (map_maker/island_roads.py) on small synthetic ground: many lines become one road,
roads meet in junctions and go round the scan cities, climb no steeper than they may, and the ground stays under them."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "map_maker"))
sys.path.insert(0, str(HERE))
import boriken_anchors as ba  # noqa: E402
import island_roads as R  # noqa: E402
import island_terrain as T  # noqa: E402
import plate_trim as pt  # noqa: E402
from test_island_terrain_v912 import isle  # noqa: E402
from test_plate_street_v9102 import road, tree  # noqa: E402
from test_plate_trim_v9101 import scan_of, square  # noqa: E402
from test_water_clip_v9102 import street_xz  # noqa: E402

CELL = 4.0


def lines(*rows):
    """The source as island_roads.lines() gives it: (kind, [[x, z], ...]) for each line."""
    return {"xz": np.concatenate([np.asarray(p, float) for _, p in rows]).astype(np.float32),
            "at": np.cumsum([0] + [len(p) for _, p in rows]), "kind": np.array([k for k, _ in rows], np.uint8)}


def arc(x, z, r, a, b, n=16):
    t = np.radians(np.linspace(a, b, n))
    return np.stack([x + r * np.cos(t), z + r * np.sin(t)], 1).tolist()


def net_of(*rows):
    """A network out of whole roads: (kind, points); ends within a metre of each other are one junction."""
    nodes, edges = [], []

    def node(p):
        for k, q in enumerate(nodes):
            if math.hypot(q[0] - p[0], q[1] - p[1]) < 1:
                return k
        nodes.append(p)
        return len(nodes) - 1
    for kind, p in rows:
        edges.append({"a": node(p[0]), "b": node(p[-1]), "kind": kind, "p": R._even(np.asarray(p, float))})
    return R.Net(nodes, edges)


def over(f, net):
    """How far the ground stands over any pavement, metres (negative: it is under all of them)."""
    worst = -99.0
    for e in net.edges:
        hw = R.WIDTH[e["kind"]] / 2
        q = R._even(e["p"], 0.5)
        for o in np.linspace(-hw, hw, 9):
            s = R._sides(q, o)
            worst = max(worst, float((f.height(q[:, 0] + s[:, 0], q[:, 1] + s[:, 1]) - q[:, 2]).max()))
    return worst


# ------------------------------------------------------------------ many lines, one network
def test_two_sides_of_a_motorway_and_its_ramps_become_one_road_and_one_junction():
    ramps = [(R.AUTOPISTA, arc(300, 200, 7.5, a, a + 90)) for a in (0, 90, 180, 270)]
    n = R.network(lines((0, [[40, 199.5], [560, 199.5]]), (0, [[560, 200.6], [40, 200.6]]), (1, [[300, 40], [300, 360]]),
                        (1, [[301.1, 360], [301.1, 40]]), *ramps), 0, 0, 151, 101, CELL)
    n.tidy((0, 0, 60.0))
    n = R.contract(n)
    d = n.degree()
    assert sorted(d.tolist()) == [1, 1, 1, 1, 4] and len(n.edges) == 4
    assert np.hypot(*(n.nodes[d == 4][0] - [300, 200])) < 3
    assert sorted(e["kind"] for e in n.edges) == [0, 0, 1, 1]


def test_roads_go_round_a_scan_city_and_not_through_it():
    px = R.PX
    x, z = (np.arange(300) + 0.5) * px, (np.arange(200) + 0.5) * px
    zz, xx = np.meshgrid(z, x, indexing="ij")
    core = np.maximum(np.abs(xx - 300) - 70, np.abs(zz - 200) - 50)             # metres to a 140 x 100 m city
    n = R.network(lines((1, [[20, 200], [580, 200]]), (2, [[300, 20], [300, 380]]), (2, [[250, 180], [350, 230]])), 0, 0, 151, 101, CELL, core=core)
    n.tidy((0, 0, 60.0))
    n = R.contract(n)
    for e in n.edges:
        p = R._even(e["p"], 1.0)
        assert np.maximum(np.abs(p[:, 0] - 300) - 70, np.abs(p[:, 1] - 200) - 50).min() > 2.5
    assert len(np.unique(n.joined())) == 1 and (n.degree() == 3).sum() == 4       # four roads end on one road all round


def test_no_bend_is_tighter_than_the_least_radius():
    z = [[0, 0], [60, 0], [62, 6], [4, 12], [2, 18], [60, 24], [90, 24]]
    p = R._even(R._round_off(R._soft(z, 2.0), 8.0))
    q = R._even(p, 2.0)
    assert R._radius(R._soft(z, 2.0), 2).min() < 4 and R._radius(q, 2)[3:-3].min() > 7
    assert np.allclose(p[0], z[0]) and np.allclose(p[-1], z[-1])


def test_roads_that_cross_share_a_junction():
    n = net_of((1, [[0, 100], [200, 100]]), (2, [[100, 0], [100, 200]]), (2, [[0, 100], [0, 200], [100, 200]]))
    assert len(R.crossings(n)) == 1
    assert R.join_crossings(n) == 1 and not R.crossings(n)
    k = int(np.hypot(*(n.nodes - [100, 100]).T).argmin())
    assert n.degree()[k] == 4 and len(np.unique(n.joined())) == 1


# ------------------------------------------------------------------ heights
def hill(rise, nz=101, nx=151):
    """Ground that climbs `rise` metres a metre to the south."""
    return np.broadcast_to((10 + rise * CELL * np.arange(nz))[:, None], (nz, nx)).astype(np.float32).copy()


def test_heights_keep_the_grade_the_water_and_level_junctions():
    n = net_of((2, [[100, 40], [100, 200]]), (2, [[100, 200], [100, 360]]), (1, [[20, 200], [100, 200]]), (1, [[100, 200], [580, 200]]))
    f = T.HeightField(hill(0.5), 0, 0, CELL)
    at = lambda p: f.height(p[:, 0], p[:, 1])
    floor = lambda p: np.where(np.abs(p[:, 0] - 400) < 12, 115.0, -np.inf)       # water to cross, over the ground there
    R.profile(n, at, floor, lambda p: np.zeros(len(p), bool))
    for e in n.edges:
        p = e["p"]
        s = np.hypot(*np.diff(p[:, :2], axis=0).T)
        assert (np.abs(np.diff(p[:, 2])) / s).max() <= R.GRADE[e["kind"]] + 1e-6
    ends = [e["p"][0 if e["a"] == k else -1, 2] for k in [int(np.hypot(*(n.nodes - [100, 200]).T).argmin())] for e in n.edges if k in (e["a"], e["b"])]
    assert len(ends) == 4 and np.ptp(ends) < 1e-9
    p = n.edges[3]["p"]
    assert (p[np.abs(p[:, 0] - 400) < 12, 2] >= 115.0 - 1e-6).all()
    for e in n.edges:                                       # level as far as the other roads' pavements reach
        near = np.hypot(*(e["p"][:, :2] - [100, 200]).T) < 4.0
        assert np.ptp(e["p"][near, 2]) < 1e-9


def test_a_road_too_steep_for_its_kind_goes_up_in_hairpins():
    y = hill(0.55)
    n = net_of((2, [[300, 60], [300, 200]]))
    f = T.HeightField(y, 0, 0, CELL)
    at = lambda p: f.height(p[:, 0], p[:, 1])
    lo, no = (lambda p: np.full(len(p), -np.inf)), (lambda p: np.zeros(len(p), bool))
    R.profile(n, at, lo, no)
    was = np.abs(n.edges[0]["p"][:, 2] - at(n.edges[0]["p"][:, :2])).max()
    assert R.reclimb(n, y, np.zeros(y.shape, np.float32), CELL, 0, 0, at) == 1
    n.edges[0]["p"] = n.edges[0]["p"][:, :2]
    R.profile(n, at, lo, no)
    p = n.edges[0]["p"]
    assert was > 15 and np.abs(p[:, 2] - at(p[:, :2])).max() < 5.5
    assert (np.abs(np.diff(p[:, 2])) / np.hypot(*np.diff(p[:, :2], axis=0).T)).max() <= R.GRADE[2] + 1e-6
    assert R._len(p[:, :2]) > 1.6 * 140 and np.allclose(p[[0, -1], :2], [[300, 60], [300, 200]])


# ------------------------------------------------------------------ the ground brought to them
def hairpin():
    p = np.array([[60, 62, 40.0], [180, 62, 28.0], [185, 64, 27.0], [187, 68.5, 26.2], [185, 73, 25.4], [180, 75, 24.6], [60, 75, 12.0]])
    n = R.Net([p[0, :2], p[-1, :2]], [{"a": 0, "b": 1, "kind": 2, "p": R._even(p)}])
    return n


def test_the_upper_leg_of_a_hairpin_does_not_bury_the_lower_one():
    for piece, clean in ((48, True), (10 ** 6, False)):     # taken whole, the lower leg is covered: what this guards
        n, y = hairpin(), np.full((41, 71), 30.0, np.float32)
        R.grade(y, n, CELL, 0.0, 0.0, np.full(y.shape, np.inf), piece=piece)
        assert (over(T.HeightField(y, 0, 0, CELL), n) < 0.9) == clean
        if clean:
            assert R.clear(y, n, CELL, 0.0, 0.0) < 59
            assert over(T.HeightField(y, 0, 0, CELL), n) < 0


def test_a_bed_is_never_raised_and_a_road_over_it_is_a_bridge():
    y = np.full((61, 101), 20.0, np.float32)
    bed = np.zeros(y.shape, bool)
    bed[:, 48:53] = True
    y[bed] = 14.0
    n = net_of((1, [[20, 120], [380, 120]]))
    n.edges[0]["p"] = np.column_stack([n.edges[0]["p"], np.full(len(n.edges[0]["p"]), 21.0)])
    R.grade(y, n, CELL, 0.0, 0.0, np.where(bed, y, np.inf))
    assert (y[bed] == 14.0).all()
    R.clear(y, n, CELL, 0.0, 0.0)
    assert R.settle(n, T.HeightField(y, 0, 0, CELL)) == 1
    p, deck = n.edges[0]["p"], n.edges[0]["deck"]
    assert deck[np.abs(p[:, 0] - 200) < 10].all() and not deck[np.abs(p[:, 0] - 200) > 30].any()
    paint = R.paint(n, y.shape, CELL, 0.0, 0.0)
    assert paint[30, 20] < -4 and paint[30, 50] > 0 and paint[30, 0] > 10          # paved; under the bridge not; past its end not


def test_a_whole_island_with_roads_is_joined_and_no_ground_covers_a_road():
    H, cover = isle()
    c = CELL
    src = lines((1, [[150, 256], [600, 256]]), (2, [[384, 60], [384, 440]]), (0, [[180, 380], [600, 380]]), (2, [[230, 120], [384, 256]]))
    res = T.compose(H, cover, min_km2=2.0, x0=0.0, z0=0.0, roads=src)
    n, f = res["net"], T.HeightField(res["h"], 0, 0, c)
    assert len(n.edges) == 7 and len(np.unique(n.joined())) == 1 and not R.crossings(n)
    assert over(f, n) < -0.02
    for e in n.edges:
        p = e["p"]
        assert (np.abs(np.diff(p[:, 2])) / np.hypot(*np.diff(p[:, :2], axis=0).T)).max() <= R.GRADE[e["kind"]] + 1e-3
        assert p[:, 2].min() >= T.SEA_Y + R.DRY - 1e-6
    assert T.reach(f, (384, 256))["walkable"] > 0.999
    assert (res["road"] < 0).sum() > 200


# ------------------------------------------------------------------ the scan cities' own street tails
def test_street_items_far_past_the_plate_do_not_grow_it():
    base = pt.Plate(scan_of([square(0, 0, 6)]), (120.0, 120.0))
    st = street_xz({"roads": [road(0, 0, 8, 0), road(0, 4, 40, 4)], "trees": [tree(1.0, 1.0), tree(30.0, 4.0)]})
    far = ba.far_items(base, st, 12.0)
    assert far["roads"].tolist() == [False, True] and far["trees"].tolist() == [False, True]
    assert not any(v.any() for v in ba.far_items(base, st, 60.0).values())
