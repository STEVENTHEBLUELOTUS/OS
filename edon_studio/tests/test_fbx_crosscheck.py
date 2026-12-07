"""Independent check of edon_fbx_reader against three.js FBXLoader (the HUD's own loader).

Binary FBX 7400 (32-bit offsets) and 7500 (64-bit), zlib and raw arrays, several meshes, one
geometry used by three models, mixed triangles/quads, and the ASCII FBX our 3MF converter writes.
The reader's `triangles_instanced` (per model use) must equal what three.js draws."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_fbx_reader as fr  # noqa: E402
import edon_mesh_convert as conv  # noqa: E402
import fbx_builder as fb  # noqa: E402
from test_edon_studio_v91 import TET_T, TET_V, TOOLS, make_3mf  # noqa: E402

NODE = shutil.which("node")
HAVE_THREE = bool(NODE) and (TOOLS / "node_modules" / "three").exists() and (TOOLS / "fbx_probe.mjs").exists()


def grid(n):
    """n x n cells: every third cell as two triangles, the rest as quads."""
    V = [(x, y, 0) for y in range(n + 1) for x in range(n + 1)]
    P = []
    for y in range(n):
        for x in range(n):
            a, b, c, d = y * (n + 1) + x, y * (n + 1) + x + 1, (y + 1) * (n + 1) + x + 1, (y + 1) * (n + 1) + x
            P += [a, b, ~c, a, c, ~d] if (x + y) % 3 == 0 else [a, b, c, ~d]
    return V, P


def cases():
    two = make_3mf([(TET_V, TET_T), ([(x + 20, y, z) for x, y, z in TET_V], TET_T)])
    return {
        "bin7400_zlib.fbx": fb.build_fbx([fb.TRI_QUAD], version=7400, compress=True, root_links=True),
        "bin7500_raw.fbx": fb.build_fbx([fb.TRI_QUAD], version=7500, compress=False, root_links=True),
        "bin7400_grid40.fbx": fb.build_fbx([grid(40)], version=7400, root_links=True),
        "bin7500_two_meshes.fbx": fb.build_fbx([grid(10), grid(25)], version=7500, root_links=True),
        "bin7400_instanced.fbx": fb.build_fbx([grid(12)], models_per_mesh=3, root_links=True),
        "ascii_converter.fbx": conv.convert_3mf(two, "two")["fbx"].encode(),
    }


def test_reader_counts_known_geometry():
    c = cases()
    assert fr.measure_fbx(c["bin7400_grid40.fbx"])["triangles"] == 40 * 40 * 2
    m = fr.measure_fbx(c["bin7400_instanced.fbx"])
    assert m["triangles"] == 12 * 12 * 2 and m["triangles_instanced"] == 3 * 12 * 12 * 2
    assert fr.measure_fbx(c["ascii_converter.fbx"])["triangles"] == 8


@pytest.mark.skipif(not HAVE_THREE, reason="node + three.js not installed (cd tools/node && npm install)")
def test_reader_matches_threejs_fbxloader(tmp_path):
    expected = {}
    for name, data in cases().items():
        (tmp_path / name).write_bytes(data)
        expected[name] = fr.measure_fbx(data)["triangles_instanced"]
    out = subprocess.run([NODE, str(TOOLS / "fbx_probe.mjs"), *sorted(str(p) for p in tmp_path.glob("*.fbx"))],
                         capture_output=True, text=True, timeout=180)
    got = json.loads(out.stdout)
    assert {n: got[n].get("triangles", got[n].get("error")) for n in expected} == expected
