"""V9.2.6 sport lab: the props GLB (ball / bat nodes animated by translation and rotation)."""
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "sport_lab"))
import props_glb  # noqa: E402
import sport_physics as sp  # noqa: E402

VALIDATE = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = shutil.which("node") and (ROOT / "tools" / "node" / "node_modules").is_dir()


def _track(n=90, fps=60):
    f = sp.Flight([0, 0, 1.0], [4.0, 0.5, 3.0], radius=0.12, restitution=0.83, horizon=n / fps)
    times = np.arange(n) / fps
    return times, np.array([f.state(t)[0] for t in times]), f


def _props(times, pos):
    n = len(times)
    rot = np.tile([0.0, 0.0, 0.0, 1.0], (n, 1))
    return [{"name": "basketball", "kind": "ball", "radius": 0.12, "color": [0.9, 0.45, 0.1],
             "translation": pos},
            {"name": "bat", "kind": "bat", "length": 0.84, "r_handle": 0.014, "r_barrel": 0.033,
             "color": [0.55, 0.35, 0.2], "translation": pos * 0 + [0.5, 0, 1], "rotation": rot}]


def test_translation_track_reads_back_exactly_as_float32():
    times, pos, _ = _track()
    data = props_glb.build(_props(times, pos), times, "Sport_Test")
    back = props_glb.read_track(data, "Sport_Test", "basketball")
    assert back["times"].shape == (90,) and back["translation"].shape == (90, 3)
    assert np.array_equal(back["translation"], pos.astype(np.float32))
    assert np.allclose(back["times"], times.astype(np.float32))


def test_read_back_track_passes_the_s5_gravity_check():
    times, pos, f = _track()
    back = props_glb.read_track(props_glb.build(_props(times, pos), times, "Sport_Test"), "Sport_Test", "basketball")
    res = sp.second_difference_check(times, back["translation"].astype(float), [b["t"] for b in f.bounces])
    assert res["pass"] and res["max_error_m"] < 1e-5


def test_bad_inputs_are_refused():
    times, pos, _ = _track()
    props = _props(times, pos)
    props[0]["translation"] = pos[:-1]
    with pytest.raises(ValueError, match="basketball"):
        props_glb.build(props, times, "Sport_Test")
    with pytest.raises(ValueError, match="kind"):
        props_glb.build([{"name": "x", "kind": "cube", "translation": pos}], times, "Sport_Test")


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_props_glb_validates_without_errors_or_warnings(tmp_path):
    times, pos, _ = _track()
    out = tmp_path / "props.glb"
    out.write_bytes(props_glb.build(_props(times, pos), times, "Sport_Test"))
    res = subprocess.run(["node", str(VALIDATE), str(out)], capture_output=True, text=True).stdout
    assert "errors 0 warnings 0" in res, res
