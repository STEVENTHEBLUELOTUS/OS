"""Rim lightening after a cap: for every output texel that holds island texels, the colour distance from the
island's own colour (0-255 per channel, max over channels). SYNTHETIC atlases from probe_gutter.py."""
import json, sys
from pathlib import Path
E = Path(__file__).resolve().parents[4] / "edon_studio"   # the repo's edon_studio/
sys.path[:0] = [str(E), str(E / "tests")]
import numpy as np
import gutter_synth as T
d = Path(sys.argv[1])
res = {}
for name, size, out in (("fixture", 256, 32), ("atlas2048", 2048, 512)):
    r = {}
    for mode in ("off", "auto"):
        small = T.image0((d / f"{name}_{mode}.glb").read_bytes()).astype(int)[..., :3]
        r[mode] = small
    # island colour per output texel: the source texels of that cell that are island (not white) -> their colour
    src = T.image0((d / f"{name}_off.glb").read_bytes())  # capped; we need the source: rebuild from the GLB input
    res[name] = r
# source atlases
import importlib
src_fix = T.atlas()
rng = np.random.default_rng(42)
S = 2048
Tx = np.full((S, S, 3), 255, np.uint8)
for i in range(12):
    w_, h_ = rng.integers(150, 300, 2)
    x0, y0 = (i % 4) * 500 + 37 + rng.integers(0, 50), (i // 4) * 650 + 41 + rng.integers(0, 50)
    Tx[y0:y0 + h_, x0:x0 + w_] = rng.integers(110, 215, 3)
out = {}
for name, src, k in (("fixture", src_fix, 8), ("atlas2048", Tx, 4)):
    isl = (src[..., :3] != 255).any(-1)
    H, W = isl.shape
    cells = isl.reshape(H // k, k, W // k, k).any(axis=(1, 3))
    col = np.where(isl[..., None], src[..., :3].astype(float), np.nan)
    # island colour of a cell: the mean of its island texels (each island is one flat colour)
    cc = np.nanmean(col.reshape(H // k, k, W // k, k, 3), axis=(1, 3))
    o = {}
    for mode in ("off", "auto"):
        dev = np.abs(res[name][mode] - cc)[cells].max(axis=-1)
        o[mode] = {"island_cells": int(cells.sum()), "max_dev": int(np.nanmax(dev)),
                   "cells_dev_over_8": int((dev > 8).sum()), "mean_dev": round(float(np.nanmean(dev)), 2)}
    out[name] = o
print(json.dumps(out, indent=1))
