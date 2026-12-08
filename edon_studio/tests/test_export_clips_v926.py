"""V9.2.6: fight_lab/export_clips.py appends several clips (pose .npz files) to one GLB in one pass,
keeping every existing byte; refuses a pose whose joints do not match the GLB's skin."""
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


def _pose(path, glb, frames=4, lift=0.0):
    g, _ = gf.read_glb(glb)
    joints = g["skins"][0]["joints"]
    rest = np.array([g["nodes"][j].get("translation", [0, 0, 0]) for j in joints], dtype=np.float64)
    T = np.repeat(rest[None], frames, axis=0)
    T[:, 1, 1] += lift                                # move joint 1 (pelvis) up
    Q = np.zeros((frames, len(joints), 4)); Q[..., 3] = 1.0
    np.savez(path, joint_nodes=np.array(joints), joint_names=np.array([g["nodes"][j]["name"] for j in joints]),
             translation=T, rotation=Q, rest_translation=rest, fps=30.0)
    return path


def test_appends_all_clips_in_order_and_keeps_bytes(tmp_path):
    base = fx.ual65_skinned_fixture_glb()
    p1 = _pose(tmp_path / "a.npz", base, lift=0.1)
    p2 = _pose(tmp_path / "b.npz", base)
    out = tmp_path / "out.glb"
    src = tmp_path / "src.glb"; src.write_bytes(base)
    rep = ec.export_clips(src, out, [("Clip_A", p1), ("Clip_B", p2)])
    g0, b0 = gf.read_glb(base); g1, b1 = gf.read_glb(out.read_bytes())
    assert b1[:len(b0)] == b0
    assert [a["name"] for a in g1["animations"]][-2:] == ["Clip_A", "Clip_B"]
    assert rep[0]["translation_channels"] == ["pelvis"] and rep[1]["translation_channels"] == []


def test_refuses_mismatched_joints(tmp_path):
    base = fx.ual65_skinned_fixture_glb()
    p = _pose(tmp_path / "a.npz", base)
    z = dict(np.load(p)); z["joint_names"] = z["joint_names"][::-1]
    np.savez(tmp_path / "bad.npz", **z)
    src = tmp_path / "src.glb"; src.write_bytes(base)
    with pytest.raises(ValueError, match="joint"):
        ec.export_clips(src, tmp_path / "out.glb", [("Bad", tmp_path / "bad.npz")])


def test_never_overwrites(tmp_path):
    base = fx.ual65_skinned_fixture_glb()
    p = _pose(tmp_path / "a.npz", base)
    src = tmp_path / "src.glb"; src.write_bytes(base)
    out = tmp_path / "out.glb"; out.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        ec.export_clips(src, out, [("A", p)])
    assert out.read_bytes() == b"keep"
