import sys
import numpy as np
sys.path.insert(0, "/home/user/steventhebluelotus/os/neural/tools")
import chaos_ab as C
d = C.load_chaos(sys.argv[1]); x = d[0]
for kind in ("random", "config", "batch"):
    for seed in (42, 43, 44, 45, 46):
        tr, te = C.split(kind, x, seed)
        va_tr, va = C.split(kind, x, seed + 1000, idx=tr, frac=0.10)
        bad = [c for c in range(x.shape[1]) if np.ptp(x[tr][:, c]) == 0 and np.ptp(x[:, c]) > 0]
        badfit = [c for c in range(x.shape[1]) if np.ptp(x[va_tr][:, c]) == 0 and np.ptp(x[:, c]) > 0]
        print(kind, seed, "constant on train side but not overall:", bad, "| constant on the fit part:", badfit)
