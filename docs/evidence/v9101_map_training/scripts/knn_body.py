"""python3 -I knn_body.py DATA_DIR: for enmd_bodies76, random 85/15 rows (seed 42), where the nearest training row
(standardized x) comes from: same clip and same body, same clip and another body, or another clip."""
import sys
import numpy as np
from sklearn.neighbors import NearestNeighbors
d = np.load(f"{sys.argv[1]}/enmd_bodies76.npz", allow_pickle=False)
X = d["x"].astype(np.float32); c = d["clip_id"]; b = d["body_id"]
p = np.random.default_rng(42).permutation(len(X)); k = int(round(len(X) * 0.15)); tr, te = p[k:], p[:k]
mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
_, idx = NearestNeighbors(n_neighbors=1, algorithm="brute", n_jobs=4).fit((X[tr] - mu) / sd).kneighbors((X[te] - mu) / sd)
j = tr[idx[:, 0]]
sc, sb = c[j] == c[te], b[j] == b[te]
print(f"enmd_bodies76 seed 42, {len(te)} held-out rows: nearest training row is same clip + same body {np.mean(sc & sb):.1%}, "
      f"same clip + another body {np.mean(sc & ~sb):.1%}, another clip {np.mean(~sc):.1%}")
