"""Scratch: plate area over the island's water, past the NAIP quad (green) and inside it (photo). python3 -I"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
import plate_trim as pt
import island_water as iw
island = json.loads(Path(sys.argv[2]).read_text()); W = iw.IslandWater(island)
for f in sys.argv[3:]:
    a = json.loads(Path(f).read_text()); res = {}
    for name, t in a["tiles"].items():
        p = t["plate"]; g, n, m = p["ground"], p["n"], p["m"]
        xs = -g[0] / 2 + (np.arange(p["nx"]) - m[0]) * (g[0] / n[0]); zs = -g[1] / 2 + (np.arange(p["nz"]) - m[1]) * (g[1] / n[1])
        F = np.array(p["f"]).reshape(p["nz"], p["nx"]); ins = F >= 0
        anyc = ins[:-1, :-1] | ins[1:, :-1] | ins[:-1, 1:] | ins[1:, 1:]
        cen, area, past = [], [], []
        for j, i in zip(*np.nonzero(anyc)):
            poly, _ = pt.cell_polygon(xs, zs, F, int(i), int(j))
            if len(poly) < 3: continue
            q = np.array(poly); cen.append(q.mean(0)); area.append(pt._area(poly))
            past.append(not (pt.Plate.naip_cell(type("P", (), {"mx": m[0], "mz": m[1], "nx_naip": n[0], "nz_naip": n[1]})(), int(i), int(j))))
        cen = np.array(cen); area = np.array(area) * 2.5 * 2.5; past = np.array(past)
        ax, az = t["anchor"]
        wet = W.mask(ax + cen[:, 0] * 2.5, az + cen[:, 1] * 2.5) > 0
        res[name] = {"plate": round(float(area.sum())), "green_over_water": round(float(area[past & wet].sum())),
                     "photo_over_water": round(float(area[~past & wet].sum())), "green": round(float(area[past].sum()))}
    tot = {k: sum(r[k] for r in res.values()) for k in ("plate", "green", "green_over_water", "photo_over_water")}
    print(Path(f).name, "total", tot); [print("   ", k, v) for k, v in res.items()]
