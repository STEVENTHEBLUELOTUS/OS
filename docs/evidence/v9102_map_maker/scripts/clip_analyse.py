"""Scratch analysis: which street items need plate growth over the island's water (run with python3 -I)."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])            # edon_studio/map_maker
import numpy as np
import plate_trim as pt
import boriken_anchors as ba
import island_water as iw

island = json.loads(Path(sys.argv[2]).read_text())
scan_dir, dump = Path(sys.argv[3]), Path(sys.argv[4])
W = iw.IslandWater(island)
meta = json.loads((dump / "street_dump.json").read_text())
k = 0.25 / ba.SCAN_SCALE
H = 0.25
out = {}
for name, t in ba.TILES.items():
    t0 = time.time()
    scan = json.loads((scan_dir / f"{name}_scan.json").read_text())
    lon1, lat1, lon2, lat2 = t["bbox"]
    ax, az = ba.project((lon1 + lon2) / 2, (lat1 + lat2) / 2)
    B = pt.Plate(scan, t["ground"], 3.0)
    res = {}
    for kind in pt.STREET_KINDS:
        r = meta["tiles"][name]["street"][kind]
        xz = np.fromfile(dump / r["file"], "<f4").astype(np.float64).reshape(-1, 2) / 2.5
        per = int(r["per_item"]); items = xz.reshape(-1, per, 2)
        onb = B.inside(xz[:, 0], xz[:, 1]).reshape(-1, per)
        grow = np.flatnonzero(~onb.all(1))
        flags = np.zeros(len(items), np.uint8)
        qflags = np.zeros(len(items), np.uint8)
        for it in grow:
            h = np.asarray(pt.hull(items[it]), np.float64).reshape(-1, 2)
            s = [items[it]]
            for a in range(len(h)):
                p, q = h[a], h[(a + 1) % len(h)]
                n = max(1, int(np.ceil(np.hypot(*(q - p)) / H)))
                s.append(p[None, :] + (q - p)[None, :] * (np.arange(n)[:, None] / n))
            s = np.concatenate(s)
            off = ~B.inside(s[:, 0], s[:, 1])
            m = W.mask(ax + s[off, 0] * k, az + s[off, 1] * k)
            flags[it] = np.bitwise_or.reduce(m) if len(m) else 0
            gw0, gh0 = t["ground"]
            outq = off & ((np.abs(s[:, 0]) > gw0 / 2) | (np.abs(s[:, 1]) > gh0 / 2))
            mq = W.mask(ax + s[outq, 0] * k, az + s[outq, 1] * k)
            qflags[it] = np.bitwise_or.reduce(mq) if len(mq) else 0
        res[kind] = {"items": len(items), "on_base": int(onb.all(1).sum()), "need_growth": len(grow),
                     "growth_over_water": int((flags > 0).sum()),
                     "by": {iw.NAMES[b]: int(((flags & b) > 0).sum()) for b in iw.NAMES},
                     "past_quad_over_water": int((qflags > 0).sum()),
                     "past_quad_by": {iw.NAMES[b]: int(((qflags & b) > 0).sum()) for b in iw.NAMES}}
    out[name] = res
    print(name, f"{time.time() - t0:.1f}s", json.dumps(res))
