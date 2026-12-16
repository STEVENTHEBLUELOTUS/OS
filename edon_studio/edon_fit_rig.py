#!/usr/bin/env python3
"""edon_fit_rig.py - fitted UAL65 rig for A-pose characters (V9.2.11).

Why: the V9.2.2 transfer scales the character to the template's height and copies weights from
the nearest point of the template body. The template stands in a T-pose (arms horizontal) and
Meshy characters stand in an A-pose (arms ~45 degrees down), so a character's arm lies next to
the template's ribs: the arm skin gets spine/clavicle weights and the side of the chest follows
the arm ("the ribs are kinda merging with the arms").

What this does instead (geometry is never changed or decimated; only a skin and clips are added):
 1. landmarks(): finds the character's joints from its own surface (front silhouette rows for the
    armpits, arms, crotch and legs; 3-D cross-section centroids for the joint centres).
 2. fit_bind(): poses and resizes the template skeleton onto those joints (the bind pose). Each
    joint keeps the template's local rotation plus a swing that aims it at its child, so a clip's
    rotations still mean the same thing; bone lengths become the character's.
 3. transfer_weights(): poses the template body into that bind pose with its own weights and copies
    weights from the nearest point of the posed body, then smooths them along mesh edges.
 4. retarget_translations(): keeps every clip rotation; translations are rescaled per joint to the
    character's bone lengths (root and pelvis motion by the leg-length ratio).

CLI: python3 -I edon_fit_rig.py TEMPLATE.glb STATIC.glb OUT.glb [--report R.json] [--png P.png]
     [--smooth N|auto] [--heat HEAT.npz] [--heat-smooth N|auto] [--markers ARMS.json] [--name NAME]
     [--heat-allow-missing bone,bone]   (bones a character may leave empty, e.g. a hand fused to the thigh)
     [--top4 smooth|continuous|plain]    (how the four influences per vertex are kept; default smooth)
     [--far-fade F]                      (a heat bone fades out between (0.2 - F) H and (0.2 + F) H from the vertex;
                                          default 0.05; 0 = the V9.3 hard cut at 0.2 H)
V9.8 (Sofia's back/arms/shoulders brief): the command line defaults to --top4 smooth --far-fade 0.05 (top4_smooth,
reject_far_influences). "--top4 continuous --far-fade 0" rebuilds a V9.3 rig, "--top4 plain --far-fade 0" Sofia's.
The Python build() keeps its V9.3 defaults (continuous, no fade) so older callers get the same bytes.
Needs NumPy and SciPy (KD-tree, sparse matrices, morphology).
"""
import json
import math
import os
import struct
import sys
import zlib

import numpy as np

if __name__ == "__main__":  # python3 -I does not put the script's own (trusted) folder on sys.path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from edon_gltf_fix import read_glb, repair_degenerate_tangents, write_glb  # noqa: E402


class FitRigError(Exception):
    pass


_DT = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_N = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
LIMB_SIDES = ("l", "r")
# Elbow and wrist as fractions of the shoulder->fingertip length. Human proportions (Drillis & Contini:
# upper arm 0.186, forearm 0.146, hand 0.108 of stature); the template's own arm has an upper arm as long as
# its forearm, which put the elbow at the sleeve hem and made the arm fold above the real elbow.
ARM_FRACTIONS = (0.186 / 0.440, 0.332 / 0.440)
KNEE_FRACTION = 0.5    # knee at the middle of hip->ankle (thigh 0.245, shank 0.246 of stature)
# Shoulder joint = the armpit point projected on the upper-arm axis, moved up the axis by this many
# arm radii. It depends on how far the arm hangs below horizontal (degrees); measured by posing the
# production template's own body at each angle and locating its known joint (tests/test_fit_rig_v9211.py).
SHOULDER_UP_TABLE = ((20, 0.21), (30, 0.37), (40, 0.58), (45, 0.655), (50, 0.735), (60, 0.905), (70, 1.835))


# ---------------------------------------------------------------- glTF and rotation helpers
def accessor(g, blob, i):
    a = g["accessors"][i]
    if "sparse" in a or "bufferView" not in a:
        raise FitRigError(f"accessor {i}: sparse or bufferView-less accessors are not supported")
    v = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(_DT[a["componentType"]])
    n = _N[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride") or dt.itemsize * n
    arr = np.ndarray((a["count"], n), dt, buffer=blob, offset=start, strides=(stride, dt.itemsize))
    out = np.array(arr, dtype=np.float64)
    if a.get("normalized") and dt.kind in "iu":
        out /= np.iinfo(dt).max
    return out


def quat_to_mat(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_to_quat(R):
    m = np.asarray(R, float)
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s]
    q = np.asarray(q)
    q /= np.linalg.norm(q)
    return q if q[3] >= 0 else -q


def rot_between(a, b):
    """Smallest rotation matrix taking direction a onto direction b."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -1 + 1e-9:
        axis = np.cross(a, [1.0, 0, 0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0, 1.0, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def fk(parent, order, R, t):
    G = np.zeros((len(parent), 4, 4))
    for k in order:
        L = np.eye(4)
        L[:3, :3] = R[k]
        L[:3, 3] = t[k]
        G[k] = L if parent[k] < 0 else G[parent[k]] @ L
    return G


def topo_order(parent):
    order, seen = [], set()

    def visit(k):
        if k in seen:
            return
        if parent[k] >= 0:
            visit(parent[k])
        seen.add(k)
        order.append(k)
    for k in range(len(parent)):
        visit(k)
    return order


# ---------------------------------------------------------------- template
class Template:
    """UAL65 production template: skeleton (rest == bind), skinned body and clips."""

    def __init__(self, data: bytes):
        g, blob = read_glb(data)
        self.g, self.blob = g, blob
        skin = g["skins"][0]
        self.node_ids = list(skin["joints"])
        self.names = [g["nodes"][i].get("name", "") for i in self.node_ids]
        if len(set(self.names)) != len(self.names):
            raise FitRigError("template joint names are not unique")
        self.k = {n: i for i, n in enumerate(self.names)}
        k_of = {n: i for i, n in enumerate(self.node_ids)}
        self.parent = np.full(len(self.node_ids), -1)
        for i, n in enumerate(self.node_ids):
            for c in g["nodes"][n].get("children", []):
                if c in k_of:
                    self.parent[k_of[c]] = i
        self.order = topo_order(self.parent)
        par_of = {c: i for i, nd in enumerate(g["nodes"]) for c in nd.get("children", [])}
        for i, n in enumerate(self.node_ids):
            if self.parent[i] < 0:
                a = par_of.get(n)
                while a is not None:
                    nd = g["nodes"][a]
                    if "matrix" in nd or nd.get("translation", [0, 0, 0]) != [0, 0, 0] or \
                            nd.get("rotation", [0, 0, 0, 1]) != [0, 0, 0, 1] or nd.get("scale", [1, 1, 1]) != [1, 1, 1]:
                        raise FitRigError("template skeleton has a transformed ancestor node")
                    a = par_of.get(a)
        n = len(self.node_ids)
        self.t = np.zeros((n, 3))
        self.R = np.tile(np.eye(3), (n, 1, 1))
        for i, nid in enumerate(self.node_ids):
            nd = g["nodes"][nid]
            if "matrix" in nd:
                raise FitRigError("template joints with a matrix are not supported")
            if not np.allclose(nd.get("scale", [1, 1, 1]), 1, atol=1e-5):
                raise FitRigError("template joints must not be scaled")
            self.t[i] = nd.get("translation", [0, 0, 0])
            self.R[i] = quat_to_mat(nd.get("rotation", [0, 0, 0, 1]))
        self.G = fk(self.parent, self.order, self.R, self.t)
        self.ibm = accessor(g, blob, skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        err = np.abs(self.G @ self.ibm - np.eye(4)).max()
        if err > 1e-4:
            raise FitRigError(f"template bind pose differs from its rest pose ({err:.2g})")
        self.pos = self.G[:, :3, 3]
        # body: the skinned mesh with the most vertices
        best = None
        for nd in g["nodes"]:
            if "mesh" in nd and "skin" in nd:
                cnt = sum(g["accessors"][p["attributes"]["POSITION"]]["count"]
                          for p in g["meshes"][nd["mesh"]]["primitives"])
                if best is None or cnt > best[0]:
                    best = (cnt, nd["mesh"])
        if best is None:
            raise FitRigError("template has no skinned body mesh")
        P, F, J, W = [], [], [], []
        base = 0
        for p in g["meshes"][best[1]]["primitives"]:
            at = p["attributes"]
            if not all(k in at for k in ("POSITION", "JOINTS_0", "WEIGHTS_0")):
                continue
            pp = accessor(g, blob, at["POSITION"])
            ii = accessor(g, blob, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p \
                else np.arange(len(pp)).reshape(-1, 3)
            P.append(pp)
            F.append(ii + base)
            J.append(accessor(g, blob, at["JOINTS_0"]).astype(np.int64))
            W.append(accessor(g, blob, at["WEIGHTS_0"]))
            base += len(pp)
        self.body_P, self.body_F = np.vstack(P), np.vstack(F)
        self.body_J, self.body_W = np.vstack(J), np.vstack(W)
        self.body_W /= self.body_W.sum(1, keepdims=True)
        self.floor = float(self.body_P[:, 1].min())
        self.anims = g.get("animations", [])

    def child(self, name):
        return [self.names[c] for c in range(len(self.names)) if self.parent[c] == self.k[name]]

    def fingertip(self, side):
        """Tip of the template's middle finger (furthest body point beyond the middle-finger leaf)."""
        hand = self.pos[self.k[f"hand_{side}"]]
        d = self.pos[self.k[f"middle_04_leaf_{side}"]] - hand
        d /= np.linalg.norm(d)
        u = (self.body_P - hand) @ d
        return hand + d * u.max()

    def toe_tip(self, side):
        foot = self.pos[self.k[f"foot_{side}"]]
        sel = (self.body_P[:, 1] < foot[1]) & (np.sign(self.body_P[:, 0]) == np.sign(foot[0]))
        pts = self.body_P[sel]
        return pts[np.argmax(pts[:, 2])]


# ---------------------------------------------------------------- landmarks
def surface_samples(P, F, step, seed=0):
    """Area-uniform random points on the surface (one per step^2 of area on average)."""
    rng = np.random.default_rng(seed)
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    n = area / (step * step)
    base = np.floor(n)
    k = (base + (rng.random(len(n)) < (n - base))).astype(np.int64)
    tri = np.repeat(np.arange(len(F)), k)
    u, v = rng.random(len(tri)), rng.random(len(tri))
    f = u + v > 1
    u[f], v[f] = 1 - u[f], 1 - v[f]
    return a[tri] + u[:, None] * (b[tri] - a[tri]) + v[:, None] * (c[tri] - a[tri])


def _runs(row):
    d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))


class Front:
    """Binary front (x, y) silhouette; row 0 is the floor."""

    def __init__(self, pts, px):
        from scipy import ndimage
        self.px = px
        self.x0, self.y0 = pts[:, 0].min() - 2 * px, pts[:, 1].min()
        cols = ((pts[:, 0] - self.x0) / px).astype(int)
        rows = ((pts[:, 1] - self.y0) / px).astype(int)
        img = np.zeros((rows.max() + 3, cols.max() + 3), bool)
        img[rows, cols] = True
        self.img = ndimage.binary_closing(img, np.ones((3, 3), bool))

    def col(self, x):
        return int(round((x - self.x0) / self.px))

    def h(self, row):
        return self.y0 + (row + 0.5) * self.px

    def row(self, y):
        return int((y - self.y0) / self.px)

    def top(self, x):
        c = self.img[:, min(max(self.col(x), 0), self.img.shape[1] - 1)]
        r = np.flatnonzero(c)
        return self.h(r.max()) if len(r) else None


def _track_arm(img, mid, side, seed_rows):
    flags = []
    seed = None
    for r in seed_rows:
        rr = _runs(img[r])
        if len(rr) < 2:
            continue
        outer = rr[-1] if side > 0 else rr[0]
        if not (outer[0] <= mid <= outer[1]):
            seed = (r, outer)
            break
    if seed is None:
        raise FitRigError("arms are not separated from the torso (not an A-pose?)")
    arm = {seed[0]: seed[1]}
    r, cur = seed
    armpit = None
    while r + 1 < img.shape[0]:
        ov = [q for q in _runs(img[r + 1]) if q[1] >= cur[0] - 1 and q[0] <= cur[1] + 1]
        if not ov:
            raise FitRigError("arm run vanished going up")
        merged = (min(q[0] for q in ov), max(q[1] for q in ov))
        if merged[0] <= mid <= merged[1]:
            armpit = r + 1
            break
        arm[r + 1] = merged
        r, cur = r + 1, merged
    if armpit is None:
        raise FitRigError("no armpit found")
    r, cur = seed
    tip = seed[0]
    while r - 1 >= 0:
        ov = [q for q in _runs(img[r - 1]) if q[1] >= cur[0] - 1 and q[0] <= cur[1] + 1]
        if not ov:
            tip = r
            break
        merged = (min(q[0] for q in ov), max(q[1] for q in ov))
        if merged[0] <= mid <= merged[1] or (merged[1] - merged[0]) > 2.0 * (cur[1] - cur[0]) + 6:
            flags.append("hand_touches_body")
            tip = r
            break
        arm[r - 1] = merged
        r, cur = r - 1, merged
        tip = r
    return arm, armpit, tip, flags


def _mask_points(front, S, spans):
    rows = ((S[:, 1] - front.y0) / front.px).astype(int)
    cols = ((S[:, 0] - front.x0) / front.px).astype(int)
    lo = np.full(front.img.shape[0], 1 << 30)
    hi = np.full(front.img.shape[0], -1)
    for r, (a, b) in spans.items():
        lo[r], hi[r] = a, b
    ok = (rows >= 0) & (rows < len(lo))
    m = np.zeros(len(S), bool)
    m[ok] = (cols[ok] >= lo[rows[ok]]) & (cols[ok] <= hi[rows[ok]])
    return m


def _polyline_at(points, frac):
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    s = frac * cum[-1]
    i = min(np.searchsorted(cum, s, side="right") - 1, len(seg) - 1)
    f = (s - cum[i]) / max(seg[i], 1e-12)
    return points[i] + f * (points[i + 1] - points[i]), cum[-1]


def _perp_mid(front, p, n, reach):
    """Filled interval of the silhouette along p + s*n that contains (or is nearest to) s = 0."""
    s = np.arange(-reach, reach, front.px * 0.5)
    q = p[None, :] + s[:, None] * n[None, :]
    cols = ((q[:, 0] - front.x0) / front.px).astype(int)
    rows = ((q[:, 1] - front.y0) / front.px).astype(int)
    ok = (rows >= 0) & (rows < front.img.shape[0]) & (cols >= 0) & (cols < front.img.shape[1])
    filled = np.zeros(len(s), bool)
    filled[ok] = front.img[rows[ok], cols[ok]]
    if not filled.any():
        return None
    i0 = int(np.argmin(np.abs(s))) if filled[int(np.argmin(np.abs(s)))] else int(np.flatnonzero(filled)[np.argmin(np.abs(s[filled]))])
    lo = i0
    while lo > 0 and filled[lo - 1]:
        lo -= 1
    hi = i0
    while hi < len(s) - 1 and filled[hi + 1]:
        hi += 1
    if lo == 0 or hi == len(s) - 1:
        return None
    return 0.5 * (s[lo] + s[hi]), 0.5 * (s[hi] - s[lo])


def _refine_axis(front, c, d, t0, t1, H):
    """Upper-arm axis in the front plane from perpendicular silhouette slices (both arm edges)."""
    for _ in range(3):
        n = np.array([-d[1], d[0]])
        pts, half = [], []
        for t in np.arange(t0, t1, front.px * 2):
            r = _perp_mid(front, c + t * d, n, 0.12 * H)
            if r is not None:
                pts.append(c + t * d + r[0] * n)
                half.append(r[1])
        if len(pts) < 4:
            raise FitRigError("upper arm outline not found")
        pts = np.asarray(pts)
        c2 = pts.mean(0)
        d2 = np.linalg.svd(pts - c2, full_matrices=False)[2][0]
        if d2 @ d < 0:
            d2 = -d2
        shift = (c2 - c) @ d
        c, d = c2 - shift * d2, d2
    return c, d, float(np.median(half))


def _arm(front, S, mid, side, H, tpl):
    img = front.img
    seed_rows = [front.row(front.y0 + f * H) for f in np.linspace(0.72, 0.52, 41)]
    spans, armpit, tip_row, flags = _track_arm(img, front.col(mid), side, seed_rows)
    A = S[_mask_points(front, S, spans)]
    if len(A) < 200:
        raise FitRigError("too few arm points")
    c = A.mean(0)
    d = np.linalg.svd(A - c, full_matrices=False)[2][0]
    if d[1] > 0:
        d = -d
    u = (A - c) @ d
    bw = H / 200
    nb = int((u.max() - u.min()) / bw) + 1
    b = np.minimum(((u - u.min()) / bw).astype(int), nb - 1)
    cnt = np.bincount(b, minlength=nb)
    cen = np.stack([np.bincount(b, A[:, i], nb) for i in range(3)], 1)
    good = cnt >= 8
    ub = u.min() + (np.arange(nb) + 0.5) * bw
    cen = cen[good] / cnt[good][:, None]
    ub = ub[good]
    upper = (ub > u.min() + 0.03 * H) & (ub < u.min() + 0.12 * H)
    if upper.sum() < 3:
        raise FitRigError("upper arm too short to fit")
    cu = cen[upper].mean(0)
    du = np.linalg.svd(cen[upper] - cu, full_matrices=False)[2][0]
    if du[1] > 0:
        du = -du
    if abs(du[1]) < 0.2:
        raise FitRigError("upper arm is nearly horizontal: not an A-pose")

    # armpit point: middle of the gap between arm and torso on the last row before they merge
    gap_row = armpit - 1
    arm_run = spans[gap_row]
    torso = [q for q in _runs(img[gap_row]) if q != arm_run and (q[0] + q[1]) * 0.5 * side < (arm_run[0] + arm_run[1]) * 0.5 * side]
    if not torso:
        raise FitRigError("no torso run next to the armpit")
    inner = max(torso, key=lambda q: q[1]) if side > 0 else min(torso, key=lambda q: q[0])  # run next to the arm
    gx = (inner[1] + arm_run[0]) * 0.5 if side > 0 else (arm_run[1] + inner[0]) * 0.5
    ap = np.array([front.x0 + (gx + 0.5) * front.px, front.h(gap_row)])
    # upper-arm axis in the front plane from both outline edges, starting below the armpit
    d2 = du[:2] / np.linalg.norm(du[:2])
    t_ap = (ap - cu[:2]) @ d2
    c2, d2, r_arm = _refine_axis(front, cu[:2], d2, t_ap + 0.01 * H, t_ap + 0.10 * H, H)
    t_ap = (ap - c2) @ d2
    drop = math.degrees(math.atan2(-d2[1], abs(d2[0])))
    beta = float(np.interp(drop, *zip(*SHOULDER_UP_TABLE)))
    t_j = t_ap - beta * r_arm
    j2 = c2 + t_j * d2
    # depth: arm points near that front-plane position
    near = A[np.linalg.norm(A[:, :2] - (c2 + (t_ap + 0.03 * H) * d2), axis=1) < 2 * r_arm]
    z = near[:, 2].mean() if len(near) > 10 else cu[2]
    shoulder = np.array([j2[0], j2[1], z])
    du = np.array([d2[0], d2[1], 0.0])
    cu = np.array([c2[0], c2[1], z])
    h_ap = ap[1]
    tip = A[np.argmax(u)]
    rest = cen[ub > u.min() + 0.03 * H]
    chain = np.vstack([shoulder, rest, tip])
    side_c = "l" if side > 0 else "r"
    t_sh = tpl.pos[tpl.k[f"upperarm_{side_c}"]]
    t_el = tpl.pos[tpl.k[f"lowerarm_{side_c}"]]
    t_wr = tpl.pos[tpl.k[f"hand_{side_c}"]]
    t_tip = tpl.fingertip(side_c)
    l1, l2, l3 = (np.linalg.norm(t_el - t_sh), np.linalg.norm(t_wr - t_el), np.linalg.norm(t_tip - t_wr))
    f_el = ARM_FRACTIONS[0] if ARM_FRACTIONS else l1 / (l1 + l2 + l3)
    f_wr = ARM_FRACTIONS[1] if ARM_FRACTIONS else (l1 + l2) / (l1 + l2 + l3)
    elbow, L = _polyline_at(chain, f_el)
    wrist, _ = _polyline_at(chain, f_wr)
    return {"shoulder": shoulder, "elbow": elbow, "wrist": wrist, "fingertip": tip,
            "armpit_h": h_ap, "armpit": ap, "arm_radius": r_arm, "arm_axis": du, "arm_axis_point": cu,
            "arm_drop_deg": drop,
            "arm_length": L, "flags": flags, "arm_points": int(len(A))}


def _slab(S, h, half, sel=None):
    m = np.abs(S[:, 1] - h) < half
    if sel is not None:
        m &= sel
    return S[m]


def _template_landmarks(tpl):
    """The same measurements, taken on the template body (T-pose legs/torso)."""
    S = surface_samples(tpl.body_P, tpl.body_F, 0.004, seed=1)
    out = {}
    hip_y = tpl.pos[tpl.k["thigh_l"], 1]
    out["pelvis_cz"] = _slab(S, hip_y, 0.01)[:, 2].mean()
    for s in LIMB_SIDES:
        f = tpl.pos[tpl.k[f"foot_{s}"]]
        sl = _slab(S, f[1], 0.006, np.sign(S[:, 0]) == np.sign(f[0]))
        out[f"ankle_cz_{s}"] = sl[:, 2].mean()
    return out


ARM_MARKERS = ("shoulder", "elbow", "wrist", "fingertip")


def landmarks(P, F, tpl, tlm=None, markers=None):
    """Joint landmarks of an A-pose character (glTF axes: +Y up, facing +Z).

    markers: optional {"shoulder_l": [x, y, z], ...} placed by a person for arms the automatic search
    cannot see (hands in pockets, arms under a poncho). A side with all four arm markers skips the
    automatic arm search; torso and legs are always measured."""
    ymin, ymax = P[:, 1].min(), P[:, 1].max()
    H = ymax - ymin
    S = surface_samples(P, F, H / 800, seed=0)
    front = Front(np.vstack([S, P]), H / 400)
    mid = float(np.median(S[np.abs(S[:, 1] - (ymin + 0.6 * H)) < 0.02 * H][:, 0]))
    lm, flags = {"floor": ymin, "height": H, "mid_x": mid}, []
    markers = markers or {}
    for side, s in ((1, "l"), (-1, "r")):
        if all(f"{m}_{s}" in markers for m in ARM_MARKERS):
            for m in ARM_MARKERS:
                lm[f"{m}_{s}"] = np.asarray(markers[f"{m}_{s}"], float)
            flags.append(f"arm_markers_{s}")
            continue
        a = _arm(front, S, mid, side, H, tpl)
        flags += [f"{x}_{s}" for x in a.pop("flags")]
        for k2, v in a.items():
            lm[f"{k2}_{s}"] = v
    if tlm is None:
        tlm = _template_landmarks(tpl)
    # scale from shoulder height (caps and hair do not change it)
    sh_c = 0.5 * (lm["shoulder_l"][1] + lm["shoulder_r"][1]) - ymin
    sh_t = 0.5 * (tpl.pos[tpl.k["upperarm_l"], 1] + tpl.pos[tpl.k["upperarm_r"], 1]) - tpl.floor
    kk = sh_c / sh_t
    lm["scale_k"] = kk
    # crotch: lowest filled row on the midline (5 columns)
    c0 = front.col(mid)
    firsts = []
    for c in range(c0 - 2, c0 + 3):
        r = np.flatnonzero(front.img[:, c])
        if len(r):
            firsts.append(r.min())
    crotch_h = front.h(int(np.median(firsts))) if firsts else ymin
    hip_t = tpl.pos[tpl.k["thigh_l"], 1] - tpl.floor
    dress = (crotch_h - ymin) < 0.62 * hip_t * kk
    if dress:
        flags.append("legs_joined_above_knee_(skirt_or_dress)")
    hip_h = ymin + hip_t * kk
    lm["crotch_h"] = crotch_h
    # leg centre lines from the runs nearest the midline
    lo_r = front.row(ymin + 0.30 * hip_t * kk)
    hi_r = front.row(min(crotch_h, ymin + 0.95 * hip_t * kk) - 0.02 * H) if not dress else front.row(crotch_h - 0.02 * H)
    for side, s in ((1, "l"), (-1, "r")):
        hs, xs = [], []
        for r in range(lo_r, max(lo_r + 1, hi_r)):
            rr = [q for q in _runs(front.img[r]) if (q[0] + q[1]) * 0.5 * side > c0 * side]
            if rr:
                q = rr[0] if side > 0 else rr[-1]
                hs.append(front.h(r))
                xs.append(front.x0 + (q[0] + q[1] + 1) * 0.5 * front.px)
        if len(hs) >= 5:
            coef = np.linalg.lstsq(np.vstack([hs, np.ones(len(hs))]).T, xs, rcond=None)[0]
        else:
            ft = S[((S[:, 0] - mid) * side > 0) & (S[:, 1] < ymin + 0.08 * H)]
            if len(ft) < 20:
                raise FitRigError(f"leg {s} not found")
            coef = np.array([0.0, ft[:, 0].mean()])
            flags.append(f"leg_line_from_feet_{s}")
        lm[f"leg_line_{s}"] = coef
    pelvis_slab = _slab(S, hip_h, 0.01 * H, np.abs(S[:, 0] - mid) < 0.12 * H)
    pz = pelvis_slab[:, 2].mean() + (tpl.pos[tpl.k["thigh_l"], 2] - tlm["pelvis_cz"]) * kk
    foot_t = tpl.pos[tpl.k["foot_l"], 1] - tpl.floor
    knee_frac = KNEE_FRACTION if KNEE_FRACTION is not None else (
        np.linalg.norm(tpl.pos[tpl.k["calf_l"]] - tpl.pos[tpl.k["thigh_l"]]) / (
            np.linalg.norm(tpl.pos[tpl.k["calf_l"]] - tpl.pos[tpl.k["thigh_l"]]) +
            np.linalg.norm(tpl.pos[tpl.k["foot_l"]] - tpl.pos[tpl.k["calf_l"]])))
    for side, s in ((1, "l"), (-1, "r")):
        coef = lm[f"leg_line_{s}"]
        hip = np.array([coef[0] * hip_h + coef[1], hip_h, pz])
        ank_h = ymin + foot_t * kk
        legsel = (S[:, 0] - mid) * side > 0
        sl = _slab(S, ank_h, 0.006 * H, legsel & (np.abs(S[:, 0] - (coef[0] * ank_h + coef[1])) < 0.08 * H))
        if len(sl) < 20:
            raise FitRigError(f"ankle {s} cross-section empty")
        az = sl[:, 2].mean() + (tpl.pos[tpl.k[f"foot_{s}"], 2] - tlm[f"ankle_cz_{s}"]) * kk
        ankle = np.array([sl[:, 0].mean(), ank_h, az])
        kh = hip_h - (hip_h - ank_h) * knee_frac
        sk = _slab(S, kh, 0.006 * H, legsel & (np.abs(S[:, 0] - (coef[0] * kh + coef[1])) < 0.10 * H))
        knee = np.array([sk[:, 0].mean(), kh, sk[:, 2].mean()]) if len(sk) > 20 else 0.5 * (hip + ankle)
        foot_pts = S[legsel & (S[:, 1] < ymin + 0.6 * (ank_h - ymin)) & (np.abs(S[:, 0] - ankle[0]) < 0.1 * H)]
        if len(foot_pts) < 20:
            raise FitRigError(f"foot {s} not found")
        toe = foot_pts[np.argmax(foot_pts[:, 2])]
        lm[f"hip_{s}"], lm[f"knee_{s}"], lm[f"ankle_{s}"], lm[f"toe_{s}"] = hip, knee, ankle, toe
    lm["flags"] = flags
    return lm


# ---------------------------------------------------------------- bind fit
SPINE = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head", "clavicle_l", "clavicle_r")


def _torso_frame(o, up_pt, left_pt, right_pt):
    up = up_pt - o
    lat = left_pt - right_pt
    upn = up / np.linalg.norm(up)
    latn = lat - upn * (lat @ upn)
    latn /= np.linalg.norm(latn)
    fwd = np.cross(latn, upn)
    return np.stack([latn, upn, fwd]), np.linalg.norm(up), np.linalg.norm(lat)


def targets(tpl, lm):
    """Target world position for each joint the fit aims at (character space)."""
    T = {}
    for s in LIMB_SIDES:
        T[f"upperarm_{s}"] = lm[f"shoulder_{s}"]
        T[f"lowerarm_{s}"] = lm[f"elbow_{s}"]
        T[f"hand_{s}"] = lm[f"wrist_{s}"]
        T[f"thigh_{s}"] = lm[f"hip_{s}"]
        T[f"calf_{s}"] = lm[f"knee_{s}"]
        T[f"foot_{s}"] = lm[f"ankle_{s}"]
    p = tpl.pos
    o_t = 0.5 * (p[tpl.k["thigh_l"]] + p[tpl.k["thigh_r"]])
    m_t = 0.5 * (p[tpl.k["upperarm_l"]] + p[tpl.k["upperarm_r"]])
    o_c = 0.5 * (T["thigh_l"] + T["thigh_r"])
    m_c = 0.5 * (T["upperarm_l"] + T["upperarm_r"])
    B_t, up_t, lat_t = _torso_frame(o_t, m_t, p[tpl.k["upperarm_l"]], p[tpl.k["upperarm_r"]])
    B_c, up_c, lat_c = _torso_frame(o_c, m_c, T["upperarm_l"], T["upperarm_r"])
    sv, sl = up_c / up_t, lat_c / lat_t
    for n in SPINE:
        e = B_t @ (p[tpl.k[n]] - o_t)
        T[n] = o_c + B_c.T @ (e * np.array([sl, sv, sl]))
    T["root"] = np.array([o_c[0], lm["floor"], o_c[2]])
    # feet: template foot shape, yawed to the character's toe direction and scaled to its length
    for s in LIMB_SIDES:
        f_t = p[tpl.k[f"foot_{s}"]]
        toe_t = tpl.toe_tip(s)
        f_c, toe_c = T[f"foot_{s}"], lm[f"toe_{s}"]
        dt = (toe_t - f_t)[[0, 2]]
        dc = (toe_c - f_c)[[0, 2]]
        r = np.linalg.norm(dc) / np.linalg.norm(dt)
        ang = math.atan2(dc[0], dc[1]) - math.atan2(dt[0], dt[1])
        yaw = np.array([[math.cos(ang), 0, math.sin(ang)], [0, 1, 0], [-math.sin(ang), 0, math.cos(ang)]])
        vy = (f_c[1] - lm["floor"]) / (f_t[1] - tpl.floor)
        for n in (f"ball_{s}", f"ball_leaf_{s}"):
            off = p[tpl.k[n]] - f_t
            off = np.array([off[0] * r, off[1] * vy, off[2] * r])
            T[n] = f_c + yaw @ off
    return T


def fit_bind(tpl, T, lm):
    """Bind-pose globals for the character: template rotations + aiming swings, character lengths."""
    n = len(tpl.names)
    Rg = np.zeros((n, 3, 3))
    pos = np.zeros((n, 3))
    t_new = tpl.t.copy()
    main = {"pelvis": "spine_01", "spine_01": "spine_02", "spine_02": "spine_03", "spine_03": "neck_01",
            "neck_01": "Head"}
    for s in LIMB_SIDES:
        main.update({f"clavicle_{s}": f"upperarm_{s}", f"upperarm_{s}": f"lowerarm_{s}",
                     f"lowerarm_{s}": f"hand_{s}", f"thigh_{s}": f"calf_{s}", f"calf_{s}": f"foot_{s}",
                     f"foot_{s}": f"ball_{s}", f"ball_{s}": f"ball_leaf_{s}"})
    hand_scale = {}
    for k in tpl.order:
        name = tpl.names[k]
        pk = tpl.parent[k]
        if pk < 0:
            pos[k] = T["root"]
            t_new[k] = T["root"]
            R0 = tpl.R[k]
        else:
            pos[k] = pos[pk] + Rg[pk] @ t_new[k]
            R0 = Rg[pk] @ tpl.R[k]
        if pk < 0:
            Rg[k] = R0          # the root keeps its rotation; its children land exactly on their targets
        elif name in main and main[name] in T:
            c = tpl.k[main[name]]
            a = R0 @ tpl.t[c]
            b = T[main[name]] - pos[k]
            Rg[k] = rot_between(a, b) @ R0
        elif name.startswith("hand_"):
            s = name[-1]
            v_local = (np.linalg.inv(tpl.G[k]) @ np.append(tpl.fingertip(s), 1.0))[:3]
            b = lm[f"fingertip_{s}"] - pos[k]
            Rg[k] = rot_between(R0 @ v_local, b) @ R0
            hand_scale[s] = np.linalg.norm(b) / np.linalg.norm(v_local)
        else:
            Rg[k] = R0
        for c in [i for i in range(n) if tpl.parent[i] == k]:
            cn = tpl.names[c]
            if cn in T:
                t_new[c] = Rg[k].T @ (T[cn] - pos[k])
            elif name.startswith("hand_") or any(cn.startswith(f) for f in ("index", "middle", "ring", "pinky", "thumb")):
                t_new[c] = tpl.t[c] * hand_scale.get(cn[-1], 1.0)
            else:
                t_new[c] = tpl.t[c] * lm["scale_k"]
    G = np.zeros((n, 4, 4))
    G[:, :3, :3] = Rg
    G[:, :3, 3] = pos
    G[:, 3, 3] = 1
    R_loc = np.array([Rg[k] if tpl.parent[k] < 0 else Rg[tpl.parent[k]].T @ Rg[k] for k in range(n)])
    return G, R_loc, t_new


# ---------------------------------------------------------------- weights
def pose_body(tpl, G):
    M = G @ tpl.ibm
    P = np.c_[tpl.body_P, np.ones(len(tpl.body_P))]
    out = np.zeros((len(P), 3))
    for c in range(4):
        out += tpl.body_W[:, c:c + 1] * np.einsum("nij,nj->ni", M[tpl.body_J[:, c]], P)[:, :3]
    return out


def closest_on_triangles(p, a, b, c):
    """Closest points and barycentrics for rows of points p on rows of triangles (a, b, c)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = p - c
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    den = np.where(np.abs(va + vb + vc) < 1e-20, 1e-20, va + vb + vc)
    v, w = vb / den, vc / den
    out = np.stack([1 - v - w, v, w], 1)
    one, zero = np.ones_like(d1), np.zeros_like(d1)

    def safe(x, y):
        return x / np.where(np.abs(y) < 1e-20, 1e-20, y)
    # Voronoi regions in reverse precedence so the earlier tests of Ericson's algorithm win
    t = safe(d4 - d3, (d4 - d3) + (d5 - d6))
    out = np.where(((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0))[:, None], np.stack([zero, 1 - t, t], 1), out)
    t = safe(d2, d2 - d6)
    out = np.where(((vb <= 0) & (d2 >= 0) & (d6 <= 0))[:, None], np.stack([1 - t, zero, t], 1), out)
    out = np.where(((d6 >= 0) & (d5 <= d6))[:, None], np.stack([zero, zero, one], 1), out)
    t = safe(d1, d1 - d3)
    out = np.where(((vc <= 0) & (d1 >= 0) & (d3 <= 0))[:, None], np.stack([1 - t, t, zero], 1), out)
    out = np.where(((d3 >= 0) & (d4 <= d3))[:, None], np.stack([zero, one, zero], 1), out)
    out = np.where(((d1 <= 0) & (d2 <= 0))[:, None], np.stack([one, zero, zero], 1), out)
    q = out[:, 0:1] * a + out[:, 1:2] * b + out[:, 2:3] * c
    return q, out


def nearest_surface_weights(P, BP, BF, BJ, BW, n_joints, k=12, chunk=40000):
    """Dense (N x n_joints) weights from the nearest point of a skinned body surface."""
    from scipy.spatial import cKDTree
    cen = BP[BF].mean(1)
    tree = cKDTree(cen)
    D = np.zeros((len(P), n_joints), np.float32)
    dist = np.zeros(len(P))
    kk = min(k, len(BF))
    for s in range(0, len(P), chunk):
        p = P[s:s + chunk]
        _, cand = tree.query(p, kk)
        cand = cand.reshape(len(p), kk)
        best_d = np.full(len(p), np.inf)
        best_t = np.zeros(len(p), np.int64)
        best_b = np.zeros((len(p), 3))
        for j in range(kk):
            tri = BF[cand[:, j]]
            q, bary = closest_on_triangles(p, BP[tri[:, 0]], BP[tri[:, 1]], BP[tri[:, 2]])
            d = ((q - p) ** 2).sum(1)
            m = d < best_d
            best_d[m], best_t[m], best_b[m] = d[m], cand[m, j], bary[m]
        tri = BF[best_t]
        rows = np.arange(len(p))
        blk = np.zeros((len(p), n_joints), np.float32)
        for corner in range(3):
            for c in range(4):
                np.add.at(blk, (rows, BJ[tri[:, corner], c]), best_b[:, corner] * BW[tri[:, corner], c])
        D[s:s + chunk] = blk
        dist[s:s + chunk] = np.sqrt(best_d)
    return D, dist


def smooth_weights(D, F, P, iters, lam=0.5):
    """Laplacian smoothing along mesh edges. Vertices that share a position (UV seams) are welded
    first so both copies keep identical weights (no cracks)."""
    if iters <= 0:
        return D
    from scipy import sparse
    key = np.round(P / 1e-6).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n = int(inv.max()) + 1
    Fw = inv[F]
    e = np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]])
    e = e[e[:, 0] != e[:, 1]]
    e = np.vstack([e, e[:, ::-1]])
    A = sparse.csr_matrix((np.ones(len(e), np.float32), (e[:, 0], e[:, 1])), shape=(n, n))
    A.data[:] = 1.0
    deg = np.asarray(A.sum(1)).ravel()
    deg[deg == 0] = 1
    A = sparse.diags((1.0 / deg).astype(np.float32)) @ A
    cnt = np.bincount(inv, minlength=n).astype(np.float32)
    Dw = np.zeros((n, D.shape[1]), np.float32)
    np.add.at(Dw, inv, D)
    Dw /= cnt[:, None]
    for _ in range(iters):
        Dw = (1 - lam) * Dw + lam * (A @ Dw)
    return Dw[inv]


TOP4_MODES = ("continuous", "plain")
BUILD_TOP4_MODES = TOP4_MODES + ("smooth",)     # "smooth" needs the mesh: top4_smooth


def top4(D, mode="continuous"):
    """Top four influences per vertex. Weights below 1e-4 are dropped.

    "continuous" (default; idea from Codex's V9.3 batch): the fifth-largest weight is subtracted before
    normalising, so a vertex whose 4th and 5th influences swap rank does not jump. Where several small weights
    are nearly equal, continuity forces the tied bones out, which sharpens dense blends.
    "plain" (V9.2.11): the four largest, renormalised; proportions kept, but a rank swap is a small jump.
    Neither wins everywhere (low-poly meshes show the jumps, dense ones the sharpening), so the batch builds
    both and keeps the one that screens better (acceptance/rig_batch.py)."""
    if mode not in TOP4_MODES:
        raise ValueError(f"top4 mode must be one of {TOP4_MODES}, not {mode!r}")
    if mode == "plain":
        order = np.argsort(-D, axis=1, kind="stable")[:, :4]
        W = np.take_along_axis(D, order, axis=1).astype(np.float64)
    else:
        order = np.argsort(-D, axis=1, kind="stable")[:, :5]
        W5 = np.take_along_axis(D, order, axis=1).astype(np.float64)
        W = np.maximum(W5[:, :4] - W5[:, 4:5], 0.0)
        order = order[:, :4]
    W[W < 1e-4] = 0.0
    s = W.sum(1, keepdims=True)
    if (s <= 0).any():
        raise FitRigError("vertex with no weight")
    W /= s
    J = np.where(W > 0, order, 0)
    return J.astype(np.uint8), W.astype(np.float32)


# V9.8 smooth top-4 settings, chosen on the SYNTHETIC fixture tests/shoulder_synth.py with
# acceptance/shoulder_fixture_report.py --ablations (docs/evidence/v98_sofia_shoulders): with far fade 0.05, radius
# 0.03 and the skeleton tie-break fold no triangle in the back or upper arms (plain: 23 and 4 + 4) and open the
# back's sharpest crease 15 degrees (plain 175, continuous 77, the untruncated skin 13); radius 0.045-0.06 leaves
# fewer top-4 drops but the shoulders move less alike left and right (mirror gap 0.0059-0.0064 H against 0.0043,
# untruncated 0.0040); no tie-break opens 58-degree creases in the upper arms (36 with it).
TOP4_SMOOTH_RADIUS = 0.03     # taper length, fraction of the height
TOP4_SMOOTH_MIN_EDGES = 3     # and at least this many median edges, so a low-poly mesh still tapers over a band
TOP4_SMOOTH_FORCE = 0.25      # a bone with this much dense weight is always kept (at most four can have it)
TOP4_SMOOTH_KIN_BIAS = 0.2    # near-ties go to the bone nearest the vertex's main bone in the skeleton
FAR_FADE = 0.05               # V9.8 default for reject_far_influences (fade from 0.15 H to 0.25 H)


def surface_graph(P, F):
    """Welded vertex graph with each edge once, weighted by its length: (A, inv, n).

    _welded_graph (V9.2.11, used by restrict_arm_influence) lists an edge once per triangle and the sparse matrix
    sums the copies, so an edge between two triangles weighs twice its length: its surface distances are 2x the
    true ones on closed meshes (the arm fade's keep/drop radii were tuned with that and are left as they are)."""
    from scipy import sparse
    key = np.round(P / 1e-6).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n = int(inv.max()) + 1
    Fw = inv[F]
    e = np.sort(np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]]), axis=1)
    e = np.unique(e[e[:, 0] != e[:, 1]], axis=0)
    Q = np.zeros((n, 3))
    Q[inv] = P
    w = np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1) + 1e-12
    A = sparse.csr_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))
    return A, inv, n


def _uniform_smoother(A, n):
    from scipy import sparse
    S = A.copy().tocsr()
    S.data[:] = 1.0
    deg = np.asarray(S.sum(1)).ravel()
    deg[deg == 0] = 1
    return sparse.diags(1.0 / deg) @ S


def tree_distance(parent):
    """Number of bones between every two joints of a skeleton (parent array), by breadth-first search."""
    n = len(parent)
    adj = [[] for _ in range(n)]
    for c, p in enumerate(parent):
        if p >= 0:
            adj[c].append(int(p))
            adj[int(p)].append(c)
    T = np.full((n, n), n + 1, np.int64)
    for s0 in range(n):
        T[s0, s0] = 0
        frontier = [s0]
        while frontier:
            nxt = []
            for a in frontier:
                for b in adj[a]:
                    if T[s0, b] > T[s0, a] + 1:
                        T[s0, b] = T[s0, a] + 1
                        nxt.append(b)
            frontier = nxt
    return T


def top4_smooth(D, P, F, H, radius=TOP4_SMOOTH_RADIUS, min_edges=TOP4_SMOOTH_MIN_EDGES, force=TOP4_SMOOTH_FORCE,
                parent=None, kin_bias=TOP4_SMOOTH_KIN_BIAS):
    """Top four influences with neither of the two old defects (V9.8, Sofia's back/arms/shoulders brief).

    Where five or more bones overlap (shoulders, armpits, upper back, back of the neck), "plain" drops a bone that
    still has weight on one vertex and keeps it on the next (a hard edge that creases and folds in poses, and that
    falls on different vertices left and right), and "continuous" subtracts the fifth weight, which on near-equal
    weights leaves small differences to be renormalised (steep gradients: the same creases, by other means).
    1. Which four bones a vertex keeps: those with at least `force` of its dense weight, then the largest of the
       dense weights diffused over r = max(radius * H, min_edges median edges), near-ties going to the bone nearest
       the vertex's main bone in the skeleton (parent given; kin_bias up to +20%). Where several bones nearly tie the
       kept set then changes along smooth lines instead of from vertex to vertex, and the same way on both sides.
    2. Near the vertices where a bone was cut although it had weight, the kept copies of that bone lose the weight
       that was cut at the nearest such vertex, tapered to nothing over r (smoothstep of the surface distance):
       next to the cut the bone is down to about 0, so it leaves no step, and a bone that is large here but was
       cut small over there loses only that small amount. Away from cuts the weights are the dense ones,
       renormalised over the four kept bones.
    UV-seam copies are welded and get one result. Returns (J, W) like top4."""
    from scipy.sparse.csgraph import dijkstra
    A, inv, n = surface_graph(P, F)
    cnt = np.bincount(inv, minlength=n).astype(np.float64)
    Dw = np.zeros((n, D.shape[1]))
    np.add.at(Dw, inv, D)
    Dw /= cnt[:, None]
    s = Dw.sum(1, keepdims=True)
    if (s <= 0).any():
        raise FitRigError("vertex with no weight")
    Dw /= s
    e = A.data[A.data > 0]
    edge = float(np.median(e)) if len(e) else H / 100
    r = max(radius * H, min_edges * edge)
    S = _uniform_smoother(A, n)
    Ds = Dw.copy()
    for _ in range(int(min(600, max(1, math.ceil(2 * (r / edge) ** 2))))):
        Ds = 0.5 * Ds + 0.5 * (S @ Ds)
    score = Ds.copy()
    if parent is not None and kin_bias > 0:     # near-ties go to the bone nearest the vertex's main bone in the
        T = tree_distance(np.asarray(parent))   # skeleton: the same rule on both sides of the body
        score *= 1 + kin_bias / (1.0 + T[np.argmax(Dw, axis=1)])
    score += 2.0 * (Dw >= force)                          # forced bones first, then the diffused ranking
    order = np.argsort(-score, axis=1, kind="stable")
    keep = np.zeros(Dw.shape, bool)
    np.put_along_axis(keep, order[:, :4], True, axis=1)
    keep &= Dw >= 1e-4
    cut = ~keep & (Dw >= 1e-4)
    W = np.where(keep, Dw, 0.0)
    for b in np.flatnonzero(cut.any(0) & keep.any(0)):
        dist, _, src = dijkstra(A, directed=False, indices=np.flatnonzero(cut[:, b]), min_only=True, limit=r,
                                return_predecessors=True)
        near = keep[:, b] & np.isfinite(dist)
        x = np.clip(dist[near] / r, 0, 1)
        level = Dw[src[near], b] * (1 - x * x * (3 - 2 * x))       # the weight cut nearby, tapered by distance
        W[near, b] = np.maximum(W[near, b] - level, 0.0)
    dead = W.sum(1) <= 1e-6                                 # every kept bone cut to 0: keep them as they were
    W[dead] = np.where(keep[dead], Dw[dead], 0.0)
    order = np.argsort(-W, axis=1, kind="stable")[:, :4]
    W4 = np.take_along_axis(W, order, axis=1)
    W4[W4 < 1e-4] = 0.0
    W4 /= W4.sum(1, keepdims=True)
    J4 = np.where(W4 > 0, order, 0)
    return J4[inv].astype(np.uint8), W4[inv].astype(np.float32)


# ---------------------------------------------------------------- clips
def retarget_translations(tpl, t_new, scale_k):
    """Per-joint factor and offsets: new = t_new + s * (clip - t_template)."""
    s = np.ones(len(tpl.names))
    for k in range(len(tpl.names)):
        a = np.linalg.norm(tpl.t[k])
        s[k] = np.linalg.norm(t_new[k]) / a if a > 1e-6 and tpl.parent[k] >= 0 else scale_k
    hip_ratio = np.linalg.norm(t_new[tpl.k["pelvis"]]) / max(np.linalg.norm(tpl.t[tpl.k["pelvis"]]), 1e-9)
    s[tpl.k["root"]] = hip_ratio
    s[tpl.k["pelvis"]] = hip_ratio
    return s


# ---------------------------------------------------------------- build
def read_static(data):
    g, blob = read_glb(data)
    mesh_nodes = [i for i, nd in enumerate(g.get("nodes", [])) if "mesh" in nd]
    if len(mesh_nodes) != 1 or len(g.get("meshes", [])) != 1 or len(g["meshes"][0]["primitives"]) != 1:
        raise FitRigError("need exactly one mesh node with one primitive (join the model first)")
    nd = g["nodes"][mesh_nodes[0]]
    if g.get("skins") or g.get("animations") or "skin" in nd:
        raise FitRigError("source must be static")
    if "matrix" in nd or nd.get("translation", [0, 0, 0]) != [0, 0, 0] or \
            nd.get("rotation", [0, 0, 0, 1]) != [0, 0, 0, 1] or nd.get("scale", [1, 1, 1]) != [1, 1, 1]:
        raise FitRigError("mesh node must have an identity transform")
    par = {c for x in g["nodes"] for c in x.get("children", [])}
    if mesh_nodes[0] in par:
        raise FitRigError("mesh node must be a scene root")
    prim = g["meshes"][0]["primitives"][0]
    if prim.get("targets"):
        raise FitRigError("morph targets are not supported")
    P = accessor(g, blob, prim["attributes"]["POSITION"])
    F = accessor(g, blob, prim["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in prim \
        else np.arange(len(P)).reshape(-1, 3)
    return g, blob, mesh_nodes[0], P, F


def heat_file_info(npz, Dh, tpl):
    """How a heat file was solved (acceptance/blender_heat_weights.py stamps it from V9.8 on) and the floor root's
    share of its weight, with a warning for each problem: a file without the stamp was solved with the importer's
    bone axes and the root in the solve (thigh weight on the back and shoulders of a skeleton whose bones are not
    along +Y; root weight on the inner thighs and crotch: tests/shoulder_synth.py)."""
    d = np.load(npz)
    info = {"version": str(d["heat_version"]) if "heat_version" in d.files else None,
            "bones_reaimed": bool(d["reaim"]) if "reaim" in d.files else None,
            "root_in_solve": bool(d["deform_root"]) if "deform_root" in d.files else None}
    r = tpl.k.get("root")
    info["root_weight_vertices"] = int((Dh[:, r] > 0.01).sum()) if r is not None else 0
    warn = []
    if info["version"] is None:
        warn.append("heat file has no V9.8 stamp (bone axes not checked, root in the solve): solve it again with "
                    "acceptance/blender_heat_weights.py")
    elif info["bones_reaimed"] is False or info["root_in_solve"]:
        warn.append("heat file was solved with --no-reaim or --deform-root")
    if info["root_weight_vertices"]:
        warn.append(f"heat gives the floor root bone weight on {info['root_weight_vertices']} vertices: they follow "
                    "the root, not the hips")
    info["warnings"] = warn
    return info


def external_weights(npz, P, names):
    """Dense weights from a Blender heat run (blender_heat_weights.py), columns in template order."""
    d = np.load(npz)
    Q, Wb, nb = d["positions"], d["weights"], [str(x) for x in d["names"]]
    if len(Q) != len(P) or np.abs(Q - P).max() > 1e-4:
        raise FitRigError("external weights do not line up with the mesh vertices")
    D = np.zeros((len(P), len(names)), np.float32)
    for c, n in enumerate(nb):
        if n in names:
            D[:, names.index(n)] = Wb[:, c]
    return D


def bone_segment_distance(P, G, tpl):
    """Distance from every vertex to every joint's bone segment (joint -> its first child) in the bind pose."""
    pos = G[:, :3, 3]
    D = np.zeros((len(P), len(tpl.names)), np.float32)
    for k in range(len(tpl.names)):
        kids = [c for c in range(len(tpl.names)) if tpl.parent[c] == k]
        a = pos[k]
        b = pos[kids[0]] if kids else a
        ab = b - a
        L = float(ab @ ab)
        t = np.clip(((P - a) @ ab) / L, 0, 1) if L > 1e-12 else np.zeros(len(P))
        D[:, k] = np.linalg.norm(P - (a + t[:, None] * ab), axis=1)
    return D


def reject_far_influences(Dh, Dt, P, G, tpl, H, limit=0.2, fade=0.0):
    """Drop heat influences from bones farther than limit*H from the vertex (bone heat sometimes
    gives a far bone, e.g. head vertices to the pelvis).

    fade=0 (V9.2.11): a hard cut at limit*H, the lost mass refilled from Dt (the template transfer).
    fade>0 (V9.8): the far bone fades out between (limit - fade)*H and (limit + fade)*H and its mass goes to the
    vertex's own remaining heat bones (Dt only if none is left). The hard cut left a step along the limit*H
    contour, and the Dt refill brought the template transfer's own steps (nearest-surface weights jump in the
    armpits) into the heat skin: the fixture's back and upper arm (tests/shoulder_synth.py)."""
    dist = bone_segment_distance(P, G, tpl)
    if fade <= 0:
        far = (Dh > 0) & (dist > limit * H)
        lost = np.where(far, Dh, 0).sum(1)
        Dh = np.where(far, 0, Dh)
        Dh = Dh + lost[:, None] * Dt
        return Dh, int(far.any(1).sum())
    x = np.clip((dist / H - (limit - fade)) / (2 * fade), 0, 1)
    keepf = 1 - x * x * (3 - 2 * x)
    touched = ((Dh > 0) & (keepf < 1)).any(1)
    before = Dh.sum(1)
    Dh = Dh * keepf
    left = Dh.sum(1)
    empty = (left <= 1e-6) & (before > 1e-6)
    ok = left > 1e-6
    Dh[ok] *= (before[ok] / left[ok])[:, None]
    Dh[empty] = Dt[empty] * before[empty, None]
    return Dh, int(touched.sum())


ARM_PARTS = ("upperarm", "lowerarm", "hand", "index", "middle", "ring", "pinky", "thumb")


def _welded_graph(P, F):
    from scipy import sparse
    key = np.round(P / 1e-6).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n = int(inv.max()) + 1
    Fw = inv[F]
    e = np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]])
    e = e[e[:, 0] != e[:, 1]]
    Q = np.zeros((n, 3))
    Q[inv] = P
    w = np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1) + 1e-12
    A = sparse.csr_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))
    return A, inv, n


def restrict_arm_influence(D, P, F, G, tpl, H, keep=0.15, drop=0.30, seed_dist=0.05):
    """Arm bones fade out with distance from the arm measured along the mesh surface.

    In an A-pose the fingertips hang next to the hips, so a sash, a shirt corner or a pocket flap there
    can pick up hand weight and then stretch towards the hand when the arm rises. Seeds are vertices that
    are mostly arm-weighted and lie within seed_dist*H of the arm bones. Arm weight is kept in full up
    to keep*H of surface distance from them and fades smoothly to zero at drop*H (a hard cut would leave
    a seam where bone heat spread arm weight over the torso). Pieces of the mesh with no seed (watches,
    bracelets) are left alone. Removed weight goes to the vertex's other bones (or the nearest non-arm
    bone). Returns (weights, vertices that lost any arm weight)."""
    from scipy.sparse.csgraph import connected_components, dijkstra
    A, inv, n = _welded_graph(P, F)
    _, comp = connected_components(A, directed=False)
    dist = bone_segment_distance(P, G, tpl)
    non_arm = [k for k, nm in enumerate(tpl.names) if nm.split("_")[0] not in ARM_PARTS]
    touched = np.zeros(len(P), bool)
    for side in LIMB_SIDES:
        cols = [k for k, nm in enumerate(tpl.names) if nm.endswith(f"_{side}") and nm.split("_")[0] in ARM_PARTS]
        arm_w = D[:, cols].sum(1)
        seeds_v = (arm_w > 0.9) & (dist[:, cols].min(1) < seed_dist * H)
        if not seeds_v.any():
            continue
        seeds = np.unique(inv[seeds_v])
        geo = dijkstra(A, directed=False, indices=seeds, min_only=True, limit=drop * H)[inv]
        seeded_comp = np.isin(comp[inv], np.unique(comp[seeds]))
        x = np.clip((np.where(np.isfinite(geo), geo, drop * H) / H - keep) / (drop - keep), 0, 1)
        factor = np.where(seeded_comp, 1 - x * x * (3 - 2 * x), 1.0)
        hit = (factor < 1) & (arm_w > 0)
        if not hit.any():
            continue
        touched |= hit
        D[np.ix_(hit, cols)] *= factor[hit, None].astype(D.dtype)
        left = D[hit].sum(1)
        empty = left <= 1e-6
        if empty.any():
            idx = np.flatnonzero(hit)[empty]
            nearest = np.array(non_arm)[np.argmin(dist[np.ix_(idx, non_arm)], axis=1)]
            D[idx, nearest] = 1.0
        D[hit] /= D[hit].sum(1, keepdims=True)
    return D, int(touched.sum())


# Bones that must carry weight in any usable skin (a partial heat failure once left calves and feet empty).
MAJOR_BONES = ["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head"] + [
    f"{b}_{s}" for b in ("clavicle", "upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball") for s in LIMB_SIDES]

# (parent bone, child bone, child's child for the axis, half-width of the blend as a fraction of height)
# Widths measured on Leo's kick/crouch frames and the deformation screen (docs/evidence/v93_rig_fixes).
# Knee 4.5%: collapses 38% less than no hinge in chambered kicks and costs no screen clip (3.2% collapsed least,
# but its build, made without the elbow hinge, flagged Crouch_Fwd_Loop, Jump_Start and Push_Loop).
# Ankle 4.5%: a 2.5% blend packed a pointed foot's bend into a ring at the shoe collar (Leo + 4 kick clips:
# 36 of 47; 4.5% and 6%: 43; no ankle blend: 43, but bone heat alone squeezed the shoe into the trouser cuff).
# Moving the ankle blend into the shoe folded the shoe upper; moving it up dragged the cuff onto the instep.
# Shoes are rigid (toe weight folded into the foot, see rigid_shoes), so there is no toe hinge. An optional 5th
# value moves a blend centre along the limb (fraction of height, + toward the child).
HINGES = (("thigh", "calf", "foot", 0.045), ("calf", "foot", "ball", 0.045),
          ("upperarm", "lowerarm", "hand", 0.016))


def hinge_blend(D, P, G, tpl, H, hinges=None):
    """Re-share each hinge's two bones as a smooth, ring-uniform function of distance along the limb.

    Bone heat and smoothing spread a knee or elbow over a long stretch, so a deep bend (a chambered kick)
    folds like a rubber hose. Near each hinge the weight already on the two bones (m) is split as
    child = m * smoothstep(1/2 + s / (2 w)), parent = m - child, where s is the distance from the joint
    along the bisector of the two bones and w the half-width; farther away the split is all-parent above
    and all-child below. Other bones' weights are untouched. Only vertices within 0.12*H of the joint and
    already carrying weight on those two bones change."""
    pos = G[:, :3, 3]
    for hinge in (HINGES if hinges is None else hinges):
        a, b, c, w = hinge[:4]
        shift = hinge[4] if len(hinge) > 4 else 0.0     # blend centre moved along the limb (fraction of H)
        for side in LIMB_SIDES:
            ka, kb, kc = (tpl.k[f"{x}_{side}"] for x in (a, b, c))
            j = pos[kb]
            d1 = (j - pos[ka]) / np.linalg.norm(j - pos[ka])
            d2 = (pos[kc] - j) / np.linalg.norm(pos[kc] - j)
            ax = d1 + d2
            ax /= np.linalg.norm(ax)
            m = D[:, ka] + D[:, kb]
            near = (m > 1e-6) & (np.linalg.norm(P - j, axis=1) < 0.12 * H)
            sv = (P[near] - j) @ ax - shift * H
            x = np.clip(0.5 + sv / (2 * w * H), 0, 1)
            child = m[near] * x * x * (3 - 2 * x)
            D[near, kb] = child.astype(D.dtype)
            D[near, ka] = (m[near] - child).astype(D.dtype)
    return D


FINGER_PARTS = ("index", "middle", "ring", "pinky", "thumb")


def rigid_shoes(D, tpl):
    """Fold toe (ball, ball_leaf) weight into the foot bone: sneakers and boots do not bend at the ball, and
    a toe bend stretched Leo's shoe soles in every kick."""
    for side in LIMB_SIDES:
        fk = tpl.k[f"foot_{side}"]
        for n in (f"ball_{side}", f"ball_leaf_{side}"):
            D[:, fk] += D[:, tpl.k[n]]
            D[:, tpl.k[n]] = 0
    return D


def rigid_low_poly_hands(D, tpl, below=3000):
    """Fold finger weights into the hand bone for hands modelled with few vertices.

    Low-poly Meshy hands are a handful of long triangles; the template clips curl the fingers, which
    stretches them (the screen flags the fingers of two low-poly characters in nearly every clip). Hands
    with fewer than `below` vertices (low-poly: 229-1,013; full resolution: 6,800-12,000) become rigid
    mittens, the PS2-era look; detailed hands keep their finger animation. Returns (D, sides folded)."""
    dom = np.argmax(D, axis=1)
    folded = []
    for side in LIMB_SIDES:
        hk = tpl.k[f"hand_{side}"]
        cols = [k for k, nm in enumerate(tpl.names) if nm.endswith(f"_{side}") and nm.split("_")[0] in FINGER_PARTS]
        count = int(np.isin(dom, cols + [hk]).sum())
        if count < below:
            D[:, hk] += D[:, cols].sum(1)
            D[:, cols] = 0
            folded.append(side)
    return D, folded


def auto_smooth_iterations(P, F, H, radius_frac=0.013):
    """Smoothing passes for a ~radius_frac*H diffusion length, whatever the mesh resolution."""
    e = np.linalg.norm(P[F[:, 0]] - P[F[:, 1]], axis=1)
    med = float(np.median(e[e > 0])) if (e > 0).any() else H / 100
    return int(min(600, max(2, math.ceil(2 * (radius_frac * H / med) ** 2))))


def build(static_glb: bytes, template_glb: bytes, name="EdonFittedRig", smooth=2, tpl=None, heat=None,
          heat_smooth="auto", heat_mix=0.0, markers=None, hinges=True, arm_fade=True, rigid_hands_below=3000,
          shoes_rigid=True, heat_allow_missing=(), top4_mode="continuous", far_fade=0.0):
    """Return (rigged GLB bytes, report). The source mesh bytes are kept; skin and clips appended.

    smooth: smoothing passes for the template-transfer weights ("auto" = resolution-aware).
    heat: optional .npz from acceptance/blender_heat_weights.py; vertices it leaves unweighted keep
    the template-transfer weights. Two light passes then blend the seams.
    top4_mode: "continuous", "plain" or "smooth" (V9.8, top4_smooth). far_fade: see reject_far_influences."""
    if top4_mode not in BUILD_TOP4_MODES:
        raise ValueError(f"top4 mode must be one of {BUILD_TOP4_MODES}, not {top4_mode!r}")
    tpl = tpl or Template(template_glb)
    static_glb, tangents_repaired = repair_degenerate_tangents(static_glb)   # V9.4: Khronos NON_UNIT
    g, blob, mesh_node, P, F = read_static(static_glb)
    lm = landmarks(P, F, tpl, markers=markers)
    T = targets(tpl, lm)
    G, R_loc, t_new = fit_bind(tpl, T, lm)
    BP = pose_body(tpl, G)
    D, dist = nearest_surface_weights(P, BP, tpl.body_F, tpl.body_J, tpl.body_W, len(tpl.names))
    if smooth == "auto":
        smooth = auto_smooth_iterations(P, F, lm["height"])
    weight_source = "template_transfer"
    heat_unweighted = heat_rejected = arm_far = heat_info = None
    Dh = None
    if heat is not None:
        Dh = external_weights(heat, P, tpl.names)
        heat_info = heat_file_info(heat, Dh, tpl)
        heat_unweighted = int((Dh.sum(1) <= 1e-6).sum())
        missing = [b for b in MAJOR_BONES if b in tpl.k and b not in heat_allow_missing and Dh[:, tpl.k[b]].max() <= 1e-6]
        if heat_unweighted > 0.5 * len(P) or missing:   # Blender's heat solve failed (fully or partly)
            weight_source = "template_transfer (bone heat failed%s)" % (": no " + ",".join(missing) if missing else "")
            Dh, heat = None, None
    if heat is not None:
        smooth = min(int(smooth), 10)   # with heat weights these only fill the few vertices heat leaves empty
    D = smooth_weights(D, F, P, int(smooth))
    if heat is not None:
        sums = Dh.sum(1)
        ok = sums > 1e-6
        Dh[ok] /= sums[ok, None]
        Dt = D / np.maximum(D.sum(1, keepdims=True), 1e-9)
        if heat_smooth == "auto":
            heat_smooth = auto_smooth_iterations(P, F, lm["height"])
        Dh[~ok] = Dt[~ok]
        Dh, heat_rejected = reject_far_influences(Dh, Dt, P, G, tpl, lm["height"], fade=far_fade)
        D = (1 - heat_mix) * Dh + heat_mix * Dt
        if arm_fade:
            D, arm_far = restrict_arm_influence(D, P, F, G, tpl, lm["height"])
        D = smooth_weights(D, F, P, heat_smooth)
        if arm_fade:
            D, _ = restrict_arm_influence(D, P, F, G, tpl, lm["height"])
        weight_source = "bone_heat_voxel_proxy"
    elif arm_fade:
        D, arm_far = restrict_arm_influence(D, P, F, G, tpl, lm["height"])
    if hinges:
        D = hinge_blend(D, P, G, tpl, lm["height"])
    D, rigid_hands = rigid_low_poly_hands(D, tpl, rigid_hands_below)
    if shoes_rigid:
        D = rigid_shoes(D, tpl)
    J, W = top4_smooth(D, P, F, lm["height"], parent=tpl.parent) if top4_mode == "smooth" else top4(D, top4_mode)
    s = retarget_translations(tpl, t_new, lm["scale_k"])

    parts = [bytes(blob)]
    size = [len(blob)]

    def add_view(raw, target=None):
        pad = (-size[0]) % 4
        if pad:
            parts.append(b"\x00" * pad)
            size[0] += pad
        view = {"buffer": 0, "byteOffset": size[0], "byteLength": len(raw)}
        if target:
            view["target"] = target
        g["bufferViews"].append(view)
        parts.append(raw)
        size[0] += len(raw)
        return len(g["bufferViews"]) - 1

    def add_acc(arr, comp, typ, target=None, bounds=False):
        arr = np.ascontiguousarray(arr)
        v = add_view(arr.astype({5121: "<u1", 5126: "<f4"}[comp]).tobytes(), target)
        a = {"bufferView": v, "componentType": comp, "count": int(arr.shape[0]), "type": typ}
        if bounds:
            a["min"] = [float(x) for x in arr.reshape(arr.shape[0], -1).min(0)]
            a["max"] = [float(x) for x in arr.reshape(arr.shape[0], -1).max(0)]
        g["accessors"].append(a)
        return len(g["accessors"]) - 1

    prim = g["meshes"][0]["primitives"][0]
    prim["attributes"]["JOINTS_0"] = add_acc(J, 5121, "VEC4", 34962)
    prim["attributes"]["WEIGHTS_0"] = add_acc(W, 5126, "VEC4", 34962)
    g["nodes"][mesh_node]["name"] = name
    g["nodes"][mesh_node]["skin"] = 0
    base = len(g["nodes"])
    for k, nm in enumerate(tpl.names):
        node = {"name": nm, "translation": [float(x) for x in t_new[k]],
                "rotation": [float(x) for x in mat_to_quat(R_loc[k])]}
        kids = [base + c for c in range(len(tpl.names)) if tpl.parent[c] == k]
        if kids:
            node["children"] = kids
        g["nodes"].append(node)
    arm = len(g["nodes"])
    roots = [base + k for k in range(len(tpl.names)) if tpl.parent[k] < 0]
    g["nodes"].append({"name": "Armature", "children": roots})
    sc = g["scenes"][g.get("scene", 0)]
    sc["nodes"] = [n for n in sc.get("nodes", []) if n != arm] + [arm]
    ibm = np.linalg.inv(G).transpose(0, 2, 1).reshape(-1, 16)
    g["skins"] = [{"name": "UAL65", "joints": [base + k for k in range(len(tpl.names))],
                   "skeleton": roots[0], "inverseBindMatrices": add_acc(ibm, 5126, "MAT4")}]
    tg, tb = tpl.g, tpl.blob
    anims, cache = [], {}

    def copy_acc(i, bounds):
        if i not in cache:
            cache[i] = add_acc(accessor(tg, tb, i), 5126, tg["accessors"][i]["type"], bounds=bounds)
        return cache[i]
    for an in tpl.anims:
        node_k = {nid: k for k, nid in enumerate(tpl.node_ids)}
        samplers, channels = [], []
        for ch in an["channels"]:
            k = node_k.get(ch["target"]["node"])
            if k is None:
                raise FitRigError("template clip animates a non-joint node")
            sm = an["samplers"][ch["sampler"]]
            if sm.get("interpolation", "LINEAR") not in ("LINEAR", "STEP"):
                raise FitRigError("CUBICSPLINE clips are not supported")
            inp = copy_acc(sm["input"], True)
            if ch["target"]["path"] == "translation":
                v = accessor(tg, tb, sm["output"])
                out = add_acc(t_new[k] + s[k] * (v - tpl.t[k]), 5126, "VEC3")
            else:
                out = copy_acc(sm["output"], False)
            samplers.append({"input": inp, "output": out, "interpolation": sm.get("interpolation", "LINEAR")})
            channels.append({"sampler": len(samplers) - 1,
                             "target": {"node": base + k, "path": ch["target"]["path"]}})
        anims.append({"name": an.get("name", f"clip{len(anims)}"), "samplers": samplers, "channels": channels})
    g["animations"] = anims
    while size[0] % 4:
        parts.append(b"\x00")
        size[0] += 1
    g["buffers"] = [{"byteLength": size[0]}]
    g.setdefault("asset", {})["generator"] = "Edon 3-D Labs fitted UAL65 rig (V9.2.11)"
    g.setdefault("extras", {})["edon_fit_rig"] = {
        "version": "9.2.11", "smooth_iterations": smooth, "weight_source": weight_source,
        "scale_k": float(lm["scale_k"]),
        "flags": lm["flags"], "joint_targets": {k2: [round(float(x), 5) for x in v] for k2, v in T.items()}}
    out = write_glb(g, b"".join(parts))
    arm_names = {f"{p}_{s2}" for p in ("upperarm", "lowerarm", "hand") for s2 in LIMB_SIDES}
    report = {"vertices": int(len(P)), "triangles": int(len(F)), "joints": len(tpl.names),
              "weight_source": weight_source, "smooth_iterations": smooth, "heat_unweighted_vertices": heat_unweighted,
              "heat_smooth_iterations": heat_smooth if heat is not None else None,
              "heat_far_influence_vertices": heat_rejected, "arm_weight_removed_far_vertices": arm_far,
              "rigid_hands": rigid_hands, "top4": top4_mode, "far_fade": far_fade, "heat_file": heat_info,
              "tangents_repaired": int(tangents_repaired),
              "clips": len(anims), "flags": lm["flags"], "scale_k": float(lm["scale_k"]),
              "height": float(lm["height"]), "crotch_h": float(lm["crotch_h"] - lm["floor"]),
              "nearest_surface_m": {"mean": float(dist.mean()), "p95": float(np.percentile(dist, 95)),
                                    "max": float(dist.max())},
              "arm_weight_vertices": int((D[:, [tpl.k[n] for n in arm_names]].sum(1) > 0.5).sum()),
              "landmarks": {k2: ([round(float(x), 4) for x in v] if isinstance(v, np.ndarray) else v)
                            for k2, v in lm.items() if k2 != "flags"},
              "translation_scale": {tpl.names[k]: round(float(s[k]), 4) for k in range(len(s))}}
    return out, report, (P, F, G, tpl)


# ---------------------------------------------------------------- diagnostic picture
def _png(img):
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[r].astype(np.uint8).tobytes() for r in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def skeleton_png(P, G, tpl, px=None):
    """Front (x, y) and side (z, y) silhouettes with the bind skeleton drawn on top."""
    H = P[:, 1].max() - P[:, 1].min()
    px = px or H / 500
    views = []
    for ax in (0, 2):
        lo = np.array([P[:, ax].min(), P[:, 1].min()]) - 0.05 * H
        hi = np.array([P[:, ax].max(), P[:, 1].max()]) + 0.05 * H
        w, h = ((hi - lo) / px).astype(int) + 1
        img = np.full((h, w, 3), 255, np.uint8)
        c = ((P[:, ax] - lo[0]) / px).astype(int)
        r = h - 1 - ((P[:, 1] - lo[1]) / px).astype(int)
        img[r, c] = (170, 170, 170)
        pos = G[:, :3, 3]

        def to_px(p):
            return np.array([h - 1 - (p[1] - lo[1]) / px, (p[ax] - lo[0]) / px])
        for k in range(len(tpl.names)):
            if tpl.parent[k] < 0:
                continue
            a, b = to_px(pos[tpl.parent[k]]), to_px(pos[k])
            for t in np.linspace(0, 1, 60):
                rr, cc = (a + t * (b - a)).astype(int)
                if 0 <= rr < h and 0 <= cc < w:
                    img[max(rr - 1, 0):rr + 1, max(cc - 1, 0):cc + 1] = (30, 60, 220)
        for k in range(len(tpl.names)):
            rr, cc = to_px(pos[k]).astype(int)
            img[max(rr - 2, 0):rr + 3, max(cc - 2, 0):cc + 3] = (220, 30, 30)
        views.append(img)
    hmax = max(v.shape[0] for v in views)
    views = [np.vstack([v, np.full((hmax - v.shape[0], v.shape[1], 3), 255, np.uint8)]) for v in views]
    return _png(np.hstack(views))


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    tpl_path, src, out = argv[:3]
    opts = argv[3:]

    def opt(k, d=None):
        return opts[opts.index(k) + 1] if k in opts else d
    sm = opt("--smooth", "auto")
    hs = opt("--heat-smooth", "auto")
    data, rep, (P, F, G, tpl) = build(open(src, "rb").read(), open(tpl_path, "rb").read(),
                                      name=opt("--name", "EdonFittedRig"), smooth=sm if sm == "auto" else int(sm),
                                      heat=opt("--heat"), heat_smooth=hs if hs == "auto" else int(hs),
                                      markers=json.load(open(opt("--markers"))) if opt("--markers") else None,
                                      heat_allow_missing=tuple(opt("--heat-allow-missing", "").split(",")) if opt("--heat-allow-missing") else (),
                                      top4_mode=opt("--top4", "smooth"),
                                      far_fade=float(opt("--far-fade", FAR_FADE)))
    with open(out, "wb") as f:
        f.write(data)
    if opt("--report"):
        with open(opt("--report"), "w") as f:
            json.dump(rep, f, indent=1)
    if opt("--png"):
        with open(opt("--png"), "wb") as f:
            f.write(skeleton_png(P, G, tpl))
    print(f"fit-rig {out}: {rep['triangles']} tris, {rep['clips']} clips, flags {rep['flags']}, "
          f"nearest mean {rep['nearest_surface_m']['mean']:.4f} m")
    for w in (rep.get("heat_file") or {}).get("warnings", []):
        print("fit-rig WARNING:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
