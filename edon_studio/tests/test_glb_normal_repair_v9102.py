"""V9.10.2: acceptance/glb_normal_repair.py (AgentGPT 12-19: Sigma's 138 animals fail Khronos, repair or quarantine).

The fixture copies the animals' layout (measured from bytes: one flat-shaded primitive, no shared vertices,
POSITION/NORMAL/COLOR_0/TEXCOORD_0, uint32 indices): zero-area triangles whose vertices carry zero normals.
"""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "acceptance"))

import glb_normal_repair as gnr  # noqa: E402
from edon_gltf_fix import read_glb, write_glb  # noqa: E402

VALIDATOR = (ROOT / "tools" / "node" / "node_modules" / "gltf-validator").exists() and shutil.which("node")


def animal_like(extra_bad_normal=False, sparse=False) -> bytes:
    """3 drawn triangles + 2 zero-area ones (zero normals), each with its own 3 vertices."""
    tris = [
        [(0, 0, 0), (0, 0, 1), (1, 0, 0)],          # floor, faces +y
        [(0, 0, 0), (0, 1, 0), (0, 0, 1)],          # wall
        [(2, 0, 0), (2, 0, 1), (3, 0, 0)],
        [(1, 1, 1), (1, 1, 1), (1, 1, 1)],          # point: zero area
        [(0, 2, 0), (1, 2, 0), (2, 2, 0)],          # collinear: zero area
    ]
    P = np.array([v for t in tris for v in t], "<f4")
    N = np.zeros_like(P)
    for i, t in enumerate(tris[:3]):
        a, b, c = (np.array(v, float) for v in t)
        n = np.cross(b - a, c - a)
        N[3 * i:3 * i + 3] = n / np.linalg.norm(n)
    if extra_bad_normal:
        N[6] = 0.0                                  # a drawn vertex with a zero normal
        N[7] *= 2.0                                 # and one that is not unit length
    C = np.ones((len(P), 4), "<f4")
    T = np.zeros((len(P), 2), "<f4")
    I = np.arange(len(P), dtype="<u4")
    blob = bytearray()
    views = []
    for arr in (P, N, C, T, I):
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes})
        blob += arr.tobytes()
    acc = [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
            "min": P.min(0).tolist(), "max": P.max(0).tolist()},
           {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC3"},
           {"bufferView": 2, "componentType": 5126, "count": len(P), "type": "VEC4"},
           {"bufferView": 3, "componentType": 5126, "count": len(P), "type": "VEC2"},
           {"bufferView": 4, "componentType": 5125, "count": len(I), "type": "SCALAR"}]
    if sparse:
        acc[1]["sparse"] = {"count": 1, "indices": {"bufferView": 4, "componentType": 5125},
                            "values": {"bufferView": 1}}
    g = {"asset": {"version": "2.0", "generator": "fixture"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "COLOR_0": 2, "TEXCOORD_0": 3},
                                     "indices": 4, "mode": 4}]}],
         "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    return write_glb(g, bytes(blob))


def test_old_bytes_have_the_defects():
    d = gnr.defects(animal_like())
    assert d == {"degenerate_triangles": 2, "non_unit_normals_drawn": 6}


def test_repair_drops_zero_area_triangles_and_keeps_drawn_geometry():
    raw = animal_like()
    out, st = gnr.repair_bytes(raw)
    assert gnr.defects(out) == {"degenerate_triangles": 0, "non_unit_normals_drawn": 0}
    assert st["degenerate_dropped"] == 2 and st["triangles_after"] == 3
    assert st["normals_unused_set_up"] == 6 and st["normals_fixed"] == 0
    assert gnr.same_drawn_geometry(raw, out) == {"ok": True}
    g0, b0 = read_glb(raw)
    g1, b1 = read_glb(out)
    assert b1[:len(b0)] == b0                         # old bytes kept, new data appended
    for k in ("POSITION", "COLOR_0", "TEXCOORD_0"):
        assert g1["meshes"][0]["primitives"][0]["attributes"][k] == g0["meshes"][0]["primitives"][0]["attributes"][k]
    assert g1["buffers"][0]["byteLength"] == len(b1)


def test_zero_normal_on_a_drawn_vertex_gets_its_face_normal_and_long_ones_are_renormalized():
    raw = animal_like(extra_bad_normal=True)
    assert gnr.defects(raw)["non_unit_normals_drawn"] == 8
    out, st = gnr.repair_bytes(raw)
    assert st["normals_fixed"] == 1 and st["normals_renormalized"] == 1
    (P, N, F), = gnr.primitives(out)
    assert np.allclose(N[6], [0, 1, 0], atol=1e-6)    # the third floor triangle faces +y
    assert np.allclose(np.linalg.norm(N[F.ravel()], axis=1), 1.0, atol=1e-6)
    assert gnr.same_drawn_geometry(raw, out)["ok"]


def test_sparse_accessors_are_quarantined_not_rewritten():
    with pytest.raises(ValueError):
        gnr.repair_bytes(animal_like(sparse=True))


def test_cli_writes_copies_never_the_input(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    (src / "a.glb").write_bytes(animal_like())
    before = (src / "a.glb").read_bytes()
    rc = gnr.main([str(src), "--out", str(tmp_path / "out"), "--report", str(tmp_path / "r.json"), "--no-validate"])
    assert rc == 4                                    # repaired by our own checks but not validated: never REPAIRED
    assert (src / "a.glb").read_bytes() == before
    rep = json.loads((tmp_path / "r.json").read_text())
    row = rep["rows"][0]
    assert row["status"] == "UNVALIDATED" and row["in_sha256"] == gnr.sha256(before)
    assert row["defects_before"]["degenerate_triangles"] == 2 and row["defects_after"]["degenerate_triangles"] == 0


@pytest.mark.skipif(not VALIDATOR, reason="node + gltf-validator not installed (cd tools/node && npm install)")
def test_khronos_rejects_the_old_bytes_and_accepts_the_repair(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    (src / "a.glb").write_bytes(animal_like())
    old = gnr.validate(src / "a.glb")
    assert old["ran"] and old["errors"] > 0 and "E ACCESSOR_VECTOR3_NON_UNIT" in old["codes"]
    rc = gnr.main([str(src), "--out", str(tmp_path / "out"), "--report", str(tmp_path / "r.json")])
    rep = json.loads((tmp_path / "r.json").read_text())
    assert rc == 0, rep
    assert rep["rows"][0]["status"] == "REPAIRED" and rep["rows"][0]["validator"]["errors"] == 0
