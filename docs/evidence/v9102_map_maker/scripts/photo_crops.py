"""The island photo at each tile, as built (top) and over the export's extent (bottom), with the OSM coast (yellow)
and the plate's bounding box (green). python3 -I photo_crops.py MAP_MAKER_DIR ISLAND_JSON NAIP_PNG ANCHORS OUT"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
from PIL import Image, ImageDraw
import island_texture as it
d = json.loads(Path(sys.argv[2]).read_text())
v = np.asarray(d["terrain"]["verts"]); xs, zs = v[:230, 0], v[::230, 2]; x0, x1, z0, z1 = xs[0], xs[-1], zs[0], zs[-1]
tex = np.asarray(Image.open(sys.argv[3]).convert("RGB")); H_, W_ = tex.shape[:2]
an = json.loads(Path(sys.argv[4]).read_text())["tiles"]
su, ou, sv, ov = it.uv_transform(it.ASKED_BOX, it.export_extent(it.ASKED_BOX, it.NAIP_SIZE))
def panel(t, fixed, half=700.0, size=420):
    ax, az = an[t]["anchor"]
    GX, GZ = np.meshgrid(np.linspace(ax - half, ax + half, size), np.linspace(az - half, az + half, size))
    u, w = (GX - x0) / (x1 - x0), (GZ - z0) / (z1 - z0)
    if fixed:
        u, w = su * u + ou, sv * w + ov
    im = Image.fromarray(tex[np.clip((w * H_).astype(int), 0, H_ - 1), np.clip((u * W_).astype(int), 0, W_ - 1)])
    dr = ImageDraw.Draw(im)
    C = lambda x, z: ((x - (ax - half)) / (2 * half) * size, (z - (az - half)) / (2 * half) * size)
    for ring in d["coast"]:
        q = [C(p[0], p[1]) for p in ring]; dr.line(q + [q[0]], fill=(255, 255, 0), width=1)
    f = an[t]["footprint_tile"]; dr.rectangle([C(f[0], f[1]), C(f[2], f[3])], outline=(0, 255, 0), width=1)
    dr.text((4, 4), "%s, %s" % (t, "export extent" if fixed else "as built"), fill=(255, 255, 255))
    return im
tiles = ["vsj", "santurce", "ponce", "mayaguez"]
sheet = Image.new("RGB", (420 * 4, 420 * 2))
for i, t in enumerate(tiles):
    sheet.paste(panel(t, False), (420 * i, 0)); sheet.paste(panel(t, True), (420 * i, 420))
sheet.save(sys.argv[5], quality=88); print(sheet.size)
