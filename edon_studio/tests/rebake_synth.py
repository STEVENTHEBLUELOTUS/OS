"""SYNTHETIC fixture for the V9.10 texture re-bake (tests/test_rebake_v910.py and the kit self-test's `rebake` check).

A leg of shorts: a cylinder (radius 0.1, height 1, Y up) whose 256 x 256 texture is skin below a white hem band
(heights 0.30-0.33), blue shorts above it with a white side stripe. SOURCE is dense (48 x 50 quads), its UVs follow
the surface exactly. TARGET is the decimated build: 12 x 4 quads on the same surface, and the ring at height 0.45
kept the UV of the hem's top edge (v 0.33) when the decimation collapsed it there, as a collapse can. Its 128 x 128
texture is the source's, box-filtered (a capped build). So the target shows white at heights 0.39-0.45, skin at
0.30-0.39 where the source has the hem and blue shorts, and no stripe below 0.45: the mechanism behind big3's white
wedges (a thin white feature stretched by decimated UVs), not big3's numbers. A flat normal map rides along: the
re-bake must leave it alone.
"""
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edon_gltf_fix as gf  # noqa: E402

R, TEX, TEX_T = 0.1, 256, 128
HEM = (0.30, 0.33)                       # heights (= v) of the white hem band
STRIPE = (0.45, 0.50)                    # u of the white side stripe, above the hem
SKIN, BLUE, WHITE = (200, 150, 120), (40, 60, 160), (250, 250, 250)
T_RINGS = (0.0, 0.2, 0.45, 0.7, 1.0)     # the target's ring heights
T_RING_V = (0.0, 0.2, 0.33, 0.7, 1.0)    # ... and the v they carry: the ring at 0.45 kept v 0.33


def texture(size=TEX):
    """(size, size, 3) uint8: row = v * size (glTF: v grows down the image), column = u * size."""
    c = (np.arange(size) + 0.5) / size
    v, u = np.meshgrid(c, c, indexing="ij")
    T = np.empty((size, size, 3), np.uint8)
    T[:] = SKIN
    T[v >= HEM[0]] = WHITE
    T[v >= HEM[1]] = BLUE
    T[(v >= HEM[1]) & (u >= STRIPE[0]) & (u < STRIPE[1])] = WHITE
    return T


def box(T, size):
    k = T.shape[0] // size
    return np.rint(T.reshape(size, k, size, k, 3).mean(axis=(1, 3))).astype(np.uint8)


def png(T) -> bytes:
    h, w, ch = T.shape
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[ch]
    raw = b"".join(b"\x00" + T[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def cylinder(segments, heights, vs=None):
    """Positions, UVs (u around, v = height unless vs gives each ring's v) and triangles; the seam column is
    duplicated (u 0 and 1)."""
    vs = heights if vs is None else vs
    P, UV = [], []
    for y, v in zip(heights, vs):
        for j in range(segments + 1):
            a = 2 * np.pi * j / segments
            P.append((R * np.cos(a), y, -R * np.sin(a)))       # counter-clockwise seen from +Y: faces point out
            UV.append((j / segments, v))
    F = []
    n = segments + 1
    for i in range(len(heights) - 1):
        for j in range(segments):
            a, b = i * n + j, i * n + j + 1
            c, d = a + n, b + n
            F += [(a, b, d), (a, d, c)]
    return np.array(P, np.float32), np.array(UV, np.float32), np.array(F, np.uint32)


def glb(P, UV, F, images, translation=None) -> bytes:
    """images: [(slot, (h, w, ch) uint8)], slot in base | mr | normal."""
    blob = bytearray()
    views = []
    for data, target in ((P.tobytes(), 34962), (UV.tobytes(), 34962), (F.tobytes(), 34963)):
        blob += b"\x00" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob += data
    mat = {"pbrMetallicRoughness": {}}
    for i, (slot, T) in enumerate(images):
        data = png(T)
        blob += b"\x00" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data
        ref = {"index": i}
        if slot == "base":
            mat["pbrMetallicRoughness"]["baseColorTexture"] = ref
        elif slot == "mr":
            mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = ref
        else:
            mat["normalTexture"] = ref
    blob += b"\x00" * (-len(blob) % 4)
    node = {"mesh": 0} | ({"translation": list(translation)} if translation else {})
    gltf = {
        "asset": {"version": "2.0", "generator": "edon test"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [node],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
        "materials": [mat],
        "textures": [{"source": i, "sampler": 0} for i in range(len(images))],
        "samplers": [{"magFilter": 9728, "minFilter": 9984}],
        "images": [{"bufferView": 3 + i, "mimeType": "image/png"} for i in range(len(images))],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
             "min": P.min(0).tolist(), "max": P.max(0).tolist()},
            {"bufferView": 1, "componentType": 5126, "count": len(UV), "type": "VEC2"},
            {"bufferView": 2, "componentType": 5125, "count": F.size, "type": "SCALAR"}],
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    return gf.write_glb(gltf, bytes(blob))


def source() -> bytes:
    P, UV, F = cylinder(48, np.linspace(0.0, 1.0, 51))
    return glb(P, UV, F, [("base", texture())])


def target(shift=(0.0, 0.0, 0.0), translation=None) -> bytes:
    """The decimated build. shift moves its vertices (another frame); translation puts them under a node transform
    (the vertices are moved back by it, so the world positions stay)."""
    P, UV, F = cylinder(12, T_RINGS, T_RING_V)
    P = P + np.array(shift, np.float32)
    if translation:
        P = P - np.array(translation, np.float32)
    flat = np.empty((64, 64, 3), np.uint8)
    flat[:] = (128, 128, 255)
    return glb(P, UV, F, [("base", box(texture(), TEX_T)), ("normal", flat)], translation=translation)
