"""V9.2.6: the V9.2 deformation screen (edon_v92_qa.py) audits one skinned mesh with one primitive and
refuses anything else. split_skinned_parts() turns a multi-part character (Leo: 10 skinned meshes, the
body with 6 primitives) into single-part GLBs that share the skin, clips and BIN bytes, so every part
can be screened; the merge flags a clip if any part flags it."""
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))

import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402
import screen_multipart as sm  # noqa: E402


def _two_part_glb():
    g, b = gf.read_glb(fx.ual65_skinned_fixture_glb())
    mesh_node = next(i for i, n in enumerate(g["nodes"]) if "mesh" in n)
    prim = g["meshes"][0]["primitives"][0]
    g["meshes"][0]["primitives"] = [prim, copy.deepcopy(prim)]          # a 2-primitive mesh
    g["meshes"].append({"name": "Second", "primitives": [copy.deepcopy(prim)]})
    g["nodes"].append({"name": "SecondMesh", "mesh": 1, "skin": 0})
    g["scenes"][0]["nodes"].append(len(g["nodes"]) - 1)
    return gf.write_glb(g, b), b, mesh_node


def test_every_part_has_one_skinned_mesh_with_one_primitive():
    data, bin0, _ = _two_part_glb()
    parts = sm.split_skinned_parts(data)
    assert [label for label, _ in parts] == ["UAL65_Fixture_Mesh#0", "UAL65_Fixture_Mesh#1", "SecondMesh#0"]
    for _, blob in parts:
        g, b = gf.read_glb(blob)
        assert b == bin0
        skinned = [n for n in g["nodes"] if "mesh" in n and "skin" in n]
        assert len(skinned) == 1 and len(g["meshes"]) == 1 and len(g["meshes"][0]["primitives"]) == 1
        assert len(g["nodes"]) == len(gf.read_glb(data)[0]["nodes"])       # hierarchy kept


def test_merge_flags_a_clip_when_any_part_flags_it():
    a = {"clips": [{"name": "Walk", "status": "SCREEN_PASS", "flags": [], "peak_edge_stretch_p99": 1.2, "min_edge_compression_p01": 0.8}]}
    b = {"clips": [{"name": "Walk", "status": "FLAGGED", "flags": ["edge_compression_p01_below_0.35x"],
                    "peak_edge_stretch_p99": 1.1, "min_edge_compression_p01": 0.3}]}
    merged = sm.merge_reports({"body#0": a, "cap#0": b})
    walk = merged["clips"]["Walk"]
    assert walk["status"] == "FLAGGED"
    assert walk["flagged_parts"] == ["cap#0"]
    assert walk["peak_edge_stretch_p99"] == 1.2 and walk["min_edge_compression_p01"] == 0.3


def test_merge_reports_errors():
    a = {"clips": [{"name": "Walk", "status": "ERROR", "flags": []}]}
    merged = sm.merge_reports({"body#0": a})
    assert merged["clips"]["Walk"]["status"] == "ERROR"


def test_no_motion_flag_needs_every_part():
    """'No body-local motion' describes the whole character: a cap rigidly on the head does not move
    relative to the pelvis in an aiming pose, but the body does."""
    body = {"clips": [{"name": "Aim", "status": "SCREEN_PASS", "flags": []}]}
    cap = {"clips": [{"name": "Aim", "status": "FLAGGED", "flags": ["no_detected_body_local_temporal_motion"]}]}
    merged = sm.merge_reports({"body#0": body, "cap#0": cap})
    assert merged["clips"]["Aim"]["status"] == "SCREEN_PASS"
    still = sm.merge_reports({"body#0": cap, "cap#0": cap})
    assert still["clips"]["Aim"]["status"] == "FLAGGED"


def test_stretch_flag_on_one_part_still_flags_with_no_motion_elsewhere():
    body = {"clips": [{"name": "Aim", "status": "FLAGGED", "flags": ["edge_stretch_p99_above_2x"]}]}
    cap = {"clips": [{"name": "Aim", "status": "FLAGGED", "flags": ["no_detected_body_local_temporal_motion"]}]}
    merged = sm.merge_reports({"body#0": body, "cap#0": cap})
    assert merged["clips"]["Aim"]["status"] == "FLAGGED"
    assert merged["clips"]["Aim"]["flags"] == ["edge_stretch_p99_above_2x"]
