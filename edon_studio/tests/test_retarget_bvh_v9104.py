"""V9.10.4: fight_lab/retarget_mixamo.py takes a BVH source (--source bvh: plain numpy, no Blender) with the CMU
cgspeed name map. A 3-joint BVH (Hips, LeftUpLeg, RightUpLeg) drives the UAL65 fixture: the pelvis follows the hips'
world rotation and translation, a thigh follows its own rotation, every other joint stays at rest, frame 0 (the
cgspeed T-pose) is skipped, 120 fps is sampled to 30 fps, and export_clips accepts the pose.
Failing first: before V9.10.4 the module imports Blender's bpy at the top (ModuleNotFoundError outside Blender)."""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "fight_lab"))

import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402
import export_clips as ec  # noqa: E402
import retarget_mixamo as rm  # noqa: E402

HEAD = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation
  JOINT LeftUpLeg
  {
    OFFSET 1 -1 0
    CHANNELS 3 Zrotation Yrotation Xrotation
    End Site
    {
      OFFSET 0 -8 0
    }
  }
  JOINT RightUpLeg
  {
    OFFSET -1 -1 0
    CHANNELS 3 Zrotation Yrotation Xrotation
    End Site
    {
      OFFSET 0 -8 0
    }
  }
}
MOTION
"""


def _bvh3():
    rows = []
    for f in range(13):                      # 120 fps; hips walk +X 0.5 per frame at standing height 9
        r = [0.5 * f, 9.0, 0.0] + [0.0] * 9
        if f == 5:
            r[4] = 90.0                      # Hips Yrotation
            r[8] = 30.0                      # LeftUpLeg Xrotation
        rows.append(r)
    rows[0] = [0.0, 9.0, 0.0] + [0.0] * 9    # cgspeed-style T-pose frame 0: skipped
    body = "\n".join(" ".join(f"{v:g}" for v in r) for r in rows)
    return HEAD + f"Frames: {len(rows)}\nFrame Time: 0.0083333\n{body}\n"


def _ang(a, b):
    return math.degrees(2 * math.acos(min(1.0, abs(float(np.dot(a, b))))))


def _setup(tmp_path):
    glb = fx.ual65_skinned_fixture_glb()
    (tmp_path / "t.glb").write_bytes(glb)
    (tmp_path / "three.bvh").write_text(_bvh3())
    return glb, tmp_path / "t.glb", tmp_path / "three.bvh"


def test_parse_bvh_and_cmu_map_names():
    b = rm.parse_bvh(_bvh3())
    assert b["names"] == ["Hips", "LeftUpLeg", "RightUpLeg"] and b["parents"] == [-1, 0, 0]
    assert b["motion"].shape == (13, 12) and b["frame_time"] == pytest.approx(1 / 120, rel=1e-4)
    assert len(rm.CMU_MAP) == 31 and rm.CMU_MAP["LeftUpLeg"] == "thigh_l" and rm.CMU_MAP["LHipJoint"] is None
    template = json.loads((ROOT / "acceptance" / "ual65_template_joints.json").read_text())
    names = {j["name"] for j in template["joints"]}
    assert {v for v in rm.CMU_MAP.values() if v} <= names
    with pytest.raises(ValueError, match="motion values"):
        rm.parse_bvh(_bvh3().rsplit("\n", 2)[0] + "\n")


def test_three_joint_bvh_drives_the_ual65_fixture(tmp_path):
    glb, glb_path, bvh_path = _setup(tmp_path)
    rep = rm.retarget_bvh_file(glb_path, bvh_path, tmp_path / "out")
    assert rep["clip"] == "CMU_three" and rep["frames"] == 3 and rep["source_frames_used"] == [1, 5, 9]
    pose = np.load(tmp_path / "out" / "CMU_three" / "pose.npz")
    g, _ = gf.read_glb(glb)
    joints = g["skins"][0]["joints"]; names = [g["nodes"][j]["name"] for j in joints]
    assert [int(j) for j in pose["joint_nodes"]] == joints and [str(n) for n in pose["joint_names"]] == names
    assert float(pose["fps"]) == 30.0 and pose["rotation"].shape == (3, len(joints), 4)
    q, T, rest_T = pose["rotation"], pose["translation"], pose["rest_translation"]
    rest_q = np.array([g["nodes"][j].get("rotation", [0, 0, 0, 1]) for j in joints], dtype=np.float64)
    pi, ti = names.index("pelvis"), names.index("thigh_l")
    for f in (0, 2):                         # every channel 0: every joint at its rest rotation
        assert max(_ang(q[f, k], rest_q[k]) for k in range(len(joints))) < 1e-6
    assert _ang(q[1, pi], rest_q[pi]) == pytest.approx(90.0, abs=1e-6)
    assert _ang(q[1, ti], rest_q[ti]) == pytest.approx(30.0, abs=1e-6)
    assert max(_ang(q[1, k], rest_q[k]) for k in range(len(joints)) if k not in (pi, ti)) < 1e-6
    assert rep["scale_rule"] == "hip_height" and rep["hip_scale"] == pytest.approx(0.98 / 9.0, rel=1e-6)
    s = rep["hip_scale"]
    for k, src in enumerate((1, 5, 9)):      # horizontal from the first clip frame, vertical from the T-pose height
        assert np.allclose(T[k, pi] - rest_T[pi], [(0.5 * src - 0.5) * s, 0.0, 0.0], atol=1e-6)
    assert rep["source_standing_height"] == pytest.approx(9.0)
    assert np.allclose(np.delete(T, pi, axis=1), np.delete(rest_T, pi, axis=0)[None], atol=1e-12)
    out = tmp_path / "o.glb"
    rep2 = ec.export_clips(glb_path, out, [(rep["clip"], tmp_path / "out" / "CMU_three" / "pose.npz")])
    g1, _ = gf.read_glb(out.read_bytes())
    assert g1["animations"][-1]["name"] == "CMU_three" and rep2[0]["translation_channels"] == ["pelvis"]


def test_refuses_a_bvh_without_the_hip_pair(tmp_path):
    _, glb_path, _ = _setup(tmp_path)
    p = tmp_path / "x.bvh"; p.write_text(_bvh3().replace("RightUpLeg", "RightThing"))
    with pytest.raises(ValueError, match="thigh_r"):
        rm.retarget_bvh_file(glb_path, p, tmp_path / "out")


def test_cli_runs_without_blender(tmp_path):
    _, glb_path, bvh_path = _setup(tmp_path)
    r = subprocess.run([sys.executable, str(ROOT / "fight_lab" / "retarget_mixamo.py"), "--source", "bvh",
                        "--target", str(glb_path), "--out", str(tmp_path / "cli"), str(bvh_path)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    summary = json.loads((tmp_path / "cli" / "retarget_summary.json").read_text())
    assert [s["clip"] for s in summary] == ["CMU_three"]
