"""Animation fluidity audit (V9.7; Sigma, 2026-12-14: "lady Sofia should move fluid like the elder").

  python3 -I acceptance/fluidity_audit.py audit RIG.glb [--json OUT.json] [--clips A,B] [--deform-fps 10]
                                                [--no-regions]
  python3 -I acceptance/fluidity_audit.py compare SUBJECT.glb REFERENCE.glb [--json OUT.json]
                                                  [--names Sofia,Elder] [--clips A,B] [--deform-fps 10]
                                                  [--no-regions]

Everything is measured from the GLB bytes (no renderer, no Blender):
- curves, per clip: keys per second, interpolation, quaternion sign flips between keys, angular speed between keys,
  kinks (the change of angular velocity at a key), STEP channels, the loop seam, bone stretch, and how smooth the
  hands, feet, head and pelvis paths are (log dimensionless jerk, LDLJ: higher is smoother);
- skin: influences per vertex, weight steps across mesh edges, top-4 rank-boundary drops (plain top-4 drops a bone
  that still has weight; continuous top-4 lets it fade to 0 first; the V9.3 notes found plain's jumps show on
  low-poly meshes), UV-seam weight mismatches (cracks), and per hinge (elbow, knee, shoulder, hip, wrist, ankle,
  neck, spine) the blend width and how many vertices bend inside it;
- deformation, by linear-blend skinning of every clip at --deform-fps: edge stretch, folded triangles, crease
  concentration (the share of all bending carried by the sharpest 1% of edges) and transform disagreement across
  edges (how differently the two ends of an edge are moved, per edge length).
- regions (V9.8, Sofia's back/arms/shoulders brief), on UAL65 skeletons: shoulders, upper arms, elbows, forearms
  (left and right) and the back, found from the bind skeleton (not the weights, so two rigs of one mesh are cut
  alike). Per region: hard weight edges (steps, top-4 drops), UV-seam weight mismatch, left/right weight mirror
  difference; per clip: collapse and pinch (thickness to the region's bones against rest: 5th percentile and the
  mean, i.e. volume loss), triangle area, folds, creases, transform disagreement and seam cracks (how far UV-seam
  copies of one vertex move apart); left against right side by side.
`compare` audits both files, checks whether the clips with the same names have the same rotation curves, and ranks
the differences by how much worse the subject is. Numbers are measurements; "flags" are review hints, not gates.
Exit codes: 0 measured, 2 usage, 3 the file could not be read as a skinned GLB.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_anim as ea  # noqa: E402

EFFECTORS = ("hand_l", "hand_r", "foot_l", "foot_r", "Head", "head", "pelvis")
HINGES = ("lowerarm_l", "lowerarm_r", "calf_l", "calf_r", "upperarm_l", "upperarm_r", "thigh_l", "thigh_r",
          "hand_l", "hand_r", "foot_l", "foot_r", "neck_01", "Head", "head", "spine_02", "spine_03")
NZ = 1e-4                    # weights below this count as absent (edon_fit_rig.top4 drops them)
STEP_SMALL, STEP_BIG = 0.05, 0.15
PLAIN_LIKE, CONT_LIKE = 1.6, 0.9          # median rank-boundary jump ratio (calibrated on tests/anim_synth.py)
EDGE_CHUNK = 60000
VERSION = "9.8"


def _r(x, n=4):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else round(x, n)


def _pct(a, p):
    a = np.asarray(a, float)
    return float(np.percentile(a, p)) if a.size else None


# ---------------------------------------------------------------- topology (welded, once per rig)
def topology(rig):
    inv, n = ea.weld(rig.P)
    rep = np.zeros(n, np.int64)
    rep[inv[::-1]] = np.arange(len(inv))[::-1]               # first vertex at each position
    Fw = inv[rig.F]
    ok = (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2])
    Fw = Fw[ok]
    _, first = np.unique(np.sort(Fw, 1), axis=0, return_index=True)
    Fw = Fw[np.sort(first)]
    Q = rig.P[rep]
    E = ea.edges_of(Fw)
    l0 = np.linalg.norm(Q[E[:, 0]] - Q[E[:, 1]], axis=1)
    keep = l0 > 1e-9
    E, l0 = E[keep], l0[keep]
    he = np.sort(np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]]), 1)
    tri = np.tile(np.arange(len(Fw)), 3)
    _, eid, cnt = np.unique(he, axis=0, return_inverse=True, return_counts=True)
    eid = eid.ravel()
    two = cnt[eid] == 2
    o = np.argsort(eid[two], kind="stable")
    pairs = tri[two][o].reshape(-1, 2)                         # interior edges: their two triangles
    n0 = _normals(Q, Fw)
    th0 = _angle(n0[pairs[:, 0]], n0[pairs[:, 1]])
    return {"inv": inv, "n": n, "rep": rep, "F": Fw, "Q": Q, "E": E, "l0": l0, "pairs": pairs, "n0": n0,
            "th0": th0, "mid": np.c_[(Q[E[:, 0]] + Q[E[:, 1]]) / 2, np.ones(len(E))]}


def _normals(X, F):
    return np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]])


def _angle(a, b):
    return np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(-1))


def dense_weights(rig, rows=None):
    rows = np.arange(len(rig.P)) if rows is None else np.asarray(rows)
    D = np.zeros((len(rows), len(rig.joints)))
    J, W = rig.J[rows], rig.W[rows]
    for k in range(J.shape[1]):
        np.add.at(D, (np.arange(len(rows)), J[:, k]), W[:, k])
    return D


# ---------------------------------------------------------------- skin
def skin_metrics(rig, topo, hinges=None):
    K = rig.W.shape[1]
    infl = (rig.W > NZ).sum(1)
    out = {"influence_slots": int(K),
           "influences": {str(k): int((infl == k).sum()) for k in range(1, K + 1)},
           "rigid_share": _r((rig.W.max(1) >= 0.99).mean())}
    Wv = dense_weights(rig)
    Ww = Wv[topo["rep"]]
    mis = 0.5 * np.abs(Wv - Ww[topo["inv"]]).sum(1)
    topo["seam_mismatch"] = mis
    out["seam_mismatch"] = {"max": _r(mis.max()), "vertices_over_0.01": int((mis > 0.01).sum())}
    E, l0, H = topo["E"], topo["l0"], rig.height
    steps, grads = [], []
    for s in range(0, len(E), EDGE_CHUNK):
        a, b = E[s:s + EDGE_CHUNK, 0], E[s:s + EDGE_CHUNK, 1]
        st = 0.5 * np.abs(Ww[a] - Ww[b]).sum(1)
        steps.append(st)
        grads.append(st / (l0[s:s + EDGE_CHUNK] / H))
    steps, grads = np.concatenate(steps), np.concatenate(grads)
    out["weight_steps"] = {"edges": int(len(steps)), "p50": _r(_pct(steps, 50)), "p90": _r(_pct(steps, 90)),
                           "p99": _r(_pct(steps, 99)), "max": _r(steps.max() if len(steps) else None),
                           f"share_ge_{STEP_SMALL}": _r((steps >= STEP_SMALL).mean() if len(steps) else None),
                           f"share_ge_{STEP_BIG}": _r((steps >= STEP_BIG).mean() if len(steps) else None),
                           "gradient_p99_per_height": _r(_pct(grads, 99))}
    out["rank_boundary"] = rank_boundary(Ww, topo["Q"], E, l0, K)
    out["hinges"] = hinge_metrics(rig, Ww, topo["Q"], hinges)
    r = rig.joint("root")
    if r is not None and rig.joint_parent[r] < 0:   # V9.8: the UAL65 motion root stands on the floor; a vertex it
        rw = Wv[:, r]                               # weights stays behind when the hips move
        out["root_weight"] = {"vertices_over_0.01": int((rw > 0.01).sum()), "max": _r(rw.max())}
    return out


def drops(Ww, E, K):
    """Rank-boundary drops (a, b, bone): the bone has weight on a and none on b, and b uses all K slots."""
    nz = Ww > NZ
    full = nz.sum(1) >= K
    A, B, Kb = [np.zeros(0, np.int64)], [np.zeros(0, np.int64)], [np.zeros(0, np.int64)]
    for s in range(0, len(E), EDGE_CHUNK):
        a, b = E[s:s + EDGE_CHUNK, 0], E[s:s + EDGE_CHUNK, 1]
        for x, y in ((a, b), (b, a)):
            i, k = np.nonzero(nz[x] & ~nz[y] & full[y][:, None])
            A.append(x[i]), B.append(y[i]), Kb.append(k)
    return np.concatenate(A), np.concatenate(B), np.concatenate(Kb)


def rank_boundary(Ww, Q, E, l0, K):
    """Where top-4 drops a bone: an edge a-b with the bone on a and not on b, while b has all K slots in use. jump is
    the bone's weight on a; jump_ratio compares the jump per edge length with the bone's steepest slope between a and
    its other neighbours. Continuous top-4 fades the bone to 0 first, so the jump is at most about one edge of slope
    (ratio up to about 1); plain top-4 drops a weight that does not shrink with the edge (ratio grows as edges get
    shorter). On coarse meshes the two look alike: then the call is "unclear"."""
    nz = Ww > NZ
    A, B, Kb = drops(Ww, E, K)
    rec = {"edges": int(len(np.unique(np.sort(np.c_[A, B], 1), axis=0))) if len(A) else 0,
           "drops": int(len(A)), "edge_share": None, "median_jump": None, "p90_jump": None,
           "median_jump_ratio": None, "p90_jump_ratio": None, "drops_with_jump_ge_0.05": 0, "inferred_top4": None}
    rec["edge_share"] = _r(rec["edges"] / max(len(E), 1))
    if len(A) < 20:
        rec["inferred_top4"] = "undetermined (fewer than 20 rank-boundary drops: blends of four bones or fewer)"
        return rec
    jump = Ww[A, Kb]
    lab = np.linalg.norm(Q[A] - Q[B], axis=1)
    src, dst, ll = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]], np.r_[l0, l0]
    o = np.argsort(src, kind="stable")
    src, dst, ll = src[o], dst[o], ll[o]
    start = np.searchsorted(src, np.arange(len(Ww) + 1))
    deg = start[A + 1] - start[A]
    item = np.repeat(np.arange(len(A)), deg)
    pos = start[A][item] + np.arange(int(deg.sum())) - np.repeat(np.cumsum(deg) - deg, deg)
    c, k = dst[pos], Kb[item]
    ok = (c != B[item]) & nz[c, k]
    slope = np.zeros(len(A))
    np.maximum.at(slope, item, np.where(ok, np.abs(Ww[A[item], k] - Ww[c, k]) / ll[pos], 0.0))
    ratio = np.where(slope > 0, (jump / np.maximum(lab, 1e-12)) / np.maximum(slope, 1e-12), 100.0)
    ratio = np.minimum(ratio, 100.0)
    med = float(np.median(ratio))
    rec.update({"median_jump": _r(np.median(jump)), "p90_jump": _r(_pct(jump, 90)),
                "median_jump_ratio": _r(med, 3), "p90_jump_ratio": _r(_pct(ratio, 90), 3),
                "drops_with_jump_ge_0.05": int((jump >= 0.05).sum()),
                "inferred_top4": "plain-like" if med >= PLAIN_LIKE else "continuous-like" if med <= CONT_LIKE
                else "unclear"})
    return rec


def hinge_metrics(rig, Ww, Q, names=None):
    """Per hinge joint: where the weight passes from the parent bone to the joint's bone along the parent bone's
    axis. width_frac: distance (fraction of the height) from 10% to 90% child share; blend_vertices: vertices with a
    child share between 5% and 95% (they bend smoothly); heights: distinct heights among them (about the number of
    vertex rings across the joint on a decimated mesh)."""
    H = rig.height
    if names is None:
        names = [n for n in HINGES if n in rig.joint_names] or \
            [rig.joint_names[k] for k in range(len(rig.joints)) if rig.joint_parent[k] >= 0]
    out = {}
    b = 0.0025 * H
    for name in names:
        j = rig.joint(name)
        if j is None or rig.joint_parent[j] < 0:
            continue
        p = rig.joint_parent[j]
        xj, xp = rig.bind[j][:3, 3], rig.bind[p][:3, 3]
        L = float(np.linalg.norm(xj - xp))
        if L < 1e-6:
            continue
        d = (xj - xp) / L
        kids = [k for k in range(len(rig.joints)) if rig.joint_parent[k] == j]
        Lc = max([float(np.linalg.norm(rig.bind[k][:3, 3] - xj)) for k in kids] or [L])
        pair = Ww[:, j] + Ww[:, p]
        u = (Q - xj) @ d
        sel = (pair >= 0.6) & (u > -0.75 * L) & (u < 0.75 * max(Lc, 1e-6))
        rec = {"parent": rig.joint_names[p], "vertices": int(sel.sum()), "width_frac": None, "blend_vertices": 0,
               "heights": 0}
        if sel.sum() >= 8:
            share = Ww[sel, j] / pair[sel]
            uu = u[sel]
            bins = np.floor(uu / b).astype(np.int64)
            ub, inv = np.unique(bins, return_inverse=True)
            med = np.array([np.median(share[inv == i]) for i in range(len(ub))])
            hi = np.flatnonzero(med >= 0.9)
            lo = np.flatnonzero(med >= 0.1)
            if len(lo) and len(hi):
                i10 = lo[0]
                after = hi[hi >= i10]
                if len(after):
                    rec["width_frac"] = _r(max((ub[after[0]] - ub[i10]) * b, b) / H, 5)
            mid = (share > 0.05) & (share < 0.95)
            rec["blend_vertices"] = int(mid.sum())
            rec["heights"] = int(len(np.unique(np.round(uu[mid] / b)))) if mid.any() else 0
        out[name] = rec
    return out


# ---------------------------------------------------------------- curves
def curve_metrics(rig, clip, fps=60):
    rec = {"name": clip.name, "duration_s": _r(clip.duration), "channels": len(clip.channels)}
    interp = {}
    for c in clip.channels:
        interp[c.interp] = interp.get(c.interp, 0) + 1
    rec["interpolation"] = interp
    animated, flips, flip_nodes, speeds, kinks, rates, stepped = 0, 0, {}, [], [], [], 0
    for c in clip.channels:
        if c.path != "rotation" or len(c.times) < 2:
            continue
        keep = np.r_[True, np.diff(c.times) > 1e-9]
        t, q = c.times[keep], ea.qnorm(c.keys[keep])
        if len(t) < 2:
            continue
        ang = ea.qangle(q[:-1], q[1:])
        if ang.max() < 1e-4:
            continue
        animated += 1
        dt = np.diff(t)
        rates.append((len(t) - 1) / (t[-1] - t[0]))
        if c.interp == "STEP":
            stepped += 1
            continue
        nf = int(((q[:-1] * q[1:]).sum(1) < 0).sum())
        if nf:
            flips += nf
            flip_nodes[rig.names[c.node]] = nf
        speeds.append(np.degrees(ang / dt))
        if len(q) >= 3:
            w = ea.qlog(ea.qmul(ea.qconj(q[:-1]), q[1:])) / dt[:, None]
            wp = np.einsum("nij,nj->ni", ea.quat_to_mat(q[:-1]), w)       # in the parent's frame
            kinks.append(np.degrees(np.linalg.norm(np.diff(wp, axis=0), axis=1)))
    sp = np.concatenate(speeds) if speeds else np.zeros(0)
    kk = np.concatenate(kinks) if kinks else np.zeros(0)
    rec.update({"animated_rotation_channels": animated, "stepped_channels": stepped, "quat_sign_flips": flips,
                "flip_joints": dict(sorted(flip_nodes.items(), key=lambda x: -x[1])[:8]),
                "key_rate_hz": _r(min(rates) if rates else None, 2),
                "key_speed_p99_dps": _r(_pct(sp, 99), 1), "key_speed_max_dps": _r(sp.max() if sp.size else None, 1),
                "kink_p95_dps": _r(_pct(kk, 95), 1), "kink_max_dps": _r(kk.max() if kk.size else None, 1)})
    scale_anim = 0
    for c in clip.channels:
        if c.path == "scale" and np.abs(c.keys - c.keys[:1]).max() > 1e-4:
            scale_anim += 1
    rec["scale_channels_animated"] = scale_anim
    if clip.duration <= 0:
        rec["pose_hold"] = True
        return rec
    times = rig.frames(clip, fps, lo=8)
    G, _ = rig.pose(clip, times)
    X = G[:, rig.joints][:, :, :3, 3] / rig.height          # (T, J, 3); G[:, idx, :3, 3] would put J first
    dt = times[1] - times[0]
    lj = {}
    for name in effectors(rig):
        lj[name] = _r(ldlj(X[:, rig.joint(name)], dt), 3)
    rec["ldlj"] = lj
    vals = [v for v in lj.values() if v is not None]
    rec["ldlj_min"] = _r(min(vals), 3) if vals else None
    jp = rig.joint_parent
    kids = np.flatnonzero(jp >= 0)
    if len(kids):
        d0 = np.linalg.norm(rig.bind[kids, :3, 3] - rig.bind[jp[kids], :3, 3], axis=1)
        ok = d0 > 1e-6
        dt_ = np.linalg.norm(X[:, kids[ok]] - X[:, jp[kids[ok]]], axis=2) * rig.height
        st = np.abs(dt_ / d0[ok][None] - 1).max(0)
        i = int(np.argmax(st))
        rec["stretch_max"] = _r(st[i])
        rec["stretch_joint"] = rig.joint_names[kids[ok][i]]
    _, q, _ = rig.local_pose(clip, np.array([clip.t0, clip.t0 + min(dt, clip.duration / 2), clip.t1 -
                                             min(dt, clip.duration / 2), clip.t1]))
    nodes = sorted({c.node for c in clip.channels if c.path == "rotation"})
    if nodes:
        gap = np.degrees(ea.qangle(q[0, nodes], q[3, nodes])).max()
        h = min(dt, clip.duration / 2)
        w0 = ea.qlog(ea.qmul(ea.qconj(q[0, nodes]), q[1, nodes])) / h
        w1 = ea.qlog(ea.qmul(ea.qconj(q[2, nodes]), q[3, nodes])) / h
        rec["loop"] = {"pose_gap_deg": _r(gap, 2),
                       "velocity_jump_dps": _r(np.degrees(np.linalg.norm(w1 - w0, axis=1)).max(), 1)}
    return rec


def effectors(rig):
    """Hands, feet, head and pelvis by UAL65 name; on other skeletons the leaf joints and the root joint."""
    names = [n for n in EFFECTORS if n in rig.joint_names]
    if names:
        return names
    has_kid = set(int(p) for p in rig.joint_parent if p >= 0)
    return [rig.joint_names[k] for k in range(len(rig.joints)) if k not in has_kid or rig.joint_parent[k] < 0]


def ldlj(x, dt):
    """Log dimensionless jerk of a path (velocity-peak normalisation); None for a path that does not move."""
    if len(x) < 6:
        return None
    v = np.gradient(x, dt, axis=0)
    vp = np.linalg.norm(v, axis=1).max()
    if vp < 1e-6:
        return None
    j = np.gradient(np.gradient(v, dt, axis=0), dt, axis=0)
    T = dt * (len(x) - 1)
    integral = float((np.linalg.norm(j, axis=1) ** 2).sum() * dt)
    if integral <= 0:
        return None
    return -math.log(T ** 3 / vp ** 2 * integral)


# ---------------------------------------------------------------- regions (V9.8)
SIDES = ("l", "r")
REGION_JOINTS = ("spine_01", "spine_02", "spine_03") + tuple(f"{b}_{s}" for b in ("clavicle", "upperarm", "lowerarm",
                                                                                 "hand") for s in SIDES)
SHOULDER_ZONE, ELBOW_ZONE = 0.07, 0.035     # zone radii around the shoulder and elbow joints, fraction of the height
MIRROR_TOL = 0.005                          # a mirror twin must lie within this fraction of the height
PAIRS = ("shoulder", "upperarm", "elbow", "forearm")
LR_KEYS = ("thickness_p5", "thickness_mean_min", "area_p5", "inverted", "collapsed", "crease_max_deg",
           "disagreement_p99")


def _seg_dist(X, a, b):
    ab = b - a
    t = np.clip(((X - a) @ ab) / max(float(ab @ ab), 1e-12), 0, 1)
    return np.linalg.norm(X - (a + t[:, None] * ab), axis=-1)


def bone_segments(rig):
    """Joint -> (joint, child) of its bone: the child most in line with the bone's own direction (spine_03 -> neck,
    not a clavicle); leaf joints have none."""
    X = rig.bind[:, :3, 3]
    out = {}
    for j in range(len(rig.joints)):
        kids = [k for k in range(len(rig.joints)) if rig.joint_parent[k] == j]
        if not kids:
            continue
        p = rig.joint_parent[j]
        d = X[j] - X[p] if p >= 0 else np.array([0.0, 1.0, 0.0])
        d = d / max(np.linalg.norm(d), 1e-12)
        c = max(kids, key=lambda k: (X[k] - X[j]) @ d / max(np.linalg.norm(X[k] - X[j]), 1e-12))
        if np.linalg.norm(X[c] - X[j]) > 1e-6:
            out[j] = (j, c)
    return out


def regions(rig, topo):
    """Welded-vertex masks of the shoulders, upper arms, elbows, forearms and back, from the bind skeleton; None
    unless the UAL65 spine and arm joints are there. A vertex belongs to the bone segment nearest to it; the shoulder
    zone is within 7% of the height of the shoulder joint (nearest to that side's clavicle, upper arm or the upper
    spine), the elbow zone within 3.5% of the elbow joint, the back is the spine's vertices behind the spine (facing
    from the feet), outside the shoulder zones. Each region keeps the bones its thickness is measured to."""
    if any(rig.joint(n) is None for n in REGION_JOINTS):
        return None
    H, Q, X = rig.height, topo["Q"], rig.bind[:, :3, 3]
    seg = bone_segments(rig)
    ids = sorted(seg)
    near = np.array(ids)[np.argmin(np.stack([_seg_dist(Q, X[seg[j][0]], X[seg[j][1]]) for j in ids], 1), 1)]
    fwd = np.array([0.0, 0.0, 1.0])
    if rig.joint("foot_l") is not None and rig.joint("ball_l") is not None:
        f = X[rig.joint("ball_l")] - X[rig.joint("foot_l")]
        f[1] = 0
        if np.linalg.norm(f) > 1e-6:
            fwd = f / np.linalg.norm(f)
    spine = [rig.joint(n) for n in ("spine_01", "spine_02", "spine_03")]
    mask, core = {}, {}
    for s in SIDES:
        cl, ua, la = (rig.joint(f"{b}_{s}") for b in ("clavicle", "upperarm", "lowerarm"))
        sh = (np.linalg.norm(Q - X[ua], axis=1) < SHOULDER_ZONE * H) & np.isin(near, [cl, ua] + spine[1:])
        el = (np.linalg.norm(Q - X[la], axis=1) < ELBOW_ZONE * H) & np.isin(near, [ua, la])
        mask[f"shoulder_{s}"], core[f"shoulder_{s}"] = sh, [cl, ua, spine[2]]
        mask[f"upperarm_{s}"], core[f"upperarm_{s}"] = (near == ua) & ~sh & ~el, [ua]
        mask[f"elbow_{s}"], core[f"elbow_{s}"] = el, [ua, la]
        mask[f"forearm_{s}"], core[f"forearm_{s}"] = (near == la) & ~el, [la]
    mask["back"] = np.isin(near, spine) & ((Q - X[spine[1]]) @ fwd < 0) & ~mask["shoulder_l"] & ~mask["shoulder_r"]
    core["back"] = spine
    core = {k: [j for j in v if j in seg] for k, v in core.items()}
    return {"mask": mask, "core": core, "segments": seg, "forward": fwd}


def mirror_map(rig, topo, tol=MIRROR_TOL):
    """Welded vertex -> its mirror twin across the body's mid-plane (between the shoulder joints), -1 if none lies
    within tol * height; and the joint permutation that swaps _l and _r."""
    from scipy.spatial import cKDTree
    X = rig.bind[:, :3, 3]
    ul, ur = X[rig.joint("upperarm_l")], X[rig.joint("upperarm_r")]
    n = (ul - ur) / max(np.linalg.norm(ul - ur), 1e-12)
    c = (ul + ur) / 2
    Q = topo["Q"]
    d, i = cKDTree(Q).query(Q - 2 * ((Q - c) @ n)[:, None] * n)
    twin = np.where(d < tol * rig.height, i, -1)
    perm = np.arange(len(rig.joints))
    for k, nm in enumerate(rig.joint_names):
        for a, b in (("_l", "_r"), ("_r", "_l")):
            if nm.endswith(a) and rig.joint(nm[:-len(a)] + b) is not None:
                perm[k] = rig.joint(nm[:-len(a)] + b)
    return twin, perm


def region_static(rig, topo, R, Ww, seam_mis):
    """Per region: hard weight edges, UV-seam weight mismatch and the left/right weight mirror difference."""
    E, Q, K = topo["E"], topo["Q"], rig.W.shape[1]
    l0 = topo["l0"]
    A, B, Kb = drops(Ww, E, K)
    jump = Ww[A, Kb] if len(A) else np.zeros(0)
    twin, perm = mirror_map(rig, topo)
    ok = twin >= 0
    asym = np.full(len(Q), np.nan)
    asym[ok] = 0.5 * np.abs(Ww[ok] - Ww[twin[ok]][:, perm]).sum(1)
    mis_w = np.zeros(len(Q))
    np.maximum.at(mis_w, topo["inv"], seam_mis)
    out = {}
    for name, m in R["mask"].items():
        e_in = m[E[:, 0]] & m[E[:, 1]]
        st = 0.5 * np.abs(Ww[E[e_in, 0]] - Ww[E[e_in, 1]]).sum(1)
        dr = m[A] & m[B] if len(A) else np.zeros(0, bool)
        rec = {"vertices": int(m.sum()), "edges": int(e_in.sum()),
               "weight_step_p99": _r(_pct(st, 99)), "weight_step_max": _r(st.max() if len(st) else None),
               "share_step_ge_0.15": _r((st >= STEP_BIG).mean() if len(st) else None),
               "rank_drops": int(dr.sum()), "rank_drops_ge_0.05": int((jump[dr] >= 0.05).sum()) if len(jump) else 0,
               "median_jump_ratio": None,
               "seam_mismatch_max": _r(mis_w[m].max() if m.any() else None),
               "mirror_twins_share": _r(ok[m].mean() if m.any() else None),
               "mirror_weight_diff_p95": _r(_pct(asym[m & ok], 95)),
               "mirror_weight_diff_max": _r(np.nanmax(asym[m & ok]) if (m & ok).any() else None)}
        if dr.sum() >= 20:
            sub = rank_boundary(Ww, Q, E[e_in], l0[e_in], K)
            rec["median_jump_ratio"] = sub["median_jump_ratio"]
        out[name] = rec
    return out


class RegionAccumulator:
    """Per-clip region deformation, fed one posed frame at a time by deform_metrics."""

    def __init__(self, rig, topo, R):
        self.rig, self.topo, self.R = rig, topo, R
        H, Q, X = rig.height, topo["Q"], rig.bind[:, :3, 3]
        F, pairs, E = topo["F"], topo["pairs"], topo["E"]
        seg = R["segments"]
        self.rest = {}
        self.f_in, self.p_in, self.e_in = {}, {}, {}
        for name, m in R["mask"].items():
            core = R["core"][name]
            self.rest[name] = (np.min(np.stack([_seg_dist(Q[m], X[seg[j][0]], X[seg[j][1]]) for j in core], 1), 1)
                               if core and m.any() else None)
            self.f_in[name] = m[F].all(1)
            self.p_in[name] = self.f_in[name][pairs[:, 0]] & self.f_in[name][pairs[:, 1]] if len(pairs) else \
                np.zeros(0, bool)
            self.e_in[name] = m[E[:, 0]] & m[E[:, 1]]
        inv = topo["inv"]
        cnt = np.bincount(inv, minlength=topo["n"])
        self.seam_rows = np.flatnonzero(cnt[inv] > 1)              # UV-seam copies (and their partners)
        self.H = H

    def start(self):
        self.acc = {k: {"th": None, "th_mean": None, "area": None, "coll": None, "inv": None, "crease": 0.0,
                        "crease_t": None, "dis": 0.0, "seam_gap": 0.0} for k in self.R["mask"]}

    def frame(self, t, X, B, Xj, Mj_t, nt, at, inv_t, dth, dis):
        rig, topo, R, seg = self.rig, self.topo, self.R, self.R["segments"]
        a0 = np.linalg.norm(topo["n0"], axis=1)
        gap = None
        if len(self.seam_rows):
            Bs = rig.blend(Mj_t, idx=self.seam_rows)[0]
            Xs = np.einsum("vij,vj->vi", Bs[..., :3], rig.P[self.seam_rows]) + Bs[..., 3]
            g = np.linalg.norm(Xs - X[topo["inv"][self.seam_rows]], axis=1) / self.H
            gap = np.zeros(topo["n"])
            np.maximum.at(gap, topo["inv"][self.seam_rows], g)
        for name, m in R["mask"].items():
            a = self.acc[name]
            if not m.any():
                continue
            core = R["core"][name]
            if self.rest[name] is not None:
                th = np.min(np.stack([_seg_dist(X[m], Xj[seg[j][0]], Xj[seg[j][1]]) for j in core], 1), 1)
                ratio = th / np.maximum(self.rest[name], 1e-4 * self.H)
                a["th"] = ratio if a["th"] is None else np.minimum(a["th"], ratio)
                mean = float(ratio.mean())
                a["th_mean"] = mean if a["th_mean"] is None else min(a["th_mean"], mean)
            fi = self.f_in[name]
            if fi.any():
                ar = at[fi] / np.maximum(a0[fi], 1e-12)
                a["area"] = ar if a["area"] is None else np.minimum(a["area"], ar)
                a["coll"] = (ar < 0.1) if a["coll"] is None else (a["coll"] | (ar < 0.1))
                a["inv"] = inv_t[fi] if a["inv"] is None else (a["inv"] | inv_t[fi])
            pi = self.p_in[name]
            if len(pi) and pi.any():
                c = float(np.degrees(dth[pi].max()))
                if c > a["crease"]:
                    a["crease"], a["crease_t"] = c, t
            ei = self.e_in[name]
            if ei.any():
                a["dis"] = max(a["dis"], float(np.percentile(dis[ei], 99)))
            if gap is not None:
                a["seam_gap"] = max(a["seam_gap"], float(gap[m].max()))

    def result(self, times):
        out = {}
        for name, a in self.acc.items():
            if a["th"] is None and a["area"] is None:
                continue
            out[name] = {"thickness_p5": _r(_pct(a["th"], 5)) if a["th"] is not None else None,
                         "thickness_min": _r(a["th"].min()) if a["th"] is not None else None,
                         "thickness_mean_min": _r(a["th_mean"]),
                         "area_p5": _r(_pct(a["area"], 5)) if a["area"] is not None else None,
                         "collapsed": int(a["coll"].sum()) if a["coll"] is not None else 0,
                         "inverted": int(a["inv"].sum()) if a["inv"] is not None else 0,
                         "crease_max_deg": _r(a["crease"], 2),
                         "crease_at_s": _r(times[a["crease_t"]], 3) if a["crease_t"] is not None else None,
                         "disagreement_p99": _r(a["dis"]), "seam_gap_max": _r(a["seam_gap"], 5)}
        return out


def pose_mirror_gap(rig, topo, R, clips, fps=10, max_frames=48):
    """For clips that move both sides alike (mirror images, such as both arms raised): per region, how far each
    vertex lands from the mirror image of its twin, as a fraction of the height (max and 99th percentile over
    frames). A symmetric character with a symmetric skin scores about 0; a one-sided skin difference shows up here
    in motion even when the rest pose is symmetric."""
    twin, _ = mirror_map(rig, topo)
    X0 = rig.bind[:, :3, 3]
    ul, ur = X0[rig.joint("upperarm_l")], X0[rig.joint("upperarm_r")]
    n = (ul - ur) / max(np.linalg.norm(ul - ur), 1e-12)
    c = (ul + ur) / 2
    ok = twin >= 0
    mx = {k: 0.0 for k in R["mask"]}
    p99 = {k: 0.0 for k in R["mask"]}
    for clip in clips:
        times = rig.frames(clip, fps, lo=2, hi=max_frames)
        _, Mj = rig.pose(clip, times)
        for t in range(len(times)):
            B = rig.blend(Mj[t:t + 1], idx=topo["rep"])[0]
            X = np.einsum("vij,vj->vi", B[..., :3], topo["Q"]) + B[..., 3]
            Xm = X - 2 * ((X - c) @ n)[:, None] * n
            gap = np.full(len(X), np.nan)
            gap[ok] = np.linalg.norm(X[ok] - Xm[twin[ok]], axis=1) / rig.height
            for k, m in R["mask"].items():
                g = gap[m & ok]
                if len(g):
                    mx[k] = max(mx[k], float(g.max()))
                    p99[k] = max(p99[k], float(np.percentile(g, 99)))
    return {k: {"max": _r(mx[k], 5), "p99": _r(p99[k], 5)} for k in R["mask"]}


def posed_difference(rig, J2, W2, clips, fps=10, max_frames=48, masks=None, topo=None):
    """How far another skin (J2, W2 for the same vertices) puts the welded vertices from where the rig's own skin
    puts them, over the clips' frames, as a fraction of the height: rms, 99th percentile and max, for all vertices
    and per mask (welded-vertex masks such as regions()["mask"]). Rest pose excluded: weights alone never move
    the rest pose."""
    topo = topo or topology(rig)
    rep, Q, H = topo["rep"], topo["Q"], rig.height
    J2, W2 = np.asarray(J2)[rep], np.asarray(W2)[rep]
    masks = dict(masks or {})
    masks["all"] = np.ones(len(Q), bool)
    acc = {k: [] for k in masks}
    for clip in clips:
        times = rig.frames(clip, fps, lo=2, hi=max_frames)
        _, Mj = rig.pose(clip, times)
        for t in range(len(times)):
            Ba = rig.blend(Mj[t:t + 1], idx=rep)[0]
            Bb = rig.blend(Mj[t:t + 1], J=J2, W=W2)[0]
            d = np.linalg.norm(np.einsum("vij,vj->vi", Ba[..., :3] - Bb[..., :3], Q) + Ba[..., 3] - Bb[..., 3],
                               axis=1) / H
            for k, m in masks.items():
                if m.any():
                    acc[k].append(d[m])
    out = {}
    for k, v in acc.items():
        if not v:
            continue
        d = np.concatenate(v)
        out[k] = {"rms": _r(np.sqrt((d ** 2).mean()), 6), "p99": _r(_pct(d, 99), 6), "max": _r(d.max(), 6)}
    return out


LOW_BETTER = ("thickness_p5", "thickness_min", "thickness_mean_min", "area_p5")


def region_summary(static, per_clip):
    """Worst value over clips per region (and the clip it came from), and left against right."""
    worst = {}
    for name, st in static.items():
        row = dict(st)
        for k in ("thickness_p5", "thickness_mean_min", "area_p5", "collapsed", "inverted", "crease_max_deg",
                  "disagreement_p99", "seam_gap_max"):
            vals = [(c["regions"][name][k], c["name"]) for c in per_clip
                    if name in c.get("regions", {}) and c["regions"][name][k] is not None]
            if not vals:
                continue
            v, clip = (min if k in LOW_BETTER else max)(vals, key=lambda x: x[0])
            row[k], row[k + "_clip"] = v, clip
        worst[name] = row
    lr = {}
    for p in PAIRS:
        a, b = worst.get(f"{p}_l"), worst.get(f"{p}_r")
        if a is None or b is None:
            continue
        lr[p] = {k: [a.get(k), b.get(k)] for k in LR_KEYS + ("weight_step_max", "rank_drops_ge_0.05")}
        lr[p]["mirror_weight_diff_p95"] = a.get("mirror_weight_diff_p95")
    return {"worst": worst, "left_right": lr}


# ---------------------------------------------------------------- deformation
def deform_metrics(rig, clip, topo, fps=10, max_frames=48, regions_acc=None):
    times = rig.frames(clip, fps, lo=2, hi=max_frames)
    G, Mj = rig.pose(clip, times)
    if regions_acc is not None:
        regions_acc.start()
    rep, E, l0, F, pairs, th0, mid = (topo[k] for k in ("rep", "E", "l0", "F", "pairs", "th0", "mid"))
    Pw = rig.P[rep]
    n0 = topo["n0"]
    a0 = np.linalg.norm(n0, axis=1)
    strain_p99, strain_max, edge_max = 0.0, 0.0, np.zeros(len(E))
    inverted = np.zeros(len(F), bool)
    collapsed = np.zeros(len(F), bool)
    crease_share, crease_max, dis_p99 = [], 0.0, 0.0
    k1 = max(1, int(math.ceil(0.01 * len(pairs))))
    dth = np.zeros(len(pairs))
    for t in range(len(times)):
        B = rig.blend(Mj[t:t + 1], idx=rep)[0]
        X = np.einsum("vij,vj->vi", B[..., :3], Pw) + B[..., 3]
        s = np.abs(np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1) / l0 - 1)
        edge_max = np.maximum(edge_max, s)
        strain_p99 = max(strain_p99, float(np.percentile(s, 99)))
        strain_max = max(strain_max, float(s.max()))
        nt = _normals(X, F)
        Rt = (B[F[:, 0], :, :3] + B[F[:, 1], :, :3] + B[F[:, 2], :, :3]) / 3
        ne = np.einsum("fij,fj->fi", Rt, n0)
        at = np.linalg.norm(nt, axis=1)
        inv_t = ((nt * ne).sum(1) < 0) & (at > 1e-12) & (a0 > 1e-12)
        inverted |= inv_t
        collapsed |= at < 0.1 * a0
        if len(pairs):
            dth = np.abs(_angle(nt[pairs[:, 0]], nt[pairs[:, 1]]) - th0)
            tot = dth.sum()
            if tot > 1e-6:
                crease_share.append(float(np.sort(dth)[-k1:].sum() / tot))
            crease_max = max(crease_max, float(np.degrees(dth.max())))
        dis = np.linalg.norm(np.einsum("eij,ej->ei", B[E[:, 0]] - B[E[:, 1]], mid), axis=1) / l0
        dis_p99 = max(dis_p99, float(np.percentile(dis, 99)))
        if regions_acc is not None:
            regions_acc.frame(t, X, B, G[t, rig.joints][:, :3, 3], Mj[t:t + 1], nt, at, inv_t, dth, dis)
    out = {"name": clip.name, "frames": int(len(times)), "strain_p99": _r(strain_p99),
            "strain_max": _r(strain_max), "edges_stretched_over_25pct": int((edge_max > 0.25).sum()),
            "inverted_triangles": int(inverted.sum()), "collapsed_triangles": int(collapsed.sum()),
            "crease_top1_share": _r(np.mean(crease_share) if crease_share else None),
            "crease_max_deg": _r(crease_max, 2), "disagreement_p99": _r(dis_p99)}
    if regions_acc is not None:
        out["regions"] = regions_acc.result(times)
    return out


# ---------------------------------------------------------------- audit
def audit(raw, clips=None, deform_fps=10, curve_fps=60, hinges=None, rig=None, with_regions=True):
    rig = rig or ea.Rig(raw)
    topo = topology(rig)
    sel = [c for c in rig.clips if clips is None or c.name in clips]
    rep = {"tool": "fluidity_audit", "version": VERSION, "sha256": hashlib.sha256(raw).hexdigest(),
           "height_m": _r(rig.height), "vertices": int(len(rig.P)), "welded_vertices": int(topo["n"]),
           "triangles": int(len(rig.F)), "joints": int(len(rig.joints)), "clips": len(rig.clips),
           "clips_audited": len(sel)}
    rep["skin"] = skin_metrics(rig, topo, hinges)
    R = regions(rig, topo) if with_regions else None
    acc = RegionAccumulator(rig, topo, R) if R is not None else None
    cur = [curve_metrics(rig, c, curve_fps) for c in sel]
    dfm = [deform_metrics(rig, c, topo, deform_fps, regions_acc=acc) for c in sel]
    rep["curves"] = {"per_clip": cur, "summary": _curve_summary(cur)}
    rep["deform"] = {"per_clip": dfm, "summary": _deform_summary(dfm)}
    if R is not None:
        Ww = dense_weights(rig)[topo["rep"]]
        static = region_static(rig, topo, R, Ww, topo["seam_mismatch"])
        rep["regions"] = region_summary(static, dfm)
    else:
        rep["regions"] = None
    rep["flags"] = flags(rep)
    return rep


def _vals(rows, key):
    return [r[key] for r in rows if r.get(key) is not None]


def _curve_summary(cur):
    lj = [v for r in cur for v in (r.get("ldlj") or {}).values() if v is not None]
    rates = _vals(cur, "key_rate_hz")
    kinks = _vals(cur, "kink_p95_dps")
    return {"quat_sign_flips": int(sum(r["quat_sign_flips"] for r in cur)),
            "clips_with_flips": int(sum(1 for r in cur if r["quat_sign_flips"])),
            "stepped_channels": int(sum(r["stepped_channels"] for r in cur)),
            "scale_channels_animated": int(sum(r["scale_channels_animated"] for r in cur)),
            "key_rate_min_hz": _r(min(rates), 2) if rates else None,
            "kink_p95_dps_median": _r(float(np.median(kinks)), 1) if kinks else None,
            "kink_max_dps": _r(max(_vals(cur, "kink_max_dps") or [0]), 1),
            "ldlj_mean": _r(float(np.mean(lj)), 3) if lj else None,
            "stretch_max": _r(max(_vals(cur, "stretch_max") or [0])),
            "loop_pose_gap_max_deg": _r(max([r["loop"]["pose_gap_deg"] for r in cur if r.get("loop")] or [0]), 2),
            "pose_holds": int(sum(1 for r in cur if r.get("pose_hold")))}


def _deform_summary(dfm):
    cs = _vals(dfm, "crease_top1_share")
    return {"strain_p99_max": _r(max(_vals(dfm, "strain_p99") or [0])),
            "strain_max": _r(max(_vals(dfm, "strain_max") or [0])),
            "edges_stretched_over_25pct_max": int(max(_vals(dfm, "edges_stretched_over_25pct") or [0])),
            "inverted_triangles_max": int(max(_vals(dfm, "inverted_triangles") or [0])),
            "clips_with_inverted": int(sum(1 for r in dfm if r["inverted_triangles"])),
            "collapsed_triangles_max": int(max(_vals(dfm, "collapsed_triangles") or [0])),
            "crease_top1_share_mean": _r(float(np.mean(cs)) if cs else None),
            "crease_max_deg": _r(max(_vals(dfm, "crease_max_deg") or [0]), 2),
            "disagreement_p99_max": _r(max(_vals(dfm, "disagreement_p99") or [0]))}


def flags(rep):
    f = []
    cs, sk, ds = rep["curves"]["summary"], rep["skin"], rep["deform"]["summary"]
    if cs["quat_sign_flips"]:
        f.append(f"curves: {cs['quat_sign_flips']} quaternion sign flips between keys in {cs['clips_with_flips']} "
                 "clips (a spec player takes the short way; players that blend componentwise pop there)")
    if cs["stepped_channels"]:
        f.append(f"curves: {cs['stepped_channels']} animated rotation channels use STEP interpolation")
    if cs["key_rate_min_hz"] is not None and cs["key_rate_min_hz"] < 12:
        f.append(f"curves: a clip has only {cs['key_rate_min_hz']} keys per second")
    noisy = [r["name"] for r in rep["curves"]["per_clip"] if r.get("kink_p95_dps") and r.get("key_speed_p99_dps")
             and r["kink_p95_dps"] > 30 and r["kink_p95_dps"] >= 0.5 * r["key_speed_p99_dps"]]
    if noisy:
        f.append(f"curves: {len(noisy)} clips change speed sharply at their keys (95th-percentile kink at least half the "
                 f"clip's own key speed: noisy or under-sampled keys): {', '.join(noisy[:6])}")
    gaps = [r["name"] for r in rep["curves"]["per_clip"] if r.get("loop") and r["loop"]["pose_gap_deg"] > 2.0]
    if gaps:
        f.append(f"curves: {len(gaps)} clips end more than 2 degrees from their first pose (a pop if they loop): "
                 f"{', '.join(gaps[:6])}")
    if cs["stretch_max"] and cs["stretch_max"] > 0.02:
        f.append(f"curves: bones change length by up to {cs['stretch_max'] * 100:.1f}% in a clip")
    if cs["scale_channels_animated"]:
        f.append(f"curves: {cs['scale_channels_animated']} scale channels are animated")
    if sk["seam_mismatch"]["vertices_over_0.01"]:
        f.append(f"skin: {sk['seam_mismatch']['vertices_over_0.01']} UV-seam vertices have other weights than their "
                 "twin (the seam opens when the joint bends)")
    rb = sk["rank_boundary"]
    if rb["inferred_top4"] == "plain-like":
        f.append(f"skin: top-4 looks plain (median jump ratio {rb['median_jump_ratio']}, median jump "
                 f"{rb['median_jump']}): a bone "
                 "switches off in one step between neighbouring vertices")
    share = sk["weight_steps"][f"share_ge_{STEP_BIG}"]
    if share and share > 0.02:
        f.append(f"skin: {share * 100:.1f}% of edges carry a weight step of {STEP_BIG} or more")
    rw = sk.get("root_weight")
    if rw and rw["vertices_over_0.01"]:
        f.append(f"skin: the root bone carries weight on {rw['vertices_over_0.01']} vertices (up to {rw['max']}): they "
                 "stay with the floor bone, not the hips, when the pelvis moves")
    for name, h in sk["hinges"].items():
        if h["width_frac"] is not None and h["width_frac"] < 0.006 and h["vertices"] >= 8:
            f.append(f"skin: {name} blends over only {h['width_frac'] * 100:.2f}% of the height (a hard hinge)")
    if ds["inverted_triangles_max"]:
        f.append(f"deform: up to {ds['inverted_triangles_max']} triangles fold over in {ds['clips_with_inverted']} clips")
    if ds["edges_stretched_over_25pct_max"]:
        f.append(f"deform: up to {ds['edges_stretched_over_25pct_max']} edges stretch over 25% in a clip")
    f += region_flags(rep.get("regions"))
    return f


# review hints per region (V9.8); a hint names the clip with the worst value
REGION_FLAG = {"pinch": 0.5, "volume": 0.85, "crease": 90.0, "seam_gap": 0.002, "mirror": 0.1, "drops": 20}


def region_flags(reg):
    if not reg:
        return []
    f = []
    for name, w in reg["worst"].items():
        where = (lambda k: f" ({w.get(k + '_clip')})" if w.get(k + "_clip") else "")
        if w.get("inverted"):
            f.append(f"region {name}: {w['inverted']} triangles fold over{where('inverted')}")
        if w.get("collapsed"):
            f.append(f"region {name}: {w['collapsed']} triangles collapse below 10% of their area"
                     f"{where('collapsed')}")
        if w.get("thickness_p5") is not None and w["thickness_p5"] < REGION_FLAG["pinch"]:
            f.append(f"region {name}: pinches to {w['thickness_p5']:.2f} of its rest thickness (5th percentile)"
                     f"{where('thickness_p5')}")
        if w.get("thickness_mean_min") is not None and w["thickness_mean_min"] < REGION_FLAG["volume"]:
            f.append(f"region {name}: loses volume, mean thickness {w['thickness_mean_min']:.2f} of rest"
                     f"{where('thickness_mean_min')}")
        if w.get("crease_max_deg") is not None and w["crease_max_deg"] > REGION_FLAG["crease"]:
            f.append(f"region {name}: a crease opens {w['crease_max_deg']:.0f} degrees{where('crease_max_deg')}")
        if w.get("seam_gap_max") is not None and w["seam_gap_max"] > REGION_FLAG["seam_gap"]:
            f.append(f"region {name}: UV-seam copies move {w['seam_gap_max'] * 100:.2f}% of the height apart "
                     f"(a seam crack){where('seam_gap_max')}")
        if w.get("rank_drops_ge_0.05", 0) >= REGION_FLAG["drops"]:
            f.append(f"region {name}: {w['rank_drops_ge_0.05']} top-4 drops of 0.05 or more (hard weight edges)")
        if w.get("mirror_weight_diff_p95") is not None and w["mirror_weight_diff_p95"] > REGION_FLAG["mirror"] \
                and not name.endswith("_r"):
            f.append(f"region {name}: left and right weights differ by {w['mirror_weight_diff_p95']:.2f} "
                     "(95th percentile over mirror twins)")
    for pair, lr in reg["left_right"].items():
        a, b = lr["inverted"]
        if (a or 0) != (b or 0) and max(a or 0, b or 0) >= 5 and max(a or 0, b or 0) >= 2 * max(min(a or 0, b or 0), 1):
            ca = reg["worst"][f"{pair}_l"].get("inverted_clip") or "-"
            cb = reg["worst"][f"{pair}_r"].get("inverted_clip") or "-"
            f.append(f"left/right {pair}: folds {a} on the left ({ca}) against {b} on the right ({cb}); a one-sided "
                     "clip folds one side by design")
    return f


def region_table(reg):
    """Printable rows: one per region, worst over clips."""
    if not reg:
        return []
    cols = (("inverted", "fold", "{:>4}"), ("collapsed", "coll", "{:>4}"), ("thickness_p5", "th_p5", "{:>5.2f}"),
            ("thickness_mean_min", "th_mn", "{:>5.2f}"), ("area_p5", "ar_p5", "{:>5.2f}"),
            ("crease_max_deg", "crease", "{:>6.1f}"), ("disagreement_p99", "dis99", "{:>5.2f}"),
            ("seam_gap_max", "seam", "{:>6.4f}"), ("weight_step_max", "stepmx", "{:>6.3f}"),
            ("rank_drops_ge_0.05", "drops", "{:>5}"), ("mirror_weight_diff_p95", "mirr95", "{:>6.3f}"))
    out = ["region       " + " ".join(f"{h:>{max(4, len(h))}}" for _, h, _ in cols)]
    for name, w in reg["worst"].items():
        cells = []
        for k, h, fmt in cols:
            v = w.get(k)
            width = max(4, len(h))
            cells.append(f"{'-':>{width}}" if v is None else fmt.format(v).rjust(width))
        out.append(f"{name:<12} " + " ".join(cells))
    return out


# ---------------------------------------------------------------- compare
def same_curves(ra, rb, fps=30):
    """Clip by clip (same names), the largest rotation difference over joints animated in both (by joint name)."""
    out = []
    by_b = {c.name: c for c in rb.clips}
    for ca in ra.clips:
        cb = by_b.get(ca.name)
        if cb is None:
            continue
        rot_a = {ra.names[c.node]: c for c in ca.channels if c.path == "rotation"}
        rot_b = {rb.names[c.node]: c for c in cb.channels if c.path == "rotation"}
        common = sorted(set(rot_a) & set(rot_b))
        t0, t1 = max(ca.t0, cb.t0), min(ca.t1, cb.t1)
        times = np.linspace(t0, t1, max(2, int(round((t1 - t0) * fps)) + 1)) if t1 > t0 else np.array([t0])
        worst = 0.0
        for n in common:
            d = np.degrees(ea.qangle(ea.sample(rot_a[n], times), ea.sample(rot_b[n], times))).max()
            worst = max(worst, float(d))
        out.append({"clip": ca.name, "joints_compared": len(common), "rot_max_deg": _r(worst, 3),
                    "only_in_subject": len(set(rot_a) - set(rot_b)), "only_in_reference": len(set(rot_b) - set(rot_a)),
                    "duration_s": [_r(ca.duration), _r(cb.duration)]})
    return out


# (path in the report, label, True when a higher value is worse)
RANKED = [
    ("skin.root_weight.vertices_over_0.01", "vertices weighted to the floor root bone", True),
    ("skin.weight_steps.share_ge_0.05", "edges with a weight step of 0.05 or more", True),
    ("skin.weight_steps.share_ge_0.15", "edges with a weight step of 0.15 or more", True),
    ("skin.weight_steps.p99", "weight step across an edge, 99th percentile", True),
    ("skin.rank_boundary.median_jump", "weight a bone still has where top-4 drops it (median)", True),
    ("skin.rank_boundary.median_jump_ratio", "top-4 drop against the bone's own slope (median)", True),
    ("skin.rank_boundary.drops_with_jump_ge_0.05", "top-4 drops of 0.05 or more", True),
    ("skin.seam_mismatch.max", "weight difference between UV-seam twins", True),
    ("deform.summary.crease_top1_share_mean", "bending carried by the sharpest 1% of edges", True),
    ("deform.summary.crease_max_deg", "sharpest crease opened by a pose (degrees)", True),
    ("deform.summary.disagreement_p99_max", "transform disagreement across edges, 99th percentile", True),
    ("deform.summary.strain_p99_max", "edge stretch, 99th percentile (worst clip)", True),
    ("deform.summary.inverted_triangles_max", "triangles folded over (worst clip)", True),
    ("curves.summary.quat_sign_flips", "quaternion sign flips between keys", True),
    ("curves.summary.stepped_channels", "STEP rotation channels", True),
    ("curves.summary.kink_p95_dps_median", "kink at a key, 95th percentile (deg/s)", True),
    ("curves.summary.ldlj_mean", "path smoothness, LDLJ (higher is smoother)", False),
    ("curves.summary.key_rate_min_hz", "keys per second (lowest clip)", False),
    ("curves.summary.stretch_max", "bone stretch in a clip", True),
]


def _get(rep, path):
    """Value at a dotted path; a key may itself hold dots ("share_ge_0.05"): the longest matching key wins."""
    cur, parts = rep, path.split(".")
    i = 0
    while i < len(parts):
        if not isinstance(cur, dict):
            return None
        for j in range(len(parts), i, -1):
            k = ".".join(parts[i:j])
            if k in cur:
                cur, i = cur[k], j
                break
        else:
            return None
    return cur


REGION_RANKED = [("inverted", "triangles folded over", True), ("collapsed", "triangles collapsed", True),
                 ("thickness_p5", "thickness to its bones, 5th percentile of rest (pinch)", False),
                 ("thickness_mean_min", "mean thickness against rest (volume)", False),
                 ("area_p5", "triangle area, 5th percentile of rest", False),
                 ("crease_max_deg", "sharpest crease (degrees)", True),
                 ("disagreement_p99", "transform disagreement, 99th percentile", True),
                 ("seam_gap_max", "UV-seam crack (fraction of the height)", True),
                 ("weight_step_max", "largest weight step across an edge", True),
                 ("rank_drops_ge_0.05", "top-4 drops of 0.05 or more", True),
                 ("mirror_weight_diff_p95", "left/right weight difference, 95th percentile", True)]


def rank(ra, rb):
    rows = list(RANKED)
    for name in sorted(set(ra["skin"]["hinges"]) & set(rb["skin"]["hinges"])):
        rows.append((f"skin.hinges.{name}.width_frac", f"{name} blend width (fraction of the height)", False))
        rows.append((f"skin.hinges.{name}.blend_vertices", f"{name} vertices inside the blend", False))
    if ra.get("regions") and rb.get("regions"):
        for name in sorted(set(ra["regions"]["worst"]) & set(rb["regions"]["worst"])):
            for key, label, hw in REGION_RANKED:
                rows.append((f"regions.worst.{name}.{key}", f"{name}: {label}", hw))
    out = []
    for path, label, higher_worse in rows:
        a, b = _get(ra, path), _get(rb, path)
        if a is None or b is None:
            continue
        a, b = float(a), float(b)
        hi, lo = (a, b) if higher_worse else (b, a)
        if hi == lo:
            factor = 1.0
        elif lo <= 0:
            factor = float("inf") if hi > 0 else 1.0
        else:
            factor = hi / lo
        if not higher_worse and hi > 0 and lo <= 0:
            factor = 0.0
        out.append({"metric": path, "label": label, "subject": _r(a, 5), "reference": _r(b, 5),
                    "subject_worse_by": "inf" if factor == float("inf") else _r(factor, 3)})
    key = (lambda r: 1e9 if r["subject_worse_by"] == "inf" else r["subject_worse_by"])
    return sorted(out, key=key, reverse=True)


def compare(raw_a, raw_b, names=("subject", "reference"), **kw):
    ra_rig, rb_rig = ea.Rig(raw_a), ea.Rig(raw_b)
    a, b = audit(raw_a, rig=ra_rig, **kw), audit(raw_b, rig=rb_rig, **kw)
    curves = same_curves(ra_rig, rb_rig)
    same = [c for c in curves if c["rot_max_deg"] is not None and c["rot_max_deg"] < 0.05 and c["joints_compared"]]
    ranked = rank(a, b)
    worse = [r for r in ranked if r["subject_worse_by"] == "inf" or (r["subject_worse_by"] or 0) > 1.1]
    verdict = []
    if curves:
        verdict.append(f"{len(same)} of {len(curves)} clips with the same name have the same rotation curves "
                       "(within 0.05 degrees)" + (": what differs is the skin and the mesh, not the animation data"
                                                  if len(same) == len(curves) else ""))
    else:
        verdict.append("no clip names in common: curves not compared")
    for r in worse[:5]:
        verdict.append(f"{names[0]} worse: {r['label']}: {r['subject']} vs {r['reference']} "
                       f"(x{r['subject_worse_by']})")
    ta, tb = a["skin"]["rank_boundary"]["inferred_top4"], b["skin"]["rank_boundary"]["inferred_top4"]
    if ta != tb:
        verdict.append(f"top-4 from the weights: {names[0]} {ta}, {names[1]} {tb}")
    if a.get("regions") and b.get("regions"):
        for name in ("back", "shoulder_l", "shoulder_r", "upperarm_l", "upperarm_r"):
            wa, wb = a["regions"]["worst"].get(name), b["regions"]["worst"].get(name)
            if wa and wb:
                verdict.append(f"{name}: folds {wa.get('inverted')} vs {wb.get('inverted')}, crease "
                               f"{wa.get('crease_max_deg')} vs {wb.get('crease_max_deg')} deg, top-4 drops >= 0.05 "
                               f"{wa.get('rank_drops_ge_0.05')} vs {wb.get('rank_drops_ge_0.05')}")
    return {"tool": "fluidity_audit compare", "version": VERSION, "names": list(names), "subject": a,
            "reference": b, "same_curves": curves, "ranked": ranked, "verdict": verdict}


# ---------------------------------------------------------------- command line
def _opt(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] not in ("audit", "compare") or (a[0] == "compare" and len(a) < 3):
        print(__doc__)
        return 2
    clips = _opt(a, "--clips")
    kw = {"clips": clips.split(",") if clips else None, "deform_fps": float(_opt(a, "--deform-fps", 10)),
          "with_regions": "--no-regions" not in a}
    try:
        if a[0] == "audit":
            raw = Path(a[1]).read_bytes()
            rep = audit(raw, **kw)
            rep["file"] = Path(a[1]).name
            s, d, k = rep["curves"]["summary"], rep["deform"]["summary"], rep["skin"]
            print(f"FLUIDITY {rep['file']}: {rep['clips_audited']} clips, {rep['vertices']} vertices; "
                  f"top-4 {k['rank_boundary']['inferred_top4']}; weight steps >= 0.05 on "
                  f"{(k['weight_steps']['share_ge_0.05'] or 0) * 100:.1f}% of edges; flips {s['quat_sign_flips']}; "
                  f"crease share {d['crease_top1_share_mean']}; folded triangles (worst clip) {d['inverted_triangles_max']}")
            for x in rep["flags"]:
                print("  - " + x)
            for line in region_table(rep.get("regions")):
                print("  " + line)
        else:
            names = tuple((_opt(a, "--names") or "subject,reference").split(",")[:2])
            rep = compare(Path(a[1]).read_bytes(), Path(a[2]).read_bytes(), names=names, **kw)
            rep["files"] = [Path(a[1]).name, Path(a[2]).name]
            print(f"FLUIDITY COMPARE {names[0]} ({rep['files'][0]}) vs {names[1]} ({rep['files'][1]}):")
            for x in rep["verdict"]:
                print("  - " + x)
    except (ea.AnimError, KeyError, ValueError, IndexError) as e:
        print(f"FLUIDITY ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    out = _opt(a, "--json")
    if out:
        Path(out).write_text(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
