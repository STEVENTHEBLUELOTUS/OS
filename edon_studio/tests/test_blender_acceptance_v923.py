"""V9.2.3 regression: Blender's glTF importer adds an 'Icosphere' helper object (42 vertices,
80 triangles) in its 'glTF_not_exported' collection and uses it as every bone's display shape.
blender_acceptance.py counted it as character geometry, so every rigged GLB read +80 triangles
and +42 vertices (PR Flag: 10,080 / 11,089 instead of 10,000 / 11,047).

Runs only where Blender is installed; skipped otherwise."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_audit as au  # noqa: E402
import edon_fixtures as fx  # noqa: E402

BLENDER = shutil.which("blender")
pytestmark = pytest.mark.skipif(BLENDER is None, reason="Blender not installed")


def _run_blender(glb: Path, out: Path) -> dict:
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                    str(ROOT / "acceptance" / "blender_acceptance.py"), "--",
                    "--inputs", str(glb), "--out", str(out), "--samples", "3"],
                   capture_output=True, text=True, timeout=600)
    return json.loads(out.read_text())["files"][0]


def test_importer_bone_shape_is_not_counted_as_character_geometry(tmp_path):
    glb = tmp_path / "ual65_fixture.glb"
    glb.write_bytes(fx.ual65_skinned_fixture_glb())
    measured = au.probe_glb(glb.read_bytes())

    rec = _run_blender(glb, tmp_path / "blender.json")

    assert rec["imported"] is True
    assert rec["joints"] == 65
    assert rec["triangles"] == measured["triangles"]
    assert rec["vertices"] == measured["vertices"]


def test_helper_objects_are_reported_separately(tmp_path):
    glb = tmp_path / "ual65_fixture.glb"
    glb.write_bytes(fx.ual65_skinned_fixture_glb())

    rec = _run_blender(glb, tmp_path / "blender.json")

    names = [m["name"] for m in rec["mesh_inventory"]]
    assert "Icosphere" not in names
    helpers = rec.get("importer_helper_objects", [])
    assert any(h["name"] == "Icosphere" and h["triangles"] == 80 for h in helpers)


# --- cross-file equivalence (acceptance/blender_crossfile.py) ---------------------------------
import struct  # noqa: E402


def _shift_first_vertex(glb: bytes, dx: float) -> bytes:
    """Return a copy of the GLB with vertex 0 of mesh 0 moved by dx along X."""
    js_len = struct.unpack_from("<I", glb, 12)[0]
    gltf = json.loads(glb[20:20 + js_len])
    bin_start = 20 + js_len + 8
    acc = gltf["accessors"][gltf["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    view = gltf["bufferViews"][acc["bufferView"]]
    off = bin_start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = bytearray(glb)
    x = struct.unpack_from("<f", out, off)[0]
    struct.pack_into("<f", out, off, x + dx)
    return bytes(out)


def _crossfile(a: Path, b: Path, out: Path) -> dict:
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                    str(ROOT / "acceptance" / "blender_crossfile.py"), "--",
                    "--a", str(a), "--b", str(b), "--out", str(out), "--samples", "3"],
                   capture_output=True, text=True, timeout=600)
    return json.loads(out.read_text())


def test_crossfile_identical_files_are_equivalent(tmp_path):
    glb = tmp_path / "a.glb"
    glb.write_bytes(fx.ual65_skinned_fixture_glb())
    r = _crossfile(glb, glb, tmp_path / "x.json")
    assert r["passed"] is True
    assert r["max_vertex_error_m"] == 0.0
    assert r["vertex_comparisons"] > 0


def test_crossfile_detects_a_one_millimetre_vertex_change(tmp_path):
    a = tmp_path / "a.glb"
    b = tmp_path / "b.glb"
    data = fx.ual65_skinned_fixture_glb()
    a.write_bytes(data)
    b.write_bytes(_shift_first_vertex(data, 0.001))
    r = _crossfile(a, b, tmp_path / "x.json")
    assert r["passed"] is False
    assert abs(r["max_vertex_error_m"] - 0.001) < 1e-6


# --- edon_blender_tangents.py: tangents must follow the FILE's normals ------------------------
import array as _array  # noqa: E402
import math as _math  # noqa: E402


def _tilted_normal_plane_glb(degenerate_uv_vertex: bool = False) -> bytes:
    """3x3-vertex plane (y=0), UV u=x, v=z, every custom normal tilted 30 degrees toward +X.

    A correct MikkTSpace tangent lies in the plane perpendicular to the FILE normal; a tangent
    built from Blender's own face normal (0,1,0) would be (1,0,0), giving |T.N| = sin 30 = 0.5."""
    import edon_gltf_fix as gf
    pos, nrm, uv = _array.array("f"), _array.array("f"), _array.array("f")
    nx, ny = _math.sin(_math.radians(30)), _math.cos(_math.radians(30))
    for j in range(3):
        for i in range(3):
            pos.extend([i * 0.5, 0.0, j * 0.5])
            nrm.extend([nx, ny, 0.0])
            uv.extend([i * 0.5, j * 0.5])
    idx = _array.array("H")
    for j in range(2):
        for i in range(2):
            a, b, c, d = j * 3 + i, j * 3 + i + 1, (j + 1) * 3 + i, (j + 1) * 3 + i + 1
            idx.extend([a, c, b, b, c, d])
    count = 9
    if degenerate_uv_vertex:
        # vertex 9 belongs only to a triangle whose three UVs are collinear (zero UV area):
        # its tangent is undefined, like vertex 4563 of the PR Flag.
        pos.extend([0.25, 0.0, -0.25])
        nrm.extend([nx, ny, 0.0])
        uv.extend([0.25, 0.0])      # on the line between uv(0)=(0,0) and uv(1)=(0.5,0)
        idx.extend([0, 1, 9])
        count = 10
    blobs = [pos.tobytes(), nrm.tobytes(), uv.tobytes(), idx.tobytes()]
    views, off = [], 0
    for blob in blobs:
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(blob)})
        off += len(blob) + (-len(blob) % 4)
    bin_ = b"".join(b + b"\x00" * (-len(b) % 4) for b in blobs)
    gltf = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "Plane", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                                    "indices": 3}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": count, "type": "VEC3",
             "min": [0.0, 0.0, -0.25 if degenerate_uv_vertex else 0.0], "max": [1.0, 0.0, 1.0]},
            {"bufferView": 1, "componentType": 5126, "count": count, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": count, "type": "VEC2"},
            {"bufferView": 3, "componentType": 5123, "count": len(idx), "type": "SCALAR"}],
        "bufferViews": views, "buffers": [{"byteLength": len(bin_)}],
    }
    return gf.write_glb(gltf, bin_)


def test_tangents_are_perpendicular_to_the_file_normals(tmp_path):
    import edon_gltf_fix as gf
    src = tmp_path / "plane.glb"
    dst = tmp_path / "plane_tangents.glb"
    src.write_bytes(_tilted_normal_plane_glb())
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                    str(ROOT / "edon_blender_tangents.py"), "--", str(src), str(dst)],
                   capture_output=True, text=True, timeout=600)
    g, b = gf.read_glb(dst.read_bytes())
    attrs = g["meshes"][0]["primitives"][0]["attributes"]

    def read(acc_index, k):
        acc = g["accessors"][acc_index]
        view = g["bufferViews"][acc["bufferView"]]
        a = _array.array("f")
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        a.frombytes(b[start:start + acc["count"] * k * 4])
        return [a[i * k:(i + 1) * k] for i in range(acc["count"])]

    normals, tangents = read(attrs["NORMAL"], 3), read(attrs["TANGENT"], 4)
    worst = max(abs(sum(t[i] * n[i] for i in range(3))) for t, n in zip(tangents, normals))
    assert worst < 0.01


def test_vertex_with_only_zero_uv_area_triangles_is_reported_not_refused(tmp_path):
    src = tmp_path / "plane.glb"
    dst = tmp_path / "plane_tangents.glb"
    src.write_bytes(_tilted_normal_plane_glb(degenerate_uv_vertex=True))
    proc = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                           str(ROOT / "edon_blender_tangents.py"), "--", str(src), str(dst)],
                          capture_output=True, text=True, timeout=600)
    line = next(ln for ln in proc.stdout.splitlines() if ln.startswith(("TANGENTS ", "REFUSED")))
    assert line.startswith("TANGENTS "), line
    report = json.loads(line[len("TANGENTS "):])
    assert report["undefined_tangent_vertices"] == [9]
    assert report["max_abs_tangent_dot_normal"] < 1e-5
