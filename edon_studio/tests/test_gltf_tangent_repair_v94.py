"""V9.4: zero-length TANGENT vectors (Blender's tangents on degenerate UV triangles) fail Khronos with
ACCESSOR_VECTOR3_NON_UNIT. Four of the 24 new 12-12 rigs failed on one to three such vertices. The repair keeps every
other byte and gives each bad vertex a unit tangent perpendicular to its normal (handedness +1)."""
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import edon_fit_rig as fr  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402
import fitrig_synth as fs  # noqa: E402


def _with_tangents(zero=(3, 17)):
    """The synthetic figure plus NORMAL and TANGENT accessors; the vertices in `zero` get a (0,0,0,1) tangent."""
    glb, *_ = fs.character_glb()
    g, blob = gf.read_glb(glb)
    prim = g["meshes"][0]["primitives"][0]
    P = fr.accessor(g, blob, prim["attributes"]["POSITION"])
    N = (P - P.mean(0)) / np.linalg.norm(P - P.mean(0), axis=1, keepdims=True)
    T = np.zeros((len(P), 4), "<f4")
    T[:, 0] = 1.0
    T[:, 3] = 1.0
    T[list(zero)] = (0, 0, 0, 1)
    chunks = []
    for name, arr, typ in (("NORMAL", N.astype("<f4"), "VEC3"), ("TANGENT", T, "VEC4")):
        while len(blob) % 4:
            blob += b"\0"
        g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes, "target": 34962})
        g["accessors"].append({"bufferView": len(g["bufferViews"]) - 1, "componentType": 5126, "count": len(P), "type": typ})
        prim["attributes"][name] = len(g["accessors"]) - 1
        blob += arr.tobytes()
    g["buffers"][0]["byteLength"] = len(blob)
    return gf.write_glb(g, blob), N


def _tangents(glb):
    g, blob = gf.read_glb(glb)
    prim = g["meshes"][0]["primitives"][0]
    return fr.accessor(g, blob, prim["attributes"]["TANGENT"]), fr.accessor(g, blob, prim["attributes"]["NORMAL"])


def test_degenerate_tangents_get_unit_vectors_perpendicular_to_the_normal():
    glb, N = _with_tangents()
    fixed, n = gf.repair_degenerate_tangents(glb)
    T, N2 = _tangents(fixed)
    assert n == 2
    assert np.allclose(np.linalg.norm(T[:, :3], axis=1), 1.0, atol=1e-5)
    assert np.allclose((T[:, :3] * N2).sum(1)[[3, 17]], 0.0, atol=1e-5)
    assert (T[:, 3] == 1.0).all()


def test_good_tangents_and_every_other_byte_are_untouched():
    glb, _ = _with_tangents()
    fixed, _ = gf.repair_degenerate_tangents(glb)
    g0, b0 = gf.read_glb(glb)
    g1, b1 = gf.read_glb(fixed)
    assert g0 == g1 and len(b0) == len(b1)
    t0, _ = _tangents(glb)
    t1, _ = _tangents(fixed)
    keep = np.setdiff1d(np.arange(len(t0)), [3, 17])
    assert np.array_equal(t0[keep], t1[keep])
    again, n = gf.repair_degenerate_tangents(fixed)
    assert n == 0 and again == fixed


def test_a_clean_glb_without_tangents_is_returned_as_is():
    glb, *_ = fs.character_glb()
    fixed, n = gf.repair_degenerate_tangents(glb)
    assert n == 0 and fixed == glb


def test_the_fitted_rig_build_repairs_them_and_reports_the_count():
    glb, N = _with_tangents()
    out, rep, _ = fr.build(glb, fs.template_glb(), name="T", smooth=0)
    T, _ = _tangents(out)
    assert rep["tangents_repaired"] == 2
    assert np.allclose(np.linalg.norm(T[:, :3], axis=1), 1.0, atol=1e-5)
