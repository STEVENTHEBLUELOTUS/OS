"""Whole-island audit (Island loop 1): a tiny synthetic island with one of every defect the real island has."""
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map_maker"))
import island_audit as ia  # noqa: E402

NX, NZ, DX, DZ = 13, 9, 50.0, 50.0
X0, Z0 = -300.0, -200.0


def _grid(height):
    verts = []
    for j in range(NZ):
        for i in range(NX):
            x, z = X0 + i * DX, Z0 + j * DZ
            verts.append([x, float(height(x, z)), z])
    idx = []
    for j in range(NZ - 1):
        for i in range(NX - 1):
            v = j * NX + i
            idx += [v, v + NX, v + 1, v + 1, v + NX, v + NX + 1]
    return {"verts": verts, "colors": [[0, 0, 0]] * len(verts), "uvs": [[0, 0]] * len(verts),
            "normals": [[0, 1, 0]] * len(verts), "indices": idx, "naip": False}


def island():
    def h(x, z):
        if x >= 250.0:                    # sea in the east
            return -14.0
        if x <= -200.0:                   # a plateau 120 m up, behind a 50 m wide wall (slope 67 degrees)
            return 130.0
        return 10.0
    return {
        "terrain": _grid(h),
        "roads": [
            {"cls": "motorway", "width": 10, "pts": [[-150.0, 10.0, 0.0], [150.0, 10.0, 0.0]]},      # on the ground
            {"cls": "trunk", "width": 10, "pts": [[150.0, 10.0, 0.0], [150.0, 14.0, 150.0]]},         # climbs to +4 m
            {"cls": "primary", "width": 10, "pts": [[-150.0, 7.0, -150.0], [100.0, 7.0, -150.0]]},    # 3 m under
        ],
        "buildings": [[0.0, 15.0, 0.0, 10.0, 10.0, 10.0, 0.4, [0.7, 0.5, 0.7]],                       # on the motorway
                      [100.0, 40.0, 100.0, 10.0, 10.0, 10.0, 0.0, [0.7, 0.5, 0.7]],                   # 25 m up
                      [280.0, 5.0, 0.0, 10.0, 10.0, 10.0, 0.0, [0.7, 0.5, 0.7]]],                      # over the sea
        "trees": [[50.0, 10.0, 50.0, 3.0, 0]], "extra_trees": [], "rocks": [], "lamps": [[0.0, 10.0, 0.0]],
        "cities": [{"name": "A", "real": "A", "pos": [0.0, 20.0]}, {"name": "B", "real": "B", "pos": [-290.0, 190.0]}],
        "landmarks": [], "rivers": [], "lakes": [], "beaches": [], "falls": [], "boats": [], "coast": [], "stats": {},
    }


def test_terrain_height_is_the_drawn_triangle():
    d = island()
    d["terrain"]["verts"][0][1] = 40.0                  # one corner raised: the two triangles of its cell differ
    T = ia.Terrain(d["terrain"])
    # lower triangle (u + w <= 1): plane through (0,0)=40, (1,0)=130, (0,1)=130 -> at (0.25, 0.25) = 40+.25*90+.25*90
    assert T.height(X0 + 0.25 * DX, Z0 + 0.25 * DZ) == pytest.approx(85.0)
    # upper triangle: plane through (1,1)=130 (0,1)=130 (1,0)=130 -> 130 everywhere
    assert T.height(X0 + 0.75 * DX, Z0 + 0.75 * DZ) == pytest.approx(130.0)
    assert np.isnan(T.height(X0 - 1.0, 0.0))


def test_a_terrain_that_is_not_the_grid_is_refused():
    d = island()
    d["terrain"]["indices"][2], d["terrain"]["indices"][5] = d["terrain"]["indices"][5], d["terrain"]["indices"][2]
    with pytest.raises(ia.AuditError):
        ia.Terrain(d["terrain"])


def test_the_audit_finds_every_planted_defect():
    r = ia.audit(island(), cell=100.0)
    cls = r["roads"]["by_class"]
    assert cls["motorway"]["floating_pct"] == 0 and cls["motorway"]["buried_pct"] == 0
    assert cls["trunk"]["floating_pct"] > 90 and cls["trunk"]["max_float"] == pytest.approx(4.0, abs=0.1)
    assert cls["primary"]["buried_pct"] == 100 and cls["primary"]["max_bury"] == pytest.approx(3.0, abs=0.01)
    # the primary shares no point with the others: two parts. A stands 20 m from the motorway's middle, 150 m from its
    # nearest data point: on the network; B is far from every road
    assert r["road_network"]["components"] == 2
    assert [c["name"] for c in r["road_network"]["cities_off_network"]] == ["B"]
    b = r["items"]["buildings"]
    assert b["floating"] == 2 and b["on_road"] == 1 and b["over_water"] == 1     # up in the air; the sea one also
    assert r["items"]["lamps"]["on_road"] == 1 and r["items"]["trees"]["on_road"] == 0
    # the plateau is walkable land no one can walk to; the sea does not touch it, so swimming does not help either
    assert r["reach"]["foot_components"] == 2
    assert r["reach"]["foot_plus_swim_reachable_cells"] < r["reach"]["walkable_cells"]
    assert r["terrain"]["cliff_pct"] > 0


def test_a_building_with_a_colour_list_is_read(tmp_path):
    p = tmp_path / "i.json"
    p.write_text(json.dumps(island()))
    assert ia.main([str(p), "--json", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text())["items"]["buildings"]["count"] == 3


def _pixels(path):
    raw = path.read_bytes()
    w, h = struct.unpack(">II", raw[16:24])
    body = b""
    at = 8
    while at < len(raw):
        n = struct.unpack(">I", raw[at:at + 4])[0]
        if raw[at + 4:at + 8] == b"IDAT":
            body += raw[at + 8:at + 8 + n]
        at += 12 + n
    d = np.frombuffer(zlib.decompress(body), np.uint8).reshape(h, w * 3 + 1)
    assert (d[:, 0] == 0).all()
    return d[:, 1:].reshape(h, w, 3)


def test_the_map_is_drawn_north_up(tmp_path):
    d = island()
    d["cities"] = [{"name": "N", "real": "N", "pos": [-100.0, -180.0]}]        # -z is north
    p, img = tmp_path / "i.json", tmp_path / "m.png"
    p.write_text(json.dumps(d))
    assert ia.main([str(p), "--png", str(img)]) == 0
    px = _pixels(img)
    ys, xs = np.nonzero((px == 255).all(-1))
    assert len(ys) and ys.mean() < px.shape[0] / 2, "a northern town must be drawn in the top half"


def test_bad_input_exits_2(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{}")
    assert ia.main([str(p)]) == 2
