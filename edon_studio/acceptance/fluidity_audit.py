"""Animation fluidity audit (V9.7; Sigma, 2026-12-14: "lady Sofia should move fluid like the elder").

  python3 -I acceptance/fluidity_audit.py audit RIG.glb [--json OUT.json] [--clips A,B] [--deform-fps 10]
  python3 -I acceptance/fluidity_audit.py compare SUBJECT.glb REFERENCE.glb [--json OUT.json]
                                                  [--names Sofia,Elder] [--clips A,B] [--deform-fps 10]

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
VERSION = "9.7"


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


# ---------------------------------------------------------------- deformation
def deform_metrics(rig, clip, topo, fps=10, max_frames=48):
    times = rig.frames(clip, fps, lo=2, hi=max_frames)
    _, Mj = rig.pose(clip, times)
    rep, E, l0, F, pairs, th0, mid = (topo[k] for k in ("rep", "E", "l0", "F", "pairs", "th0", "mid"))
    Pw = rig.P[rep]
    n0 = topo["n0"]
    a0 = np.linalg.norm(n0, axis=1)
    strain_p99, strain_max, edge_max = 0.0, 0.0, np.zeros(len(E))
    inverted = np.zeros(len(F), bool)
    collapsed = np.zeros(len(F), bool)
    crease_share, crease_max, dis_p99 = [], 0.0, 0.0
    k1 = max(1, int(math.ceil(0.01 * len(pairs))))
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
        inverted |= ((nt * ne).sum(1) < 0) & (at > 1e-12) & (a0 > 1e-12)
        collapsed |= at < 0.1 * a0
        if len(pairs):
            dth = np.abs(_angle(nt[pairs[:, 0]], nt[pairs[:, 1]]) - th0)
            tot = dth.sum()
            if tot > 1e-6:
                crease_share.append(float(np.sort(dth)[-k1:].sum() / tot))
            crease_max = max(crease_max, float(np.degrees(dth.max())))
        dis = np.linalg.norm(np.einsum("eij,ej->ei", B[E[:, 0]] - B[E[:, 1]], mid), axis=1) / l0
        dis_p99 = max(dis_p99, float(np.percentile(dis, 99)))
    return {"name": clip.name, "frames": int(len(times)), "strain_p99": _r(strain_p99),
            "strain_max": _r(strain_max), "edges_stretched_over_25pct": int((edge_max > 0.25).sum()),
            "inverted_triangles": int(inverted.sum()), "collapsed_triangles": int(collapsed.sum()),
            "crease_top1_share": _r(np.mean(crease_share) if crease_share else None),
            "crease_max_deg": _r(crease_max, 2), "disagreement_p99": _r(dis_p99)}


# ---------------------------------------------------------------- audit
def audit(raw, clips=None, deform_fps=10, curve_fps=60, hinges=None, rig=None):
    rig = rig or ea.Rig(raw)
    topo = topology(rig)
    sel = [c for c in rig.clips if clips is None or c.name in clips]
    rep = {"tool": "fluidity_audit", "version": VERSION, "sha256": hashlib.sha256(raw).hexdigest(),
           "height_m": _r(rig.height), "vertices": int(len(rig.P)), "welded_vertices": int(topo["n"]),
           "triangles": int(len(rig.F)), "joints": int(len(rig.joints)), "clips": len(rig.clips),
           "clips_audited": len(sel)}
    rep["skin"] = skin_metrics(rig, topo, hinges)
    cur = [curve_metrics(rig, c, curve_fps) for c in sel]
    dfm = [deform_metrics(rig, c, topo, deform_fps) for c in sel]
    rep["curves"] = {"per_clip": cur, "summary": _curve_summary(cur)}
    rep["deform"] = {"per_clip": dfm, "summary": _deform_summary(dfm)}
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
    for name, h in sk["hinges"].items():
        if h["width_frac"] is not None and h["width_frac"] < 0.006 and h["vertices"] >= 8:
            f.append(f"skin: {name} blends over only {h['width_frac'] * 100:.2f}% of the height (a hard hinge)")
    if ds["inverted_triangles_max"]:
        f.append(f"deform: up to {ds['inverted_triangles_max']} triangles fold over in {ds['clips_with_inverted']} clips")
    if ds["edges_stretched_over_25pct_max"]:
        f.append(f"deform: up to {ds['edges_stretched_over_25pct_max']} edges stretch over 25% in a clip")
    return f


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


def rank(ra, rb):
    rows = list(RANKED)
    for name in sorted(set(ra["skin"]["hinges"]) & set(rb["skin"]["hinges"])):
        rows.append((f"skin.hinges.{name}.width_frac", f"{name} blend width (fraction of the height)", False))
        rows.append((f"skin.hinges.{name}.blend_vertices", f"{name} vertices inside the blend", False))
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
    kw = {"clips": clips.split(",") if clips else None, "deform_fps": float(_opt(a, "--deform-fps", 10))}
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
