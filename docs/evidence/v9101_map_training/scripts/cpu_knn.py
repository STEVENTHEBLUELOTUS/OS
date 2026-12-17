"""python3 -I cpu_knn.py DATA_DIR OUT.json: zero-target share, and 1-nearest-neighbour lookup (standardized x, brute
force) on random 85/15 rows vs a 15% clip holdout, seeds 42-43, for enmd_full and enmd_bodies76."""
import json, sys, time
import numpy as np
from sklearn.neighbors import NearestNeighbors
D, OUT = sys.argv[1], sys.argv[2]
res = {"format": "edon-cpu-knn/1", "results": {}}
def rsplit(n, s):
    p = np.random.default_rng(s).permutation(n); k = int(round(n * 0.15)); return p[k:], p[:k]
def gsplit(g, s):
    u = np.unique(g); p = np.random.default_rng(s).permutation(u); k = max(1, int(round(len(u) * 0.15)))
    te = np.isin(g, p[:k]); return np.where(~te)[0], np.where(te)[0]
t0 = time.time()
for name in ["enmd_full", "enmd_bodies76"]:
    d = np.load(f"{D}/{name}.npz", allow_pickle=False); X = d["x"].astype(np.float32); Y = d["y"].astype(np.float32); g = d["clip_id"]
    r = {"rows": len(Y), "zero_target_rows_share": round(float((np.abs(Y).max(1) < 1e-6).mean()), 6)}
    for mode in ["random", "clip_holdout"]:
        out = []
        for s in [42, 43]:
            tr, te = rsplit(len(X), s) if mode == "random" else gsplit(g, s)
            mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
            nn = NearestNeighbors(n_neighbors=1, algorithm="brute", n_jobs=4).fit((X[tr] - mu) / sd)
            _, idx = nn.kneighbors((X[te] - mu) / sd)
            P = Y[tr][idx[:, 0]]
            same_clip = float((g[tr][idx[:, 0]] == g[te]).mean())
            out.append({"seed": s, "knn1_rmse": round(float(np.sqrt(((P - Y[te]) ** 2).mean())), 6),
                        "no_motion_rmse": round(float(np.sqrt((Y[te] ** 2).mean())), 6), "neighbour_same_clip_share": round(same_clip, 4)})
            print(name, mode, out[-1], flush=True)
        r[mode] = out
    res["results"][name] = r
res["seconds"] = round(time.time() - t0, 1)
json.dump(res, open(OUT, "w"), indent=1); print("done", res["seconds"], "s")
