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
