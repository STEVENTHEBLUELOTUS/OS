"""V9.2.6: edon_gltf_fix.append_animation() adds a new animation clip to a GLB without touching any
existing byte of the BIN chunk (fight-lab clips are appended to the original characters)."""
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


def _clip(n=5):
    times = [i / 30 for i in range(n)]
    rot = [[0.0, 0.0, 0.0, 1.0]] * n
    tr = [[0.0, 0.9 + 0.01 * i, 0.0] for i in range(n)]
    return times, rot, tr


def _joint_nodes(glb):
    g, _ = gf.read_glb(glb)
    return g["skins"][0]["joints"]


def test_append_keeps_existing_bin_bytes_and_adds_one_clip():
    data = fx.ual65_skinned_fixture_glb()
    times, rot, tr = _clip()
    j = _joint_nodes(data)
    out = gf.append_animation(data, "Fight_Test", times, [(j[1], "rotation", rot), (j[1], "translation", tr)])
    g0, b0 = gf.read_glb(data)
    g1, b1 = gf.read_glb(out)
    assert b1[:len(b0)] == b0
    assert len(g1.get("animations", [])) == len(g0.get("animations", [])) + 1
    anim = g1["animations"][-1]
    assert anim["name"] == "Fight_Test" and len(anim["channels"]) == 2
    t_acc = g1["accessors"][anim["samplers"][0]["input"]]
    assert t_acc["min"] == [0.0] and abs(t_acc["max"][0] - 4 / 30) < 1e-6 and t_acc["count"] == 5
    assert g1["buffers"][0]["byteLength"] == len(b1)
    assert g1["accessors"][:len(g0["accessors"])] == g0["accessors"]


def test_round_trip_values():
    data = fx.ual65_skinned_fixture_glb()
    times, rot, tr = _clip()
    j = _joint_nodes(data)
    out = gf.append_animation(data, "Fight_Test", times, [(j[1], "translation", tr)])
    g, b = gf.read_glb(out)
    s = g["animations"][-1]["samplers"][0]
    acc = g["accessors"][s["output"]]; view = g["bufferViews"][acc["bufferView"]]
    vals = array.array("f"); start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    vals.frombytes(b[start:start + acc["count"] * 12])
    assert [round(v, 6) for v in vals[3:6]] == [0.0, 0.91, 0.0]


def test_refuses_bad_input():
    data = fx.ual65_skinned_fixture_glb()
    times, rot, tr = _clip()
    j = _joint_nodes(data)
    once = gf.append_animation(data, "Fight_Test", times, [(j[1], "rotation", rot)])
    with pytest.raises(ValueError, match="already"):
        gf.append_animation(once, "Fight_Test", times, [(j[1], "rotation", rot)])
    with pytest.raises(ValueError, match="increasing"):
        gf.append_animation(data, "X", [0.0, 0.1, 0.1, 0.2, 0.3], [(j[1], "rotation", rot)])
    with pytest.raises(ValueError, match="unit"):
        gf.append_animation(data, "X", times, [(j[1], "rotation", [[0.0, 0.0, 0.0, 2.0]] * 5)])
    with pytest.raises(ValueError, match="node"):
        gf.append_animation(data, "X", times, [(10 ** 6, "rotation", rot)])
    with pytest.raises(ValueError, match="values"):
        gf.append_animation(data, "X", times, [(j[1], "translation", rot)])


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_appended_clip_validates_without_errors(tmp_path):
    data = fx.ual65_skinned_fixture_glb()
    times, rot, tr = _clip()
    j = _joint_nodes(data)
    out = tmp_path / "anim.glb"
    out.write_bytes(gf.append_animation(data, "Fight_Test", times, [(j[1], "rotation", rot), (j[1], "translation", tr)]))
    res = subprocess.run(["node", str(VALIDATE), str(out)], capture_output=True, text=True).stdout
    assert " errors 0 " in res, res
