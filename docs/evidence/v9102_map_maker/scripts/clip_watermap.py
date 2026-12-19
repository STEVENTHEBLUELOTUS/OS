"""Scratch: top-down water map per tile (island water by reason, NAIP quad, V9.10.1 / V9.10.2 plates, items). python3 -I"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
from PIL import Image, ImageDraw
import plate_trim as pt
import boriken_anchors as ba
import island_water as iw
island = json.loads(Path(sys.argv[2]).read_text()); old = json.loads(Path(sys.argv[3]).read_text())
new = json.loads(Path(sys.argv[4]).read_text()); out = sys.argv[5]
clip = json.loads(Path(sys.argv[6]).read_text()) if len(sys.argv) > 6 else None
dump = Path(sys.argv[7]) if len(sys.argv) > 7 else None
W = iw.IslandWater(island)
k = 2.5
panels = []
for name in ("vsj", "santurce", "ponce", "mayaguez"):
    tn, to = new["tiles"][name], old["tiles"][name]
    ax, az = tn["anchor"]
    x0, z0, x1, z1 = tn["footprint_tile"]
    pad = 30
    x0, z0, x1, z1 = x0 - pad, z0 - pad, x1 + pad, z1 + pad
    sc = 900 / max(x1 - x0, z1 - z0)
    w, h = int((x1 - x0) * sc), int((z1 - z0) * sc)
    px, pz = np.meshgrid(x0 + (np.arange(w) + 0.5) / sc, z0 + (np.arange(h) + 0.5) / sc)
    m = W.mask(px.ravel(), pz.ravel()).reshape(h, w)
    img = np.zeros((h, w, 3), np.uint8); img[:] = (176, 160, 120)              # land
    img[(m & iw.OFF_COAST) > 0] = (60, 100, 170)                              # off the coast rings only
    img[(m & iw.SEA) > 0] = (60, 100, 170)
    img[((m & iw.SEA) > 0) & ((m & iw.OFF_COAST) == 0)] = (40, 70, 140)        # drawn sea inside a ring
    img[((m & iw.OFF_COAST) > 0) & ((m & iw.SEA) == 0)] = (120, 150, 200)      # off the rings, drawn land
    img[(m & iw.LAKE) > 0] = (40, 190, 210)
    img[(m & iw.RIVER) > 0] = (90, 200, 250)
    im = Image.fromarray(img); d = ImageDraw.Draw(im, "RGBA")
    def P(sx, sz): return ((ax + sx * k - x0) * sc, (az + sz * k - z0) * sc)
    layers = [(tn["plate"], (40, 110, 40, 150)), (to["plate"], (150, 200, 120, 170))]
    if clip is not None:
        layers = [(tn["plate"], (200, 60, 60, 110)), (clip["tiles"][name]["plate"], (40, 110, 40, 170)), (to["plate"], (150, 200, 120, 170))]
    for p, col in layers:
        g, n_, m_ = p["ground"], p["n"], p["m"]
        xs = -g[0] / 2 + (np.arange(p["nx"]) - m_[0]) * (g[0] / n_[0]); zs = -g[1] / 2 + (np.arange(p["nz"]) - m_[1]) * (g[1] / n_[1])
        f = np.array(p["f"]).reshape(p["nz"], p["nx"])
        ins = f >= 0
        anyc = ins[:-1, :-1] | ins[1:, :-1] | ins[:-1, 1:] | ins[1:, 1:]
        for j, i in zip(*np.nonzero(anyc)):
            poly, _ = pt.cell_polygon(xs, zs, f, int(i), int(j))
            if len(poly) >= 3:
                d.polygon([P(*q) for q in poly], fill=col)
    gw0, gh0 = tn["plate"]["ground"]
    d.rectangle([P(-gw0 / 2, -gh0 / 2), P(gw0 / 2, gh0 / 2)], outline=(255, 255, 255, 255), width=2)
    if clip is not None and dump is not None:
        meta = json.loads((dump / "street_dump.json").read_text())
        wc = clip["tiles"][name]["plate"]["street"]["water_clip"]
        for kind in pt.STREET_KINDS:
            r = meta["tiles"][name]["street"][kind]
            xz = np.fromfile(dump / r["file"], "<f4").astype(np.float64).reshape(-1, int(r["per_item"]), 2) / 2.5
            for i in wc["dropped"][kind]:
                c = xz[i].mean(0)
                q = P(*c)
                d.ellipse([q[0] - 2, q[1] - 2, q[0] + 2, q[1] + 2], fill=(255, 40, 40, 255))
    lab = "red = V9.10.2 growth clipped, red dots = items Godot now drops; " if clip is not None else ""
    d.text((6, 6), lab + f"{name}: tan land, blue sea, cyan lake/river; light green V9.10.1 plate, dark green growth kept; white = NAIP photo quad", fill=(255, 255, 255, 255))
    panels.append(im)
H = sum(p.height for p in panels) + 10 * len(panels); Wd = max(p.width for p in panels)
sheet = Image.new("RGB", (Wd, H), (0, 0, 0)); y = 0
for p in panels:
    sheet.paste(p, (0, y)); y += p.height + 10
sheet.save(out, quality=88)
print(out, sheet.size)
