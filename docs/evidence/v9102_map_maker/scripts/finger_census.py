# Finger weights on a rig: which non-leaf finger joints carry weight (>= 0.01) and on how many vertices (V9.6 census).
import json, sys
from pathlib import Path
sys.path.insert(0, "/home/user/steventhebluelotus/os/edon_studio")
sys.path.insert(0, "/home/user/steventhebluelotus/os/edon_studio/acceptance")
import numpy as np
from finger_donor import load, dense, finger_names, weighted_fingers
raw = Path(sys.argv[1]).read_bytes()
g, blob, names, heads, prims = load(raw)
out = {"file": Path(sys.argv[1]).name, "joints": len(names), "per_side": {}}
for side in ("l", "r"):
    want = [n for n in finger_names(side) if n in names]
    got = set()
    verts = 0
    for p in prims:
        D = dense(p["J"], p["W"], len(names))
        got |= set(weighted_fingers(D, names, side, 0.01))
        idx = [names.index(n) for n in want]
        verts += int((D[:, idx].sum(axis=1) >= 0.01).sum()) if idx else 0
    out["per_side"][side] = {"finger_joints_in_rig": len(want), "weighted": len(got), "vertices_on_fingers": verts}
out["vertices"] = int(sum(len(p["P"]) for p in prims))
print(json.dumps(out))
