"""Anatomical knee and ankle blending for low-poly legs (V9.2.10).

Linear blend skinning pinches a knee whose weights jump from shin to thigh within one edge ring, and opens
a gap at the ankle when the trouser cuff follows only the shin while the shoe follows the foot. This tool
rewrites the weights of the leg rings near each joint as a smooth function of height along the leg:

    knee:  w_thigh = smoothstep((s - s0) / (2 w) + 1/2),  w_calf = 1 - w_thigh       (s = height - knee)
    ankle: w_foot  = foot_max * smoothstep((-s - a0) / (2 a) + 1/2)  on the cuff rings, rest to the calf

Weights are uniform around each ring (no per-vertex twist) and pair-consistent across material seams:
coincident vertices of the trousers and shoes always get the same weights, so seams stay closed.
Quality is measured with the deformation screen's own skinning (acceptance/weight_lab.py):
knee pinch (smallest triangle area ratio), knee stretch (largest edge ratio) and the cuff-to-shoe gap.
"""
import numpy as np

import weight_lab as wl


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


class Leg:
    """Trousers + shoes evaluated together (one skin), with rest geometry around knee and ankle."""

    def __init__(self, pants, shoes, side, joints_rest):
        self.parts = (pants, shoes)
        self.side = side
        self.names = pants.joint_names
        self.jidx = {n: i for i, n in enumerate(self.names)}
        self.knee = joints_rest[f"calf_{side}"]
        self.ankle = joints_rest[f"foot_{side}"]
        sgn = -1.0 if side == "r" else 1.0                       # glTF: character right is -X
        self.mask = [np.sign(p.P[:, 0]) == sgn for p in self.parts]
        self.offset = len(pants.P)
        self.P = np.concatenate([p.P for p in self.parts])
        self.tri = np.concatenate([pants.tri, shoes.tri + self.offset])
        self.side_v = np.concatenate(self.mask)
        # coincident trouser/shoe vertex pairs (seams): (pants index, shoes index)
        key = {tuple(np.round(q / 1e-5).astype(np.int64)): i for i, q in enumerate(shoes.P)}
        self.pairs = [(i, key[k]) for i, q in enumerate(pants.P)
                      if (k := tuple(np.round(q / 1e-5).astype(np.int64))) in key]

    def region(self, center, dy, part):
        p = self.parts[part]
        return np.flatnonzero(self.mask[part] & (np.abs(p.P[:, 1] - center[1]) < dy))

    def skin(self, clip_index, sample, weights):
        out = []
        for p, (J, W) in zip(self.parts, weights):
            out.append(p._skin(p.clips[clip_index][1][sample], J, W))
        return np.concatenate(out)

    def rest(self, weights):
        return np.concatenate([p._skin(p.clips[0][1][0] * 0 + np.eye(4), J, W) for p, (J, W) in zip(self.parts, weights)])


def blended_weights(leg, params):
    """New (J, W) for trousers and shoes from the knee/ankle parameters (other vertices unchanged)."""
    pants, shoes = leg.parts
    n = len(leg.names)
    Dp, Ds = wl.dense(pants.J, pants.W, n), wl.dense(shoes.J, shoes.W, n)
    s = leg.side
    th, ca, fo = leg.jidx[f"thigh_{s}"], leg.jidx[f"calf_{s}"], leg.jidx[f"foot_{s}"]
    # knee rings on the trousers: thigh/calf only
    kv = leg.region(leg.knee, params["knee_reach"], 0)
    kv = kv[(Dp[kv][:, [th, ca]].sum(axis=1) > 0.99)]
    sk = pants.P[kv, 1] - leg.knee[1]
    # front/back asymmetry: the back of the knee (popliteal side, -Z in glTF) may blend at another height
    back = pants.P[kv, 2] < leg.knee[2]
    s0 = params["knee_s0"] + np.where(back, params.get("knee_back_shift", 0.0), 0.0)
    wt = smoothstep((sk - s0) / (2 * params["knee_w"]) + 0.5)
    Dp[kv] = 0.0
    Dp[kv, th], Dp[kv, ca] = wt, 1 - wt
    # ankle: trouser cuff rings get some foot weight; their shoe partners follow exactly
    av = leg.region(leg.ankle, params["ankle_reach"], 0)
    av = av[(pants.P[av, 1] - leg.ankle[1]) < params["ankle_reach"]]
    av = av[(Dp[av][:, [ca, fo]].sum(axis=1) > 0.99)]
    sa = pants.P[av, 1] - leg.ankle[1]
    wf = params["foot_max"] * smoothstep((-sa - params["ankle_s0"]) / (2 * params["ankle_w"]) + 0.5)
    Dp[av] = 0.0
    Dp[av, fo], Dp[av, ca] = wf, 1 - wf
    for i, k in leg.pairs:                                  # seams: shoes copy their trouser partner
        if i in set(av.tolist()) or i in set(kv.tolist()):
            Ds[k] = Dp[i]
    return [wl.sparse4(Dp), wl.sparse4(Ds)], {"knee_vertices": int(len(kv)), "ankle_vertices": int(len(av))}


def quality(leg, weights, clip_names):
    """Per clip: knee pinch (min triangle area ratio), knee stretch (max edge ratio) and cuff gap (m)."""
    pants, shoes = leg.parts
    names = [c for c, _ in pants.clips]
    rest = np.concatenate([p.P for p in leg.parts])           # bind pose = rest positions (skinned rest == P)
    knee_t = leg.tri[np.all(np.abs(rest[leg.tri][:, :, 1] - leg.knee[1]) < 0.10, axis=1)
                     & np.all(leg.side_v[leg.tri], axis=1)]
    def area(X, T):
        return 0.5 * np.linalg.norm(np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]]), axis=1)
    a0 = area(rest, knee_t)
    ke = np.unique(np.sort(np.concatenate([knee_t[:, [0, 1]], knee_t[:, [1, 2]], knee_t[:, [2, 0]]]), axis=1), axis=0)
    l0 = np.linalg.norm(rest[ke[:, 0]] - rest[ke[:, 1]], axis=1)
    cuff = leg.region(leg.ankle, 0.03, 0)
    shoe_top = leg.region(leg.ankle, 0.05, 1) + leg.offset
    d0 = np.min(np.linalg.norm(rest[cuff][:, None] - rest[shoe_top][None], axis=2), axis=1) if len(cuff) and len(shoe_top) else None
    out = {}
    for c in clip_names:
        ci = names.index(c)
        pinch, stretch, gap = np.inf, 0.0, 0.0
        for si in range(len(pants.clips[ci][1])):
            X = leg.skin(ci, si, weights)
            pinch = min(pinch, float((area(X, knee_t) / np.maximum(a0, 1e-12)).min()))
            stretch = max(stretch, float((np.linalg.norm(X[ke[:, 0]] - X[ke[:, 1]], axis=1) / l0).max()))
            if d0 is not None:
                d = np.min(np.linalg.norm(X[cuff][:, None] - X[shoe_top][None], axis=2), axis=1)
                gap = max(gap, float((d - d0).max()))
        out[c] = {"knee_pinch_min_area_ratio": pinch, "knee_max_edge_ratio": stretch, "cuff_gap_opening_m": gap}
    return out
