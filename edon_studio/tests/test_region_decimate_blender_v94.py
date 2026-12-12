"""Fix #11 Blender stage end to end on the synthetic capsule figure (runs only where Blender is installed).

The figure is ~20 capsules (7 islands once touching capsules merge on import, fingers included) with a head in the face box. Decimated to a budget
well below its size, the result must fit the budget, keep every island, pass the face gate, and carry no
instruments (SEAM_LOCK group, region/island/seam attributes) into the exported GLB."""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import fitrig_synth as fs  # noqa: E402

BLENDER = shutil.which("blender")
pytestmark = pytest.mark.skipif(BLENDER is None, reason="Blender not installed")


def _gltf(path):
    b = path.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + n])


def test_dense_figure_is_decimated_to_budget_with_every_island_and_the_face_kept(tmp_path):
    glb, *_ = fs.character_glb()
    src = tmp_path / "figure.glb"
    src.write_bytes(glb)
    total = sum(a["count"] for a in [_gltf(src)["accessors"][p["indices"]]
                                     for m in _gltf(src)["meshes"] for p in m["primitives"]]) // 3
    budget = total // 2
    out, rep = tmp_path / "out.glb", tmp_path / "rep.json"
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                        str(ROOT / "acceptance" / "blender_region_decimate.py"), "--",
                        str(src), str(out), str(rep), "--budget", str(budget)],
                       capture_output=True, text=True, timeout=900)
    report = json.loads(rep.read_text())
    assert r.returncode == 0, report.get("result")
    assert report["result"] == "PASS" and all(report["gates"].values())
    assert report["final_triangles"] <= budget
    assert report["islands_after"] == report["islands_before"] >= 5    # touching capsules merge on import (7)
    assert report["achieved"]["face_core"] >= report["face_required"] > 0
    shape = report["shape"]["check"]                                    # V9.4: limbs neither fused nor lost
    assert report["gates"]["shape"] and shape["gap_rows_checked"] > 100
    assert shape["closed_m"] <= shape["thresholds_m"]["closed_max"] and shape["lost_m"] <= shape["thresholds_m"]["lost_max"]
    g = _gltf(out)
    tris = sum(g["accessors"][p["indices"]]["count"] for m in g["meshes"] for p in m["primitives"]) // 3
    assert tris == report["final_triangles"]
    attrs = {k for m in g["meshes"] for p in m["primitives"] for k in p["attributes"]}
    assert not any(k.lower().startswith(("_edon", "edon")) for k in attrs)


def test_impossible_budget_is_reported_infeasible_not_forced(tmp_path):
    glb, *_ = fs.character_glb()
    src = tmp_path / "figure.glb"
    src.write_bytes(glb)
    out, rep = tmp_path / "out.glb", tmp_path / "rep.json"
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                        str(ROOT / "acceptance" / "blender_region_decimate.py"), "--",
                        str(src), str(out), str(rep), "--budget", "300"],
                       capture_output=True, text=True, timeout=900)
    report = json.loads(rep.read_text())
    assert r.returncode == 3 and report["result"] == "INFEASIBLE"
    assert not out.exists()


def _cracked_figure_glb():
    """The figure as a triangle soup whose copies of each vertex differ by under a micron (like the SEIS source:
    62,394 open boundary edges that a 2-micron weld closes completely)."""
    import numpy as np
    P = fs.character_pose()
    V, F, _ = fs._mesh(fs._parts(P, scale=1.08))
    rng = np.random.default_rng(0)
    Vs = V[F].reshape(-1, 3) + rng.uniform(-3e-7, 3e-7, (len(F) * 3, 3))
    Fs = np.arange(len(Vs)).reshape(-1, 3)
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "C", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, Vs.astype("<f4"), 5126, "VEC3", 34962, True)
    ia = fs._acc(g, chunks, Fs.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "C", "primitives": [{"attributes": {"POSITION": pa}, "indices": ia}]})
    return fs._glb(g, chunks), len(Fs)


def test_micro_cracks_are_welded_before_decimation(tmp_path):
    glb, total = _cracked_figure_glb()
    src = tmp_path / "cracked.glb"
    src.write_bytes(glb)
    results = {}
    for label, extra in (("no_weld", ["--no-pre-weld"]), ("weld", [])):
        out, rep = tmp_path / f"{label}.glb", tmp_path / f"{label}.json"
        r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                            str(ROOT / "acceptance" / "blender_region_decimate.py"), "--",
                            str(src), str(out), str(rep), "--budget", str(total // 2)] + extra,
                           capture_output=True, text=True, timeout=900)
        results[label] = (r.returncode, json.loads(rep.read_text()))
    assert results["no_weld"][0] == 3                                   # open seams: cannot reach the budget
    code, rep = results["weld"]
    assert code == 0 and rep["result"] == "PASS"
    w = rep["pre_weld"]
    assert w["boundary_edges_before"] > 1000 and w["boundary_edges_after"] < w["boundary_edges_before"] // 20


def _rough_figure_with_studs_glb(n=6):
    """The figure roughened by +-3 mm (so no collapse on the body is free, as on a real scanned/generated surface) plus
    n separate 1.5 mm strips of 3 triangles over 5 vertices at the waist, the shape of the piece the low-poly source
    906200e5 lost (3 faces, 5 vertices). Without protection the decimator removes all six (measured: 6 of 6 lost)."""
    import numpy as np
    P = fs.character_pose()
    V, F, _ = fs._mesh(fs._parts(P, scale=1.08))
    V = V + np.random.default_rng(7).uniform(-0.003, 0.003, V.shape)
    mid = 0.5 * (V[:, 1].max() + V[:, 1].min())
    strip = 0.0015 * np.array([[0, 0, 0], [.5, .27, 0], [.5, -.27, .07], [1, .13, 0], [1, -.2, .13]])
    vs, fl, base = [V], [F], len(V)
    for k in range(n):
        vs.append(np.array([0.16 * (1 if k % 2 else -1), mid + 0.02 * k, 0.16]) + strip)
        fl.append(base + np.array([[0, 2, 1], [1, 2, 4], [1, 4, 3]]))
        base += len(strip)
    V2, F2 = np.vstack(vs), np.vstack(fl)
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "C", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, V2.astype("<f4"), 5126, "VEC3", 34962, True)
    ia = fs._acc(g, chunks, F2.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "C", "primitives": [{"attributes": {"POSITION": pa}, "indices": ia}]})
    return fs._glb(g, chunks), len(F2)


def test_tiny_islands_survive_decimation(tmp_path):
    glb, total = _rough_figure_with_studs_glb()
    src = tmp_path / "studs.glb"
    src.write_bytes(glb)
    out, rep = tmp_path / "out.glb", tmp_path / "rep.json"
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                        str(ROOT / "acceptance" / "blender_region_decimate.py"), "--",
                        str(src), str(out), str(rep), "--budget", str(total // 4)],
                       capture_output=True, text=True, timeout=900)
    report = json.loads(rep.read_text())
    assert report["islands_after"] == report["islands_before"], report.get("gates")
    assert r.returncode == 0 and report["result"] == "PASS"
    assert report.get("islands_lost") == [] and report["islands_protected"] >= 6


def _png(w, h, rgb):
    import zlib
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _normal_mapped_figure_glb():
    """The figure with planar UVs and a material that has a (flat) normal map, as every textured Meshy source has."""
    import numpy as np
    V, F, _ = fs._mesh(fs._parts(fs.character_pose(), scale=1.08))
    uv = (V[:, :2] - V[:, :2].min(0)) / np.ptp(V[:, :2], 0)
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "C", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": [], "samplers": [{"magFilter": 9728, "minFilter": 9984}],
         "images": [], "textures": [], "materials": []}
    chunks = []
    pa = fs._acc(g, chunks, V.astype("<f4"), 5126, "VEC3", 34962, True)
    ta = fs._acc(g, chunks, uv.astype("<f4"), 5126, "VEC2", 34962)
    ia = fs._acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    for rgb in ((200, 120, 90), (128, 128, 255)):
        png = np.frombuffer(_png(4, 4, rgb), np.uint8)
        chunks.append((png, None))
        g["images"].append({"bufferView": len(chunks) - 1, "mimeType": "image/png"})
        g["textures"].append({"source": len(g["images"]) - 1, "sampler": 0})
    g["materials"].append({"name": "Skin", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
                           "normalTexture": {"index": 1}})
    g["meshes"].append({"name": "C", "primitives": [{"attributes": {"POSITION": pa, "TEXCOORD_0": ta},
                                                     "indices": ia, "material": 0}]})
    return fs._glb(g, chunks), len(F)


def test_normal_mapped_source_keeps_tangents(tmp_path):
    """V9.4: the decimated GLB dropped TANGENT, so every rig built from a normal-mapped source failed Khronos with
    MESH_PRIMITIVE_GENERATED_TANGENT_SPACE (18 of 30 rigs). Tangents are exported whenever a normal map is used."""
    glb, total = _normal_mapped_figure_glb()
    src = tmp_path / "nm.glb"
    src.write_bytes(glb)
    out, rep = tmp_path / "out.glb", tmp_path / "rep.json"
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                        str(ROOT / "acceptance" / "blender_region_decimate.py"), "--",
                        str(src), str(out), str(rep), "--budget", str(total // 2)],
                       capture_output=True, text=True, timeout=900)
    assert r.returncode == 0 and json.loads(rep.read_text())["result"] == "PASS"
    g = _gltf(out)
    assert "normalTexture" in g["materials"][0]
    assert all("TANGENT" in p["attributes"] for m in g["meshes"] for p in m["primitives"])
    validate = ROOT / "tools" / "node" / "validate.mjs"
    if shutil.which("node") and (ROOT / "tools" / "node" / "node_modules").is_dir():
        v = subprocess.run(["node", str(validate), str(out)], capture_output=True, text=True, timeout=120).stdout
        assert " errors 0 warnings 0" in v, v


def test_fit_driver_raises_an_impossible_budget_until_every_gate_passes(tmp_path):
    """Steven, 2026-12-12: fit them all. At 300 the figure is INFEASIBLE (see above); the driver raises the budget
    to the plan's own requirement and the build passes with every gate."""
    glb, *_ = fs.character_glb()
    src = tmp_path / "figure.glb"
    src.write_bytes(glb)
    out, rep = tmp_path / "out.glb", tmp_path / "rep.json"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "acceptance" / "decimate_fit.py"), str(src), str(out), str(rep),
                        "--budget", "300"], capture_output=True, text=True, timeout=1800)
    report = json.loads(rep.read_text())
    assert r.returncode == 0 and report["result"] == "PASS" and all(report["gates"].values())
    assert report["requested_budget"] == 300 and report["fitted_budget"] > 300
    assert report["final_triangles"] <= report["fitted_budget"]
    assert report["fit_attempts"][0]["result"] == "INFEASIBLE" and report["fit_attempts"][-1]["result"] == "PASS"
    assert out.exists()
