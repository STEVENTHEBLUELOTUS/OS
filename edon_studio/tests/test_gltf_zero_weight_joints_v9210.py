"""V9.2.10: joint indices left on zero-weight skin slots (Khronos ACCESSOR_JOINTS_USED_ZERO_WEIGHT).

The V9.2.7/V9.2.9 Leo weight candidates moved weight between bones but kept the old joint index in the
emptied slot: 118 validator warnings. zero_unused_joint_slots() sets those indices to 0 in a new JOINTS
accessor (existing BIN bytes kept); skinning is unchanged because the slots carry no weight."""
import array
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402

VALIDATE = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = shutil.which("node") and (ROOT / "tools" / "node" / "node_modules").is_dir()


def _skin_arrays(data):
    g, blob = gf.read_glb(data)
    prim = next(p for m in g["meshes"] for p in m["primitives"] if "JOINTS_0" in p["attributes"])
    out = {}
    for key in ("JOINTS_0", "WEIGHTS_0"):
        a = g["accessors"][prim["attributes"][key]]
        v = g["bufferViews"][a["bufferView"]]
        code = {5121: "B", 5123: "H", 5126: "f"}[a["componentType"]]
        size = array.array(code).itemsize
        off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        out[key] = array.array(code, blob[off: off + a["count"] * 4 * size])
    return out


def _with_stale_joint(data):
    """A copy of the fixture where one vertex keeps joint 5 in a slot whose weight is 0."""
    g, blob = gf.read_glb(data)
    prim = next(p for m in g["meshes"] for p in m["primitives"] if "JOINTS_0" in p["attributes"])
    a = g["accessors"][prim["attributes"]["JOINTS_0"]]
    w = _skin_arrays(data)["WEIGHTS_0"]
    v = g["bufferViews"][a["bufferView"]]
    size = {5121: 1, 5123: 2}[a["componentType"]]
    slot = next(i for i in range(len(w)) if w[i] == 0.0)
    off = v.get("byteOffset", 0) + a.get("byteOffset", 0) + slot * size
    blob = bytearray(blob)
    blob[off: off + size] = (5).to_bytes(size, "little")
    return gf.write_glb(g, bytes(blob)), slot


def test_stale_joint_slots_are_zeroed_without_touching_weights_or_existing_bytes():
    broken, slot = _with_stale_joint(fx.ual65_skinned_fixture_glb())
    fixed, rep = gf.zero_unused_joint_slots(broken)
    _, b0 = gf.read_glb(broken)
    _, b1 = gf.read_glb(fixed)
    assert b1[:len(b0)] == b0                                   # existing BIN bytes kept
    before, after = _skin_arrays(broken), _skin_arrays(fixed)
    assert after["WEIGHTS_0"] == before["WEIGHTS_0"]
    assert before["JOINTS_0"][slot] == 5 and after["JOINTS_0"][slot] == 0
    assert all(j == 0 for j, w in zip(after["JOINTS_0"], after["WEIGHTS_0"]) if w == 0.0)
    assert all(j0 == j1 for j0, j1, w in zip(before["JOINTS_0"], after["JOINTS_0"], before["WEIGHTS_0"]) if w != 0.0)
    assert rep["slots_zeroed"] == 1 and rep["primitives_fixed"] == 1


def test_clean_file_is_returned_unchanged():
    data = fx.ual65_skinned_fixture_glb()
    out, rep = gf.zero_unused_joint_slots(data)
    assert out == data and rep["slots_zeroed"] == 0


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_validator_warning_disappears(tmp_path):
    broken, _ = _with_stale_joint(fx.ual65_skinned_fixture_glb())
    fixed, _ = gf.zero_unused_joint_slots(broken)
    for name, blob, want in (("broken.glb", broken, "ACCESSOR_JOINTS_USED_ZERO_WEIGHT"), ("fixed.glb", fixed, None)):
        p = tmp_path / name
        p.write_bytes(blob)
        res = subprocess.run(["node", str(VALIDATE), str(p)], capture_output=True, text=True).stdout
        if want:
            assert want in res, res
        else:
            assert "warnings 0" in res and "errors 0" in res, res
