"""V9.11.1, island loop 1: the playable island's Python side (the Godot side is in test_island_ground_v9111.py).

Santurce moved off Old San Juan (their plates overlapped, so only one could be shown, and swapping them moved the ground
2.6 m under a hero standing there), and the traversal QA split into parts and merged."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "map_maker"), str(HERE)]
import boriken_anchors as ba  # noqa: E402
import island_play as ip  # noqa: E402
import test_map_maker_v910 as v910  # noqa: E402


# ------------------------------------------------------------------ the offset
def test_an_offset_moves_one_tile_and_keeps_the_projected_place_on_record(tmp_path):
    inputs = v910.write_inputs(tmp_path)
    plain = ba.anchors(*inputs)
    assert [p["tiles"] for p in plain["exclusive_pairs"]] == [["vsj", "santurce"]]
    moved = ba.anchors(*inputs, offsets={"santurce": (400.0, 500.0)})
    a, b = plain["tiles"]["santurce"], moved["tiles"]["santurce"]
    assert b["anchor"] == pytest.approx([a["anchor"][0] + 400.0, a["anchor"][1] + 500.0])
    assert b["offset"] == [400.0, 500.0] and b["anchor_projected"] == a["anchor"]
    assert [x + 400.0 for x in a["footprint_tile"][::2]] == pytest.approx(b["footprint_tile"][::2])
    assert moved["exclusive_pairs"] == []
    for t in ("vsj", "ponce", "mayaguez"):
        assert moved["tiles"][t] == plain["tiles"][t]


def test_no_offset_leaves_the_anchors_as_they_were(tmp_path):
    inputs = v910.write_inputs(tmp_path)
    plain = json.dumps(ba.anchors(*inputs))
    assert json.dumps(ba.anchors(*inputs, offsets={})) == plain
    assert "offset" not in plain and "anchor_projected" not in plain


def test_an_offset_for_an_unknown_tile_is_refused(tmp_path):
    inputs = v910.write_inputs(tmp_path)
    with pytest.raises(ba.AnchorRefused, match="caguas"):
        ba.anchors(*inputs, offsets={"caguas": (1.0, 0.0)})
    out = tmp_path / "a.json"
    base = [str(inputs[0]), str(inputs[1]), str(out), "--plate", "rect"]
    assert ba.main([*base, "--offset", "santurce=400,500"]) == 0
    assert json.loads(out.read_text())["tiles"]["santurce"]["offset"] == [400.0, 500.0]
    assert ba.main([*base, "--offset", "santurce=400"]) == 2
    assert ba.main([*base, "--offset", "caguas=1,1"]) == 3


# ------------------------------------------------------------------ the QA's parts and their merge
def test_the_qa_splits_into_parts_that_cover_every_mode():
    p = ip.parts("all", 4)
    assert {m for _, m, _, _ in p} == set(ip.MODES)
    assert sorted(k for _, m, k, _ in p if m == "walk") == [0, 1, 2, 3] and len({n for n, *_ in p}) == len(p)
    assert [(m, n) for _, m, _, n in p if m == "edges"] == [("edges", 4)] * 4
    assert ip.parts("ground", 4) == [("ground", "ground", 0, 1)]
    with pytest.raises(ValueError, match="fly"):
        ip.parts("ground,fly", 4)


def walk(**kw):
    w = {k: 0 for k in ip.WALK_SUMS}
    return {"walk": {**w, "samples": 500, "ok": 500, "land_cells": 13000, "defects": [], **kw},
            "gates": {"walk_no_falls": {"ok": True}, "walk_no_stuck": {"ok": True}, "no_rescues": {"ok": True}},
            "rescues": [], "script_errors": 0, "passed": True}


def test_merge_judges_the_whole_walk_not_its_shards():
    one = {"a": walk(stuck=1), "b": walk(stuck=1)}
    r = ip.merge(one)
    assert r["walk"]["samples"] == 1000 and r["walk"]["stuck"] == 2 and r["passed"]
    r = ip.merge({"a": walk(stuck=1), "b": walk(stuck=2)})
    assert r["failed_gates"] == ["walk_no_stuck"] and not r["passed"]
    r = ip.merge({"a": walk(), "b": walk(fell=1, defects=[["fell", 1]])})
    assert r["failed_gates"] == ["walk_no_falls"] and r["walk"]["defects"] == [["fell", 1]]


def test_merge_fails_on_a_missing_part_a_script_error_or_a_rescue():
    r = ip.merge({"a": walk(), "edges0": {"passed": False, "gates": {}, "exit_code": "timeout"}})
    assert r["failed_gates"] == ["edges0_ran"] and not r["passed"]
    r = ip.merge({"a": {**walk(), "script_errors": 3}})
    assert not r["failed_gates"] and not r["passed"]
    r = ip.merge({"a": {**walk(), "rescues": [[1, 2, 3, 4]]}})
    assert r["failed_gates"] == ["no_rescues"]


def test_merge_adds_up_city_edges_and_a_city_that_never_showed_fails():
    def edges(t, shown=True, **kw):
        way = {"ok": 5, "blocked": 1, "fell": 0, "stuck": 0}
        tot = {"in": {**way, **kw}, "out": dict(way), "skipped": 2, "at_sea": 3, "not_shown": [] if shown else [t], "defects": []}
        return {"edges": {"total": tot, "per_city": {t: tot}}, "gates": {"edges_crossed": {"ok": shown}}, "rescues": []}
    r = ip.merge({"e0": edges("ponce"), "e1": edges("vsj")})
    assert r["passed"] and r["gates"]["edges_crossed"]["value"]["in"]["ok"] == 10 and set(r["edges"]["per_city"]) == {"ponce", "vsj"}
    assert r["gates"]["edges_crossed"]["value"]["at_sea"] == 6
    assert ip.merge({"e0": edges("ponce"), "e1": edges("vsj", fell=1)})["failed_gates"] == ["edges_crossed"]
    assert ip.merge({"e0": edges("ponce"), "e1": edges("vsj", shown=False)})["failed_gates"] == ["edges_crossed"]


# ------------------------------------------------------------------ the build
def test_build_refuses_what_is_not_a_world_project_or_a_glb(tmp_path):
    (tmp_path / "w").mkdir()
    hero = tmp_path / "hero.glb"
    hero.write_bytes(b"glTF" + bytes(16))
    with pytest.raises(ValueError, match="not an assembled world project"):
        ip.build(tmp_path / "w", hero, tmp_path / "o")
    assert ip.main(["build", str(tmp_path / "w"), str(hero), str(tmp_path / "o")]) == 3
    assert not (tmp_path / "o").exists()
