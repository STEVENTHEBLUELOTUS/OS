"""V9.2.10: replace one primitive's skin weights by appending accessors (weight repairs)."""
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


def _prim(data):
    g, _ = gf.read_glb(data)
    mi = next(i for i, m in enumerate(g["meshes"]) if any("JOINTS_0" in p["attributes"] for p in m["primitives"]))
    pi = next(i for i, p in enumerate(g["meshes"][mi]["primitives"]) if "JOINTS_0" in p["attributes"])
    return g, mi, pi


def _new_weights(n):
    joints = [[1, 2, 0, 0] for _ in range(n)]
    weights = [[0.25, 0.75, 0.0, 0.0] for _ in range(n)]
    return joints, weights


def test_weights_are_replaced_and_existing_bytes_kept():
    data = fx.ual65_skinned_fixture_glb()
    g, mi, pi = _prim(data)
    n = g["accessors"][g["meshes"][mi]["primitives"][pi]["attributes"]["POSITION"]]["count"]
    joints, weights = _new_weights(n)
    out = gf.set_primitive_skin(data, mi, pi, joints, weights)
    g2, b2 = gf.read_glb(out)
    _, b1 = gf.read_glb(data)
    assert b2[:len(b1)] == b1
    attrs = g2["meshes"][mi]["primitives"][pi]["attributes"]
    assert gf._read_components(g2, b2, attrs["JOINTS_0"]) == [v for row in joints for v in row]
    got = gf._read_components(g2, b2, attrs["WEIGHTS_0"])
    assert all(abs(a - b) < 1e-7 for a, b in zip(got, [v for row in weights for v in row]))
    assert g2.get("animations") == g.get("animations") and g2["skins"] == g["skins"]


def test_bad_weights_are_refused():
    data = fx.ual65_skinned_fixture_glb()
    g, mi, pi = _prim(data)
    n = g["accessors"][g["meshes"][mi]["primitives"][pi]["attributes"]["POSITION"]]["count"]
    joints, weights = _new_weights(n)
    with pytest.raises(ValueError, match="count"):
        gf.set_primitive_skin(data, mi, pi, joints[:-1], weights[:-1])
    weights[0] = [0.5, 0.2, 0.0, 0.0]
    with pytest.raises(ValueError, match="sum"):
        gf.set_primitive_skin(data, mi, pi, joints, weights)
    joints, weights = _new_weights(n)
    joints[0][0] = 999
    with pytest.raises(ValueError, match="joint"):
        gf.set_primitive_skin(data, mi, pi, joints, weights)


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_result_validates_clean(tmp_path):
    data = fx.ual65_skinned_fixture_glb()
    g, mi, pi = _prim(data)
    n = g["accessors"][g["meshes"][mi]["primitives"][pi]["attributes"]["POSITION"]]["count"]
    out = tmp_path / "w.glb"
    out.write_bytes(gf.set_primitive_skin(data, mi, pi, *_new_weights(n)))
    res = subprocess.run(["node", str(VALIDATE), str(out)], capture_output=True, text=True).stdout
    assert "errors 0 warnings 0" in res, res
