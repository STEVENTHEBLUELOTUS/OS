"""Skinned-GLB animation in numpy (V9.7): the skeleton, skin and clips of a GLB, clips sampled the way glTF 2.0
says (STEP, LINEAR with shortest-path slerp for rotations, CUBICSPLINE Hermite), forward kinematics and
linear-blend skinning. Used by acceptance/fluidity_audit.py (Sigma, 12-14: "lady Sofia should move fluid like the
elder") and acceptance/garment_studio.py.

Reads GLB 2.0 with embedded buffers (what the game builds are). The skinned mesh is the skinned node with the most
vertices; its primitives are merged in order (`Rig.prims` keeps each one's vertex range). Skinning follows the spec:
joint matrix = world(joint) x inverseBindMatrix, and the mesh node's own transform is ignored.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edon_fit_rig import accessor, topo_order  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

PATHS = ("translation", "rotation", "scale")


class AnimError(Exception):
    pass


@dataclass
class Channel:
    node: int
    path: str
    times: np.ndarray
    values: np.ndarray            # CUBICSPLINE: 3 rows per key (in-tangent, value, out-tangent)
    interp: str = "LINEAR"

    @property
    def keys(self):
        """Key values, without CUBICSPLINE tangents."""
        if self.interp == "CUBICSPLINE":
            return self.values.reshape(len(self.times), 3, -1)[:, 1]
        return self.values


@dataclass
class Clip:
    name: str
    channels: list = field(default_factory=list)

    @property
    def t0(self):
        return float(min((c.times[0] for c in self.channels), default=0.0))

    @property
    def t1(self):
        return float(max((c.times[-1] for c in self.channels), default=0.0))

    @property
    def duration(self):
        return self.t1 - self.t0


# ---------------------------------------------------------------- quaternions
def qnorm(q):
    q = np.asarray(q, float)
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def qmul(a, b):
    """Hamilton product of (..., 4) xyzw quaternions."""
    ax, ay, az, aw = np.moveaxis(np.asarray(a, float), -1, 0)
    bx, by, bz, bw = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz], -1)


def qconj(q):
    q = np.asarray(q, float).copy()
    q[..., :3] *= -1
    return q


def qangle(a, b):
    """Rotation angle (radians) between unit quaternions, sign-blind (q and -q are one rotation)."""
    d = np.abs((qnorm(a) * qnorm(b)).sum(-1))
    return 2 * np.arccos(np.clip(d, -1.0, 1.0))


def qlog(q):
    """Rotation vector (axis x angle, radians) of unit quaternions, shortest way."""
    q = qnorm(q)
    q = np.where(q[..., 3:4] < 0, -q, q)
    s = np.linalg.norm(q[..., :3], axis=-1)
    ang = 2 * np.arctan2(s, q[..., 3])
    k = np.where(s > 1e-12, ang / np.maximum(s, 1e-12), 2.0)
    return q[..., :3] * k[..., None]


def slerp(q0, q1, u):
    """glTF LINEAR rotation: spherical interpolation the short way, (n, 4) x (n, 4) x (n,)."""
    q0, q1 = qnorm(q0), qnorm(q1)
    d = (q0 * q1).sum(-1)
    q1 = np.where(d[..., None] < 0, -q1, q1)
    d = np.abs(d)
    near = d > 0.9995
    th = np.arccos(np.clip(d, -1.0, 1.0))
    s = np.where(near, 1.0, np.sin(th))
    w0 = np.where(near, 1 - u, np.sin((1 - u) * th) / s)
    w1 = np.where(near, u, np.sin(u * th) / s)
    return qnorm(w0[..., None] * q0 + w1[..., None] * q1)


def quat_to_mat(q):
    """(..., 4) xyzw -> (..., 3, 3)."""
    x, y, z, w = np.moveaxis(qnorm(q), -1, 0)
    R = np.empty(np.shape(q)[:-1] + (3, 3))
    R[..., 0, 0] = 1 - 2 * (y * y + z * z)
    R[..., 0, 1] = 2 * (x * y - z * w)
    R[..., 0, 2] = 2 * (x * z + y * w)
    R[..., 1, 0] = 2 * (x * y + z * w)
    R[..., 1, 1] = 1 - 2 * (x * x + z * z)
    R[..., 1, 2] = 2 * (y * z - x * w)
    R[..., 2, 0] = 2 * (x * z - y * w)
    R[..., 2, 1] = 2 * (y * z + x * w)
    R[..., 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def trs(t, q, s):
    """Local matrices T * R * S, (..., 4, 4)."""
    M = np.zeros(np.shape(t)[:-1] + (4, 4))
    M[..., :3, :3] = quat_to_mat(q) * np.asarray(s, float)[..., None, :]
    M[..., :3, 3] = t
    M[..., 3, 3] = 1.0
    return M


# ---------------------------------------------------------------- sampling
def sample(ch: Channel, times):
    """Channel values at `times` (seconds), held at the first/last key outside the keyed range."""
    tk = np.asarray(ch.times, float)
    n = len(tk)
    times = np.asarray(times, float)
    val = ch.keys
    if n == 1:
        out = np.repeat(val[:1], len(times), 0).astype(float)
        return qnorm(out) if ch.path == "rotation" else out
    tt = np.clip(times, tk[0], tk[-1])
    if ch.interp == "STEP":
        k = np.clip(np.searchsorted(tk, tt, side="right") - 1, 0, n - 1)
        out = val[k].astype(float)
        return qnorm(out) if ch.path == "rotation" else out
    k = np.clip(np.searchsorted(tk, tt, side="right") - 1, 0, n - 2)
    dt = tk[k + 1] - tk[k]
    u = np.where(dt > 0, (tt - tk[k]) / np.where(dt > 0, dt, 1.0), 0.0)
    if ch.interp == "CUBICSPLINE":
        v = ch.values.reshape(n, 3, -1)
        u2, u3 = u * u, u * u * u
        h00, h10, h01, h11 = 2 * u3 - 3 * u2 + 1, u3 - 2 * u2 + u, -2 * u3 + 3 * u2, u3 - u2
        out = (h00[:, None] * v[k, 1] + (h10 * dt)[:, None] * v[k, 2] + h01[:, None] * v[k + 1, 1]
               + (h11 * dt)[:, None] * v[k + 1, 0])
        return qnorm(out) if ch.path == "rotation" else out
    if ch.interp != "LINEAR":
        raise AnimError(f"unknown interpolation {ch.interp!r}")
    if ch.path == "rotation":
        return slerp(val[k], val[k + 1], u)
    return val[k] + (val[k + 1] - val[k]) * u[:, None]


# ---------------------------------------------------------------- rig
class Rig:
    """Skeleton, skin, mesh and clips of a skinned GLB."""

    def __init__(self, raw: bytes, mesh=None):
        """mesh: the skinned mesh node to use (node index or node name); None = the one with the most vertices (a
        fitted GLB keeps the body's vertex count, so a big garment can outnumber the body: pass the body there)."""
        g, blob = read_glb(raw)
        self.g, self.blob = g, blob
        nodes = g.get("nodes", [])
        n = len(nodes)
        self.names = [nd.get("name", f"node{i}") for i, nd in enumerate(nodes)]
        self.parent = np.full(n, -1)
        for i, nd in enumerate(nodes):
            for c in nd.get("children", []):
                self.parent[c] = i
        self.order = topo_order(self.parent)
        self.t0, self.q0, self.s0 = np.zeros((n, 3)), np.tile([0, 0, 0, 1.0], (n, 1)), np.ones((n, 3))
        self.fixed = {}                              # nodes given as a matrix (not animatable)
        for i, nd in enumerate(nodes):
            if "matrix" in nd:
                self.fixed[i] = np.array(nd["matrix"], float).reshape(4, 4).T
            else:
                self.t0[i] = nd.get("translation", [0, 0, 0])
                self.q0[i] = qnorm(nd.get("rotation", [0, 0, 0, 1]))
                self.s0[i] = nd.get("scale", [1, 1, 1])
        best = None
        for i, nd in enumerate(nodes):
            if "mesh" in nd and "skin" in nd:
                if mesh is not None and mesh != i and mesh != nd.get("name"):
                    continue
                cnt = sum(g["accessors"][p["attributes"]["POSITION"]]["count"]
                          for p in g["meshes"][nd["mesh"]]["primitives"] if "POSITION" in p.get("attributes", {}))
                if best is None or cnt > best[0]:
                    best = (cnt, i)
        if best is None:
            raise AnimError("no skinned mesh in the file" if mesh is None else f"no skinned mesh node {mesh!r}")
        self.mesh_node = best[1]
        nd = nodes[self.mesh_node]
        self.mesh_index = nd["mesh"]
        skin = g["skins"][nd["skin"]]
        self.joints = np.array(skin["joints"], int)
        self.joint_names = [self.names[j] for j in self.joints]
        if "inverseBindMatrices" in skin:
            self.ibm = accessor(g, blob, skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        else:
            self.ibm = np.tile(np.eye(4), (len(self.joints), 1, 1))
        self.bind = np.linalg.inv(self.ibm)          # joint world matrices at bind time
        jpos = {int(j): k for k, j in enumerate(self.joints)}
        self.joint_parent = np.full(len(self.joints), -1)
        for k, j in enumerate(self.joints):
            a = self.parent[j]
            while a >= 0 and int(a) not in jpos:
                a = self.parent[a]
            self.joint_parent[k] = jpos[int(a)] if a >= 0 else -1
        P, F, J, W, self.prims = [], [], [], [], []
        base = 0
        for pi, p in enumerate(g["meshes"][self.mesh_index]["primitives"]):
            at = p.get("attributes", {})
            if p.get("mode", 4) != 4 or "POSITION" not in at:
                continue
            pp = accessor(g, blob, at["POSITION"])
            ff = (accessor(g, blob, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p
                  else np.arange(len(pp)).reshape(-1, 3))
            jj, ww = [], []
            for s in ("0", "1"):
                if f"JOINTS_{s}" in at and f"WEIGHTS_{s}" in at:
                    jj.append(accessor(g, blob, at[f"JOINTS_{s}"]).astype(np.int64))
                    ww.append(accessor(g, blob, at[f"WEIGHTS_{s}"]))
            if not jj:
                raise AnimError(f"primitive {pi} of the skinned mesh has no JOINTS_0/WEIGHTS_0")
            P.append(pp)
            F.append(ff + base)
            J.append(np.hstack(jj))
            W.append(np.hstack(ww))
            self.prims.append({"primitive": pi, "start": base, "count": len(pp), "attributes": at,
                               "material": p.get("material")})
            base += len(pp)
        k = max(x.shape[1] for x in J)
        J = [np.pad(x, ((0, 0), (0, k - x.shape[1]))) for x in J]
        W = [np.pad(x, ((0, 0), (0, k - x.shape[1]))) for x in W]
        self.P, self.F, self.J, self.W = np.vstack(P), np.vstack(F), np.vstack(J), np.vstack(W)
        s = self.W.sum(1, keepdims=True)
        self.W = self.W / np.where(s > 0, s, 1.0)
        self.height = float(np.ptp(self.P[:, 1])) or 1.0
        self.clips = []
        for ai, an in enumerate(g.get("animations", [])):
            chans = []
            for ch in an.get("channels", []):
                tgt = ch.get("target", {})
                if "node" not in tgt or tgt.get("path") not in PATHS:
                    continue                          # morph weights / pointer channels do not move joints
                sm = an["samplers"][ch["sampler"]]
                chans.append(Channel(int(tgt["node"]), tgt["path"], accessor(g, blob, sm["input"]).ravel(),
                                     accessor(g, blob, sm["output"]), sm.get("interpolation", "LINEAR")))
            self.clips.append(Clip(an.get("name") or f"clip{ai}", chans))

    # ------------------------------------------------------------ poses
    def joint(self, name):
        return self.joint_names.index(name) if name in self.joint_names else None

    def clip(self, name):
        for c in self.clips:
            if c.name == name:
                return c
        raise AnimError(f"no clip named {name!r}")

    def local_pose(self, clip, times):
        """Local translation, rotation and scale of every node at `times` (rest values where not animated)."""
        T = len(times)
        t = np.repeat(self.t0[None], T, 0)
        q = np.repeat(self.q0[None], T, 0)
        s = np.repeat(self.s0[None], T, 0)
        if clip is not None:
            for ch in clip.channels:
                v = sample(ch, times)
                {"translation": t, "rotation": q, "scale": s}[ch.path][:, ch.node] = v
        return t, q, s

    def world(self, t, q, s):
        """World matrices of every node, (T, N, 4, 4)."""
        L = trs(t, q, s)
        for i, M in self.fixed.items():
            L[:, i] = M
        G = np.empty_like(L)
        for k in self.order:
            p = self.parent[k]
            G[:, k] = L[:, k] if p < 0 else G[:, p] @ L[:, k]
        return G

    def skin_mats(self, G):
        """Joint matrices world(joint) x IBM, (T, J, 4, 4)."""
        return G[:, self.joints] @ self.ibm[None]

    def pose(self, clip, times):
        """(world matrices of every node, joint matrices) at `times`; clip None = rest pose."""
        G = self.world(*self.local_pose(clip, np.atleast_1d(np.asarray(times, float))))
        return G, self.skin_mats(G)

    def blend(self, Mj, idx=None, J=None, W=None):
        """Blended 3x4 skinning matrices per vertex, (T, V, 3, 4)."""
        J = (self.J if idx is None else self.J[idx]) if J is None else J
        W = (self.W if idx is None else self.W[idx]) if W is None else W
        B = np.zeros((Mj.shape[0], len(J), 3, 4))
        for k in range(J.shape[1]):
            B += W[None, :, k, None, None] * Mj[:, J[:, k], :3, :]
        return B

    def deform(self, B, P=None):
        """Skinned positions (T, V, 3) from blended matrices and bind-space positions."""
        P = self.P if P is None else P
        return np.einsum("tvij,vj->tvi", B[..., :3], P) + B[..., 3]

    def frames(self, clip, fps, lo=2, hi=None):
        """Evenly spaced sample times covering the clip at about `fps` (at least `lo`, at most `hi`)."""
        if clip is None or clip.duration <= 0:
            return np.array([0.0 if clip is None else clip.t0])
        n = max(lo, int(round(clip.duration * fps)) + 1)
        if hi:
            n = min(n, hi)
        return np.linspace(clip.t0, clip.t1, n)


def weld(P, tol=1e-6):
    """(welded id per vertex, number of welded positions): vertices at one position (UV seams) become one."""
    key = np.round(np.asarray(P, float) / tol).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    return inv, int(inv.max()) + 1 if len(inv) else 0


def edges_of(F):
    """Unique undirected edges of a triangle list (sorted pairs)."""
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e = np.sort(e, axis=1)
    e = e[e[:, 0] != e[:, 1]]
    return np.unique(e, axis=0)
