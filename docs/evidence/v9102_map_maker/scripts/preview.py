# plates V9.10.1 vs V9.10.2 (street) from the anchors' f grids, with buildings and street vertices; scratch tool
import json, sys
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, "/home/user/steventhebluelotus/os/edon_studio/map_maker")
import plate_trim as pt
old = json.load(open(sys.argv[1])); new = json.load(open(sys.argv[2])); scan_dir = sys.argv[3]; dump = sys.argv[4]; out = sys.argv[5]
tiles = ["vsj", "santurce", "ponce", "mayaguez"]
W = 900
panels = []
for t in tiles:
    po, pn = old["tiles"][t]["plate"], new["tiles"][t]["plate"]
    scan = json.load(open(f"{scan_dir}/{t}_scan.json"))
    st = pt.load_street(dump, t, 2.5)
    def grid(p):
        g = p["ground"]; n = p["n"]; m = p["m"]
        xs = -g[0] / 2 + (np.arange(p["nx"]) - m[0]) * (g[0] / n[0]); zs = -g[1] / 2 + (np.arange(p["nz"]) - m[1]) * (g[1] / n[1])
        return xs, zs, np.array(p["f"]).reshape(p["nz"], p["nx"])
    xo, zo, fo = grid(po); xn, zn, fn = grid(pn)
    x0, x1, z0, z1 = xn[0], xn[-1], zn[0], zn[-1]
    sc = W / max(x1 - x0, z1 - z0)
    img = Image.new("RGB", (int((x1 - x0) * sc) + 1, int((z1 - z0) * sc) + 1), (20, 40, 80))
    d = ImageDraw.Draw(img)
    def P(x, z): return ((x - x0) * sc, (z - z0) * sc)
    for xs, zs, f, col in ((xn, zn, fn, (90, 140, 70)), (xo, zo, fo, (150, 190, 110))):
        cx, cz = xs[1] - xs[0], zs[1] - zs[0]
        for j in range(len(zs) - 1):
            for i in range(len(xs) - 1):
                if (f[j:j + 2, i:i + 2] >= 0).any():
                    poly, _ = pt.cell_polygon(xs, zs, f, i, j)
                    if len(poly) >= 3:
                        d.polygon([P(*q) for q in poly], fill=col)
    for b in scan["buildings"]:
        if len(b["poly"]) >= 3:
            d.polygon([P(*q) for q in b["poly"]], fill=(120, 120, 120))
    pts = st["points"]
    for x, z in pts[::3]:
        a, b = P(x, z); d.point((a, b), fill=(255, 220, 60))
    d.text((8, 8), f"{t}: light = V9.10.1 plate, dark = added (street), yellow = street vertices", fill=(255, 255, 255))
    panels.append(img)
h = max(p.size[1] for p in panels); w = sum(p.size[0] for p in panels[:2])
sheet = Image.new("RGB", (max(panels[0].size[0] + panels[1].size[0], panels[2].size[0] + panels[3].size[0]), panels[0].size[1] + max(panels[2].size[1], panels[3].size[1])), (0, 0, 0))
sheet.paste(panels[0], (0, 0)); sheet.paste(panels[1], (panels[0].size[0], 0))
y2 = max(panels[0].size[1], panels[1].size[1]); sheet = sheet.crop((0, 0, sheet.size[0], y2 + max(panels[2].size[1], panels[3].size[1])))
sheet.paste(panels[2], (0, y2)); sheet.paste(panels[3], (panels[2].size[0], y2))
sheet.save(out, quality=88)
print(out, sheet.size)
