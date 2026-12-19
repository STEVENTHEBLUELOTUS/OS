"""V9.10.2 road strips (Steven 12-19: "clip them at the island's coast (and at water generally). Keeping every street item
is the win; green strips running into the sea is a defect"). island_water.py reads round 2's water the way boriken.gd
draws it; boriken_anchors --water-clip leaves off the plate the street items whose growth would lie over that water,
and lists exactly which items Godot's trim will drop. Small stand-in islands and scans; Sigma's files are not used
here (the evidence runs them).
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "map_maker"))
sys.path.insert(0, str(HERE))
import assemble_world as aw  # noqa: E402
import boriken_anchors as ba  # noqa: E402
import island_water as iw  # noqa: E402
import plate_trim as pt  # noqa: E402
from test_map_maker_v910 import island_fixture, write_inputs  # noqa: E402
from test_plate_street_v9102 import road, tree, write_dump  # noqa: E402
from test_plate_trim_v9101 import scan_of, square  # noqa: E402

GODOT = HERE.parent / "map_maker" / "godot"


def grid_indices(nx, nz):
    out = []
    for j in range(nz - 1):
        for i in range(nx - 1):
            a = j * nx + i
            out += [a, a + nx, a + 1, a + 1, a + nx, a + nx + 1]
    return out


def small_island(ys, **extra):
    """A 4 x 3 terrain grid, 10 units a cell, heights ys[j][i]; round 2's index split; extra fields as given."""
    nz, nx = len(ys), len(ys[0])
    verts = [[10.0 * i, float(ys[j][i]), 10.0 * j] for j in range(nz) for i in range(nx)]
    return {"terrain": {"verts": verts, "indices": grid_indices(nx, nz)},
            "coast": extra.get("coast", [[[-5, -5], [40, -5], [40, 30], [-5, 30], [-5, -5]]]),
            "lakes": extra.get("lakes", []), "rivers": extra.get("rivers", [])}


def test_the_sea_follows_the_drawn_triangles_not_a_bilinear_guess():
    # cell (0, 0) has sea at (0,0) and (1,1) and land at (1,0) and (0,1): split along (1,0)-(0,1) the drawn terrain is
    # land all along that diagonal, where a bilinear read (boriken_anchors.terrain_height) puts it under the sea plane
    ys = [[-14, 20, 20, 20], [20, -14, 20, 20], [20, 20, 20, 20]]
    w = iw.IslandWater(small_island(ys), nx=4, nz=3)
    assert w.height(5.0, 5.0)[0] == pytest.approx(20.0)                       # on the diagonal: -14 + 34 * 1
    assert w.height(4.0, 4.0)[0] == pytest.approx(-14 + 34 * 0.8)
    bilinear = 0.36 * -14 + 0.24 * 20 + 0.24 * 20 + 0.16 * -14
    assert bilinear < iw.WATER_Y < w.height(4.0, 4.0)[0]
    m = w.mask([4.0, 0.5, 25.0, -20.0], [4.0, 0.5, 15.0, 5.0])
    assert m[0] == 0 and m[1] & iw.SEA and m[2] == 0
    assert m[3] & iw.SEA and m[3] & iw.OFF_COAST                                # off the grid and off the ring


def test_coast_rings_lakes_and_rivers_as_godot_draws_them():
    lake = {"name": "L", "pos": [15.0, 20.0, 10.0], "rx": 4.0, "rz": 2.0}
    river = {"name": "R", "width": 2.0, "pts": [[0.0, 20.0, 18.0], [30.0, 20.0, 18.0]]}
    ring = [[-5, -5], [22, -5], [22, 30], [-5, 30], [-5, -5]]                 # the east part of the grid is off the coast
    w = iw.IslandWater(small_island([[20] * 4] * 3, coast=[ring], lakes=[lake], rivers=[river]), nx=4, nz=3)
    # the lake is a 28-gon inscribed in its ellipse: just inside the ellipse between two vertices is not lake
    a = math.pi / 28
    r_in, r_out = math.cos(a) * 0.999, math.cos(a) * 1.004
    px = [15 + 4 * math.sin(a) * r for r in (r_in, r_out)]
    pz = [10 + 2 * math.cos(a) * r for r in (r_in, r_out)]
    assert ((px[1] - 15) / 4) ** 2 + ((pz[1] - 10) / 2) ** 2 < 1                # inside the ellipse
    m = w.mask(px + [10.0, 10.0, 30.0], pz + [18.99, 19.01, 2.0])
    assert m[0] == iw.LAKE and m[1] == 0
    assert m[2] == iw.RIVER and m[3] == 0                                      # half the river's width, then past it
    assert m[4] == iw.OFF_COAST


def test_the_island_must_be_round_2s_grid():
    isl = small_island([[20] * 4] * 3)
    with pytest.raises(iw.IslandRefused):
        iw.IslandWater(isl, nx=5, nz=3)
    isl["terrain"]["indices"][0], isl["terrain"]["indices"][1] = isl["terrain"]["indices"][1], isl["terrain"]["indices"][0]
    with pytest.raises(iw.IslandRefused):
        iw.IslandWater(isl, nx=4, nz=3)


class Pond:
    """Stand-in water: sea east of x = 15 and a pond over the base plate (|x|, |z| < 3)."""

    def mask(self, x, z):
        x, z = np.asarray(x, float), np.asarray(z, float)
        return ((x > 15) | ((np.abs(x) < 3) & (np.abs(z) < 3))).astype(np.uint8) * iw.SEA


def street_xz(items):
    xz, polys, pts, n = {}, [], [], {}
    for kind in pt.STREET_KINDS:
        arrs = items.get(kind, [])
        per = {"roads": 6, "trees": 60, "cars": 30, "lamps": 6}[kind]
        xz[kind] = np.array(arrs, float).reshape(-1, per, 2)
        n[kind] = len(arrs)
        for a in arrs:
            polys.append(pt.hull(a))
            pts.append(a)
    return {"polys": polys, "points": np.concatenate(pts), "items": n, "xz": xz, "sha256": {}, "scan_tile_sha256": None,
            "godot": None}


def test_only_growth_past_the_photo_quad_over_water_is_clipped():
    base = pt.Plate(scan_of([square(0, 0, 6)]), (60.0, 50.0))
    st = street_xz({"roads": [road(8, 0, 20, 0),          # off the base plate, over water inside the quad (x 15..20)
                              road(8, 10, 40, 10),        # past the quad (x > 30) and over water there
                              road(-8, 0, -40, 0)],       # past the quad, over land
                    "trees": [tree(1.0, 1.0)]})           # on the base plate, over the pond
    ident = (lambda x, z: (np.asarray(x), np.asarray(z)))
    q = ba.water_clip_items(base, st, Pond(), ident, (60.0, 50.0), "past-quad")
    assert q["roads"]["grow"].tolist() == [True, True, True] and q["trees"]["grow"].tolist() == [False]
    assert q["roads"]["clip"].tolist() == [False, True, False] and q["trees"]["clip"].tolist() == [False]
    a = ba.water_clip_items(base, st, Pond(), ident, (60.0, 50.0), "all")
    assert a["roads"]["clip"].tolist() == [True, True, False] and a["trees"]["clip"].tolist() == [False]
    assert a["roads"]["bits"][0] == iw.SEA
    with pytest.raises(ValueError):
        ba.water_clip_items(base, st, Pond(), ident, (60.0, 50.0), "off")


def test_street_subset_keeps_the_dump_order():
    st = street_xz({"roads": [road(0, 0, 5, 0), road(0, 2, 5, 2), road(0, 4, 5, 4)], "trees": [tree(9, 9)]})
    sub = pt.street_subset(st, {"roads": np.array([True, False, True])})
    assert sub["items"] == {"roads": 2, "trees": 1, "cars": 0, "lamps": 0}
    assert np.array_equal(sub["xz"]["roads"][1], st["xz"]["roads"][2])
    assert sub["polys"][1] == st["polys"][2] and len(sub["points"]) == 2 * 6 + 60
    with pytest.raises(ValueError):
        pt.street_subset(st, {"roads": np.array([True, False])})


def wet_inputs(root: Path):
    """The V9.10 stand-in island with round 2's index list, one coast ring round the grid, land everywhere (lifted)
    and a lake east of Ponce's photo quad."""
    isl = island_fixture()
    for v in isl["terrain"]["verts"]:
        v[1] += 20.0
    isl["terrain"]["indices"] = grid_indices(ba.TERRAIN_NX, ba.TERRAIN_NZ)
    xs = [v[0] for v in isl["terrain"]["verts"]]
    zs = [v[2] for v in isl["terrain"]["verts"]]
    isl["coast"] = [[[min(xs) + 1, min(zs) + 1], [max(xs) - 1, min(zs) + 1], [max(xs) - 1, max(zs) - 1],
                     [min(xs) + 1, max(zs) - 1], [min(xs) + 1, min(zs) + 1]]]
    lon1, lat1, lon2, lat2 = ba.TILES["ponce"]["bbox"]
    ax, az = ba.project((lon1 + lon2) / 2, (lat1 + lat2) / 2)
    gw = ba.TILES["ponce"]["ground"][0]
    k = 0.25 / ba.SCAN_SCALE
    isl["lakes"] = [{"name": "test lake", "pos": [ax + (gw / 2 + 20) * k, 20.0, az], "rx": 12.0 * k, "rz": 12.0 * k}]
    isl["rivers"] = []
    return write_inputs(root, island=isl)


def wet_dump(root: Path, inp):
    tiles = {}
    for t in ba.TILES:
        scan = json.loads((inp[1] / f"{t}_scan.json").read_text())
        x, z = np.mean(np.array(scan["buildings"][0]["poly"], float), 0)
        tiles[t] = {"trees": [tree(x + 9.0, z + 1.0)], "roads": [road(x, z, x - 12.0, z + 5.0)]}
    gw = ba.TILES["ponce"]["ground"][0]
    tiles["ponce"]["roads"] += [road(gw / 2 - 4, 0.0, gw / 2 + 26, 0.0),       # out of the quad into the lake
                                road(-gw / 2 + 4, 0.0, -gw / 2 - 26, 0.0)]     # out of the quad over land
    write_dump(root, tiles)
    return root


def test_anchors_clip_the_strip_into_the_lake_and_list_what_godot_drops(tmp_path):
    inp = wet_inputs(tmp_path / "in")
    dump = wet_dump(tmp_path / "dump", inp)
    off = ba.anchors(*inp, plate="trim", street_dir=dump)                       # the Python default: no clip (759382a)
    assert all("water_clip" not in t["plate"]["street"] for t in off["tiles"].values())
    assert "water_clip" not in off["plate_mode"]
    assert off["tiles"]["ponce"]["plate"]["street"]["items"]["roads"] == 3
    rep = ba.anchors(*inp, plate="trim", street_dir=dump, water_clip="past-quad")
    assert rep["plate_mode"]["water_clip"] == "past-quad"
    w = rep["tiles"]["ponce"]["plate"]["street"]["water_clip"]
    assert w["dropped"] == {"roads": [1], "trees": [], "cars": [], "lamps": []}
    assert w["kept"]["roads"] == 2 and w["reasons"]["roads"]["lake"] == 1
    assert rep["tiles"]["ponce"]["plate"]["street"]["items"]["roads"] == 3      # built stays round 5's count
    assert rep["tiles"]["ponce"]["plate"]["street"]["grown_for"]["roads"] == 2
    for t in ("vsj", "santurce", "mayaguez"):
        assert rep["tiles"][t]["plate"]["street"]["water_clip"]["dropped"] == {k: [] for k in pt.STREET_KINDS}
    # the plate no longer reaches the lake: smaller than the unclipped plate, its east edge short of the lake
    p_off, p_on = off["tiles"]["ponce"], rep["tiles"]["ponce"]
    assert p_on["plate"]["area_world"] < p_off["plate"]["area_world"]
    lake_west = off["tiles"]["ponce"]["anchor"][0] + (ba.TILES["ponce"]["ground"][0] / 2 + 8) * 2.5
    assert p_off["footprint_tile"][2] > lake_west > p_on["footprint_tile"][2]
    with pytest.raises(ba.AnchorRefused):
        ba.anchors(*inp, plate="trim", water_clip="past-quad")                  # needs --street
    with pytest.raises(ba.AnchorRefused):
        ba.anchors(*inp, plate="trim", street_dir=dump, water_clip="wet")


def test_cli_clips_by_default_with_street_and_off_rolls_back(tmp_path):
    inp = wet_inputs(tmp_path / "in")
    dump = wet_dump(tmp_path / "dump", inp)
    a = [str(inp[0]), str(inp[1])]
    assert ba.main(a + [str(tmp_path / "on.json"), "--street", str(dump)]) == 0
    on = json.loads((tmp_path / "on.json").read_text())
    assert on["tiles"]["ponce"]["plate"]["street"]["water_clip"]["mode"] == "past-quad"
    assert ba.main(a + [str(tmp_path / "off.json"), "--street", str(dump), "--water-clip", "off"]) == 0
    off = json.loads((tmp_path / "off.json").read_text())
    assert off == ba.anchors(*inp, plate="trim", street_dir=dump)               # 759382a's anchors
    assert ba.main(a + [str(tmp_path / "x.json"), "--street", str(dump), "--water-clip", "wet"]) == 2
    assert ba.main(a + [str(tmp_path / "y.json"), "--water-clip", "all"]) == 3


def test_set_anchors_names_the_water_clip(tmp_path):
    proj = tmp_path / "p"
    (proj / "data").mkdir(parents=True)
    old = json.dumps({"inputs_sha256": {"a": "1"}, "tiles": {"t": {"plate": {"dilate": 3.0}}}}).encode()
    (proj / "data" / "anchors.json").write_bytes(old)
    prov = {"inputs": {"anchors": "x"}, "anchors_inputs_sha256": {"a": "1"},
            "files": [{"path": "data/anchors.json", "sha256": aw.sha256(old), "bytes": len(old), "from": "edon:anchors"}]}
    (proj / "PROVENANCE.json").write_text(json.dumps(prov))
    new = tmp_path / "clip.json"
    new.write_text(json.dumps({"inputs_sha256": {"a": "1"}, "tiles": {"t": {"plate": {
        "street": {"margin": 0.5, "water_clip": {"mode": "past-quad"}}}}}}))
    out = aw.set_anchors(proj, new)
    assert out["files"][0]["from"] == "edon:anchors (boriken_anchors.py --street --water-clip past-quad)"


def test_godot_checks_the_dropped_items_against_the_anchors_list():
    t = (GODOT / "scan_tile_node.gd").read_text(encoding="utf-8")
    assert "trim_dropped[what] = dropped" in t
    w = (GODOT / "world.gd").read_text(encoding="utf-8")
    assert "p.street.water_clip.dropped[what]" in w and "got == want" in w
    assert "same(mono.trim_dropped, cut.trim_dropped" in w                     # the slice check compares them too
