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


def test_a_ring_road_stays_off_its_city_at_the_corners_and_round_a_small_pad():
    """Its line is softened after it is drawn: at a corner of the plate, and where a pad for one lamp or tree sticks out,
    it was pulled in under the plate (V9.13, measured in the game: 66 rays of the roads gate hit a city's plate)."""
    px = R.PX

    def core(q):                                            # a 140 x 100 m city, a pad 6 m wide standing 11 m out of it
        box = lambda x, z, w, h: np.hypot(np.maximum(np.abs(q[..., 0] - x) - w, 0), np.maximum(np.abs(q[..., 1] - z) - h, 0)) \
            + np.minimum(np.maximum(np.abs(q[..., 0] - x) - w, np.abs(q[..., 1] - z) - h), 0)
        return np.minimum(box(300, 200, 70, 50), box(300, 140, 3, 11))
    zz, xx = np.meshgrid((np.arange(200) + 0.5) * px, (np.arange(300) + 0.5) * px, indexing="ij")
    n = R.network(lines((1, [[20, 200], [580, 200]]), (2, [[300, 380], [300, 200]])), 0, 0, 151, 101, CELL,
                  core=core(np.stack([xx, zz], -1)))
    n.tidy((0, 0, 60.0))
    n = R.contract(n)
    y = np.full((101, 151), 10.0, np.float32)
    R.route(n, y, np.zeros_like(y), CELL, 0, 0, core=core)
    ring = [e for e in n.edges if e["ring"]]
    assert ring
    for e in n.edges:
        q = R._even(e["p"], 0.5)
        assert core(q).min() > R.WIDTH[e["kind"]] / 2 + 0.6, (e["kind"], e["ring"])
        assert R._radius(R._even(e["p"], 2.0), 2)[2:-2].min() > 0.8 * R.TIGHT[e["kind"]]


def side_by_side(net):
    """The longest stretch two roads out of one junction share before their pavements part, metres."""
    worst = 0
    for k, ends in enumerate(net.degree()):
        out = [e["p"][:, :2] if e["a"] == k else e["p"][::-1, :2] for e in net.edges if k in (e["a"], e["b"])]
        kind = [e["kind"] for e in net.edges if k in (e["a"], e["b"])]
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                p, q = R._even(out[i], 1.0), R._even(out[j], 1.0)
                d = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1]).min(1)
                far = np.flatnonzero(d >= (R.WIDTH[kind[i]] + R.WIDTH[kind[j]]) / 2 + 0.6)
                worst = max(worst, int(far[0]) if len(far) else len(p))
    return worst


def test_roads_that_leave_a_junction_side_by_side_run_as_one_until_they_part():
    n = net_of((1, [[0, 100], [200, 100]]), (2, [[0, 100], [40, 102], [70, 106], [110, 130], [200, 190]]), (2, [[0, 100], [0, 0]]),
               (2, [[0, 100], [-100, 100]]))
    assert side_by_side(n) > 60
    assert R.part(n) == 1
    assert side_by_side(n) <= 20 and max(R.mouths(n, cut=False).ravel()) <= 24
    assert sorted(n.degree().tolist()) == [1, 1, 1, 1, 3, 3] and len(np.unique(n.joined())) == 1
    main = [e for e in n.edges if e["kind"] == 1]
    assert len(main) == 2 and all(np.abs(e["p"][:, 1] - 100).max() < 0.5 for e in main)       # the main road keeps its line
    b = [e for e in n.edges if e["kind"] == 2 and np.hypot(*(e["p"][[0, -1], :2] - [200, 190]).T).min() < 1][0]
    assert R._radius(R._even(b["p"][:, :2], 2.0), 2)[2:-2].min() > 0.8 * R.TIGHT[2]
    assert R.part(n) == 0                                   # nothing left to do


def test_roads_that_bow_apart_and_touch_again_are_one_until_they_part_for_good():
    """A real junction (V9.13): its two roads were a road's width apart after 10 m and touched again after 40."""
    a = [[0, 0], [-3.9, -7], [-10.6, -10.9], [-17.5, -7.3], [-21.4, -.3], [-24.8, 6.9], [-28.3, 14.1], [-31.8, 21.3], [-33, 29.1],
         [-30.1, 36.5], [-26.6, 43.6], [-22.6, 50.5], [-17.4, 56.5], [-11.7, 62.2], [5.2, 79.1], [40, 160]]
    b = [[0, 0], [-7.8, -2.5], [-15.5, -.3], [-20.3, 6.4], [-21.2, 14.5], [-19, 22.3], [-15.6, 29.5], [-11.8, 36.5], [-6.9, 42.8],
         [-1.2, 48.3], [5.3, 52.9], [12.4, 56.7], [47.8, 74.9], [160, 110]]
    n = net_of((2, a), (1, b), (1, [[0, 0], [3.7, -6.3], [8.7, -21.2], [16.4, -35.2], [30, -150]]))
    assert R.mouths(n, cut=False).max() > 35
    assert R.part(n) == 1
    assert R.mouths(n, cut=False).max() < 20
    assert len(np.unique(n.joined())) == 1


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


def test_a_straight_road_does_not_cross_itself():
    """Two stretches of one straight line are parallel but for rounding noise, which put a crossing at random on one road in
    three as soon as any road had one long step (7,451 of them, V9.13)."""
    rng = np.random.default_rng(3)
    rows = [(2, R._even([c, c + 300 * np.array([math.cos(a), math.sin(a)])])) for c, a in
            zip(rng.uniform(-3000, 3000, (40, 2)) * [1, 0.01] + np.arange(40)[:, None] * [0, 900], rng.uniform(0, 6.28, 40))]
    n = net_of(*rows, (2, [[9000, 0], [9000, 18]]))                                  # one long step
    n.edges[-1]["p"] = np.array([[9000.0, 0.0], [9000.0, 18.0]])
    assert R.crossings(n) == []
    n = net_of((2, [[0, 0], [100, 0]]), (2, [[50, -50], [50, 50]]))
    assert len(R.crossings(n)) == 1


def test_stations_stand_where_a_junctions_ground_ends():
    p = R._even([[0, 0], [40, 0], [40, 30]], 4)
    q = R._spaced(p, 9.3, 13.1)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    assert np.abs(s - 9.3).min() < 1e-6 and np.abs(s[-1] - 13.1 - s).min() < 1e-6
    assert np.diff(s).max() < 6.0 and np.allclose(q[[0, -1]], p[[0, -1]])
    assert np.allclose(R._spaced(p, 0.0, 0.0), R._even(p))


def test_junctions_whose_crossings_overlap_become_one():
    rows = [(2, [[0, 0], [100, 0]]), (2, [[100, 0], [112, 0]]), (2, [[112, 0], [220, 0]]), (2, [[100, 0], [100, 90]]), (2, [[112, 0], [112, -90]])]
    n = net_of(*rows)
    assert R.mouths(n, cut=False)[1].sum() > 12 > R.mouths(n)[1].sum()              # they need more than there is between them
    assert R.merge_near(n) == 1
    d = n.degree()
    assert sorted(d.tolist()) == [1, 1, 1, 1, 4] and len(np.unique(n.joined())) == 1 and not R.crossings(n)
    assert np.hypot(*(n.nodes[d == 4][0] - [106, 0])) < 0.1
    for e in n.edges:
        assert R._radius(R._even(e["p"], 2.0), 2)[2:-2].min() > 0.8 * R.TIGHT[2]
    m = net_of(*[(k, [[x * (3 if 100 < x < 200 else 1), z] for x, z in p]) for k, p in rows])          # far enough apart
    assert R.merge_near(m) == 0 and len(m.edges) == 5


def test_a_road_that_ends_beside_another_joins_it_and_stubs_go():
    n = net_of((1, [[0, 0], [200, 0]]), (2, [[90, 120], [92, 9]]),                  # ends 1.4 m short of the pavement
               (2, [[300, 0], [420, 0]]), (2, [[428, 3], [540, 60]]),               # two ends that face each other
               (2, [[0, 300], [100, 300]]), (1, [[100, 300], [100, 330]]), (1, [[100, 300], [200, 280]]))     # a stub
    assert R.join_ends(n) == 2
    assert R.join_crossings(n) == 1
    n.tidy(stub=R.STUB)
    d = n.degree()
    x = n.nodes[d == 3]
    assert len(x) == 1 and np.hypot(*(x[0] - [92, 0])) < 0.2                          # the junction, on the main road's line
    parts = n.joined()
    assert len(np.unique(parts)) == 3
    assert not any(330 in np.round(e["p"][[0, -1], 1]) for e in n.edges)              # the stub is gone
    assert sorted(d.tolist()) == [1, 1, 1, 1, 1, 1, 1, 2, 3]                          # and nobody else's end was touched
    assert R.join_ends(n) == 0


def test_two_roads_made_one_do_not_meet_in_a_corner():
    n = net_of((1, [[0, 0], [100, 0]]), (1, [[100, 0], [130, 95]]), (2, [[100, 0], [160, -60]]))
    n.edges.pop()                                                                   # the road that made it a junction goes
    n.tidy(stub=(0, 0, 0))
    assert len(n.edges) == 1
    assert R._radius(R._even(n.edges[0]["p"], 2.0), 2).min() < 0.6 * R.TIGHT[1]
    R.round_bends(n)
    q = R._even(n.edges[0]["p"], 2.0)
    assert R._radius(q, 2)[2:-2].min() > 0.95 * R.TIGHT[1]
    assert {tuple(np.round(p, 6)) for p in (q[0], q[-1])} == {(0.0, 0.0), (130.0, 95.0)}


def test_a_road_carries_the_number_and_name_most_of_its_lines_have():
    src = {**lines((0, [[0, 0], [200, 0]]), (0, [[200, 0], [600, 0]]), (0, [[0, 3], [600, 3]]),             # a motorway's two sides
                   (2, [[0, 12], [600, 12]]), (2, [[300, 0], [300, 200]]), (2, [[300, 200], [300, 400]]), (2, [[500, 0], [500, 90]])),
           "ref": np.array(["52", "", "52;PR-1", "PR 1", "", "Pr-0552", ""]),
           "name": np.array(["", "Autopista Luis", "Autopista Luis", "", "Carretera Quemados", "Carretera Quemados", ""])}
    num, name = R.numbers(src)
    assert num == ["52", "52", "52", "1", "552", "552", ""]                         # a line's own; its name's; none
    n = net_of((0, [[0, 1.5], [600, 1.5]]), (2, [[300, 1.5], [300, 400]]), (2, [[500, 1.5], [500, 90]]), (2, [[0, 300], [90, 300]]))
    R.call(n, src)
    assert [(e["ref"], e["name"]) for e in n.edges] == [("52", "Autopista Luis"), ("552", "Carretera Quemados"), ("", ""), ("", "")]
    one = {**lines((2, [[0, 0], [90, 0]]), (2, [[90, 0], [900, 0]])), "ref": np.array(["105", ""]), "name": np.array(["Ruta Panorámica"] * 2)}
    assert R.numbers(one)[0] == ["105", ""]                                          # a tenth of a name does not speak for all
    n = net_of((2, [[0, 0], [30, 0]]), (2, [[30, 0], [200, 0]]))
    for e, q in zip(n.edges, ("8", "14")):
        e.update(ref=q, name="Carretera " + q)
    n.tidy()
    assert [(e["ref"], e["name"]) for e in n.edges] == [("14", "Carretera 14")]      # made one: the longer part's
    n = net_of((2, [[0, 0], [30, 0]]))
    R.call(n, lines((2, [[0, 0], [30, 0]])))                                         # a source that names nothing
    assert n.edges[0]["ref"] == n.edges[0]["name"] == ""


@pytest.mark.parametrize("text,number", [("PR-129", "129"), ("2", "2"), ("Carretera 157", "157"), ("Carr. 0843", "843"), ("Pr-552", "552"),
                                         ("PR 3", "3"), ("Calle 5", ""), ("Avenida Regimiento 65 de Infantería", ""), ("", ""),
                                         ("Carretera PR-4416", "4416"), ("Ruta 66", "66"), ("Calle 25 de Julio", ""),
                                         ("65 de Infantería", ""), ("Carretera Estatal 183", "183"), ("PR-167R", "167R"), ("Calle 4R", "")])
def test_a_route_number_is_read_from_what_people_write(text, number):
    assert R._number(text) == number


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


def test_a_ring_road_keeps_its_citys_level_all_round():
    """Where steep roads joined it the ring was pulled up to 1.7 m under the city's pad, and the plate's edge stood there
    like a wall (V9.13: ten walks of the QA bot got stuck at one)."""
    box = [[200, 150], [400, 150], [400, 250], [200, 250]]
    n = net_of((1, [box[0], box[1]]), (1, [box[1], box[2]]), (1, [box[2], box[3]]), (1, [box[3], box[0]]), (2, [box[0], [200, 20]]),
               (2, [box[2], [400, 390]]), (2, [box[3], [20, 250]]))
    y = hill(0.22)
    y[34:66, 47:103] = 54.0                                                         # the pad, on a slope that falls 0.22 m a metre
    f = T.HeightField(y, 0, 0, CELL)
    at = lambda p: f.height(p[:, 0], p[:, 1])
    ring = lambda p: (np.abs(np.maximum(np.abs(p[:, 0] - 300) / 100, np.abs(p[:, 1] - 200) / 50) - 1) < 0.02)
    dry = (lambda p: np.full(len(p), -np.inf)), (lambda p: np.zeros(len(p), bool))
    R.profile(n, at, *dry)
    assert max(np.abs(e["p"][ring(e["p"]), 2] - 54.0).max() for e in n.edges) > 0.4   # left to itself it dips
    R.profile(n, at, *dry, pin=lambda p: np.where(ring(p), 54.12, np.nan))
    for e in n.edges:
        p = e["p"]
        on = ring(p)
        assert on.any() and np.abs(p[on, 2] - 54.12).max() < 1e-6
        s = np.hypot(*np.diff(p[:, :2], axis=0).T)
        assert (np.abs(np.diff(p[:, 2])) / s).max() <= R.GRADE[e["kind"]] + 1e-6


def test_a_road_that_cannot_keep_up_with_its_mountain_may_climb_more_steeply_and_no_other():
    """From a city's level ring a motorway climbing 16% reached the hills up to 38 m under the ground (V9.13, PR-10)."""
    n = net_of((0, [[20, 200], [300, 200]]), (0, [[300, 200], [580, 200]]), (2, [[300, 200], [300, 20]]), (0, [[20, 380], [580, 380]]))
    up = lambda p: np.where(p[:, 1] < 300, 10 + 0.21 * np.maximum(p[:, 0] - 20, 0), 10 + 0.05 * p[:, 0])
    dry = (lambda p: np.full(len(p), -np.inf)), (lambda p: np.zeros(len(p), bool))
    pin = lambda p: np.where((p[:, 0] < 22) & (p[:, 1] < 300), 10.0, np.nan)
    off = lambda: max(float((up(e["p"]) - e["p"][:, 2]).max()) for e in n.edges)
    run = lambda: R.profile(n, up, *dry, pin=pin)
    run()
    assert off() > 20
    assert R.steepen(n, up, run) >= 1
    assert off() < R.OFF + 1
    assert R.GRADE[0] < n.edges[0]["grade"] <= R.STEEP[0]
    assert n.edges[3].get("grade", R.GRADE[0]) == R.GRADE[0]                         # the road on the plain keeps its own
    for e in n.edges:
        s = np.hypot(*np.diff(e["p"][:, :2], axis=0).T)
        assert (np.abs(np.diff(e["p"][:, 2])) / s).max() <= e.get("grade", R.GRADE[e["kind"]]) + 1e-6


def slope_changes(e):
    p = e["p"]
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
    g = np.diff(p[:, 2]) / np.maximum(np.diff(s), 1e-3)
    return s, g


def test_a_road_leaves_a_junction_gently_and_goes_over_a_river_without_a_peak():
    n = net_of((2, [[60, 200], [300, 200]]), (2, [[300, 200], [540, 200]]), (2, [[300, 200], [300, 40]]), (2, [[300, 200], [300, 360]]))
    f = T.HeightField(hill(0.22), 0, 0, CELL)
    at = lambda p: f.height(p[:, 0], p[:, 1])
    floor = lambda p: np.where(np.abs(p[:, 0] - 440) < 5, 61.0, -np.inf)          # a river's bank to clear, 7 m over the ground
    R.profile(n, at, floor, lambda p: np.zeros(len(p), bool))
    for e in n.edges:
        s, g = slope_changes(e)
        assert np.abs(np.diff(g)).max() < 0.13
        out, into = int(np.searchsorted(s, e["mouth"][0] - 1e-6)), int(np.searchsorted(s, s[-1] - e["mouth"][1] - 1e-6))
        assert max(abs(g[out]), abs(g[into - 1])) <= 0.35 * R.GRADE[e["kind"]]
    p = n.edges[1]["p"]
    assert p[np.abs(p[:, 0] - 440) < 5, 2].min() >= 61.0 - 1e-6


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
