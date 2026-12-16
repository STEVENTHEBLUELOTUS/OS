"""V9.10 texture re-bake: a high-resolution source's colours, put back on a decimated mesh (image bytes only).

Why (big3, measured on its delivered bytes, docs/evidence/v910_council_pack): the white wedges along the shorts'
hem and side stripe are the shorts' white trim, stretched over big triangles by the 100,000 -> 4,246 decimation.
They are in the albedo-only render, and in the V9.5 render made before the texture cap existed, so neither the cap
nor the gutter makes them: the decimated triangles map the old texture onto new geometry. Re-baking writes, for
every texel a decimated triangle covers, the source's colour at the nearest point of the source surface, so the trim
lands where the source has it. The mesh, rig, weights and clips keep their bytes.

    python3 -I edon_studio/acceptance/texture_rebake.py SOURCE.glb TARGET.glb OUT.glb [--slots base,mr]
        [--supersample 4] [--max-dist 0.02] [--json REPORT.json]
    python3 -I edon_studio/acceptance/texture_fidelity.py SOURCE.glb TARGET.glb [--points 40000] [--json R.json]

- SOURCE: the full-resolution model in the same frame (the master, or any static GLB of the same surface).
  TARGET: the decimated build. Positions are read in mesh space for skinned meshes (glTF ignores their node
  transform) and in world space otherwise.
- Every image of the chosen slots (base colour, metallic-roughness, occlusion, emissive) is baked at supersample x
  its own size: each texel centre a target triangle covers gets the source colour at the nearest source surface point
  whose face agrees with the target triangle's face (or the nearest at all when none in reach does). Then the gutter is filled
  from the islands (edon_textures.dilate_gutter, V9.9) and the image is box-filtered back to its own size and stored
  as PNG. Normal maps are never re-baked: each mesh has its own tangent space.
- A texel whose nearest source surface is farther than max-dist x the model height keeps the target's colour.
- Refused (RebakeRefused, exit 3 in the tools) when the meshes are not in one frame: the median distance from the
  target's vertices to the source surface is over 1% of the height.
- fidelity(): the base colour the target shows (its own filter) against the source's colour at the nearest source
  point, on area-weighted samples of the target surface: max-channel difference, its percentiles and the share of
  the surface off by more than 0.25 and 0.5, by dominant joint for a skinned target.
Needs numpy and scipy.
"""
from __future__ import annotations

import hashlib
import io
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import edon_gltf_fix as gf  # noqa: E402
import edon_textures as et  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402

SLOTS = {"base": ("pbrMetallicRoughness", "baseColorTexture"),
         "mr": ("pbrMetallicRoughness", "metallicRoughnessTexture"),
         "occlusion": (None, "occlusionTexture"),
         "emissive": (None, "emissiveTexture")}
FRAME_TOL = 0.01          # median target-vertex-to-source distance allowed, as a share of the model height
MAX_DIST = 0.02           # a texel farther than this share of the height from the source keeps the target colour
NORMAL_MIN = 0.2          # source face normal . target normal at least this, unless nothing in reach agrees
REPEAT, CLAMP, MIRROR = 10497, 33071, 33648
NEAREST_FILTERS = (9728, 9984, 9986)


class RebakeRefused(ValueError):
    """The re-bake would be wrong (meshes in different frames, nothing textured): nothing is written."""


# ----------------------------------------------------------------------------------------------- images
def decode(raw: bytes):
    """(H, W, C) uint8 array, or None when the image cannot be decoded here (JPEG without Pillow)."""
    if raw[:8] == et.PNG_SIG:
        w, h, c, px = et.png_decode(raw)
        return np.frombuffer(bytes(px), np.uint8).reshape(h, w, c).copy()
    Image = et._pillow()
    if Image is None:
        return None
    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    return np.asarray(im, dtype=np.uint8).copy()


def _rgba(a):
    """uint8 (H, W, C) -> float (H, W, 4) in [0, 1]."""
    f = a.astype(np.float64) / 255.0
    c = f.shape[2]
    if c == 1:
        return np.concatenate([np.repeat(f, 3, axis=2), np.ones(f.shape[:2] + (1,))], axis=2)
    if c == 2:
        return np.concatenate([np.repeat(f[..., :1], 3, axis=2), f[..., 1:]], axis=2)
    if c == 3:
        return np.concatenate([f, np.ones(f.shape[:2] + (1,))], axis=2)
    return f


def _wrap(t, mode):
    if mode == CLAMP:
        return np.clip(t, 0.0, 1.0)
    if mode == MIRROR:
        m = np.mod(t, 2.0)
        return np.where(m > 1.0, 2.0 - m, m)
    return np.mod(t, 1.0)


def sample(img, u, v, wrap_s=REPEAT, wrap_t=REPEAT, nearest=False):
    """img float (H, W, 4); u, v arrays (glTF: v grows downwards). Bilinear between texel centres, or nearest."""
    H, W = img.shape[:2]
    x = _wrap(u, wrap_s) * W
    y = _wrap(v, wrap_t) * H
    if nearest:
        return img[np.clip(y.astype(np.int64), 0, H - 1), np.clip(x.astype(np.int64), 0, W - 1)]
    x, y = x - 0.5, y - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]

    def ix(i, n, mode):
        if mode == REPEAT:
            return np.mod(i, n)
        return np.clip(i, 0, n - 1)
    xa, xb = ix(x0, W, wrap_s), ix(x0 + 1, W, wrap_s)
    ya, yb = ix(y0, H, wrap_t), ix(y0 + 1, H, wrap_t)
    return ((img[ya, xa] * (1 - fx) + img[ya, xb] * fx) * (1 - fy) +
            (img[yb, xa] * (1 - fx) + img[yb, xb] * fx) * fy)


# ----------------------------------------------------------------------------------------------- meshes
def _node_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    t = np.array(node.get("translation", [0, 0, 0]), float)
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    s = np.array(node.get("scale", [1, 1, 1]), float)
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R * s
    M[:3, 3] = t
    return M


def _mesh_frames(g):
    """{mesh index: (world matrix or None for skinned/unplaced, skinned flag)} from the first node using it."""
    nodes = g.get("nodes", [])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    out = {}
    for i, n in enumerate(nodes):
        if "mesh" not in n or n["mesh"] in out:
            continue
        if "skin" in n:
            out[n["mesh"]] = (None, True)
            continue
        M, j = np.eye(4), i
        while j is not None:
            M = _node_matrix(nodes[j]) @ M
            j = parent.get(j)
        out[n["mesh"]] = (M, False)
    return out


def _tex_ref(mat, slot):
    parent, key = SLOTS[slot]
    return (mat.get(parent, {}) if parent else mat).get(key)


def load(raw: bytes):
    """Triangles of every mode-4 primitive, concatenated. Returns a dict of arrays and per-primitive records."""
    g, blob = gf.read_glb(raw)
    frames = _mesh_frames(g)
    A, B, C, prim_of = [], [], [], []
    prims = []
    for mi, mesh in enumerate(g.get("meshes", [])):
        M, skinned = frames.get(mi, (None, False))
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                continue
            at = prim["attributes"]
            P = accessor(g, blob, at["POSITION"]).astype(np.float64)
            F = (accessor(g, blob, prim["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in prim
                 else np.arange(len(P)).reshape(-1, 3))
            if M is not None:
                P = P @ M[:3, :3].T + M[:3, 3]
                if np.linalg.det(M[:3, :3]) < 0:          # a mirroring transform flips the winding
                    F = F[:, [0, 2, 1]]
            uv = {int(k.split("_")[1]): accessor(g, blob, v).astype(np.float64)
                  for k, v in at.items() if k.startswith("TEXCOORD_")}
            joints = None
            if "JOINTS_0" in at and "WEIGHTS_0" in at and g.get("skins"):
                J = accessor(g, blob, at["JOINTS_0"]).astype(np.int64)
                W = accessor(g, blob, at["WEIGHTS_0"]).astype(np.float64)
                joints = J[np.arange(len(J)), W.argmax(axis=1)]
            pid = len(prims)
            prims.append({"material": prim.get("material"), "F": F, "uv": uv, "P": P, "joints": joints,
                          "skinned": skinned, "first": sum(len(p["F"]) for p in prims)})
            A.append(P[F[:, 0]]), B.append(P[F[:, 1]]), C.append(P[F[:, 2]])
            prim_of.append(np.full(len(F), pid))
    if not prims:
        raise RebakeRefused("no triangles")
    m = {"g": g, "blob": blob, "prims": prims, "A": np.concatenate(A), "B": np.concatenate(B),
         "C": np.concatenate(C), "prim": np.concatenate(prim_of)}
    fn = np.cross(m["B"] - m["A"], m["C"] - m["A"])
    m["area"] = 0.5 * np.linalg.norm(fn, axis=1)
    m["fn"] = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-20)
    allp = np.concatenate([m["A"], m["B"], m["C"]])
    m["height"] = float(np.ptp(allp[:, 1])) or float(np.ptp(allp, axis=0).max())
    return m


def _image(g, blob, idx):
    im = g["images"][idx]
    if "bufferView" in im:
        bv = g["bufferViews"][im["bufferView"]]
        return bytes(blob[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]])
    uri = im.get("uri", "")
    if uri.startswith("data:"):
        import base64
        return base64.b64decode(uri.split(",", 1)[1])
    raise RebakeRefused(f"image {idx} is external ({uri}): embed it first")


def _slot_info(m, mat_idx, slot, cache):
    """(image float array or None, texCoord, wrap_s, wrap_t, nearest, factor (4,)) for a material's slot."""
    g = m["g"]
    mat = g.get("materials", [])[mat_idx] if mat_idx is not None else {}
    pbr = mat.get("pbrMetallicRoughness", {})
    factor = np.ones(4)
    if slot == "base":
        factor = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]), float)
    elif slot == "mr":
        factor = np.array([1.0, pbr.get("roughnessFactor", 1.0), pbr.get("metallicFactor", 1.0), 1.0])
    elif slot == "emissive":
        factor = np.array(list(mat.get("emissiveFactor", [0, 0, 0])) + [1.0])
    ref = _tex_ref(mat, slot)
    if ref is None:
        return None, 0, REPEAT, REPEAT, True, factor
    tex = g["textures"][ref["index"]]
    samp = g.get("samplers", [])[tex["sampler"]] if "sampler" in tex else {}
    src = tex.get("source")
    if src not in cache:
        arr = decode(_image(g, m["blob"], src))
        cache[src] = None if arr is None else _rgba(arr)
    return (cache[src], ref.get("texCoord", 0), samp.get("wrapS", REPEAT), samp.get("wrapT", REPEAT),
            samp.get("magFilter") in NEAREST_FILTERS, factor)


# ----------------------------------------------------------------------------------------------- geometry
def _dot(x, y):
    return np.einsum("ij,ij->i", x, y)


def closest_points(p, a, b, c):
    """Closest point to each p on triangle (a, b, c), all (n, 3) (Ericson's regions, vectorized).
    Returns (barycentric (n, 3), squared distance (n,))."""
    ab, ac = b - a, c - a
    ap, bp, cp = p - a, p - b, p - c
    d1, d2, d3, d4, d5, d6 = _dot(ab, ap), _dot(ac, ap), _dot(ab, bp), _dot(ac, bp), _dot(ab, cp), _dot(ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    s = va + vb + vc
    s = np.where(s == 0, 1, s)
    u, v, w = 1 - (vb + vc) / s, vb / s, vc / s                   # inside the face
    one, zero = np.ones(len(p)), np.zeros(len(p))
    # the regions, lowest priority first: each later one overrides (the order of Ericson's early returns, reversed)
    den = (d4 - d3) + (d5 - d6)
    t = (d4 - d3) / np.where(den == 0, 1, den)
    regions = [((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), (zero, 1 - t, t))]          # edge BC
    t = d2 / np.where(d2 - d6 == 0, 1, d2 - d6)
    regions.append(((vb <= 0) & (d2 >= 0) & (d6 <= 0), (1 - t, zero, t)))                    # edge AC
    regions.append(((d6 >= 0) & (d5 <= d6), (zero, zero, one)))                              # vertex C
    t = d1 / np.where(d1 - d3 == 0, 1, d1 - d3)
    regions.append(((vc <= 0) & (d1 >= 0) & (d3 <= 0), (1 - t, t, zero)))                   # edge AB
    regions.append(((d3 >= 0) & (d4 <= d3), (zero, one, zero)))                              # vertex B
    regions.append(((d1 <= 0) & (d2 <= 0), (one, zero, zero)))                               # vertex A
    for mask, (ru, rv, rw) in regions:
        u, v, w = np.where(mask, ru, u), np.where(mask, rv, v), np.where(mask, rw, w)
    q = u[:, None] * a + v[:, None] * b + w[:, None] * c
    return np.stack([u, v, w], axis=1), ((p - q) ** 2).sum(axis=1)


class Surface:
    """Exact nearest-point queries on a triangle soup.

    Every triangle is sampled on a barycentric grid (r subdivisions, r = ceil(longest edge / spacing)), so any point
    of a triangle is within rho = max(longest edge / r) of one of its own sample points. A query takes the triangles
    of its k nearest sample points and finds the exact closest point on each (Ericson). A triangle none of whose
    samples is among the k is at least (distance to the k-th sample - rho) away, so the answer is certified when the
    best distance is within that bound; otherwise k grows (x4, up to K_MAX) and the rows still open are counted."""

    K0, K_MAX, PAIRS, MAX_POINTS = 16, 1024, 400_000, 4_000_000

    def __init__(self, m, spacing=None):
        from scipy.spatial import cKDTree
        self.m = m
        A, B, C = m["A"], m["B"], m["C"]
        L = np.maximum.reduce([np.linalg.norm(B - A, axis=1), np.linalg.norm(C - B, axis=1),
                               np.linalg.norm(A - C, axis=1)])
        sp = float(spacing or max(0.5 * float(np.median(L)), 1e-9))
        while True:
            r = np.maximum(1, np.ceil(L / sp)).astype(np.int64)
            if int(((r + 1) * (r + 2) // 2).sum()) <= self.MAX_POINTS:
                break
            sp *= 1.5
        self.spacing = sp
        self.rho = float((L / r).max())
        pts, owner = [], []
        for rv in np.unique(r):
            sel = np.nonzero(r == rv)[0]
            i, j = np.meshgrid(np.arange(rv + 1), np.arange(rv + 1), indexing="ij")
            keep = (i + j) <= rv
            u, v = i[keep] / rv, j[keep] / rv
            w = 1.0 - u - v
            P = (w[None, :, None] * A[sel][:, None, :] + u[None, :, None] * B[sel][:, None, :] +
                 v[None, :, None] * C[sel][:, None, :])
            pts.append(P.reshape(-1, 3))
            owner.append(np.repeat(sel, len(u)))
        self.points = np.concatenate(pts)
        self.tri_of = np.concatenate(owner)
        self.tree = cKDTree(self.points)

    def nearest(self, P, N=None, reach=np.inf, normal_min=NORMAL_MIN):
        """For each query point: (triangle index, barycentric (n, 3), distance, normal fallback flag). Exact.

        With normals N (n, 3): the nearest point on a triangle whose face normal . N >= normal_min, when one is
        within `reach`; otherwise the nearest point at all (fallback flag). Rows the k-nearest rounds cannot certify
        by K_MAX are solved against every triangle (self.brute_force counts them)."""
        n = len(P)
        tri = np.full(n, -1, np.int64)
        bar = np.zeros((n, 3))
        dist = np.full(n, np.inf)
        fall = np.zeros(n, bool)
        todo = np.arange(n)
        k = self.K0
        self.brute_force = 0
        while len(todo):
            every = k > self.K_MAX or k >= len(self.points)
            if every:
                self.brute_force += len(todo)
            nxt = []
            width = len(self.tri_of) if every else k
            step = max(1, self.PAIRS // (len(self.m["A"]) if every else k))
            for s0 in range(0, len(todo), step):
                rows = todo[s0:s0 + step]
                if every:
                    cand = np.broadcast_to(np.arange(len(self.m["A"])), (len(rows), len(self.m["A"])))
                    bound = np.full(len(rows), np.inf)
                else:
                    rk, idx = self.tree.query(P[rows], k=width)
                    rk, idx = rk.reshape(len(rows), -1), idx.reshape(len(rows), -1)
                    cand = np.sort(self.tri_of[idx], axis=1)          # each candidate triangle once per row
                    bound = rk[:, -1] - self.rho     # every triangle not in cand is at least this far
                ok, t, bb, d, fb = self._solve(P[rows], None if N is None else N[rows], cand, bound, reach,
                                               normal_min)
                rr = rows[ok]
                tri[rr], bar[rr], dist[rr], fall[rr] = t[ok], bb[ok], d[ok], fb[ok]
                nxt.append(rows[~ok])
            todo = np.concatenate(nxt) if nxt else np.zeros(0, np.int64)
            k *= 4
        return tri, bar, dist, fall

    def _solve(self, p, N, cand, bound, reach, normal_min):
        """The best candidate per row and whether it is certified (no unseen triangle can beat it)."""
        m = self.m
        valid = np.ones(cand.shape, bool)
        valid[:, 1:] = cand[:, 1:] != cand[:, :-1]
        vr = np.nonzero(valid)[0]
        cf = cand[valid]
        bf, d2 = closest_points(p[vr], m["A"][cf], m["B"][cf], m["C"][cf])
        d = np.full(cand.shape, np.inf)
        d[valid] = np.sqrt(d2)
        b = np.zeros(cand.shape + (3,))
        b[valid] = bf
        r = np.arange(len(p))
        pick_all = d.argmin(axis=1)
        d_all = d[r, pick_all]
        if N is None:
            ok, pick, fb = d_all <= bound, pick_all, np.zeros(len(p), bool)
        else:
            agree = np.einsum("nkd,nd->nk", m["fn"][cand], N) >= normal_min
            d_ag = np.where(agree, d, np.inf)
            pick_ag = d_ag.argmin(axis=1)
            d_agree = d_ag[r, pick_ag]
            ok_ag = (d_agree <= bound) & (d_agree <= reach)
            # nothing that agrees is within reach: the seen ones are farther, the unseen ones beyond the bound
            fb = ~ok_ag & (np.minimum(d_agree, bound) > reach) & (d_all <= bound)
            ok = ok_ag | fb
            pick = np.where(ok_ag, pick_ag, pick_all)
        return ok, cand[r, pick], b[r, pick], d[r, pick], fb


def frame_check(src, tgt, surface=None):
    """Distances from the target's vertices to the source surface, as shares of the source height."""
    surface = surface or Surface(src)
    V = np.unique(np.concatenate([tgt["A"], tgt["B"], tgt["C"]]), axis=0)
    _, _, d, _ = surface.nearest(V)
    h = src["height"]
    return {"vertices": int(len(V)), "median": round(float(np.median(d) / h), 6),
            "p95": round(float(np.percentile(d, 95) / h), 6), "max": round(float(d.max() / h), 6),
            "height_source": round(h, 4), "height_target": round(tgt["height"], 4),
            "same_frame": bool(np.median(d) <= FRAME_TOL * h)}


def colours(m, slot, tri, bar, cache):
    """Colour (n, 4) of `slot` at points of mesh m (triangle, barycentric), as the mesh shows it: its own sampler
    filter (NEAREST or bilinear), wrap modes and factors."""
    out = np.zeros((len(tri), 4))
    pid = m["prim"][tri]
    for p in np.unique(pid):
        sel = pid == p
        rec = m["prims"][p]
        img, tc, ws, wt, near, fac = _slot_info(m, rec["material"], slot, cache)
        if img is None or tc not in rec["uv"]:
            out[sel] = fac
            continue
        F = rec["F"][tri[sel] - rec["first"]]
        uv = np.einsum("nk,nkd->nd", bar[sel], rec["uv"][tc][F])
        out[sel] = sample(img, uv[:, 0], uv[:, 1], ws, wt, nearest=near) * fac
    return out


# ----------------------------------------------------------------------------------------------- raster
def raster(uv_tris, W, H, eps=1e-9):
    """Texel-centre coverage of UV triangles (n, 3, 2) in a W x H image (v grows downwards).
    Returns (triangle index per texel or -1, barycentric (H, W, 3), texels strictly inside a triangle that another
    triangle already claimed (stacked or overlapping islands: one place wins), triangles skipped (outside [0, 1]))."""
    tri = np.full((H, W), -1, np.int64)
    bar = np.zeros((H, W, 3))
    overlap, skipped = 0, 0
    for t, T in enumerate(uv_tris):
        if (T < -1e-6).any() or (T > 1 + 1e-6).any():
            skipped += 1
            continue
        X, Y = T[:, 0] * W, T[:, 1] * H
        x0, x1 = max(int(np.floor(X.min() - 0.5)), 0), min(int(np.ceil(X.max() - 0.5)), W - 1)
        y0, y1 = max(int(np.floor(Y.min() - 0.5)), 0), min(int(np.ceil(Y.max() - 0.5)), H - 1)
        if x1 < x0 or y1 < y0:
            continue
        d = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
        if abs(d) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        l0 = ((Y[1] - Y[2]) * (gx - X[2]) + (X[2] - X[1]) * (gy - Y[2])) / d
        l1 = ((Y[2] - Y[0]) * (gx - X[2]) + (X[0] - X[2]) * (gy - Y[2])) / d
        l2 = 1 - l0 - l1
        inside = (l0 >= -eps) & (l1 >= -eps) & (l2 >= -eps)
        if not inside.any():
            continue
        sub = tri[y0:y1 + 1, x0:x1 + 1]
        free = inside & (sub < 0)
        strict = (l0 > 1e-6) & (l1 > 1e-6) & (l2 > 1e-6)      # a texel centre on a shared edge is no overlap
        overlap += int((strict & (sub >= 0)).sum())
        sub[free] = t
        bsub = bar[y0:y1 + 1, x0:x1 + 1]
        bsub[free] = np.stack([l0, l1, l2], axis=-1)[free]
    return tri, bar, overlap, skipped


def _box(a, k):
    """Mean of k x k blocks of a float (H, W, C) array whose sides are multiples of k."""
    H, W, C = a.shape
    return a.reshape(H // k, k, W // k, k, C).mean(axis=(1, 3))


# ----------------------------------------------------------------------------------------------- re-bake
def rebake(source_raw: bytes, target_raw: bytes, slots=("base", "mr"), supersample=4, max_dist=MAX_DIST,
           max_bake=4096):
    """(new GLB bytes, report). Raises RebakeRefused."""
    t0 = time.time()
    for s in slots:
        if s not in SLOTS:
            raise RebakeRefused(f"unknown slot {s} (choose from {', '.join(SLOTS)})")
    src, tgt = load(source_raw), load(target_raw)
    surface = Surface(src)
    frame = frame_check(src, tgt, surface)
    if not frame["same_frame"]:
        raise RebakeRefused(f"the meshes are not in one frame: median target-vertex distance to the source is "
                            f"{frame['median']:.2%} of the height (limit {FRAME_TOL:.0%})")
    g, blob = tgt["g"], tgt["blob"]
    # target image -> (slot, texCoord, primitives using it)
    uses = {}
    for pid, rec in enumerate(tgt["prims"]):
        mat = g.get("materials", [])[rec["material"]] if rec["material"] is not None else {}
        for slot in slots:
            ref = _tex_ref(mat, slot)
            if ref is None or "KHR_texture_transform" in ref.get("extensions", {}):
                continue
            src_img = g["textures"][ref["index"]].get("source")
            if src_img is None:
                continue
            u = uses.setdefault(src_img, {"slots": set(), "texcoords": set(), "prims": set()})
            u["slots"].add(slot)
            u["texcoords"].add(ref.get("texCoord", 0))
            u["prims"].add(pid)
    if not uses:
        raise RebakeRefused("no target image in the chosen slots: nothing to re-bake")
    normal_images = {g["textures"][m["normalTexture"]["index"]].get("source")
                     for m in g.get("materials", []) if "normalTexture" in m}
    new_views, rows, cache = {}, [], {}
    queries = {}
    for img_idx, u in sorted(uses.items()):
        row = {"image": img_idx, "slots": sorted(u["slots"])}
        rows.append(row)
        if img_idx in normal_images:
            row["skipped"] = "the image is also a normal map"
            continue
        if len(u["slots"]) > 1 or len(u["texcoords"]) > 1:
            row["skipped"] = "the image serves several slots or texture coordinates"
            continue
        slot, tc = next(iter(u["slots"])), next(iter(u["texcoords"]))
        raw_img = _image(g, blob, img_idx)
        arr = decode(raw_img)
        if arr is None:
            row["skipped"] = "JPEG and no Pillow: cannot decode"
            continue
        H, W, ch = arr.shape
        k = max(1, min(int(supersample), max_bake // max(W, H)))
        Wb, Hb = W * k, H * k
        key = (tc, Wb, Hb, tuple(sorted(u["prims"])))
        if key not in queries:
            tris = []
            owner = []
            for pid in sorted(u["prims"]):
                rec = tgt["prims"][pid]
                if tc not in rec["uv"]:
                    continue
                tris.append(rec["uv"][tc][rec["F"]])
                owner.append(np.arange(len(rec["F"])) + rec["first"])
            uvt = np.concatenate(tris)
            glob = np.concatenate(owner)
            ti, bi, overlap, skipped = raster(uvt, Wb, Hb)
            cov = ti >= 0
            gt = glob[ti[cov]]
            b = bi[cov]
            P = b[:, :1] * tgt["A"][gt] + b[:, 1:2] * tgt["B"][gt] + b[:, 2:] * tgt["C"][gt]
            st, sb, sd, sf = surface.nearest(P, tgt["fn"][gt], reach=max_dist * src["height"])
            queries[key] = (cov, st, sb, sd, sf, surface.brute_force, overlap, skipped)
        cov, st, sb, sd, sf, brute, overlap, skipped = queries[key]
        mat0 = tgt["prims"][min(u["prims"])]["material"]
        _, _, _, _, _, tfac = _slot_info(tgt, mat0, slot, {})
        col = colours(src, slot, st, sb, cache)
        safe = np.where(np.abs(tfac) < 1e-6, 1.0, tfac)
        col = np.where(np.abs(tfac) < 1e-6, 0.0, col / safe)
        far = sd > max_dist * src["height"]
        own = _rgba(arr)
        up = np.repeat(np.repeat(own, k, axis=0), k, axis=1)
        bake = up.copy()
        cv = bake[cov]
        cv[~far] = np.clip(col[~far], 0, 1)
        bake[cov] = cv
        px = np.clip(np.rint(bake * 255), 0, 255).astype(np.uint8)
        filled, ginfo = et.dilate_gutter(px, cov, passes=et.gutter_passes(Wb, Hb, W, H))
        out = _box(filled.astype(np.float64), k) if k > 1 else filled.astype(np.float64)
        out = np.clip(np.rint(out), 0, 255).astype(np.uint8)
        if ch == 1:
            out = out[..., :1]
        elif ch == 2:
            out = out[..., [0, 3]]
        elif ch == 3:
            out = out[..., :3]
        png = et.png_encode(W, H, out.shape[2], out.tobytes())
        im = g["images"][img_idx]
        if "bufferView" not in im:
            row["skipped"] = "image is not in the BIN chunk"
            continue
        new_views[im["bufferView"]] = png
        im["mimeType"] = "image/png"
        row.update({"slot": slot, "texCoord": tc, "size": [W, H], "bake_size": [Wb, Hb], "supersample": k,
                    "covered_bake_texels": int(cov.sum()), "baked_from_source": int((~far).sum()),
                    "kept_too_far": int(far.sum()), "normal_fallback": int(sf.sum()), "brute_force_queries": int(brute),
                    "overlap_texels": int(overlap), "tiling_triangles_skipped": int(skipped),
                    "source_distance_p95_share": round(float(np.percentile(sd, 95) / src["height"]), 6),
                    "gutter": {"passes": ginfo["passes"], "filled_texels": ginfo["filled_texels"]},
                    "before": {"bytes": len(raw_img), "sha256": hashlib.sha256(raw_img).hexdigest()},
                    "after": {"bytes": len(png), "sha256": hashlib.sha256(png).hexdigest()}})
    if not new_views:
        raise RebakeRefused("every target image was skipped: " + "; ".join(
            f"image {r['image']}: {r.get('skipped')}" for r in rows))
    for i in sorted(normal_images):
        rows.append({"image": i, "slots": ["normal"], "skipped": "normal maps are never re-baked (tangent space)"})
    new_blob = et.relay_bin(g, blob, new_views, 0)
    out = gf.write_glb(g, new_blob)
    old, oblob = gf.read_glb(target_raw)
    new, nblob = gf.read_glb(out)
    same = all(bytes(oblob[o.get("byteOffset", 0):o.get("byteOffset", 0) + o["byteLength"]]) ==
               bytes(nblob[n.get("byteOffset", 0):n.get("byteOffset", 0) + n["byteLength"]])
               for vi, (o, n) in enumerate(zip(old.get("bufferViews", []), new.get("bufferViews", [])))
               if vi not in new_views and o.get("buffer", 0) == 0)
    if not same:
        raise RebakeRefused("internal check failed: a view that is not a re-baked image changed")
    report = {"frame": frame, "images": rows, "views_changed": sorted(new_views), "other_views_byte_identical": same,
              "max_dist_share": max_dist, "source_triangles": int(len(src["A"])),
              "target_triangles": int(len(tgt["A"])), "bytes_before": len(target_raw), "bytes_after": len(out),
              "seconds": round(time.time() - t0, 1)}
    return out, report


# ----------------------------------------------------------------------------------------------- fidelity
def fidelity(source_raw: bytes, target_raw: bytes, points=40000, seed=0, joint_names=True):
    """How far the target's base colour is from the source's at the same places (see the module docstring)."""
    src, tgt = load(source_raw), load(target_raw)
    surface = Surface(src)
    frame = frame_check(src, tgt, surface)
    rng = np.random.default_rng(seed)
    w = tgt["area"] / tgt["area"].sum()
    t = rng.choice(len(w), size=points, p=w)
    r1, r2 = np.sqrt(rng.random(points)), rng.random(points)
    b = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], axis=1)
    P = b[:, :1] * tgt["A"][t] + b[:, 1:2] * tgt["B"][t] + b[:, 2:] * tgt["C"][t]
    tcol = colours(tgt, "base", t, b, {})
    pid = tgt["prim"][t]
    st, sb, sd, sf = surface.nearest(P, tgt["fn"][t], reach=MAX_DIST * src["height"])
    scol = colours(src, "base", st, sb, {})
    diff = np.abs(tcol[:, :3] - scol[:, :3]).max(axis=1)
    far = sd > MAX_DIST * src["height"]
    rep = {"frame": frame, "points": int(points), "seed": seed, "too_far_points": int(far.sum()),
           "normal_fallback_points": int(sf.sum()), "brute_force_points": int(surface.brute_force),
           "diff_mean": round(float(diff.mean()), 4),
           "diff_p50": round(float(np.percentile(diff, 50)), 4),
           "diff_p90": round(float(np.percentile(diff, 90)), 4),
           "diff_p99": round(float(np.percentile(diff, 99)), 4),
           "off_share_0.25": round(float((diff > 0.25).mean()), 4),
           "off_share_0.5": round(float((diff > 0.5).mean()), 4)}
    joints = [tgt["prims"][p]["joints"] for p in range(len(tgt["prims"]))]
    if all(j is not None for j in joints):
        g = tgt["g"]
        names = [g["nodes"][n].get("name", str(n)) for n in g["skins"][0]["joints"]] if joint_names else None
        dom = np.empty(points, np.int64)
        for p in np.unique(pid):
            sel = pid == p
            rec = tgt["prims"][p]
            F = rec["F"][t[sel] - rec["first"]]
            jv = rec["joints"][F]
            dom[sel] = [np.bincount(x).argmax() for x in jv]
        by = {}
        for j in np.unique(dom):
            sel = dom == j
            by[names[j] if names else int(j)] = {"points": int(sel.sum()),
                                                 "off_share_0.25": round(float((diff[sel] > 0.25).mean()), 4),
                                                 "off_points_0.25": int((diff[sel] > 0.25).sum())}
        rep["by_joint"] = dict(sorted(by.items(), key=lambda kv: -kv[1]["off_points_0.25"]))
    return rep
