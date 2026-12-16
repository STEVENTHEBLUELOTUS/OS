"""SYNTHETIC fixture for V9.9 gutter dilation (tests/test_gutter_v99.py and the kit self-test's `gutter` check).

A 256 x 256 white atlas with two light islands (a light blue and a skin tone, the colours that turn near-white
first), each 24 x 24 texels, starting on the last texel of an 8 x 8 cap cell; one quad per texel. Capped to 32 (ratio
8), the plain box filter mixes each island's left and top border texels with the white gutter, and white_tris counts
the triangles along them; gutter dilation fills the gutter from the islands first, and none are left. It reproduces
the mechanism behind big3's white triangles, not big3's numbers.
"""
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edon_gltf_fix as gf  # noqa: E402

SIZE, CAP = 256, 32                                   # ratio 8: every output texel is an 8 x 8 source cell
ISLANDS = [((23, 39), 24, (120, 160, 200)),           # (x0, y0), side, colour: x0 and y0 = 8k + 7
           ((135, 151), 24, (210, 170, 140))]


def _png(w, h, channels, pixels: bytes) -> bytes:
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    raw = b"".join(b"\x00" + pixels[y * w * channels:(y + 1) * w * channels] for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def atlas(channels=3, gutter=255):
    T = np.full((SIZE, SIZE, channels), gutter, np.uint8)
    for (x0, y0), n, col in ISLANDS:
        T[y0:y0 + n, x0:x0 + n, :3] = col
        if channels == 4:
            T[y0:y0 + n, x0:x0 + n, 3] = 255
    return T


def island_mesh(uv_offset=(0.0, 0.0)):
    """One quad per island texel, UVs on texel corners (glTF: v down the image)."""
    P, UV, F = [], [], []
    for (x0, y0), n, _ in ISLANDS:
        base = len(P)
        for j in range(n + 1):
            for i in range(n + 1):
                P.append((x0 + i, -(y0 + j), 0.0))
                UV.append(((x0 + i) / SIZE + uv_offset[0], (y0 + j) / SIZE + uv_offset[1]))
        for j in range(n):
            for i in range(n):
                a = base + j * (n + 1) + i
                F += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    return np.array(P, np.float32) / SIZE, np.array(UV, np.float32), np.array(F, np.uint32)


def glb(T=None, uv_offset=(0.0, 0.0), tex_ext=None, used=True) -> bytes:
    """The fixture GLB. uv_offset moves the UVs (1.0: outside 0-1), tex_ext puts extensions on the texture info
    (KHR_texture_transform), used=False leaves the image unsampled: the three cases gutter dilation must skip."""
    T = atlas() if T is None else T
    P, UV, F = island_mesh(uv_offset)
    img = _png(T.shape[1], T.shape[0], T.shape[2], T.tobytes())
    blob = bytearray()
    views = []
    for arr, target in ((P, 34962), (UV, 34962), (F, 34963), (None, None)):
        data = img if arr is None else arr.tobytes()
        blob += b"\x00" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)} |
                     ({"target": target} if target else {}))
        blob += data
    blob += b"\x00" * (-len(blob) % 4)
    tinfo = {"index": 0} | ({"extensions": tex_ext} if tex_ext else {})
    gltf = {
        "asset": {"version": "2.0", "generator": "edon test"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2,
                                    "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": ({"baseColorTexture": tinfo} if used else {})}],
        "textures": [{"source": 0, "sampler": 0}],
        "samplers": [{"magFilter": 9728, "minFilter": 9984}],
        "images": [{"bufferView": 3, "mimeType": "image/png"}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
             "min": P.min(0).tolist(), "max": P.max(0).tolist()},
            {"bufferView": 1, "componentType": 5126, "count": len(UV), "type": "VEC2"},
            {"bufferView": 2, "componentType": 5125, "count": F.size, "type": "SCALAR"}],
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    if tex_ext:
        gltf["extensionsUsed"] = sorted(tex_ext)
    return gf.write_glb(gltf, bytes(blob))


def image0(raw: bytes):
    """The first image of a GLB as an (h, w, channels) uint8 array."""
    import edon_textures as tx
    g, blob = gf.read_glb(raw)
    v = g["bufferViews"][g["images"][0]["bufferView"]]
    w, h, ch, px = tx.png_decode(bytes(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]))
    return np.frombuffer(px, np.uint8).reshape(h, w, ch)
