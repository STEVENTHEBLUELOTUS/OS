"""V9.12, island loop 2: the world's builder (map_maker/island_world.py) and the QA report's sharded gates."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "map_maker"))
import island_play as ip  # noqa: E402
import island_world as iw  # noqa: E402
from mom_slice import sha256  # noqa: E402


def terrain(d: Path) -> Path:
    d.mkdir()
    for n in iw.TERRAIN:
        (d / n).write_bytes(n.encode())
    (d / "isla_plants.u8").write_bytes(b"plants")
    (d / "terrain.json").write_text(json.dumps({"files": {n: sha256(d / n) for n in ("height.f32", "waves.u8", "water.json")}}))
    return d


def test_the_builder_copies_every_terrain_file_and_drops_stale_ones(tmp_path):
    t = terrain(tmp_path / "t")
    proj = tmp_path / "project"
    (proj / "isla" / "ter").mkdir(parents=True)
    (proj / "isla" / "ter" / "isla_old.u8").write_bytes(b"x")
    got = iw._isla(proj, t)
    here = {p.name for p in (proj / "isla" / "ter").iterdir()}
    assert here == set(iw.TERRAIN) | {"isla_plants.u8"} and got["terrain"] == sha256(t / "terrain.json")
    src = {p.name for p in (Path(iw.__file__).parent / "godot" / "isla").iterdir() if p.suffix.startswith(".gd")}
    assert src <= {p.name for p in (proj / "isla").iterdir()}


@pytest.mark.parametrize("change", ["missing", "altered"])
def test_a_terrain_with_a_missing_or_changed_file_is_refused(tmp_path, change):
    t = terrain(tmp_path / "t")
    if change == "missing":
        (t / "waves.u8").unlink()
    else:
        (t / "height.f32").write_bytes(b"another ground")
    (tmp_path / "p").mkdir()
    with pytest.raises(ValueError, match="waves.u8" if change == "missing" else "height.f32"):
        iw._isla(tmp_path / "p", t)


def test_the_cities_stand_on_the_pads_the_terrain_made():
    a = {"tiles": {"ponce": {"anchor": [0, 0], "tile_origin_y": 4.0, "ground_y": 3.5, "floor_y": 3.0,
                             "island_buildings_over": [1, 2]}}, "round11_embed": {"x": 1}}
    b = iw.bare_anchors(a, {"cities": {"ponce": {"top": 9.2}}})
    c = b["tiles"]["ponce"]
    assert (c["tile_origin_y"], c["ground_y"], c["floor_y"], c["island_buildings_over"]) == (9.2, 8.7, 8.2, [])
    assert b["bare"] is True and a["tiles"]["ponce"]["tile_origin_y"] == 4.0
    with pytest.raises(ValueError, match="ponce"):
        iw.bare_anchors(a, {"cities": {}})


def test_a_plate_s_edge_hangs_down_from_the_new_ground():
    """Old San Juan's plate was made for a round-2 island 13.5 m under the sea: its edge ended 16.5 m over its origin, and
    set down on the new ground it stood round the city as a wall that high (found by loop 4, in every build since loop 2)."""
    a = {"tiles": {"vsj": {"anchor": [0, 0], "node_scale": 1.0, "tile_origin_y": -13.5,
                           "plate": {"skirt_bottom_world": 3.0, "skirt_bottom_local": 16.5}},
                   "ponce": {"anchor": [0, 0], "node_scale": 0.5, "tile_origin_y": 12.5,
                             "plate": {"skirt_bottom_world": 3.0, "skirt_bottom_local": -19.0}},
                   "low": {"anchor": [0, 0], "node_scale": 1.0, "tile_origin_y": 12.5,
                           "plate": {"skirt_bottom_world": 3.0, "skirt_bottom_local": -9.5}}}}
    meta = {"cities": {"vsj": {"top": 8.5}, "ponce": {"top": 8.0}, "low": {"top": 3.2}}}
    b = iw.bare_anchors(a, meta)
    edge = {t: c["plate"]["skirt_bottom_local"] for t, c in b["tiles"].items()}
    assert edge == {"vsj": -5.5, "ponce": -10.0, "low": -1.0}        # to the same height as before, or a metre at least
    assert iw.bare_anchors(b, meta) == b                              # a second refresh changes nothing


def test_a_terrain_made_for_other_anchors_is_refused_before_anything_is_copied(tmp_path):
    t = terrain(tmp_path / "t")
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text('{"tiles": {}}')
    b.write_text('{"tiles": {}, "moved": 1}')
    m = json.loads((t / "terrain.json").read_text())
    (t / "terrain.json").write_text(json.dumps({**m, "cities": {}, "inputs_sha256": {"anchors": sha256(a)}}))
    proj = tmp_path / "out" / "project"
    for d in ("play", "scripts", "slice", "isla/ter", "data"):
        (proj / d).mkdir(parents=True)
    (proj / "data" / "anchors_isla.json").write_text(a.read_text())
    (proj / "isla" / "ter" / "height.f32").write_bytes(b"the ground that is there")
    with pytest.raises(ValueError, match="other anchors"):
        iw.refresh(tmp_path / "out", t, b)
    assert (proj / "isla" / "ter" / "height.f32").read_bytes() == b"the ground that is there"
    assert not list((proj / "isla").glob("*.gd"))


def test_places_take_the_new_grounds_height():
    isl = {"cities": [{"name": "A", "pos": [1.0, 2.0]}, {"name": "B", "pos": [9e9, 0.0]}], "landmarks": [{"name": "L", "pos": [3.0, 99.0, 4.0]}]}
    p = iw.places(isl, lambda x, z: float("nan") if x > 1e6 else x + z)
    assert [c["y"] for c in p["cities"]] == [3.0, None] and p["landmarks"][0]["pos"] == [3.0, 7.0, 4.0]


# ------------------------------------------------------------------ the ground gate dealt out
def report(missing, rays, off=0.0):
    ok = missing == 0
    return {"gates": {"ground_everywhere": {"ok": ok, "value": {"rays": rays, "missing": missing, "max_off": off}}},
            "ground": {"island": {"rays": rays, "missing": missing, "max_off": off, "where": [["missing"]] * missing}},
            "passed": ok, "failed_gates": [] if ok else ["ground_everywhere"], "seconds": 1.0, "exit_code": 0, "script_errors": 0,
            "rescues": []}


def test_the_ground_gate_can_be_dealt_out_and_one_bad_part_fails_it():
    assert [n for n, *_ in ip.parts("ground", 4)] == ["ground"]
    p = ip.parts("ground,solids", 4, ("ground", "solids"))
    assert [(m, k, n) for _, m, k, n in p if m == "ground"] == [("ground", k, 4) for k in range(4)]
    good = ip.merge({"ground0": report(0, 10, 0.01), "ground1": report(0, 20, 0.03)})
    g = good["gates"]["ground_everywhere"]
    assert g == {"ok": True, "value": {"rays": 30, "missing": 0, "max_off": 0.03}} and good["passed"]
    bad = ip.merge({"ground0": report(0, 10), "ground1": report(2, 20)})
    assert not bad["passed"] and bad["gates"]["ground_everywhere"]["value"]["missing"] == 2
    assert len(bad["ground"]["island"]["where"]) == 2


def test_one_report_merges_to_itself():
    r = report(0, 7, 0.02)
    m = ip.merge({"ground": r})
    assert m["gates"]["ground_everywhere"] == r["gates"]["ground_everywhere"] and m["ground"] == r["ground"]
