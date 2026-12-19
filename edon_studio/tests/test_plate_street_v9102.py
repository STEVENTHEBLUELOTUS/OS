"""V9.10.2 street-aware plates (Steven 12-19: Viejo San Juan kept 48 of 240 trees and 71% of its road segments; AgentGPT:
trimmed items cannot certify retention). plate_trim.Plate(street=...) holds every street vertex; without street the
plate is V9.10.1's. Small stand-in scans and dumps; Sigma's files are not used here (the evidence runs them).
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "map_maker"))
sys.path.insert(0, str(HERE))
import assemble_world as aw  # noqa: E402
import boriken_anchors as ba  # noqa: E402
import plate_trim as pt  # noqa: E402
from test_map_maker_v910 import write_inputs  # noqa: E402
from test_plate_trim_v9101 import scan_of, square  # noqa: E402

S = 2.5


def tree(cx, cz, r=0.2, n=60):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([cx + r * np.cos(a), cz + r * np.sin(a)], 1)


def road(ax, az, bx, bz, w=0.16):
    d = np.array([bx - ax, bz - az], float)
    d /= np.linalg.norm(d)
    p = np.array([-d[1], d[0]]) * w / 2
    a, b = np.array([ax, az]), np.array([bx, bz])
    return np.array([a + p, b + p, b - p, a + p, b - p, a - p])


def street_of(items: dict) -> dict:
    polys, pts, n = [], [], {}
    for kind, arrs in items.items():
        n[kind] = len(arrs)
        for a in arrs:
            polys.append(pt.hull(a))
            pts.append(a)
    for kind in pt.STREET_KINDS:
        n.setdefault(kind, 0)
    return {"polys": polys, "points": np.concatenate(pts) if pts else np.zeros((0, 2)), "items": n,
            "sha256": {}, "scan_tile_sha256": None, "godot": None}


def far_street():
    # a tree 14 scan units from the only building (the V9.10.1 plate reaches 3) and a road leaving the city
    return {"trees": [tree(14.0, 2.0)], "roads": [road(4.0, -1.0, 22.0, -9.0)]}


def test_v9101_plate_drops_far_street_life_and_the_street_plate_holds_all_of_it():
    scan = scan_of([square(0, 0, 6)])
    items = far_street()
    st = street_of(items)
    old = pt.Plate(scan, (60.0, 50.0))
    assert not old.inside(st["points"][:, 0], st["points"][:, 1]).all()         # the defect: items off the plate
    new = pt.Plate(scan, (60.0, 50.0), street=st)
    assert new.inside(st["points"][:, 0], st["points"][:, 1]).all()
    assert new.street["points_off_plate"] == 0 and new.street["items"]["trees"] == 1
    assert new.stats()["area"] > old.stats()["area"]


def test_without_street_the_plate_is_v9101s_value_for_value():
    scan = scan_of([square(0, 0, 6), square(9, 4, 3)])
    a, b = pt.Plate(scan, (60.0, 50.0)), pt.Plate(scan, (60.0, 50.0), street=None)
    assert np.array_equal(a.f, b.f) and np.array_equal(a.xs, b.xs) and b.street is None


def test_a_vertex_the_field_misses_gets_its_cell_raised():
    # a margin far below a cell: the band misses most tree vertices, the raise must still put all of them on
    scan = scan_of([square(0, 0, 6)])
    st = street_of({"trees": [tree(14.3, 2.7, r=0.4)]})
    pl = pt.Plate(scan, (60.0, 50.0), street=st, street_margin=0.01)
    assert pl.street["points_missed_by_the_field"] > 0 and pl.street["corners_raised"] > 0
    assert pl.street["points_off_plate"] == 0
    assert pl.inside(st["points"][:, 0], st["points"][:, 1]).all()


def test_street_margin_must_fit_inside_the_dilation():
    with pytest.raises(ValueError):
        pt.Plate(scan_of([square(0, 0, 6)]), (60.0, 50.0), street=street_of(far_street()), street_margin=5.0)


def write_dump(d: Path, tiles: dict, tile_scale=S):
    d.mkdir(parents=True, exist_ok=True)
    meta = {"format": "edon-street-dump/1", "scan_tile_sha256": "x", "godot": "test", "tiles": {}}
    for t, items in tiles.items():
        rec = {}
        for kind, per in (("roads", 6), ("trees", 60), ("cars", 30), ("lamps", 6)):
            arrs = items.get(kind, [])
            xz = (np.concatenate(arrs) if arrs else np.zeros((0, 2))) * tile_scale
            b = xz.astype("<f4").tobytes()
            (d / f"{t}_{kind}.f32").write_bytes(b)
            rec[kind] = {"per_item": per, "vertices": len(xz), "items": len(arrs), "file": f"{t}_{kind}.f32",
                         "sha256": hashlib.sha256(b).hexdigest()}
        meta["tiles"][t] = {"street": rec, "tile_scale": tile_scale}
    (d / "street_dump.json").write_text(json.dumps(meta))


def test_load_street_reads_godot_floats_and_refuses_changed_files(tmp_path):
    write_dump(tmp_path / "d", {"ponce": far_street()})
    st = pt.load_street(tmp_path / "d", "ponce", S)
    assert st["items"] == {"roads": 1, "trees": 1, "cars": 0, "lamps": 0} and len(st["points"]) == 66
    exp = np.float32(far_street()["roads"][0] * S).astype(np.float64) / S        # 32-bit as Godot keeps them
    assert np.array_equal(st["points"][:6], exp)
    with pytest.raises(pt.StreetDumpRefused):
        pt.load_street(tmp_path / "d", "ponce", 2.0)                             # another tile scale
    with pytest.raises(pt.StreetDumpRefused):
        pt.load_street(tmp_path / "d", "vsj", S)                                 # a tile the dump does not have
    f = tmp_path / "d" / "ponce_trees.f32"
    f.write_bytes(f.read_bytes()[:-4] + b"\0\0\0\0")
    with pytest.raises(pt.StreetDumpRefused):
        pt.load_street(tmp_path / "d", "ponce", S)


def test_anchors_with_street_hold_every_item_and_default_anchors_are_unchanged(tmp_path):
    inp = write_inputs(tmp_path / "in")
    base = ba.anchors(*inp, plate="trim")
    assert "street" not in base["tiles"]["ponce"]["plate"]
    # street items around each fixture tile's first building, well past its V9.10.1 plate
    tiles = {}
    for t in ba.TILES:
        scan = json.loads((inp[1] / f"{t}_scan.json").read_text())
        x, z = np.mean(np.array(scan["buildings"][0]["poly"], float), 0)
        tiles[t] = {"trees": [tree(x + 9.0, z + 1.0)], "roads": [road(x, z, x - 12.0, z + 5.0)],
                    "cars": [tree(x - 8.0, z - 8.0, r=0.2, n=30)], "lamps": [tree(x + 3.0, z - 9.0, r=0.05, n=6)]}
    write_dump(tmp_path / "dump", tiles)
    rep = ba.anchors(*inp, plate="trim", street_dir=tmp_path / "dump")
    for t in ba.TILES:
        st = rep["tiles"][t]["plate"]["street"]
        assert st["points_off_plate"] == 0 and st["items"] == {"roads": 1, "trees": 1, "cars": 1, "lamps": 1}
        assert len(st["dump_sha256"]) == 4
    assert ba.anchors(*inp, plate="trim") == base                                  # the default stays V9.10.1's
    with pytest.raises(ba.AnchorRefused):
        ba.anchors(*inp, plate="rect", street_dir=tmp_path / "dump")


def test_set_anchors_needs_the_same_inputs_and_records_the_old_file(tmp_path):
    proj = tmp_path / "p"
    (proj / "data").mkdir(parents=True)
    old = json.dumps({"inputs_sha256": {"a": "1"}, "v": 1}).encode()
    (proj / "data" / "anchors.json").write_bytes(old)
    prov = {"inputs": {"anchors": "x"}, "anchors_inputs_sha256": {"a": "1"},
            "files": [{"path": "data/anchors.json", "sha256": aw.sha256(old), "bytes": len(old), "from": "edon:anchors"}]}
    (proj / "PROVENANCE.json").write_text(json.dumps(prov))
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"inputs_sha256": {"a": "2"}}))
    with pytest.raises(aw.AssemblyRefused):
        aw.set_anchors(proj, other)
    new = tmp_path / "new.json"
    new.write_text(json.dumps({"inputs_sha256": {"a": "1"}, "v": 2}))
    out = aw.set_anchors(proj, new)
    assert json.loads((proj / "data" / "anchors.json").read_text())["v"] == 2
    assert out["anchors_replaced"][0]["old_sha256"] == aw.sha256(old)
    assert out["files"][0]["sha256"] == aw.sha256(new.read_bytes())


def test_set_anchors_names_where_the_new_anchors_came_from(tmp_path):
    # Rolling back to the first pass's anchors (no street blocks) must not be recorded as --street anchors.
    # The layout is boriken_anchors' own: tiles[name]["plate"]["street"] (checked on a real run's anchors).
    proj = tmp_path / "p"
    (proj / "data").mkdir(parents=True)
    old = json.dumps({"inputs_sha256": {"a": "1"}, "tiles": {"t": {"plate": {"street": {"margin": 0.5}}}}}).encode()
    (proj / "data" / "anchors.json").write_bytes(old)
    prov = {"inputs": {"anchors": "x"}, "anchors_inputs_sha256": {"a": "1"},
            "files": [{"path": "data/anchors.json", "sha256": aw.sha256(old), "bytes": len(old), "from": "edon:anchors"}]}
    (proj / "PROVENANCE.json").write_text(json.dumps(prov))
    back = tmp_path / "first_pass.json"
    back.write_text(json.dumps({"inputs_sha256": {"a": "1"}, "tiles": {"t": {"plate": {"dilate": 3.0}}}}))
    out = aw.set_anchors(proj, back)
    assert out["files"][0]["from"] == "edon:anchors (boriken_anchors.py)"
    street = tmp_path / "street.json"
    street.write_text(json.dumps({"inputs_sha256": {"a": "1"}, "tiles": {"t": {"plate": {"street": {"margin": 0.5}}}}}))
    out = aw.set_anchors(proj, street)
    assert out["files"][0]["from"] == "edon:anchors (boriken_anchors.py --street)"
