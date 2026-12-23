"""V9.11.1, island loop 1: everything on the island stands on its ground (map_maker/island_seat.py).

Round 2 placed buildings, trees, rocks and lamps at heights of its own: 903 buildings floated (the hero's head hit the
underside of one 1.5 m over a slope), 405 were under the ground, 1,307 stood on a highway and 2,741 lamps on one."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "map_maker"), str(HERE)]
import island_audit as ia  # noqa: E402
import island_seat as st  # noqa: E402

COL = [0.5, 0.5, 0.5]


def island(slope=0.3, **kw):
    """A 400 x 400 m slope rising east, 20 m grid, columns rounded to 0.1 m like round 2's; one highway along z = 0."""
    n = 21
    xs = [round(-200 + 20 * i + (0.05 if i % 2 else 0.0), 1) for i in range(n)]
    verts = [[x, round(80 + slope * x, 3), -200.0 + 20 * j] for j in range(n) for x in xs]
    idx = []
    for j in range(n - 1):
        for i in range(n - 1):
            v = j * n + i
            idx += [v, v + n, v + 1, v + 1, v + n, v + n + 1]
    d = {"terrain": {"verts": verts, "indices": idx}, "buildings": [], "trees": [], "extra_trees": [], "rocks": [],
         "lamps": [], "cities": [], "roads": [{"cls": "motorway", "width": 20, "pts": [[-190, 80, 0], [190, 80, 0]]}]}
    d.update(kw)
    return d


def ground(x, slope=0.3):
    return 80 + slope * x


def test_a_floating_building_gets_a_foundation_and_keeps_its_height_over_the_ground():
    # 20 x 12 x 16 at x = 50: the ground under it runs 92..98; its base floats at 105
    d, rep = st.seat(island(buildings=[[50, 111, 80, 20, 12, 16, 0.0, COL]]))
    x, y, z, sx, sy, sz, ry, col = d["buildings"][0]
    assert (x, z, sx, sz, ry, col) == (50, 80, 20, 16, 0.0, COL)
    assert y - sy / 2 <= ground(40) - 0.3                       # under the lowest ground beneath it
    assert y + sy / 2 == pytest.approx(ground(50) + 12, abs=0.11)       # as tall over its middle as before
    assert rep["buildings"]["floating_before"] == 1


def test_a_buried_building_comes_up_and_keeps_a_storey_over_the_uphill_ground():
    d, rep = st.seat(island(slope=0.6, buildings=[[50, 80, 80, 40, 6, 16, 0.0, COL]]))       # ground 98..122 under it
    _, y, _, _, sy, _, _, _ = d["buildings"][0]
    assert y + sy / 2 >= ground(70, 0.6) + st.STOREY - 0.01
    assert rep["buildings"]["sunk_before"] == 1


def test_a_turned_building_is_measured_at_its_turned_corners():
    d, _ = st.seat(island(buildings=[[50, 111, 80, 60, 12, 4, np.pi / 2, COL]]))         # turned: 4 m across the slope
    _, y, _, _, sy, _, _, _ = d["buildings"][0]
    assert ground(48) - 1.2 < y - sy / 2 < ground(48) - 0.3


def test_buildings_on_the_highway_or_in_the_sea_are_cleared_and_those_beside_it_stay():
    on, beside = [0, 90, 5, 20, 12, 16, 0.0, COL], [0, 90, 24, 20, 12, 16, 0.0, COL]
    d, rep = st.seat(island(buildings=[on, beside]))
    assert [b[2] for b in d["buildings"]] == [24] and rep["buildings"]["cleared_from_roads"] == 1
    sea = island(slope=0.6, buildings=[[-180, 5, 80, 10, 12, 10, 0.0, COL]])                  # ground -28 there
    d, rep = st.seat(sea)
    assert d["buildings"] == [] and rep["buildings"]["cleared_from_water"] == 1


def test_trees_rocks_and_lamps_stand_on_the_ground_and_lamps_beside_the_road():
    src = island(trees=[[50, 130, 80, 9.0, 0], [0, 80, 2, 9.0, 1]], extra_trees=[[60, 10, 90, 12.0, 0]],
                 rocks=[[70, 150, 80, 10.0, 0.5]], lamps=[[30, 80, 1.0], [30, 80, 60.0]])
    d, rep = st.seat(src)
    assert [t[1] for t in d["trees"]] == pytest.approx([ground(50)], abs=0.05)              # the one on the road is gone
    assert d["extra_trees"][0][1] == pytest.approx(ground(60), abs=0.05)
    r = d["rocks"][0]                                                                       # its base (y - 0.8 s) in the ground
    assert ground(60) - 1.5 < r[1] - 0.8 * r[3] <= ground(60)
    a, b = d["lamps"]
    assert a[0] == pytest.approx(30, abs=1.5) and a[2] == pytest.approx(10 + st.LAMP_OUT, abs=0.1)   # to the road's edge
    assert b[2] == 60.0 and a[1] == pytest.approx(ground(a[0]), abs=0.05) and b[1] == pytest.approx(ground(30), abs=0.05)
    assert rep["lamps"]["moved_off_roads"] == 1


def test_the_audit_finds_nothing_left_and_the_input_is_untouched():
    rng = np.random.default_rng(5)
    b = [[float(x), float(rng.uniform(40, 160)), float(z), 18, 12, 14, float(r), COL]
         for x, z, r in zip(rng.uniform(-170, 170, 60), rng.uniform(-170, 170, 60), rng.uniform(-0.4, 0.4, 60))]
    t = [[float(x), 90.0, float(z), 8.0, 0] for x, z in rng.uniform(-170, 170, (60, 2))]
    src = island(buildings=b, trees=t, lamps=[[float(x), 80.0, 0.5] for x in range(-150, 150, 20)],
                 rocks=[[float(x), 95.0, 120.0, 9.0, 0.3] for x in range(-150, 150, 50)])
    keep = copy.deepcopy(src)
    before = ia.audit(src)["items"]
    assert before["buildings"]["floating"] and before["buildings"]["on_road"] and before["lamps"]["on_road"]
    d, _ = st.seat(src)
    assert src == keep
    after = ia.audit(d)["items"]
    for k in ("buildings", "trees", "lamps", "rocks"):
        assert (after[k]["floating"], after[k]["sunk"], after[k]["on_road"]) == (0, 0, 0), (k, after[k])


def test_the_height_follows_the_rounded_columns():
    d = island(slope=2.0)
    T = ia.Terrain(d["terrain"])
    x = np.array([v[0] for v in d["terrain"]["verts"][:21]])
    mid = (x[:-1] + x[1:]) / 2
    want = np.interp(mid, x, [v[1] for v in d["terrain"]["verts"][:21]])
    assert np.abs(T.height(mid, np.full(20, -200.0)) - want).max() < 1e-6


def test_cli(tmp_path):
    p, o = tmp_path / "in.json", tmp_path / "out.json"
    p.write_text(json.dumps(island(buildings=[[50, 111, 80, 20, 12, 16, 0.0, COL]])))
    assert st.main([str(p), str(o), "--report", str(tmp_path / "r.json")]) == 0
    assert json.loads(o.read_text())["buildings"][0][1] < 111
    r = json.loads((tmp_path / "r.json").read_text())
    assert len(r["input_sha256"]) == len(r["output_sha256"]) == 64 and r["buildings"]["kept"] == 1
    p.write_text("{}")
    assert st.main([str(p), str(o)]) == 3
