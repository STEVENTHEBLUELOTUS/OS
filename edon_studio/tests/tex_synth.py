"""Small textured GLBs for the white-triangle counter, the kit self-test and the gutter tests (no pytest needed)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_textures as et  # noqa: E402
import fitrig_synth as fs  # noqa: E402


def textured_glb(png, mime="image/png", sampler=None):
    """Three triangles: two on a red island, one on the white gutter sharing a position with a red one (a seam)."""
    P = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0), (2, 0, 0), (1, 1, 0)], "<f4")
    UV = np.array([(0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5),
                   (0.6, 0.6), (0.95, 0.6), (0.6, 0.95)], "<f4")
    F = np.array([0, 1, 2, 1, 3, 2, 4, 5, 6], "<u4")
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, P, 5126, "VEC3", 34962, True)
    ta = fs._acc(g, chunks, UV, 5126, "VEC2", 34962)
    ia = fs._acc(g, chunks, F, 5125, "SCALAR", 34963)
    chunks.append((np.frombuffer(png, np.uint8), None))
    g["images"] = [{"bufferView": len(chunks) - 1, "mimeType": mime}]
    g["textures"] = [{"source": 0, **({"sampler": 0} if sampler else {})}]
    if sampler:
        g["samplers"] = [sampler]
    g["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
    g["meshes"].append({"primitives": [{"attributes": {"POSITION": pa, "TEXCOORD_0": ta}, "indices": ia,
                                        "material": 0}]})
    return fs._glb(g, chunks)


def png_red_island(n=32):
    """n x n RGB PNG: the lower-left quarter red (the island), the rest white (the gutter)."""
    px = bytearray(b"\xff\xff\xff" * n * n)
    for y in range(n // 2):
        for x in range(n // 2):
            px[(y * n + x) * 3:(y * n + x) * 3 + 3] = b"\xcc\x10\x10"
    return et.png_encode(n, n, 3, bytes(px))
