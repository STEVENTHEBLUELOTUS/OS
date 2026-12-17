"""python3 -I dup_rows.py DATA_DIR: rows of each data v2 set that repeat an earlier row exactly (inputs and targets),
and, for the motion sets, rows in clips whose whole target sequence repeats an earlier clip's."""
import sys, collections, json
import numpy as np
D = sys.argv[1]
SETS = {"enmd_full": ["x", "y"], "anim_screener_v2": ["x", "y"], "enmd_bodies76": ["x", "y"], "weightnet": ["x", "y_joints", "y_weights"],
        "garment_verts": ["x", "y"], "map_elements": ["x", "y_collision", "y_tag"], "chaos_control_v2": ["x", "y"]}
tot = collections.Counter(); out = {}
for name, cols in SETS.items():
    d = np.load(f"{D}/{name}.npz", allow_pickle=False)
    arrs = [np.ascontiguousarray(d[c]).reshape(len(d[c]), -1) for c in cols]
    n = len(arrs[0]); seen = set(); dup = 0
    for i in range(n):
        k = b"".join(a[i].tobytes() for a in arrs)
        if k in seen: dup += 1
        else: seen.add(k)
    r = {"rows": n, "exact_repeat_rows": dup}
    if "clip_id" in d.files:
        Y = np.round(d["y"], 6); g = d["clip_id"]; first = {}; rep = 0; rep_clips = 0
        for c in np.unique(g):
            h = Y[g == c].tobytes()
            if h in first: rep += int((g == c).sum()); rep_clips += 1
            else: first[h] = c
        r["clips_repeating_an_earlier_clip"] = rep_clips; r["rows_in_those_clips"] = rep
    out[name] = r; tot["rows"] += n; tot["exact_repeat_rows"] += dup; tot["rows_in_repeated_clips"] += r.get("rows_in_those_clips", 0)
    print(name, r, flush=True)
out["total"] = dict(tot); print("total", dict(tot))
json.dump(out, open(sys.argv[2], "w"), indent=1)
