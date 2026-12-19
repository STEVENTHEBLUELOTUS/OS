"""Scratch: kept street items on plate pieces that do not touch the V9.10.1 plate (detached by the clip). python3 -I"""
import json, sys
from collections import deque
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
import plate_trim as pt
old = json.loads(Path(sys.argv[2]).read_text()); new = json.loads(Path(sys.argv[3]).read_text()); dump = Path(sys.argv[4])
meta = json.loads((dump / "street_dump.json").read_text())
def grid(p):
    g, n, m = p["ground"], p["n"], p["m"]
    xs = -g[0] / 2 + (np.arange(p["nx"]) - m[0]) * (g[0] / n[0]); zs = -g[1] / 2 + (np.arange(p["nz"]) - m[1]) * (g[1] / n[1])
    return xs, zs, np.array(p["f"]).reshape(p["nz"], p["nx"])
for name in ("vsj", "santurce", "ponce", "mayaguez"):
    xs, zs, f = grid(new["tiles"][name]["plate"]); xo, zo, fo = grid(old["tiles"][name]["plate"])
    ins = f >= 0
    lab = -np.ones(f.shape, int); nl = 0
    for j0, i0 in zip(*np.nonzero(ins)):
        if lab[j0, i0] >= 0: continue
        q = deque([(j0, i0)]); lab[j0, i0] = nl
        while q:
            j, i = q.popleft()
            for jj, ii in ((j+1,i),(j-1,i),(j,i+1),(j,i-1)):
                if 0 <= jj < f.shape[0] and 0 <= ii < f.shape[1] and ins[jj, ii] and lab[jj, ii] < 0:
                    lab[jj, ii] = nl; q.append((jj, ii))
        nl += 1
    # which labels hold a V9.10.1 plate sample (same grid when the axes match, else nearest)
    base_labels = set()
    for j, i in zip(*np.nonzero(fo >= 0)):
        jj = int(np.argmin(np.abs(zs - zo[j]))); ii = int(np.argmin(np.abs(xs - xo[i])))
        if lab[jj, ii] >= 0: base_labels.add(int(lab[jj, ii]))
    sizes = np.bincount(lab[lab >= 0].ravel(), minlength=nl)
    wc = new["tiles"][name]["plate"]["street"].get("water_clip", {"dropped": {}})
    det = {}
    for kind in pt.STREET_KINDS:
        r = meta["tiles"][name]["street"][kind]
        xz = np.fromfile(dump / r["file"], "<f4").astype(np.float64).reshape(-1, int(r["per_item"]), 2) / 2.5
        drop = set(wc["dropped"].get(kind, []))
        n = 0
        for i in range(len(xz)):
            if i in drop: continue
            c = xz[i].mean(0)
            ii = int(np.clip(np.searchsorted(xs, c[0]) - 1, 0, len(xs) - 1)); jj = int(np.clip(np.searchsorted(zs, c[1]) - 1, 0, len(zs) - 1))
            ls = {int(lab[b, a]) for b in (jj, jj + 1) for a in (ii, ii + 1) if 0 <= b < f.shape[0] and 0 <= a < f.shape[1] and lab[b, a] >= 0}
            if ls and not (ls & base_labels): n += 1
        det[kind] = n
    print(name, "pieces", nl, "touching the V9.10.1 plate", len(base_labels), "detached piece sizes (samples)",
          sorted(int(sizes[l]) for l in range(nl) if l not in base_labels)[-8:], "kept items on detached pieces", det)
