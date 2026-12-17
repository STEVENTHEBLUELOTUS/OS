"""V9.10.1 trimmed base plates (map_maker/plate_trim.py and boriken_anchors.py --plate trim; Steven 12-16: "Base
plates: trim them to the buildings"). Small stand-in scans with the round-5 fields; Sigma's files are not used here
(the evidence runs them).
"""
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "map_maker"))
sys.path.insert(0, str(HERE))
import boriken_anchors as ba  # noqa: E402
import plate_trim as pt  # noqa: E402
from test_map_maker_v910 import island_fixture, write_inputs  # noqa: E402


def square(cx, cz, a):
    return [[cx - a / 2, cz - a / 2], [cx + a / 2, cz - a / 2], [cx + a / 2, cz + a / 2], [cx - a / 2, cz + a / 2]]


def scan_of(polys, ground=(60.0, 50.0)):
    return {"ground": list(ground), "buildings": [{"poly": p, "h": 5.0} for p in polys], "roads": []}


def test_one_building_gives_the_rounded_square_and_a_closed_outline():
    a, r = 10.0, 3.0
    pl = pt.Plate(scan_of([square(0, 0, a)]), (60.0, 50.0), dilate=r)
    st = pl.stats()
    assert st["area"] == pytest.approx(a * a + 4 * a * r + math.pi * r * r, rel=0.02)
    assert st["boundary_length"] == pytest.approx(4 * a + 2 * math.pi * r, rel=0.02)
    assert st["pieces"] == 1 and st["holes_filled_samples"] == 0
    ends = Counter()
    for p, q in pl.segments():
        ends[(round(p[0], 9), round(p[1], 9))] += 1
        ends[(round(q[0], 9), round(q[1], 9))] += 1
    assert ends and set(ends.values()) == {2}          # every outline point starts one segment and ends another
    assert pl.inside(np.array([0.0, 6.0, 9.0]), np.array([0.0, 0.0, 9.0])).tolist() == [True, True, False]


def test_the_cells_share_their_edge_points_so_the_plate_has_no_cracks():
    pl = pt.Plate(scan_of([square(-8, 3, 6), square(9, -4, 4), [[0, 10], [7, 14], [2, 18]]]), (60.0, 50.0), dilate=2.5)
    edge_pts = {}
    for i, j, poly, _ in pl.cells():
        for x, z in poly:
            on_v = min(abs(x - pl.xs[i]), abs(x - pl.xs[i + 1])) < 1e-12
            on_h = min(abs(z - pl.zs[j]), abs(z - pl.zs[j + 1])) < 1e-12
            assert on_v or on_h                         # every polygon point lies on its cell's border
            edge_pts.setdefault((round(x, 9), round(z, 9)), set()).add((i, j))
    # a crossing inside the grid belongs to the two cells on either side of its edge
    shared = [cells for (x, z), cells in edge_pts.items()
              if not any(abs(x - v) < 1e-9 for v in pl.xs) or not any(abs(z - v) < 1e-9 for v in pl.zs)]
    assert shared and all(len(c) == 2 for c in shared)


def test_a_courtyard_enclosed_by_buildings_is_filled():
    ring = [[[-20, -20], [20, -20], [20, -17], [-20, -17]], [[-20, 17], [20, 17], [20, 20], [-20, 20]],
            [[-20, -17], [-17, -17], [-17, 17], [-20, 17]], [[17, -17], [20, -17], [20, 17], [17, 17]]]
    pl = pt.Plate(scan_of(ring), (60.0, 50.0), dilate=3.0)
    assert pl.holes_filled > 0
    assert pl.inside(np.array([0.0]), np.array([0.0]))[0]                  # the courtyard centre is plate
    assert not pl.inside(np.array([27.0]), np.array([0.0]))[0]              # 7 units outside the ring is not
    assert pl.stats()["pieces"] == 1


def test_the_grid_is_aligned_with_the_naip_quad():
    pl = pt.Plate(scan_of([square(0, 0, 10), square(33, 0, 4)]), (60.1, 49.7), dilate=3.0)
    assert any(abs(x + 30.05) < 1e-9 for x in pl.xs) and any(abs(x - 30.05) < 1e-9 for x in pl.xs)
    assert any(abs(z + 24.85) < 1e-9 for z in pl.zs) and any(abs(z - 24.85) < 1e-9 for z in pl.zs)
    for i in range(len(pl.xs) - 1):
        for j in range(len(pl.zs) - 1):
            cx, cz = (pl.xs[i] + pl.xs[i + 1]) / 2, (pl.zs[j] + pl.zs[j + 1]) / 2
            assert pl.naip_cell(i, j) == (abs(cx) < 30.05 and abs(cz) < 24.85)
    assert pl.xs[-1] >= 35 + 3                         # the grid holds the building past the quad and its margin


def test_the_give_way_grid_is_a_lower_bound_of_the_distance_to_the_plate():
    pl = pt.Plate(scan_of([square(0, 0, 10), [[12, 12], [20, 12], [16, 19]]]), (60.0, 50.0), dilate=3.0)
    ax, az, k = 1000.0, -500.0, 2.5

    def to_world(x, z):
        return ax + np.asarray(x) * k, az + np.asarray(z) * k

    def to_scan(x, z):
        return (np.asarray(x) - ax) / k, (np.asarray(z) - az) / k
    g = pt.dist_grid(pl, to_world, to_scan, world_cell=10.0, margin=150.0)
    rng = np.random.default_rng(3)
    px = ax + rng.uniform(-150, 150, 4000)
    pz = az + rng.uniform(-150, 150, 4000)
    seg = pl.segments()
    wa = np.stack(to_world(seg[:, 0, 0], seg[:, 0, 1]), 1)
    wb = np.stack(to_world(seg[:, 1, 0], seg[:, 1, 1]), 1)
    exact = pt._seg_dist(px, pz, wa[:, 0], wa[:, 1], wb[:, 0], wb[:, 1]).min(1)
    inside = pl.inside(*to_scan(px, pz))
    exact[inside] = 0.0
    got = pt.grid_lookup(g, px, pz)
    assert np.all(got <= exact + 1e-9)                 # never more than the true distance
    assert np.all(got[inside] == 0.0)                  # every plate point is in a zero cell
    assert np.all(exact - got <= 10.0 * math.sqrt(2) + 0.011)   # and at most one cell diagonal less
    assert pt.grid_lookup(g, [ax + 1e6], [az])[0] == math.inf
    assert pt.grid_rect_min(g, ax - 1, az - 1, ax + 1, az + 1) == 0.0


def test_trimmed_anchors_count_what_is_over_the_plate_not_the_round5_slab(tmp_path):
    rect = ba.anchors(*write_inputs(tmp_path / "a"))["tiles"]["ponce"]
    ax, az = rect["anchor"]
    fl = rect["floor_y"]
    f = rect["footprint_tile"]
    isl = island_fixture()
    isl["buildings"] = [[ax, fl, az, 10, 4, 10, 0.0, [0.5, 0.5, 0.5]],                 # on the city: over both
                        [f[0] + 3, fl, f[1] + 3, 10, 4, 10, 0.0, [0.5, 0.5, 0.5]]]     # slab corner: rect only
    inp = write_inputs(tmp_path / "b", island=isl)
    r = ba.anchors(*inp)["tiles"]["ponce"]
    t = ba.anchors(*inp, plate="trim")["tiles"]["ponce"]
    assert r["island_buildings_over"] == [0, 1] and t["island_buildings_over"] == [0]
    assert r["island_instances_hidden"]["buildings"] == 2 and t["island_instances_hidden"]["buildings"] == 1
    assert t["round5_slab_rect"] == f and t["r_show"] == r["r_show"]          # the swap radii do not move
    p = t["plate"]
    assert p["building_vertices_outside"] == 0 and p["pieces"] == 2           # the fixture's two buildings are apart
    assert len(p["f"]) == p["nx"] * p["nz"] and p["give_way"]["nx"] * p["give_way"]["nz"] == len(p["give_way"]["values"])
    assert t["footprint_size"][0] < r["footprint_size"][0] and t["footprint_size"][1] < r["footprint_size"][1]


def test_trimmed_plates_free_the_pair_that_the_slabs_kept_apart(tmp_path):
    inp = write_inputs(tmp_path / "in")
    assert [p["tiles"] for p in ba.anchors(*inp)["exclusive_pairs"]] == [["vsj", "santurce"]]
    rep = ba.anchors(*inp, plate="trim")
    assert rep["format"] == "edon-boriken-anchors/2" and rep["exclusive_pairs"] == []
    emb = rep["round11_embed"]["rect"]
    assert rep["tiles"]["vsj"]["hides_round11_embed"] is True        # the inset sits on Viejo San Juan's anchor
    s = rep["tiles"]["santurce"]
    assert s["footprint_tile"][0] < emb[2] and s["hides_round11_embed"] is True   # its plate still reaches the inset
    assert rep["tiles"]["ponce"]["hides_round11_embed"] is False


def test_a_plate_that_stops_short_of_the_inset_leaves_it_shown(tmp_path):
    isl = island_fixture()
    isl["tile"]["anchor"] = [2120.2 - 40.0, -1629.1]                 # inset's east edge now 2367.7, west of Santurce's plate
    rep = ba.anchors(*write_inputs(tmp_path / "in", island=isl), plate="trim")
    s, emb = rep["tiles"]["santurce"], rep["round11_embed"]["rect"]
    assert emb[2] < s["footprint_tile"][0] - 7.1                        # more than one give-way cell diagonal apart
    assert s["hides_round11_embed"] is False and rep["tiles"]["vsj"]["hides_round11_embed"] is True
    assert ba.anchors(*write_inputs(tmp_path / "r", island=isl))["tiles"]["santurce"]["hides_round11_embed"] is True


def test_plates_that_overlap_are_measured_and_kept_exclusive(tmp_path):
    big = scan_of([square(x, z, 9) for x in range(-110, 111, 10) for z in range(-100, 101, 10)], ground=(148.1, 132.7))
    big2 = dict(big, ground=[127.0, 110.6])
    inp = write_inputs(tmp_path / "in", scans={"vsj": big, "santurce": big2})
    rep = ba.anchors(*inp, plate="trim")
    pairs = {tuple(p["tiles"]): p for p in rep["exclusive_pairs"]}
    assert set(pairs) == {("vsj", "santurce")} and pairs[("vsj", "santurce")]["overlap_area"] > 0
    assert pairs[("vsj", "santurce")]["largest_scale_without_overlap"] is None


def test_the_skirt_reaches_below_the_ground_and_the_sea(tmp_path):
    rep = ba.anchors(*write_inputs(tmp_path / "in"), plate="trim")
    for t in rep["tiles"].values():
        p = t["plate"]
        # below whichever shows at the plate's edge: the island lowered to the floor, or the sea over it
        assert p["skirt_bottom_world"] <= max(t["floor_y"], ba.WATER_Y) - ba.SKIRT_BELOW + 1e-9
        assert p["skirt_bottom_world"] >= ba.WATER_Y - ba.SKIRT_BELOW - 1e-9
        assert p["skirt_bottom_local"] == pytest.approx((p["skirt_bottom_world"] - t["tile_origin_y"]) / t["node_scale"], abs=1e-3)
