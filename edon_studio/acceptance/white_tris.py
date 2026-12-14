"""Count the triangles of a textured GLB that show near-white texels (V9.6, Lane 2: big3's white triangles).

python3 -I acceptance/white_tris.py MODEL.glb [--json OUT.json] [--white 0.9] [--share 0.5]

Every triangle of every textured primitive is sampled at 10 interior points of its UV footprint, nearest texel
(the shipped samplers are NEAREST), in its base-colour texture. A triangle is white when at least --share of its samples
are near-white (R, G and B all >= --white of full scale, after the base-colour factor). Each white triangle is classed
"seam" (a corner is a UV seam vertex: the same position appears with another UV) or "interior". Texels no triangle
covers are the gutter; their mean colour is reported, since a light gutter bleeds into island borders when a texture
is shrunk (2048 -> 512 box filter) and in mipmaps.

How to use it on big3 (no rendering needed): run it on the 4,300 build and on the full-resolution master. Many more
white triangles at 4,300, mostly "seam", is the defect. Then put the master's texture on the 4,300 mesh (or the
512 texture on the master) and run it again: that tells the mesh (decimation) from the texture cap. PNG is decoded by
edon_textures; JPEG needs Pillow, and without it the texture's counts are None, never 0.
"""
import io
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_textures as et  # noqa: E402
import edon_uv_cover as uc  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

REPEAT, CLAMP, MIRROR = 10497, 33071, 33648


def decode_image(raw):
    """(H, W, 4) float array in [0, 1], or None when it cannot be decoded here."""
    if raw[:8] == et.PNG_SIG:
        w, h, c, px = et.png_decode(raw)
        a = np.frombuffer(bytes(px), np.uint8).reshape(h, w, c).astype(float) / 255.0
        if c in (1, 2):
            a = np.concatenate([np.repeat(a[..., :1], 3, axis=2), a[..., 1:] if c == 2 else np.ones((h, w, 1))], axis=2)
        elif c == 3:
            a = np.concatenate([a, np.ones((h, w, 1))], axis=2)
        return a
    Image = et._pillow()
    if Image is None:
        return None
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    return np.asarray(im, dtype=float) / 255.0


def _wrap(t, mode):
    if mode == CLAMP:
        return np.clip(t, 0.0, 1.0 - 1e-9)
    if mode == MIRROR:
        m = np.mod(t, 2.0)
        return np.where(m > 1.0, 2.0 - m, m).clip(0.0, 1.0 - 1e-9)
    return np.mod(t, 1.0)


def seam_vertices(P, UV):
    """Vertex indices whose position also appears with a different UV (glTF splits vertices at UV seams)."""
    _, pid = np.unique(np.round(P, 6), axis=0, return_inverse=True)
    pid = pid.ravel()
    _, uid = np.unique(np.round(UV, 6), axis=0, return_inverse=True)
    pairs = np.unique(np.c_[pid, uid.ravel()], axis=0)
    multi = np.bincount(pairs[:, 0], minlength=pid.max() + 1) > 1
    return multi[pid]


def white_triangles(raw, white=0.9, share=0.5):
    g, blob = read_glb(raw)
    out = {"white_threshold": white, "share": share, "primitives": [], "triangles": 0, "white_triangles": 0,
           "white_on_seams": 0, "unmeasured_primitives": 0}
    for mi, mesh in enumerate(g.get("meshes", [])):
        for pi, prim in enumerate(mesh.get("primitives", [])):
            rec = {"mesh": mi, "primitive": pi}
            mat = g.get("materials", [])[prim["material"]] if "material" in prim else {}
            pbr = mat.get("pbrMetallicRoughness", {})
            tex = pbr.get("baseColorTexture")
            attrs = prim.get("attributes", {})
            if tex is None or prim.get("mode", 4) != 4 or f"TEXCOORD_{tex.get('texCoord', 0)}" not in attrs:
                rec["note"] = "no base-colour texture on triangles"
                out["primitives"].append(rec)
                continue
            texture = g["textures"][tex["index"]]
            img = g["images"][texture["source"]] if "source" in texture else None
            samp = g.get("samplers", [])[texture["sampler"]] if "sampler" in texture else {}
            if img is None or "bufferView" not in img:
                rec["note"] = "texture is not embedded"
                out["unmeasured_primitives"] += 1
                out["primitives"].append(rec)
                continue
            bv = g["bufferViews"][img["bufferView"]]
            data = bytes(blob[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]])
            T = decode_image(data)
            P = accessor(g, blob, attrs["POSITION"])
            UV = accessor(g, blob, attrs[f"TEXCOORD_{tex.get('texCoord', 0)}"])
            F = (accessor(g, blob, prim["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in prim
                 else np.arange(len(P)).reshape(-1, 3))
            rec.update({"triangles": int(len(F)), "texture": [None if T is None else int(T.shape[1]),
                                                              None if T is None else int(T.shape[0])],
                        "mime": img.get("mimeType"), "extensions": sorted(tex.get("extensions", {}))})
            out["triangles"] += int(len(F))
            if T is None:
                rec.update({"white_triangles": None, "note": "JPEG/other texture and no Pillow: not measured"})
                out["unmeasured_primitives"] += 1
                out["primitives"].append(rec)
                continue
            fac = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]), float)
            H, W = T.shape[:2]
            B = uc._bary(6)
            S = np.einsum("pk,nkd->npd", B, UV[F])
            u = _wrap(S[..., 0], samp.get("wrapS", REPEAT))
            v = _wrap(S[..., 1], samp.get("wrapT", REPEAT))
            col = T[(v * H).astype(int), (u * W).astype(int)][..., :3] * fac[:3]
            is_white = (col >= white).all(axis=-1).mean(axis=1) >= share
            on_seam = seam_vertices(P, UV)[F].any(axis=1)
            rec.update({"white_triangles": int(is_white.sum()), "white_on_seams": int((is_white & on_seam).sum()),
                        "seam_triangles": int(on_seam.sum())})
            if H == W:
                cover = uc.coverage_mask(np.c_[_wrap(UV[:, 0], CLAMP), _wrap(UV[:, 1], CLAMP)], F, res=W, grow=0)
                gut = T[~cover][..., :3]
                rec["gutter_share"] = round(float(1 - cover.mean()), 4)
                rec["gutter_mean_rgb"] = [round(float(c), 3) for c in gut.mean(axis=0)] if len(gut) else None
            out["white_triangles"] += rec["white_triangles"]
            out["white_on_seams"] += rec["white_on_seams"]
            out["primitives"].append(rec)
    return out


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0].startswith("-"):
        print(__doc__)
        return 2
    white = float(a[a.index("--white") + 1]) if "--white" in a else 0.9
    share = float(a[a.index("--share") + 1]) if "--share" in a else 0.5
    rep = white_triangles(Path(a[0]).read_bytes(), white, share)
    rep["file"] = Path(a[0]).name
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    print(f"WHITE_TRIS {rep['file']}: {rep['white_triangles']} of {rep['triangles']} triangles near-white "
          f"({rep['white_on_seams']} on UV seams); unmeasured primitives {rep['unmeasured_primitives']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
