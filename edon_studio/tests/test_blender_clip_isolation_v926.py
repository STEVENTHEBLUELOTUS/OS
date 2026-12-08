"""V9.2.6: when Blender switches to a clip, bones the clip does not animate keep whatever the
previous clip left behind. glTF requires them at rest. blender_acceptance.py and blender_crossfile.py
switched actions without a reset, so a rotation-only clip played after a clip that moved the pelvis
inherited that offset. Found when the PR Flag fight clip (rotation-only on most joints) was mixed with
its 19 Meshy clips (translation and scale on 32 joints). Runs only where Blender is installed."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402

BLENDER = shutil.which("blender")
pytestmark = pytest.mark.skipif(BLENDER is None, reason="Blender not installed")


def _files(tmp_path):
    """a: A_Lift lifts the pelvis 0.5 m, then B_Rotate. b: A_Lift is a no-op, then the same B_Rotate.
    Without a pose reset, B_Rotate in `a` inherits the 0.5 m lift; with it, B_Rotate is identical."""
    base = fx.ual65_skinned_fixture_glb()
    g, _ = gf.read_glb(base)
    joints = g["skins"][0]["joints"]
    pelvis = next(j for j in joints if g["nodes"][j]["name"] == "pelvis")
    spine = next(j for j in joints if g["nodes"][j]["name"] == "spine_01")
    rt = g["nodes"][pelvis].get("translation", [0, 0, 0])
    times = [0.0, 0.5, 1.0]
    rot = [[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, 0.3826834, 0.9238795], [0.0, 0.0, 0.0, 1.0]]
    out = []
    for name, lift in (("a.glb", 0.5), ("b.glb", 0.0)):
        moved = [[rt[0], rt[1] + lift, rt[2]]] * 3
        data = gf.append_animation(base, "A_Lift", times, [(pelvis, "translation", moved)])
        data = gf.append_animation(data, "B_Rotate", times, [(spine, "rotation", rot)])
        (tmp_path / name).write_bytes(data)
        out.append(tmp_path / name)
    extra = gf.append_animation((tmp_path / "b.glb").read_bytes(), "C_Extra", times, [(spine, "rotation", rot)])
    (tmp_path / "b_extra.glb").write_bytes(extra)
    return out[0], out[1], tmp_path / "b_extra.glb"


def _cross(a, b, out, *flags):
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                    str(ROOT / "acceptance" / "blender_crossfile.py"), "--",
                    "--a", str(a), "--b", str(b), "--out", str(out), "--samples", "3", *flags],
                   capture_output=True, text=True, timeout=600)
    return json.loads(out.read_text())


def test_clip_is_not_contaminated_by_the_previously_played_clip(tmp_path):
    a, b, _ = _files(tmp_path)
    r = _cross(a, b, tmp_path / "x.json")
    clip = next(c for c in r["per_clip"] if c["clip"].startswith("B_Rotate"))
    assert clip["max_vertex_error_m"] < 1e-5, clip
    lift = next(c for c in r["per_clip"] if c["clip"].startswith("A_Lift"))
    assert abs(lift["max_vertex_error_m"] - 0.5) < 1e-4      # the clips that differ still differ


def test_extra_clips_in_b_fail_by_default_and_pass_with_the_flag(tmp_path):
    a, _, b_extra = _files(tmp_path)
    strict = _cross(b_extra.with_name("b.glb"), b_extra, tmp_path / "s.json")
    assert strict["passed"] is False and any("clip sets differ" in p for p in strict["problems"])
    lenient = _cross(b_extra.with_name("b.glb"), b_extra, tmp_path / "l.json", "--allow-extra-clips-in-b")
    assert lenient["passed"] is True
    assert [c.split("_")[0] for c in lenient["extra_clips_in_b"]] == ["C"]
