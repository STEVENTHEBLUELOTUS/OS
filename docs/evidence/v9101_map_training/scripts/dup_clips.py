"""python3 -I dup_clips.py DATA_DIR: exact duplicate target rows across clips in enmd_full / enmd_bodies76."""
import sys, collections
import numpy as np
D = sys.argv[1]
for name in ["enmd_full", "enmd_bodies76"]:
    d = np.load(f"{D}/{name}.npz", allow_pickle=False); Y = np.round(d["y"], 6); g = d["clip_id"]
    nz = np.abs(Y).max(1) >= 1e-6
    keys = [r.tobytes() for r in Y]
    clips_of = collections.defaultdict(set)
    for k, c, z in zip(keys, g, nz):
        if z: clips_of[k].add(int(c))
    shared = np.array([z and len(clips_of[k]) > 1 for k, z in zip(keys, nz)])
    seq = collections.defaultdict(list)
    for c in np.unique(g):
        seq[hash(Y[g == c].tobytes())].append(int(c))
    same_seq = sum(len(v) for v in seq.values() if len(v) > 1)
    print(f"{name}: rows {len(Y)}, non-zero target rows {nz.sum()}, non-zero rows whose exact target also occurs in another clip "
          f"{shared.sum()} ({shared.mean():.1%}), clips {len(np.unique(g))}, clips whose whole target sequence equals another clip's {same_seq}")
    if name == "enmd_full":
        names = d["names"]; by = collections.Counter()
        for k, z, c in zip(keys, nz, g):
            if z and len(clips_of[k]) > 1: by[int(c)] += 1
        top = by.most_common(6)
        print("  clips with the most shared rows:", [(str(names[c]), n, int((g == c).sum())) for c, n in top])
