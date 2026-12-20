"""The whole island: dry land drawn with a water colour, as built (left) and re-registered (right). python3 -I
photo_vs_coast.py MAP_MAKER_DIR ISLAND_JSON NAIP_PNG OUT.png  (red = dry land drawn as water; blue = the island's
water; tan = dry land drawn as land; one sample per 2 x 2 texels)"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
from PIL import Image, ImageDraw
import island_texture as it
import island_water as iw
W = iw.IslandWater(json.loads(Path(sys.argv[2]).read_text()))
tex = np.asarray(Image.open(sys.argv[3]).convert("RGB")).astype(np.int32); H_, W_ = tex.shape[:2]
fill = (tex[..., 0] == it.NODATA_FILL[0]) & (tex[..., 1] == it.NODATA_FILL[1]) & (tex[..., 2] == it.NODATA_FILL[2])
water = ((tex[..., 2] > tex[..., 0] + 60) & (tex[..., 2] > tex[..., 1] + 30)) | fill
su, ou, sv, ov = it.uv_transform(it.ASKED_BOX, it.export_extent(it.ASKED_BOX, it.NAIP_SIZE))
x0, x1, z0, z1 = W.xs[0], W.xs[-1], W.zs[0], W.zs[-1]
N, M = W_ // 2, H_ // 2
u = (np.arange(N) + 0.5) / N; v = (np.arange(M) + 0.5) / M
U, V = np.meshgrid(u, v)
X, Z = (x0 + U * (x1 - x0)).ravel(), (z0 + V * (z1 - z0)).ravel()
dry = np.concatenate([W.mask(X[i:i + 8192], Z[i:i + 8192]) for i in range(0, X.size, 8192)]).reshape(M, N) == 0
panels = []
for fixed in (False, True):
    uu, vv = (su * U + ou, sv * V + ov) if fixed else (U, V)
    wt = water[np.clip((vv * H_).astype(int), 0, H_ - 1), np.clip((uu * W_).astype(int), 0, W_ - 1)]
    img = np.zeros((M, N, 3), np.uint8)
    img[~dry] = (40, 80, 160); img[dry & ~wt] = (176, 160, 120); img[dry & wt] = (230, 40, 40)
    im = Image.fromarray(img); d = ImageDraw.Draw(im)
    d.text((8, 6), ("re-registered: %d" if fixed else "as built: %d") % int((dry & wt).sum()) + " dry samples drawn as water", fill=(255, 255, 255))
    panels.append(im)
out = Image.new("RGB", (2 * N + 8, M), (0, 0, 0)); out.paste(panels[0], (0, 0)); out.paste(panels[1], (N + 8, 0))
out.save(sys.argv[4]); print(out.size)
