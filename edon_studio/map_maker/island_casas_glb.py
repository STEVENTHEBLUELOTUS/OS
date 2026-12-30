#!/usr/bin/env python3
"""A piece of a baked city as a GLB (V9.14, island loop 4): to look at it outside the game, in Blender or any viewer, and
to put it before a validator that knows nothing of the game.

  python3 map_maker/island_casas_glb.py TER TILE OUT.glb --box X0,Z0,X1,Z1 [--px 256]

TER is a terrain folder with isla_casas_<tile>.json, .bin and _plan.json and isla_casas_tiles.*. The box is in the island's
metres (x east, -z north): every house whose middle lies in it is written, whole, with what hangs on it and the lamps that
stand nearest to it (up to 3 m away); without a box the whole city. A triangle is written as the game draws it: place, normal,
picture; the two paints go into the pictures, a face's own light into COLOR_0. The origin is the box's middle at the height of
the city's ground.
Not in the file, because the game makes them when it runs: the sun and its shadows, the ground, the letters of the signs,
plants. Exit 0; 2 when asked wrongly or nothing lies in the box."""
import argparse
import json
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from edon_gltf_fix import write_glb  # noqa: E402
from edon_textures import png_encode  # noqa: E402


def _linear(v):
    v = np.asarray(v, float) / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _display(v):
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055) * 255.0


def _away(p, poly):
    """How far points are from a footprint; 0 inside it."""
    a = np.asarray(poly, float)
    b = np.roll(a, -1, 0)
    d = b - a
    t = np.clip(((p[:, None] - a) * d).sum(2) / np.maximum((d * d).sum(1), 1e-12), 0.0, 1.0)
    far = np.linalg.norm(p[:, None] - (a + t[..., None] * d), axis=2).min(1)
    x, z = p[:, :1], p[:, 1:]
    up = (a[:, 1] > z) != (b[:, 1] > z)
    with np.errstate(divide="ignore", invalid="ignore"):
        hit = up & (x < (b[:, 0] - a[:, 0]) * (z - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0])
    return np.where(hit.sum(1) % 2 == 1, 0.0, far)


def _street(plan, P):
    """Which lamp or monument of the street each triangle is part of (-1: none). They are listed by their posts: what is within a
    lamp's reach of one, on no house and in none of the pieces listed for the houses, is the lamp's."""
    m, who = P.mean(1)[:, [0, 2]], np.full(len(P), -1)
    for k, s in enumerate(plan.get("street", ())):
        q = np.array(s["q"], float)
        who[np.linalg.norm(m - q.mean(0), axis=1) < (1.4 if s["kind"] == "lamp" else np.linalg.norm(q - q.mean(0), axis=1).max() + 0.1)] = k
    at = np.nonzero(who >= 0)[0]
    if len(at):
        for b in plan["buildings"]:
            h = np.array(b["poly"], float)
            x = at[((m[at] > h.min(0) - 0.1) & (m[at] < h.max(0) + 0.1)).all(1)]
            who[x[_away(m[x], h) < 0.03]] = -1
        for r in plan["relief"]:
            q = np.array(r["q"], float)
            x = at[((m[at] > q.min(0) - 0.05) & (m[at] < q.max(0) + 0.05)).all(1)]
            if len(x):
                c = P[x].reshape(-1, 3)
                on = (_away(c[:, [0, 2]], q) < 0.03) & (c[:, 1] > r["y"][0] - 0.03) & (c[:, 1] < r["y"][1] + 0.03)
                who[x[on.reshape(-1, 3).all(1)]] = -1
    return who


def triangles(ter: Path, tile: str, box=None):
    """What the game draws of a city (or of a box of it): for each triangle its three corners (local metres), the pictures'
    places, its normal, its layer, two paints and light, and whether it is cut out (railings)."""
    head = json.loads((ter / f"isla_casas_{tile}.json").read_text())
    blob = (ter / f"isla_casas_{tile}.bin").read_bytes()
    P, U, W, C = [], [], [], []
    for part in ("far", "near", "cut"):
        for off, size, _, nv, ni in head["parts"][part].values():
            raw = zlib.decompress(blob[off:off + size])
            v, u, w = (np.frombuffer(raw, "<f4", nv * n, o).reshape(-1, n) for n, o in ((3, 0), (2, nv * 12), (2, nv * 20)))
            t = np.frombuffer(raw, "<u4", ni, nv * 28).reshape(-1, 3).astype(int)
            P.append(v[t]), U.append(u[t]), W.append(w[t[:, 0]]), C.append(np.full(len(t), part == "cut"))
    P, U, W, C = np.concatenate(P).astype(float), np.concatenate(U).astype(float), np.concatenate(W).astype(np.int64), np.concatenate(C)
    n = np.stack([W[:, 0] % 256, W[:, 0] // 256 % 256, W[:, 0] // 65536], 1) - 128.0
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]
    if box is not None:
        ox, _, oz = head["origin"]
        lo, hi = np.array([box[0] - ox, box[1] - oz]), np.array([box[2] - ox, box[3] - oz])
        plan = json.loads((ter / f"isla_casas_{tile}_plan.json").read_text())
        houses = [np.array(b["poly"], float) for b in plan["buildings"]]
        mine = np.array([((h.min(0) + h.max(0)) / 2 >= lo).all() and ((h.min(0) + h.max(0)) / 2 < hi).all() for h in houses])
        keep = np.zeros(len(P), bool)
        if mine.any():
            lo, hi = np.min([h.min(0) for h, w in zip(houses, mine) if w], 0) - 4.5, np.max([h.max(0) for h, w in zip(houses, mine) if w], 0) + 4.5
            # a piece belongs to one house, the nearest to what is right behind its face: on the line two houses share, a wall is
            # the house's it looks away from
            m = P.mean(1)[:, [0, 2]] - 0.03 * n[:, [0, 2]]
            near = np.nonzero(((m >= lo) & (m <= hi)).all(1))[0]
            some = [k for k, h in enumerate(houses) if (h.max(0) > lo - 3.0).all() and (h.min(0) < hi + 3.0).all()]
            lamp = _street(plan, P[near])                                    # a lamp by its post, so that it comes whole or not at all
            post = np.array([np.mean(s["q"], 0) for s in plan.get("street", ())]).reshape(-1, 2)
            m[near[lamp >= 0]] = post[lamp[lamp >= 0]]
            far, whose = np.full(len(near), np.inf), np.zeros(len(near), int)
            for k in some:
                d = _away(m[near], houses[k])
                whose, far = np.where(d < far, k, whose), np.minimum(d, far)
            keep[near] = mine[whose] & (far < 3.0)
        P, U, W, C, n = P[keep], U[keep], W[keep], C[keep], n[keep]
    look = np.stack([W[:, 1] % 32, W[:, 1] // 32 % 64, W[:, 1] // 2048 % 64], 1)
    return head, P, U, n, look, W[:, 1] // 131072, C


def export(ter: Path, tile: str, out: Path, box=None, px: int = 256) -> dict:
    head, P, U, N, look, light, cut = triangles(ter, tile, box)
    if not len(P):
        raise ValueError("no house of the city lies in the box")
    tiles = json.loads((ter / "isla_casas_tiles.json").read_text())
    size, names = tiles["size"], tiles["names"]
    rgba = np.fromfile(ter / "isla_casas_tiles.rgba8", np.uint8).reshape(-1, size, size, 4)
    mask = np.fromfile(ter / "isla_casas_mask.rg8", np.uint8).reshape(-1, size, size, 2) / 255.0
    used = mask.reshape(len(mask), -1, 2).max(1) > 0.0                         # which paints a picture takes at all
    look = np.where(np.c_[np.ones(len(look), bool), used[look[:, 0]]], look, -1)
    lo, hi = P.reshape(-1, 3).min(0), P.reshape(-1, 3).max(0)
    mid = np.array([(lo[0] + hi[0]) / 2, head["plate_y"], (lo[2] + hi[2]) / 2])
    if box is not None:
        mid[0], mid[2] = (box[0] + box[2]) / 2 - head["origin"][0], (box[1] + box[3]) / 2 - head["origin"][2]
    paint, blob = head["paint"], bytearray()
    g = {"asset": {"version": "2.0", "generator": "Edon island_casas_glb.py", "copyright": "; ".join(head.get("credits", []))},
         "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": f"casas_{tile}", "mesh": 0, "extras": {"origin_on_the_island": [round(float(a + b), 4) for a, b in zip(mid, head["origin"])]}}],
         "meshes": [{"name": f"casas_{tile}", "primitives": []}], "materials": [], "textures": [], "images": [],
         "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}], "accessors": [], "bufferViews": []}

    def view(data, target=None):
        blob.extend(b"\0" * (-len(blob) % 4))
        g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), **({"target": target} if target else {})})
        blob.extend(data)
        return len(g["bufferViews"]) - 1

    def accessor(a, kind, ctype, target=34962, **k):
        g["accessors"].append({"bufferView": view(a.tobytes(), target), "componentType": ctype, "count": len(a), "type": kind, **k})
        return len(g["accessors"]) - 1

    for key in np.unique(np.c_[look, cut], axis=0):
        layer, wall, trim, holes = (int(v) for v in key)
        at = (look == key[:3]).all(1) & (cut == bool(holes))
        m = mask[layer]
        rgb = _linear(rgba[layer, :, :, :3]) * (1.0 - m.sum(2)[..., None] + sum(
            m[..., k, None] * (_linear(paint[c]) if c >= 0 else 0.0) for k, c in enumerate((wall, trim))))
        pic = np.dstack([np.rint(_display(rgb)), rgba[layer, :, :, 3]]).astype(np.uint8) if holes else np.rint(_display(rgb)).astype(np.uint8)
        q = size // px
        if q > 1:
            pic = pic.reshape(px, q, px, q, -1).mean((1, 3)).round().astype(np.uint8)
        name = "__".join([names[layer]] + [head["paint_names"][c] for c in (wall, trim) if c >= 0])
        g["images"].append({"name": name, "mimeType": "image/png", "bufferView": view(png_encode(px, px, pic.shape[2], pic.tobytes()))})
        g["textures"].append({"sampler": 0, "source": len(g["images"]) - 1})
        g["materials"].append({"name": name, "pbrMetallicRoughness": {"baseColorTexture": {"index": len(g["textures"]) - 1}, "metallicFactor": 0.0, "roughnessFactor": 0.9},
                               **({"alphaMode": "MASK", "alphaCutoff": 0.5, "doubleSided": True} if holes else {})})
        # the game's front is clockwise, a GLB's the other way about: the last two corners change places
        rows = np.c_[(P[at] - mid)[:, [0, 2, 1]].reshape(-1, 3), np.repeat(N[at], 3, 0), U[at][:, [0, 2, 1]].reshape(-1, 2), np.repeat(light[at], 3)].astype("<f4")
        rows, index = np.unique(rows, axis=0, return_inverse=True)
        col = np.rint(np.repeat(rows[:, 8:9] / 127.0 * 65535.0, 4, 1)).astype("<u2")
        col[:, 3] = 65535
        small = len(rows) < 65536
        g["meshes"][0]["primitives"].append({
            "attributes": {"POSITION": accessor(rows[:, :3], "VEC3", 5126, min=rows[:, :3].min(0).tolist(), max=rows[:, :3].max(0).tolist()),
                           "NORMAL": accessor(rows[:, 3:6], "VEC3", 5126), "TEXCOORD_0": accessor(rows[:, 6:8], "VEC2", 5126),
                           "COLOR_0": accessor(col, "VEC4", 5123, normalized=True)},
            "indices": accessor(index.reshape(-1).astype("<u2" if small else "<u4"), "SCALAR", 5123 if small else 5125, 34963),
            "material": len(g["materials"]) - 1})
    blob.extend(b"\0" * (-len(blob) % 4))
    g["buffers"] = [{"byteLength": len(blob)}]
    out.write_bytes(write_glb(g, bytes(blob)))
    return {"triangles": int(len(P)), "materials": len(g["materials"]), "bytes": out.stat().st_size,
            "size_m": [round(float(v), 3) for v in hi - lo], "origin_on_the_island": g["nodes"][0]["extras"]["origin_on_the_island"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ter", type=Path)
    ap.add_argument("tile")
    ap.add_argument("out", type=Path)
    ap.add_argument("--box", default="", metavar="X0,Z0,X1,Z1", help="on the island, in metres")
    ap.add_argument("--px", type=int, default=256, choices=(64, 128, 256))
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--box" in argv[:-1]:                                      # the west of the island is below zero: a number, not an option
        i = argv.index("--box")
        argv[i:i + 2] = [f"--box={argv[i + 1]}"]
    a = ap.parse_args(argv)
    try:
        box = [float(v) for v in a.box.split(",")] if a.box else None
        if box is not None and len(box) != 4:
            raise ValueError("--box takes four numbers")
        print("ISLAND_CASAS_GLB", json.dumps(export(a.ter, a.tile, a.out, box, a.px)))
    except (ValueError, OSError) as e:
        print("ISLAND_CASAS_GLB", e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
