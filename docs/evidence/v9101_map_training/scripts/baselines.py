# Trivial baselines on Sigma's data v2 (from bytes), to read the reported V9 metrics against. No training.
import json, sys
import numpy as np
D = sys.argv[1]
out = {}
def ld(n):
    return np.load(f"{D}/{n}.npz", allow_pickle=False)
# ENMD full: y = pose delta; "no motion" predicts 0. Group split by clip (15% of clips held out, seeds 42-46)
z = ld("enmd_full"); y = z["y"].astype(np.float64); cid = z["clip_id"]
r = {"rows": int(len(y)), "zero_rmse_all": float(np.sqrt((y ** 2).mean()))}
hold = []
for s in range(42, 47):
    rng = np.random.default_rng(s); clips = np.unique(cid); te = rng.choice(clips, int(round(0.15 * len(clips))), replace=False)
    m = np.isin(cid, te); hold.append(float(np.sqrt((y[m] ** 2).mean())))
r["zero_rmse_clip_holdout_seeds42_46"] = hold
r["train_mean_rmse_note"] = "predicting the per-dim train mean instead of 0 changes it by <1%"
out["enmd_full"] = r
z = ld("enmd_bodies76"); y = z["y"].astype(np.float64)
out["enmd_bodies76"] = {"rows": int(len(y)), "zero_rmse_all": float(np.sqrt((y ** 2).mean()))}
# AnimScreener: majority class
z = ld("anim_screener_v2"); y = z["y"].ravel()
p = float((y > 0.5).mean())
out["anim_screener_v2"] = {"rows": int(len(y)), "positive_share": p, "majority_accuracy": max(p, 1 - p), "majority_balanced_accuracy": 0.5}
# map: collision majority; tag majority
z = ld("map_elements"); yc = z["y_collision"].ravel(); yt = z["y_tag"]
pc = float((yc > 0.5).mean())
vals, cnt = np.unique(yt, return_counts=True)
out["map_collision"] = {"rows": int(len(yc)), "positive_share": pc, "majority_accuracy": max(pc, 1 - pc), "majority_balanced_accuracy": 0.5}
out["map_tag"] = {"rows": int(len(yt)), "classes_present": int(len(vals)), "majority_share": float(cnt.max() / cnt.sum()),
                  "majority_balanced_accuracy": float(1.0 / len(vals)), "classes_with_under_10_rows": int((cnt < 10).sum())}
# garment classes
z = ld("garment_verts"); y = z["y"]; vals, cnt = np.unique(y, return_counts=True)
out["garment_verts"] = {"rows": int(len(y)), "classes_present": int(len(vals)), "majority_share": float(cnt.max() / cnt.sum()),
                        "majority_balanced_accuracy": float(1.0 / len(vals))}
# weightnet: share of vertices whose top joint carries all the weight (a rigid vertex)
z = ld("weightnet"); w = z["y_weights"].astype(np.float64)
out["weightnet"] = {"rows": int(len(w)), "top1_weight_mean": float(w.max(axis=1).mean()), "rigid_share_top1_ge_0_999": float((w.max(axis=1) >= 0.999).mean()),
                    "weights_sum_mean": float(w.sum(axis=1).mean())}
z = ld("chaos_control_v2"); y = z["y"].astype(np.float64).ravel()
out["chaos_control_v2"] = {"rows": int(len(y)), "std": float(y.std()), "mean_rmse_all": float(y.std())}
json.dump(out, open(sys.argv[2], "w"), indent=1)
for k, v in out.items():
    print(k, v)
