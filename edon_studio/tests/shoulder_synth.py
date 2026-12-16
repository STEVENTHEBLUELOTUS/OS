"""A single-surface humanoid with real shoulders, armpits and a back, rigged by the production pipeline (V9.8).

Sofia's back/arms/shoulders brief (Steven 12-16). Her files are not in this session, so this fixture rebuilds the
path her rig took (V9.3 records: bone heat on a voxel proxy, 43 clips, top-4 kept "plain" by a 1-clip margin, the
elders "continuous"):
- humanoid_glb(): the V9.2.11 capsule figure's proportions (tests/fitrig_synth.py, A-pose, arms 45 degrees down) as ONE
  closed surface: a smooth union of the capsules (signed distance), meshed by naive surface nets on a grid symmetric
  about x = 0, so the figure is mirror-symmetric and the shoulders blend into the chest and back like a real mesh
  (the capsule figure's parts only intersect);
- heat_weights() / heat_npz(): Blender's bone heat (Baran and Popovic's Pinocchio, as ARMATURE_AUTO computes it)
  re-done in numpy on the fitted skeleton: each vertex is heated by its nearest bone segments that it can see
  (visibility through the signed distance), the cotangent Laplacian diffuses the heat, and Blender's heat limit
  drops weights under 0.025 and fades them to 0.05; so five or more bones overlap at the shoulders, the armpits and
  the upper back, as on Sofia's dense heat-weighted mesh. asym moves the right shoulder's heat source (a one-sided
  fit or heat difference);
- rig(): edon_fit_rig.build on that mesh with those weights: the real heat path (far-influence rejection, arm fade,
  smoothing, knee/ankle/elbow blends, rigid hands, top-4), then symmetric test clips appended: ArmsRaise,
  ArmsForward, ElbowBend, ForearmTwist, SpineBend, SpineTwist, Shrug, HipTilt (2 s loops, both sides mirrored
  except the spine twist, which turns one way), on top of the template's TPose (the A-pose arms lifted to T) and
  Wave (left arm raised).
SYNTHETIC: a capsule figure, not Sofia's mesh; it reproduces the mechanism, not her numbers.
"""
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_anim as ea  # noqa: E402
import edon_fit_rig as fr  # noqa: E402
import fitrig_synth as fs  # noqa: E402
from edon_gltf_fix import append_animation  # noqa: E402

FIG = dict(drop=45.0, scale=1.08, arm_scale=1.1)


def _seg(X, a, b):
    ab = b - a
    t = np.clip(((X - a) @ ab) / max(float(ab @ ab), 1e-12), 0, 1)
    return np.linalg.norm(X - (a + t[:, None] * ab), axis=1)


def sdf(X, parts, k=0.025):
    """Smooth union (log-sum-exp, blend radius k) of the capsules' signed distances."""
    d = np.stack([_seg(X, a, b) - r for a, b, r, _ in parts], 1)
    m = d.min(1, keepdims=True)
    return (m - k * np.log(np.exp(-(d - m) / k).sum(1, keepdims=True)))[:, 0]


def surface_nets(f, origin, h):
    """Naive surface nets: one vertex per sign-changing cell (mean of its edge crossings), one quad per
    sign-changing grid edge; returns (V, F) with outward winding."""
    nx, ny, nz = f.shape
    offs = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    fv = np.stack([f[o[0]:nx - 1 + o[0], o[1]:ny - 1 + o[1], o[2]:nz - 1 + o[2]] for o in offs], -1)
    neg = fv < 0
    active = neg.any(-1) & ~neg.all(-1)
    ci = np.argwhere(active)
    idx = -np.ones(active.shape, np.int64)
    idx[tuple(ci.T)] = np.arange(len(ci))
    fa = fv[active]
    acc, cnt = np.zeros((len(ci), 3)), np.zeros(len(ci))
    for a in range(8):
        for b in range(a + 1, 8):
            if np.abs(offs[a] - offs[b]).sum() != 1:
                continue
            m = (fa[:, a] < 0) != (fa[:, b] < 0)
            t = fa[m, a] / (fa[m, a] - fa[m, b])
            acc[m] += offs[a] + t[:, None] * (offs[b] - offs[a])
            cnt[m] += 1
    V = origin + (ci + acc / cnt[:, None]) * h
    s = f < 0
    F = []
    for ax in range(3):
        u, v = [d for d in range(3) if d != ax]
        rng = [np.arange(f.shape[d] - 1) if d == ax else np.arange(1, f.shape[d] - 1) for d in range(3)]
        Pt = np.stack(np.meshgrid(*rng, indexing="ij"), -1).reshape(-1, 3)
        e = np.eye(3, dtype=int)[ax]
        a_in = s[tuple(Pt.T)]
        m = a_in != s[tuple((Pt + e).T)]
        Pt, a_in = Pt[m], a_in[m]
        du, dv = np.eye(3, dtype=int)[u], np.eye(3, dtype=int)[v]
        q = np.stack([idx[tuple(c.T)] for c in (Pt - du - dv, Pt - dv, Pt, Pt - du)], 1)
        right = np.cross(du, dv) @ e > 0                          # quad normal (u x v) along +ax
        keep = a_in == right                                      # outward = from inside to outside
        q[~keep] = q[~keep][:, ::-1]
        F.append(np.r_[q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    F = np.vstack(F)
    if (np.einsum("ij,ij->i", V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]]))).sum() < 0:
        F = F[:, ::-1]
    return V, F


def figure(h=0.02, k=0.025):
    pose = fs.character_pose(**FIG)
    parts = fs._parts(pose, scale=FIG["scale"])
    lo = np.array([-1.0, -0.12, -0.32])
    hi = np.array([1.0, 2.05, 0.36])
    n = np.ceil((hi - lo) / h).astype(int) + 1
    n[0] += (n[0] + 1) % 2                                        # odd count: a grid point column at x = 0
    lo[0] = -(n[0] - 1) * h / 2
    g = [lo[d] + np.arange(n[d]) * h for d in range(3)]
    X = np.stack(np.meshgrid(*g, indexing="ij"), -1).reshape(-1, 3)
    f = sdf(X, parts, k).reshape(n)
    V, F = surface_nets(f, lo, h)
    return V, F, pose


def humanoid_glb(h=0.02, k=0.025):
    V, F, pose = figure(h, k)
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Body", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, V.astype("<f4"), 5126, "VEC3", 34962, True)
    ia = fs._acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "Body", "primitives": [{"attributes": {"POSITION": pa}, "indices": ia}]})
    return fs._glb(g, chunks), V.astype("<f4").astype(float), pose


def bones(G, parent, names):
    """Bone segments as Blender makes them from the fitted joints: head at the joint, tail at the child most in
    line with the bone (a leaf continues its parent's direction for its parent's length). The root (at the floor)
    gets no heat source."""
    pos = G[:, :3, 3]
    segs = {}
    for k, n in enumerate(names):
        if parent[k] < 0:
            continue
        kids = [c for c in range(len(names)) if parent[c] == k]
        d_in = pos[k] - pos[parent[k]]
        if kids:
            u = d_in / max(np.linalg.norm(d_in), 1e-9)
            c = max(kids, key=lambda c: (pos[c] - pos[k]) @ u / max(np.linalg.norm(pos[c] - pos[k]), 1e-9))
            segs[n] = (pos[k].copy(), pos[c].copy())
        else:
            segs[n] = (pos[k].copy(), pos[k] + d_in)
    return segs


def _laplacian(V, F):
    """Cotangent Laplacian (half cotangent weights) and barycentric vertex areas."""
    from scipy import sparse
    n = len(V)
    i, j, k = F.T

    def cot(a, b, c):
        u, v = V[b] - V[a], V[c] - V[a]
        return (u * v).sum(1) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12)
    ci, cj, ck = cot(i, j, k), cot(j, k, i), cot(k, i, j)
    rows, cols = np.r_[j, k, k, i, i, j], np.r_[k, j, i, k, j, i]
    Wc = sparse.coo_matrix((0.5 * np.r_[ci, ci, cj, cj, ck, ck], (rows, cols)), shape=(n, n)).tocsr()
    L = sparse.diags(np.asarray(Wc.sum(1)).ravel()) - Wc
    area = 0.5 * np.linalg.norm(np.cross(V[j] - V[i], V[k] - V[i]), axis=1)
    return L, np.bincount(F.ravel(), np.repeat(area / 3, 3), n)


def heat_weights(V, F, segs, inside, eps=1e-4):
    """Bone heat (Baran and Popovic 2007, as Blender's automatic weights solve it): every vertex is heated by its
    nearest bone (ties shared) when the straight line to that bone stays inside the body, H = 1 / d^2, and each
    bone's weight solves (L + A H) w = A H p on the surface; weights under 0.025 are dropped and those up to 0.05
    faded (Blender's heat limit). inside(X) is the body's signed distance (negative inside)."""
    from scipy.sparse.linalg import factorized
    names = list(segs)
    Dist = np.stack([_seg(V, a, b) for a, b in segs.values()], 1)
    near = Dist.min(1)
    close = Dist <= near[:, None] * (1 + eps)
    vis = np.zeros_like(close)
    ts = np.linspace(0.1, 1.0, 12)
    for b, (a, c) in enumerate(segs.values()):
        rows = np.flatnonzero(close[:, b])
        if not len(rows):
            continue
        ab = c - a
        t = np.clip(((V[rows] - a) @ ab) / max(float(ab @ ab), 1e-12), 0, 1)
        tgt = a + t[:, None] * ab
        S = V[rows, None] + ts[None, :, None] * (tgt - V[rows])[:, None]
        vis[rows, b] = (inside(S.reshape(-1, 3)).reshape(len(rows), len(ts)) < 0.004).all(1)
    src = close & vis
    cnt = src.sum(1)
    Hd = np.where(cnt > 0, cnt / np.maximum(near, 1e-4) ** 2, 0.0)
    L, A = _laplacian(V, F)
    from scipy import sparse
    solve = factorized((L + sparse.diags(A * Hd)).tocsc())
    p = src / np.maximum(cnt, 1)[:, None]
    W = np.stack([solve(A * Hd * p[:, b]) for b in range(len(names))], 1)
    W = np.where(W < 0.025, 0.0, np.where(W < 0.05, (W - 0.025) / 0.025 * 0.05, W))
    return W, names


def heat_npz(path, P, F, segs, inside, asym=0.0):
    """Write the heat weights in blender_heat_weights.py's npz layout. asym moves the right shoulder joint (the
    right upper arm's head and the right clavicle's tail) by (-asym, +asym, 0) for the heat only."""
    if asym:
        segs = dict(segs)
        shift = np.array([-asym, asym, 0.0])
        a, b = segs["upperarm_r"]
        segs["upperarm_r"] = (a + shift, b)
        a, b = segs["clavicle_r"]
        segs["clavicle_r"] = (a, b + shift)
    W, names = heat_weights(P, F, segs, inside)
    np.savez(path, positions=P.astype(np.float32), weights=W.astype(np.float32), names=np.array(names))


def _q(axis, ang):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    return np.r_[axis * math.sin(ang / 2), math.cos(ang / 2)]


CLIPS = {   # name: [(joint, world axis for the left side, peak degrees)]; the right side is mirrored
    "ArmsRaise": [("upperarm_l", (0, 0, 1), 100)],
    "ArmsForward": [("upperarm_l", (1, 0, 0), -90)],
    "ElbowBend": [("lowerarm_l", (0, 1, 0), 120)],
    "ForearmTwist": [("hand_l", "bone", 90)],
    "SpineBend": [("spine_01", (1, 0, 0), 15), ("spine_02", (1, 0, 0), 15), ("spine_03", (1, 0, 0), 15)],
    "SpineTwist": [("spine_01", (0, 1, 0), 15), ("spine_02", (0, 1, 0), 15), ("spine_03", (0, 1, 0), 15)],
    "Shrug": [("clavicle_l", (0, 0, 1), 25)],
    "HipTilt": [("pelvis", (1, 0, 0), 20)],      # the pelvis tips forward: hips and thighs follow it, the root not
}


def add_clips(raw, clips=CLIPS, rate=30, seconds=2.0):
    """Append mirrored 2 s loops (0 -> peak -> 0) as full local rotations of the rig's joint nodes."""
    rig = ea.Rig(raw)
    G0 = rig.world(rig.t0[None], rig.q0[None], rig.s0[None])[0]
    times = np.linspace(0, seconds, int(round(seconds * rate)) + 1)
    amt = np.sin(np.pi * times / seconds) ** 2
    for name, moves in clips.items():
        chans = []
        for joint, axis, deg in moves:
            for side in (("l", "r") if joint.endswith("_l") else ("",)):
                jn = joint[:-1] + side if side else joint
                node = rig.names.index(jn)
                Rp = G0[rig.parent[node], :3, :3] if rig.parent[node] >= 0 else np.eye(3)
                if axis == "bone":                                # roll about the left bone's own direction
                    ln = rig.names.index(joint)
                    kid = [c for c in range(len(rig.names)) if rig.parent[c] == ln]
                    ax_w = G0[kid[0], :3, 3] - G0[ln, :3, 3] if kid else G0[ln, :3, 0]
                else:
                    ax_w = np.array(axis, float)
                if side == "r":                                   # mirror x: a rotation axis (x,y,z) -> (x,-y,-z)
                    ax_w = ax_w * np.array([1, -1, -1])
                ax_p = Rp.T @ ax_w                                # the world axis in the parent's frame
                q = np.array([ea.qmul(_q(ax_p, math.radians(deg) * a), rig.q0[node]) for a in amt])
                chans.append((int(node), "rotation", ea.qnorm(q)))
        raw = append_animation(raw, name, times, chans)
    return raw


_PREPARED = {}


def prepared(h=0.02, asym=0.0):
    """(static GLB, template GLB, heat npz bytes) for one grid size and asymmetry, computed once per process."""
    key = (h, asym)
    if key not in _PREPARED:
        glb, P, pose = humanoid_glb(h)
        V, F, _ = figure(h)
        parts = fs._parts(pose, scale=FIG["scale"])
        tpl_glb = fs.template_glb()
        _, _, (_, _, G, tpl) = fr.build(glb, tpl_glb)
        segs = bones(G, tpl.parent, tpl.names)
        with tempfile.TemporaryDirectory() as t:
            npz = Path(t) / "heat.npz"
            heat_npz(npz, P, F, segs, lambda X: sdf(X, parts), asym=asym)
            _PREPARED[key] = (glb, tpl_glb, npz.read_bytes())
    return _PREPARED[key]


def rig(top4="plain", h=0.02, asym=0.0, hinges=None, clips=True, heat=None, **build_kw):
    """The production order (rig_batch.py): fit and template-transfer build, bone heat on the fitted skeleton,
    final build with the heat weights; then the test clips. top4 "plain" with far_fade 0 is the path Sofia's V9.3
    rig took; build_kw go to edon_fit_rig.build (far_fade=..., ...). heat: npz bytes to use instead of this
    module's heat solve (e.g. Blender's, from acceptance/blender_heat_weights.py on the same mesh)."""
    glb, tpl_glb, own = prepared(h, asym)
    heat = own if heat is None else heat
    with tempfile.TemporaryDirectory() as t:
        npz = Path(t) / "heat.npz"
        npz.write_bytes(heat)
        old = fr.HINGES
        if hinges is not None:
            fr.HINGES = hinges
        try:
            out, rep, extra = fr.build(glb, tpl_glb, heat=str(npz), top4_mode=top4, **build_kw)
        finally:
            fr.HINGES = old
    return (add_clips(out) if clips else out), rep
