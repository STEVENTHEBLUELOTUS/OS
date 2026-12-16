"""Where does the dilated cap still bleed on BoomBox (CC0, see probe_real_cc0.py)? For mixed cells over 8 (dilated): island labels near the cell
(scipy connected components of the coverage mask, window = the cell grown by the 16-texel ring reach) and island
texels inside the cell.

  python3 -I docs/evidence/v99_council_handoff/probes/probe_real_residual.py DIR   (DIR/dl/BoomBox.glb, DIR/out/BoomBox_auto.glb)
"""
import io, json, sys
from pathlib import Path
E = Path(__file__).resolve().parents[4] / "edon_studio"   # the repo's edon_studio/
sys.path[:0] = [str(E), str(E / "acceptance")]
import numpy as np
from PIL import Image
from scipy import ndimage
import edon_gltf_fix as gf, edon_textures as tx
R = Path(sys.argv[1])
raw = (R / "dl/BoomBox.glb").read_bytes()
g, blob = gf.read_glb(raw)
users = tx._image_uses(g)
def imgs(b):
    gg, bb = gf.read_glb(b)
    out = []
    for im in gg["images"]:
        v = gg["bufferViews"][im["bufferView"]]; o = v.get("byteOffset", 0)
        out.append(np.asarray(Image.open(io.BytesIO(bytes(bb[o:o + v["byteLength"]]))).convert("RGB")).astype(float))
    return out
src, on = imgs(raw), imgs((R / "out/BoomBox_auto.glb").read_bytes())
res = {}
for i in (0, 1):
    A = src[i]; h, w = A.shape[:2]; k = 4
    (mask, keep), _ = tx._gutter_mask(g, blob, users[i], w, h)
    lab, n = ndimage.label(keep)
    isl = keep.astype(float)
    cell = isl.reshape(h // k, k, w // k, k).sum((1, 3))
    want = (A * isl[..., None]).reshape(h // k, k, w // k, k, -1).sum((1, 3)) / np.maximum(cell, 1)[..., None]
    dev = np.abs(on[i] - want).max(-1)
    mixed = (cell > 0) & (cell < 16)
    ys, xs = np.nonzero(mixed & (dev > 8))
    multi, few = 0, 0
    for y, x in zip(ys, xs):
        y0, x0 = max(0, y * k - 16), max(0, x * k - 16)
        win = lab[y0:y * k + k + 16, x0:x * k + k + 16]
        if len(np.unique(win[win > 0])) >= 2:
            multi += 1
        if cell[y, x] <= 4:
            few += 1
    res[i] = {"islands_in_image": int(n), "cells_over_8": int(len(ys)), "with_2plus_islands_within_16": multi,
              "with_at_most_4_island_texels": few}
print(json.dumps(res, indent=1))
