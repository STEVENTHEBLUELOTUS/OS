"""V9.10.1 sliced tile builds (Steven 12-16: "spread tile building over several frames").

scan_tile_node.gd carries scan_tile_sliced(), a copy of Sigma's round-5 scan_tile() with whole yield lines added. These
tests pin the copy to Sigma's text without Sigma's file: less its yield lines and with Sigma's function name, the copy
must hash to SCAN_TILE_SHA256, the hash of scan_tile() in Sigma's round-5 main.gd (the streamer compares the two texts
again at run time, and world.gd --slice-check compares the meshes the two builds make).
"""
import hashlib
import re
from pathlib import Path

GODOT = Path(__file__).resolve().parent.parent / "map_maker" / "godot"
NODE = GODOT / "scan_tile_node.gd"


def fn_text(src, name):
    # as tile_streamer.gd _fn_text(): "func NAME(" up to the newline before the next line that starts with "func "
    a = src.find("\nfunc " + name + "(")
    assert a >= 0, name
    b = src.find("\nfunc ", a + 1)
    assert b >= 0
    return src[a + 1:b + 1]


def const(src, name):
    m = re.search(r'^const %s := "([^"]*)"' % name, src, re.M)
    assert m, name
    return m.group(1)


def test_the_sliced_copy_is_sigmas_scan_tile_plus_yield_lines():
    src = NODE.read_text(encoding="utf-8")
    line = const(src, "SLICE_LINE")
    copy = fn_text(src, "scan_tile_sliced")
    kept = [ln for ln in copy.split("\n") if ln.strip() != line]
    back = "\n".join(kept)
    assert back.startswith("func scan_tile_sliced(")
    back = "func scan_tile(" + back[len("func scan_tile_sliced("):]
    assert hashlib.sha256(back.encode("utf-8")).hexdigest() == const(src, "SCAN_TILE_SHA256")


def test_yield_lines_are_whole_lines_and_there_are_enough_of_them():
    src = NODE.read_text(encoding="utf-8")
    line = const(src, "SLICE_LINE")
    copy = fn_text(src, "scan_tile_sliced")
    yields = [ln for ln in copy.split("\n") if line in ln]
    assert len(yields) == 12                              # after the JSON, per building / road / tree try / road, commits
    assert all(re.fullmatch(r"\t+" + re.escape(line), ln) for ln in yields)


def test_a_changed_copy_no_longer_matches():
    # the guard the streamer relies on: any edit besides yield lines changes the hash
    src = NODE.read_text(encoding="utf-8")
    line = const(src, "SLICE_LINE")
    copy = fn_text(src, "scan_tile_sliced").replace("placed_trees<240", "placed_trees<239", 1)
    back = "\n".join(ln for ln in copy.split("\n") if ln.strip() != line)
    back = "func scan_tile(" + back[len("func scan_tile_sliced("):]
    assert hashlib.sha256(back.encode("utf-8")).hexdigest() != const(src, "SCAN_TILE_SHA256")


def test_the_streamer_defaults_keep_one_frame_builds_and_world_defaults_to_slices():
    # rollback: the streamer's own default is V9.10's one-frame build; the runner (world.gd) asks for 4 ms slices
    streamer = (GODOT / "tile_streamer.gd").read_text(encoding="utf-8")
    world = (GODOT / "world.gd").read_text(encoding="utf-8")
    assert re.search(r"^var slice_ms := 0\.0\b", streamer, re.M)
    assert re.search(r"^const SLICE_MS := 4\.0\b", world, re.M)
    assert "streamer.slice_ms = SLICE_MS" in world and '"--slice-ms"' in world
