"""Gutter dilation and texture_swap on two REAL public models: Khronos glTF-Sample-Assets BoomBox and Avocado,
both CC0 1.0 ("Microsoft for Everything"). They are not Meshy files and not Edon characters, and they are not
committed: the probe reads them from DL_DIR and records their SHA-256.

  python3 -I docs/evidence/v99_council_handoff/probes/probe_real_cc0.py DL_DIR OUT_DIR > real_cc0_models.json

Per model:
- The 2048 -> 512 cap, plain (--gutter off) and dilated (auto), with Pillow when installed, as the command line does.
- Near-white triangles (white_tris).
- Per image:
  - the gutter row;
  - border bleed: for every output texel whose 4 x 4 source cell holds both island and gutter texels, the
    distance (max over channels, 0-255) between the output and the mean of the cell's island texels, which is what
    the triangles there should sample. It works whatever colour the gutter is;
  - inner cells: output texels whose whole cell is island, which must come out the same in both modes.
- The swap: texture_swap.py puts the full-resolution images back on the dilated build. Images by material slot,
  bytes equal to the source's, every other view byte-identical.
"""
import hashlib
import io
import json
import sys
import time
from pathlib import Path

E = Path(__file__).resolve().parents[4] / "edon_studio"   # the repo's edon_studio/
sys.path[:0] = [str(E), str(E / "acceptance")]
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402
import edon_textures as tx  # noqa: E402
import texture_swap as ts  # noqa: E402
import white_tris as wt  # noqa: E402

CAP = 512


def images(raw):
    g, blob = gf.read_glb(raw)
    out = []
    for im in g.get("images", []):
        v = g["bufferViews"][im["bufferView"]]
        o = v.get("byteOffset", 0)
        out.append(bytes(blob[o:o + v["byteLength"]]))
    return out


def arr(data):
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA" if b"tRNS" in data[:4096] else "RGB")).astype(float)


dl, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
res = {"cap": CAP, "pillow": tx._pillow() is not None, "models": {}}
for f in sorted(dl.glob("*.glb")):
    raw = f.read_bytes()
    m = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "license": "CC0 1.0",
         "source": "github.com/KhronosGroup/glTF-Sample-Assets Models/%s/glTF-Binary" % f.stem}
    capped, reps = {}, {}
    for mode in ("off", "auto"):
        t0 = time.time()
        capped[mode], reps[mode] = tx.downscale_glb_textures(raw, CAP, gutter=mode)
        m[f"seconds_{mode}"] = round(time.time() - t0, 2)
        (out_dir / f"{f.stem}_{mode}.glb").write_bytes(capped[mode])
    m["white_triangles"] = {k: wt.white_triangles(v)["white_triangles"] for k, v in
                            (("source", raw), ("off", capped["off"]), ("auto", capped["auto"]))}
    g, blob = gf.read_glb(raw)
    users = tx._image_uses(g)
    src, off, on = images(raw), images(capped["off"]), images(capped["auto"])
    rows = []
    for i, d in enumerate(src):
        A = arr(d)
        h, w = A.shape[:2]
        k = w // CAP
        row = {"image": i, "size": [w, h], "gutter": reps["auto"]["images"][i].get("gutter")}
        masks, why = tx._gutter_mask(g, blob, users.get(i), w, h)
        if masks is None:
            row["bleed"] = f"not measured: {why}"
            rows.append(row)
            continue
        isl = masks[1].astype(float)                                   # kept texels: under a triangle
        cell = isl.reshape(h // k, k, w // k, k).sum((1, 3))
        csum = (A * isl[..., None]).reshape(h // k, k, w // k, k, -1).sum((1, 3))
        want = csum / np.maximum(cell, 1)[..., None]
        mixed = (cell > 0) & (cell < k * k)
        inner = cell == k * k
        o_off, o_on = arr(off[i])[..., :A.shape[2]], arr(on[i])[..., :A.shape[2]]
        bleed = {}
        for mode, o in (("off", o_off), ("auto", o_on)):
            dev = np.abs(o - want).max(-1)[mixed]
            bleed[mode] = {"mixed_cells": int(mixed.sum()), "max": int(np.rint(dev.max())),
                           "mean": round(float(dev.mean()), 2), "over_8": int((dev > 8).sum()),
                           "over_32": int((dev > 32).sum())}
        row["bleed"] = bleed
        row["inner_cells"] = int(inner.sum())
        row["inner_cells_equal_off_vs_auto"] = int((np.abs(o_off - o_on).max(-1)[inner] == 0).sum())
        rows.append(row)
    m["images"] = rows
    sw, srep = ts.swap(raw, capped["auto"])
    m["texture_swap"] = {"pairs": [(p["target_image"], p["donor_image"], p["paired_by"]) for p in srep["pairs"]],
                         "images_equal_source": [a == b for a, b in zip(images(sw), src)],
                         "other_views_byte_identical": srep["other_views_byte_identical"],
                         "unpaired": srep["unpaired_target_images"]}
    (out_dir / f"{f.stem}_swapped_back.glb").write_bytes(sw)
    res["models"][f.stem] = m
print(json.dumps(res, indent=1))
