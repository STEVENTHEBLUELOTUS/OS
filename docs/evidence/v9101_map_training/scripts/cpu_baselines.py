"""CPU baselines on Sigma's data v2 (python3 -I cpu_baselines.py DATA_DIR OUT.json).
Small models trained here, scored like the V9 report (seed-style random 85/15 row splits, seeds 42-46), and, where the
data carries a group id, on group holdouts too. Also: the share of held-out rows whose exact target appears in the
training rows (a direct leakage measure for the motion sets). npz read with allow_pickle=False."""
import json, sys, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import balanced_accuracy_score, accuracy_score

D, OUT = sys.argv[1], sys.argv[2]
SEEDS = [42, 43, 44, 45, 46]
res = {"format": "edon-cpu-baselines/1", "seeds": SEEDS, "protocol": "random 85/15 row split per seed (numpy default_rng(seed).permutation); group holdout: 15% of groups", "results": {}}

def rsplit(n, seed):
    p = np.random.default_rng(seed).permutation(n); k = int(round(n * 0.15)); return p[k:], p[:k]

def gsplit(g, seed):
    u = np.unique(g); p = np.random.default_rng(seed).permutation(u); k = max(1, int(round(len(u) * 0.15)))
    te = np.isin(g, p[:k]); return np.where(~te)[0], np.where(te)[0]

def load(name):
    return np.load(f"{D}/{name}.npz", allow_pickle=False)

def put(key, vals, extra=None):
    a = np.array(vals, dtype=float)
    r = {"per_seed": [round(float(v), 6) for v in a], "mean": round(float(a.mean()), 6), "sd": round(float(a.std(ddof=1)), 6)}
    if extra: r.update(extra)
    res["results"][key] = r; print(key, r["mean"], "+-", r["sd"], flush=True)

t0 = time.time()
# anim_screener_v2: 443 clips, binary
d = load("anim_screener_v2"); X, y = d["x"], d["y"].ravel() > 0.5
ba, ac = [], []
for s in SEEDS:
    tr, te = rsplit(len(X), s)
    m = HistGradientBoostingClassifier(random_state=s).fit(X[tr], y[tr]); p = m.predict(X[te])
    ba.append(balanced_accuracy_score(y[te], p)); ac.append(accuracy_score(y[te], p))
put("anim_screener_v2/hgb/bal_acc", ba, {"test_rows": int(round(len(X) * 0.15)), "reported_v9": 0.961806})
put("anim_screener_v2/hgb/acc", ac)

# map_elements: collision (binary) and tag (298 classes)
d = load("map_elements"); X, yc, yt = d["x"], d["y_collision"].ravel() > 0.5, d["y_tag"]
ba, ac = [], []
for s in SEEDS:
    tr, te = rsplit(len(X), s)
    m = HistGradientBoostingClassifier(random_state=s).fit(X[tr], yc[tr]); p = m.predict(X[te])
    ba.append(balanced_accuracy_score(yc[te], p)); ac.append(accuracy_score(yc[te], p))
put("map_collision/hgb/bal_acc", ba, {"reported_v9": 0.985153}); put("map_collision/hgb/acc", ac, {"reported_v9": 0.99034})
ba, ac = [], []
for s in SEEDS:
    tr, te = rsplit(len(X), s)
    m = RandomForestClassifier(n_estimators=200, n_jobs=4, random_state=s).fit(X[tr], yt[tr]); p = m.predict(X[te])
    ba.append(balanced_accuracy_score(yt[te], p)); ac.append(accuracy_score(yt[te], p))
put("map_tag/rf200/bal_acc", ba, {"reported_v9": 0.642745}); put("map_tag/rf200/acc", ac, {"reported_v9": 0.958554})

# garment_verts: 64 classes
d = load("garment_verts"); X, y = d["x"], d["y"]
ba = []
for s in SEEDS:
    tr, te = rsplit(len(X), s)
    m = RandomForestClassifier(n_estimators=200, n_jobs=4, random_state=s).fit(X[tr], y[tr])
    ba.append(balanced_accuracy_score(y[te], m.predict(X[te])))
put("garment_verts/rf200/bal_acc", ba, {"reported_v9": 0.888293})

# motion sets: ridge (closed form) and no-motion, random rows vs clip holdout; exact-target overlap
def ridge(X, Y, tr, lam=1e-3):
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-8; Z = (X - mu) / sd
    A = Z[tr].T @ Z[tr] + lam * len(tr) * np.eye(Z.shape[1]); ym = Y[tr].mean(0)
    W = np.linalg.solve(A, Z[tr].T @ (Y[tr] - ym)); return Z @ W + ym

def overlap(Y, tr, te):
    key = lambda r: np.round(r, 6).tobytes()
    seen = {key(r) for r in Y[tr]}; return sum(key(r) in seen for r in Y[te]) / len(te)

for name, gname, rep in [("enmd_full", "clip_id", 0.035488), ("enmd_bodies76", "clip_id", 0.001528)]:
    d = load(name); X = d["x"].astype(np.float64); Y = d["y"].astype(np.float64); g = d[gname]
    for mode, sp in [("random", rsplit), ("clip_holdout", None)]:
        rr, zz, ov = [], [], []
        for s in SEEDS:
            tr, te = rsplit(len(X), s) if mode == "random" else gsplit(g, s)
            P = ridge(X, Y, tr)
            rr.append(float(np.sqrt(((P[te] - Y[te]) ** 2).mean()))); zz.append(float(np.sqrt((Y[te] ** 2).mean())))
            ov.append(overlap(Y.astype(np.float32), tr, te))
        put(f"{name}/{mode}/ridge_rmse", rr, {"reported_v9": rep})
        put(f"{name}/{mode}/no_motion_rmse", zz)
        put(f"{name}/{mode}/test_targets_seen_in_train", ov)
res["seconds"] = round(time.time() - t0, 1)
json.dump(res, open(OUT, "w"), indent=1); print("done", res["seconds"], "s")
