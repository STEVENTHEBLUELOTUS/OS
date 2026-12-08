"""V9.2.5: headless visual-review contact sheet (acceptance/blender_contact_sheet.py).

EEVEE and Workbench need OpenGL and abort on headless machines (libEGL missing); the sheet renders
with Cycles on the CPU. Runs only where Blender is installed."""
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_gltf_fix as gf  # noqa: E402

BLENDER = shutil.which("blender")
pytestmark = pytest.mark.skipif(BLENDER is None, reason="Blender not installed")


def _png_size_and_pixels(path: Path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack(">II", data[16:24])
    idat = b"".join(data[i + 8:i + 8 + struct.unpack(">I", data[i:i + 4])[0]]
                    for i in _chunks(data) if data[i + 4:i + 8] == b"IDAT")
    return w, h, zlib.decompress(idat)


def _chunks(data):
    i = 8
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        yield i
        i += 12 + n


def _cube_glb() -> bytes:
    """A static 1 m cube (no armature): props and set pieces must render too."""
    import array
    v = [(x, y, z) for x in (-0.5, 0.5) for y in (0.0, 1.0) for z in (-0.5, 0.5)]
    pos = array.array("f", [c for p in v for c in p])
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    idx = array.array("H", [i for f in faces for i in f])
    pb, ib = pos.tobytes(), idx.tobytes()
    bin_ = pb + ib + b"\x00" * (-len(ib) % 4)
    gltf = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"name": "Cube", "mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                           "min": [-0.5, 0.0, -0.5], "max": [0.5, 1.0, 0.5]},
                          {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pb)},
                            {"buffer": 0, "byteOffset": len(pb), "byteLength": len(ib)}],
            "buffers": [{"byteLength": len(bin_)}]}
    return gf.write_glb(gltf, bin_)


def test_sheet_renders_one_tile_per_pose_without_opengl(tmp_path):
    glb = tmp_path / "cube.glb"
    glb.write_bytes(_cube_glb())
    out = tmp_path / "sheet.png"
    proc = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                           str(ROOT / "acceptance" / "blender_contact_sheet.py"), "--",
                           str(out), str(glb), "--clips", "", "--size", "64"],
                          capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    w, h, raw = _png_size_and_pixels(out)
    assert (w, h) == (64, 64)          # 1 file x (rest pose only)
    assert len(set(raw)) > 8           # not a blank tile: the character was drawn
