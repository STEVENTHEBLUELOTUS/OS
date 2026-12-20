"""Garment Studio V1 (V9.7; Sigma 12-14 item 2, the clothes rules of docs/evidence/v96_council/lane4_preset_cast_spec.md).

A garment modelled on a rigged body (same space as the body's bind pose, as exported) is skinned to the body's
skeleton and checked the way the spec asks:
- weights: each garment vertex takes the body's weights at the nearest body surface point (barycentric, as
  edon_fit_rig does for template transfer), relaxed along the garment (--smooth) and cut to four bones with
  continuous top-4 (no rank-swap jumps);
- poke-through: every body vertex under the garment is paired with its nearest garment point (the offset must run
  along the garment normal; vertices beside a hem are not "under"); the signed distance along the garment's outward
  normal is measured at rest and, with both meshes skinned, in every pose of the selected clips (a body vertex
  outside the cloth pokes through);
- body faces under cloth: triangles whose three vertices are under the garment interior (not within two triangle rings
  of a hem) can be removed (--cull), as the spec asks ("delete body faces under cloth");
- hems: the garment's open edges form loops; each must be closed with at least 12 vertices and, given the source
  garment, lie within 0.5% of the height of a source hem;
- knees: where the garment covers a knee, the garment triangles across it (within 5% of the height of the knee joint
  along the leg, weighted mostly to that leg) must number at least 108 with at least 3 vertex rings (rings counted
  as 0.5%-of-height bands along the leg holding at least 6 vertices: an approximation of edge loops);
- names: no "GTA_SA" in any name, URI or string of the output, nor in its file name (the repo is public).
The body and the garment are written as one GLB: the garment is a second mesh node on the body's skin 0, with its own
materials and textures copied over. Nothing here needs Blender; scipy is needed for the nearest-point search.
"""
from __future__ import annotations

import copy
import struct

import numpy as np

import edon_anim as ea
import edon_fit_rig as fr
from edon_gltf_fix import read_glb, write_glb

VERSION = "9.7"
FORBIDDEN = ("gta_sa",)
HEM_MIN_VERTICES = 12
HEM_TOL_FRAC = 0.005
KNEE_RADIUS_FRAC = 0.05
KNEE_MIN_TRIANGLES = 108
KNEE_MIN_RINGS = 3
COVER_FRAC = 0.03            # a body vertex is "under" the garment within 3% of the height of it
POKE_EPS_FRAC = 0.0003       # outside the cloth by more than 0.03% of the height (0.5 mm at 1.7 m) is a poke
_COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class GarmentError(Exception):
    pass


# ---------------------------------------------------------------- reading a static garment
def _node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    return ea.trs(np.array(n.get("translation", [0, 0, 0]), float)[None],
                  np.array(n.get("rotation", [0, 0, 0, 1]), float)[None],
                  np.array(n.get("scale", [1, 1, 1]), float)[None])[0]


def _acc(g, blob, i):
    return fr.accessor(g, blob, i)


def load_garment(raw):
    """Triangle primitives of every mesh node in the default scene, world transforms baked in."""
    g, blob = read_glb(raw)
    if g.get("skins"):
        raise GarmentError("the garment is already skinned: give the static garment")
    nodes = g.get("nodes", [])
    scene = g.get("scenes", [{"nodes": list(range(len(nodes)))}])[g.get("scene", 0)]
    prims, stack = [], [(i, np.eye(4)) for i in scene.get("nodes", [])]
    while stack:
        i, parent = stack.pop()
        n = nodes[i]
        M = parent @ _node_matrix(n)
        for c in n.get("children", []):
            stack.append((c, M))
        if "mesh" not in n:
            continue
        for pi, pr in enumerate(g["meshes"][n["mesh"]]["primitives"]):
            if pr.get("mode", 4) != 4 or "POSITION" not in pr["attributes"]:
                continue
            at = pr["attributes"]
            P = _acc(g, blob, at["POSITION"]).astype(float)
            P = P @ M[:3, :3].T + M[:3, 3]
            Nn = None
            if "NORMAL" in at:
                Nn = _acc(g, blob, at["NORMAL"]).astype(float) @ np.linalg.inv(M[:3, :3])
                Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-12)
            F = (_acc(g, blob, pr["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in pr
                 else np.arange(len(P)).reshape(-1, 3))
            if np.linalg.det(M[:3, :3]) < 0:
                F = F[:, ::-1]
            uv = _acc(g, blob, at["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in at else None
            prims.append({"node": n.get("name", f"node{i}"), "P": P, "N": Nn, "UV": uv, "F": F,
                          "material": pr.get("material")})
    if not prims:
        raise GarmentError("no triangle primitive in the garment")
    off = np.cumsum([0] + [len(p["P"]) for p in prims])
    for p, o in zip(prims, off):
        p["start"] = int(o)
    return {"g": g, "blob": blob, "prims": prims, "P": np.vstack([p["P"] for p in prims]),
            "F": np.vstack([p["F"] + p["start"] for p in prims])}


# ---------------------------------------------------------------- geometry
def closest_points(X, P, F, k=12, chunk=40000):
    """Nearest point on the triangles (P, F) to every row of X: (triangle, barycentrics, distance)."""
    from scipy.spatial import cKDTree
    tree = cKDTree(P[F].mean(1))
    kk = min(k, len(F))
    tri = np.zeros(len(X), np.int64)
    bary = np.zeros((len(X), 3))
    dist = np.zeros(len(X))
    for s in range(0, len(X), chunk):
        p = X[s:s + chunk]
        _, cand = tree.query(p, kk)
        cand = cand.reshape(len(p), kk)
        best = np.full(len(p), np.inf)
        for j in range(kk):
            t = F[cand[:, j]]
            q, b = fr.closest_on_triangles(p, P[t[:, 0]], P[t[:, 1]], P[t[:, 2]])
            d = ((q - p) ** 2).sum(1)
            m = d < best
            best[m] = d[m]
            tri[s:s + chunk][m], bary[s:s + chunk][m] = cand[m, j], b[m]
        dist[s:s + chunk] = np.sqrt(best)
    return tri, bary, dist


def tri_normals(X, F):
    n = np.cross(X[..., F[:, 1], :] - X[..., F[:, 0], :], X[..., F[:, 2], :] - X[..., F[:, 0], :])
    return n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)


def vertex_normals(P, F):
    inv, n = ea.weld(P)
    Fw = inv[F]
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    acc = np.zeros((n, 3))
    for c in range(3):
        np.add.at(acc, Fw[:, c], fn)
    acc /= np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-12)
    return acc[inv]


def safe_normals(P, F, N=None):
    """Unit normals for every vertex (Khronos: NORMAL must be unit length): the given ones where usable, else the
    area-weighted vertex normal, else +Y."""
    calc = vertex_normals(P, F)
    out = calc if N is None else np.where((np.linalg.norm(N, axis=1) > 0.5)[:, None], N, calc)
    bad = ~(np.abs(np.linalg.norm(out, axis=1) - 1) < 1e-3)
    out[bad] = (0.0, 1.0, 0.0)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def boundary_loops(P, F):
    """Open-edge loops of a mesh (welded): list of welded-vertex index arrays and whether each closes."""
    inv, n = ea.weld(P)
    Fw = inv[F]
    he = np.sort(np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]]), 1)
    he = he[he[:, 0] != he[:, 1]]
    e, cnt = np.unique(he, axis=0, return_counts=True)
    b = e[cnt == 1]
    adj = {}
    for x, y in b:
        adj.setdefault(int(x), []).append(int(y))
        adj.setdefault(int(y), []).append(int(x))
    seen, loops = set(), []
    for s in adj:
        if s in seen:
            continue
        loop, prev, cur, closed = [s], None, s, False
        seen.add(s)
        while True:
            nxt = [v for v in adj[cur] if v != prev and (v not in seen or (v == s and len(loop) > 2))]
            if not nxt:
                break
            v = nxt[0]
            if v == s:
                closed = all(len(adj[x]) == 2 for x in loop)
                break
            loop.append(v)
            seen.add(v)
            prev, cur = cur, v
        loops.append((np.array(loop), closed))
    rep = np.zeros(n, np.int64)
    rep[inv[::-1]] = np.arange(len(inv))[::-1]
    return [(P[rep[lp]], closed) for lp, closed in loops], set(int(v) for v in adj), inv


def hem_report(P, F, H, source=None):
    loops, bverts, _ = boundary_loops(P, F)
    src = boundary_loops(source[0], source[1])[0] if source is not None else None
    out = []
    for X, closed in loops:
        rec = {"vertices": int(len(X)), "closed": bool(closed), "centroid": [round(float(v), 4) for v in X.mean(0)],
               "perimeter_m": round(float(np.linalg.norm(np.diff(np.vstack([X, X[:1]]), axis=0), axis=1).sum()), 4)}
        if src is not None:
            d = [float(np.linalg.norm(X.mean(0) - S.mean(0))) for S, _ in src]
            rec["source_offset_frac"] = round(min(d) / H, 5) if d else None
        out.append(rec)
    return out


def hem_zone(P, F, rings=2):
    """Garment triangles within `rings` triangle rings of an open edge (a hem, a cuff, a collar)."""
    _, bverts, inv = boundary_loops(P, F)
    Fw = inv[F]
    near = np.zeros(int(inv.max()) + 1, bool)
    near[list(bverts)] = True
    zone = near[Fw].any(1)
    for _ in range(rings - 1):
        near[Fw[zone].ravel()] = True
        zone = near[Fw].any(1)
    return zone


# ---------------------------------------------------------------- weights
def transfer_weights(Pg, Fg, rig, smooth=3):
    BJ, BW = rig.J[:, :4], rig.W[:, :4] / np.maximum(rig.W[:, :4].sum(1, keepdims=True), 1e-12)
    D, dist = fr.nearest_surface_weights(Pg, rig.P, rig.F, BJ, BW, len(rig.joints))
    D = fr.smooth_weights(D, Fg, Pg, smooth)
    J, W = fr.top4(np.pad(D, ((0, 0), (0, max(0, 5 - D.shape[1])))), "continuous")   # top4 reads 5 columns
    return J, W, dist


# ---------------------------------------------------------------- poke-through
def correspond(body_P, gP, gF, H, body_N=None):
    """Body vertex -> nearest cloth point. covered: within COVER_FRAC x height and along the cloth's normal.
    body_N (V9.10.4, Round 2; None = V9.7): a body vertex is under the cloth only when it also faces the way the cloth
    faces. A limb beside the cloth faces it: the hero's A-pose arms hang 3-5 cm from the shirt's sides, and without
    this their inner faces counted as pokes through the shirt."""
    tri, bary, dist = closest_points(body_P, gP, gF)
    q = np.einsum("vc,vcd->vd", bary, gP[gF[tri]])
    n = tri_normals(gP, gF)[tri]
    d = body_P - q
    s = (d * n).sum(1)
    align = np.abs(s) / np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    covered = (dist <= COVER_FRAC * H) & ((align >= 0.8) | (dist <= 1e-4 * H))
    flipped = False
    if covered.any() and np.median(s[covered]) > 0:                # garment wound inward: measure with -n
        s, flipped = -s, True
    if body_N is not None:
        covered &= (body_N * n).sum(1) * (-1.0 if flipped else 1.0) > 0.0
    return {"tri": tri, "bary": bary, "s": s, "covered": covered, "flipped": flipped}


SHELL_FRAC = 0.04            # V9.10.4: a body shell with under 4% of the body's faces is an accessory (pendant, chain)
SHELL_UNDER_FRAC = 0.5       # ... culled whole with the cloth when at least half its vertices are under the interior


def small_shells(P, F, frac=SHELL_FRAC):
    """Per face: the label of its shell (faces joined over shared edges, welded; an edge used by 3+ faces joins them
    all) and whether that shell has fewer than frac of all faces. A shell that touches another at a vertex only stays
    its own: the playtest hero's pendant meets its chest at a vertex and joined the body when shells were joined over
    vertices."""
    lab, k = _edge_shells(P, F)
    size = np.bincount(lab, minlength=k)
    return lab, size[lab] < frac * len(F)


def _edge_shells(P, F):
    """Faces joined over shared welded edges: (per-face label, count)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    inv, n = ea.weld(P)
    Fw = inv[F]
    e = np.sort(np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]]), 1)
    fid = np.tile(np.arange(len(F)), 3)
    key = e[:, 0].astype(np.int64) * max(n, 1) + e[:, 1]
    order = np.argsort(key, kind="stable")
    ks, fs = key[order], fid[order]
    same = ks[1:] == ks[:-1]
    r, c = fs[1:][same], fs[:-1][same]
    k, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(len(F), len(F))), directed=False)
    return lab, int(k)


def _components(P, F):
    """Connected components of a mesh over welded vertices: (per-face label, count)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    inv, n = ea.weld(P)
    Fw = inv[F]
    r = np.r_[Fw[:, 0], Fw[:, 1], Fw[:, 2]]
    c = np.r_[Fw[:, 1], Fw[:, 2], Fw[:, 0]]
    k, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(n, n)), directed=False)
    return lab[Fw[:, 0]], int(k)


def _closed_signed_volume(P, F):
    """Signed volume of a closed component (None when any welded edge is not shared by exactly two faces)."""
    inv, _ = ea.weld(P)
    Fw = inv[F]
    e = np.sort(np.r_[Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]], axis=1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    if (cnt != 2).any():
        return None
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def orient_outward(gP, gF, body_P, H):
    """V9.10.3: per connected component, the garment's winding turned to face away from the body.

    A component that covers body vertices (as correspond() pairs them) is flipped when the median signed offset of
    those body vertices along its own face normals is positive, i.e. its faces point into the body; a component
    covering fewer than 3 body vertices is flipped only when it is closed with a negative signed volume. Returns the
    new faces, a per-vertex flip mask (for the normals) and a report. correspond() keeps measuring either way."""
    tri, bary, dist = closest_points(body_P, gP, gF)
    q = np.einsum("vc,vcd->vd", bary, gP[gF[tri]])
    n = tri_normals(gP, gF)[tri]
    d = body_P - q
    s = (d * n).sum(1)
    align = np.abs(s) / np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    covered = (dist <= COVER_FRAC * H) & ((align >= 0.8) | (dist <= 1e-4 * H))
    lab, k = _components(gP, gF)
    F = gF.copy()
    vflip = np.zeros(len(gP), bool)
    comps = []
    for c in range(k):
        fm = lab == c
        m = covered & (lab[tri] == c)
        if m.sum() >= 3:
            flip, basis = bool(np.median(s[m]) > 0), "covered body vertices"
        else:
            vol = _closed_signed_volume(gP, gF[fm])
            flip, basis = (vol is not None and vol < 0), ("closed volume" if vol is not None else "open, no body: kept")
        if flip:
            F[fm] = F[fm][:, ::-1]
            vflip[np.unique(gF[fm])] = True
        comps.append({"faces": int(fm.sum()), "covered_body_vertices": int(m.sum()), "flipped": flip, "basis": basis})
    return F, vflip, {"components": k, "flipped_components": int(sum(c["flipped"] for c in comps)),
                      "flipped_faces": int(sum(c["faces"] for c in comps if c["flipped"])), "per_component": comps}


PUSH_MARGIN_FRAC = 0.003     # V9.10.3: cloth pushed this far (0.3% of the height, 5.7 mm at 1.9 m) past the body
PUSH_RADIUS_FRAC = 0.03      # neighbours within 3% of the height follow with a smooth falloff
PUSH_MAX_FRAC = 0.03         # no garment vertex moves more than 3% of the height in all; deeper pokes stay as failures
PUSH_ITERS = 8


def push_out(gP, gF, body_P, H, keep_v=None, margin_frac=PUSH_MARGIN_FRAC, radius_frac=PUSH_RADIUS_FRAC,
             max_frac=PUSH_MAX_FRAC, iters=PUSH_ITERS, body_N=None):
    """V9.10.3: where body vertices poke through the garment at rest, move the cloth out along its vertex normals and
    repeat until no covered body vertex is outside it or the iterations run out.

    Each poke moves the three corners of its nearest cloth triangle by its need (its offset outside + margin), so the
    nearest cloth point clears it however coarse the garment; neighbours within radius_frac x height follow with the
    falloff (1 - (d/R)^2)^2; the largest need wins; welded copies move together. Only open components (cloth with a
    hem) move: closed shells (shoes, watch cases) are rigid accessories and keep their shape (cull the body under
    them instead). No vertex moves more than max_frac x height in all: deeper pokes are reported, not hidden. Faces
    must point outward first (orient_outward). Returns the new positions and a report."""
    from scipy.spatial import cKDTree
    P = gP.astype(float).copy()
    eps = POKE_EPS_FRAC * H
    R, cap = radius_frac * H, max_frac * H
    lab, k = _components(gP, gF)
    inv, _ = ea.weld(gP)
    movable = np.zeros(len(P), bool)
    open_comps = []
    for c in range(k):
        Fc = gF[lab == c]
        if _closed_signed_volume(gP, Fc) is None:          # has open edges: cloth
            movable[np.unique(Fc)] = True
            open_comps.append(c)
    hist, total = [], np.zeros(len(P))
    best = (None, None, None)                                 # (pokes, positions, total move) of the best pass
    for _ in range(iters + 1):
        corr = correspond(body_P, P, gF, H, body_N)
        poke = corr["covered"] & (corr["s"] > eps) & movable[gF[corr["tri"]]].any(1)
        if keep_v is not None:
            poke &= keep_v
        hist.append(int(poke.sum()))
        if best[0] is None or hist[-1] < best[0]:
            best = (hist[-1], P.copy(), total.copy())
        if not poke.any() or len(hist) > iters:
            break
        tri = corr["tri"][poke]
        q = np.einsum("vc,vcd->vd", corr["bary"][poke], P[gF[tri]])
        need = corr["s"][poke] + margin_frac * H
        Nv = vertex_normals(P, gF) * (-1.0 if corr["flipped"] else 1.0)
        disp = np.zeros(len(P))
        for v, nb in enumerate(cKDTree(q).query_ball_point(P, R)):
            if nb:
                dd = np.linalg.norm(q[nb] - P[v], axis=1) / R
                disp[v] = float((need[nb] * (1 - np.minimum(dd, 1) ** 2) ** 2).max())
        corner = np.zeros(len(P))
        np.maximum.at(corner, gF[tri].ravel(), np.repeat(need, 3))
        disp = np.maximum(disp, corner)
        wd = np.zeros(inv.max() + 1)
        np.maximum.at(wd, inv, disp)                          # welded copies move together
        disp = np.where(movable, np.minimum(wd[inv], np.maximum(cap - total, 0.0)), 0.0)
        if not (disp > 0).any():
            break
        P += disp[:, None] * Nv
        total += disp
    P, total = best[1], best[2]                               # a later pass can uncover new pokes: keep the best
    return P, {"open_components_moved": len(open_comps), "closed_components_kept": k - len(open_comps),
               "pokes_per_pass": hist, "kept_pass": int(hist.index(best[0])), "vertices_moved": int((total > 0).sum()),
               "max_move_m": round(float(total.max(initial=0.0)), 5), "cap_m": round(cap, 5),
               "vertices_at_cap": int((total >= cap - 1e-9).sum()), "margin_m": round(margin_frac * H, 5),
               "radius_m": round(R, 5)}


def pose_pokes(rig, gF, gJ, gW, gP, corr, keep_v, clips, fps, eps, max_frames=24):
    """Per clip: body vertices (kept, under the garment) outside the cloth in any sampled pose, and the garment's
    own edge stretch."""
    cv = np.flatnonzero(corr["covered"] & keep_v)
    sign = -1.0 if corr["flipped"] else 1.0
    gE = ea.edges_of(gF)
    l0 = np.linalg.norm(gP[gE[:, 0]] - gP[gE[:, 1]], axis=1)
    ok = l0 > 1e-9
    poked = np.zeros(len(rig.P), bool)
    per_clip = []
    for clip in clips:
        times = rig.frames(clip, fps, lo=2, hi=max_frames)
        _, Mj = rig.pose(clip, times)
        Xb = rig.deform(rig.blend(Mj, idx=cv), rig.P[cv])
        Xg = rig.deform(rig.blend(Mj, J=gJ, W=gW), gP)
        tri = gF[corr["tri"][cv]]
        q = np.einsum("vc,tvcd->tvd", corr["bary"][cv], Xg[:, tri])
        n = np.cross(Xg[:, tri[:, 1]] - Xg[:, tri[:, 0]], Xg[:, tri[:, 2]] - Xg[:, tri[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)
        s = sign * ((Xb - q) * n).sum(-1)
        hit = (s > eps).any(0)
        poked[cv[hit]] = True
        strain = np.abs(np.linalg.norm(Xg[:, gE[ok, 0]] - Xg[:, gE[ok, 1]], axis=-1) / l0[ok] - 1)
        per_clip.append({"name": clip.name, "frames": int(len(times)), "body_vertices_poking": int(hit.sum()),
                         "max_outside_m": round(float(max(s.max(), 0.0)), 5),
                         "garment_strain_p99": round(float(np.percentile(strain, 99)), 4),
                         "garment_strain_max": round(float(strain.max()), 4)})
    return poked, per_clip


# ---------------------------------------------------------------- knees
def knee_report(rig, gP, gF, H, J, W):
    """Per side: the garment triangles across the knee (centroid within 5% of the height of the knee joint along
    the leg, and the triangle's corners weighted at least half to that side's thigh and calf) and the vertex rings
    there (0.5%-of-height bands along the leg holding at least 6 vertices: an approximation of edge loops)."""
    out = {}
    tc = gP[gF].mean(1)
    for side in ("l", "r"):
        k, th, ft = rig.joint(f"calf_{side}"), rig.joint(f"thigh_{side}"), rig.joint(f"foot_{side}")
        if k is None or th is None:
            continue
        knee = rig.bind[k][:3, 3]
        lower = rig.bind[ft][:3, 3] if ft is not None else knee + (knee - rig.bind[th][:3, 3])
        axis = lower - rig.bind[th][:3, 3]
        axis /= max(np.linalg.norm(axis), 1e-12)
        leg = ((J == k) * W).sum(1) + ((J == th) * W).sum(1)
        zone = (np.abs((tc - knee) @ axis) <= KNEE_RADIUS_FRAC * H) & (leg[gF].mean(1) >= 0.5)
        if not zone.any():
            out[side] = {"covered": False}
            continue
        vz = np.unique(gF[zone].ravel())
        bins = np.floor(((gP[vz] - knee) @ axis) / (0.005 * H)).astype(np.int64)
        _, cnt = np.unique(bins, return_counts=True)
        rings = int((cnt >= 6).sum())
        out[side] = {"covered": True, "triangles": int(zone.sum()), "rings": rings,
                     "pass": bool(zone.sum() >= KNEE_MIN_TRIANGLES and rings >= KNEE_MIN_RINGS)}
    return out


# ---------------------------------------------------------------- names
def name_hits(obj, path="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            hits += name_hits(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits += name_hits(v, f"{path}[{i}]")
    elif isinstance(obj, str) and any(f in obj.lower() for f in FORBIDDEN):
        hits.append(path)
    return hits


# ---------------------------------------------------------------- writing
class _Bin:
    def __init__(self, g, blob):
        self.g, self.blob = g, bytearray(blob or b"")
        g.setdefault("buffers", [{"byteLength": 0}])
        g.setdefault("bufferViews", [])
        g.setdefault("accessors", [])

    def view(self, data, target=None):
        self.blob += b"\x00" * (-len(self.blob) % 4)
        v = {"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.blob += data
        self.g["bufferViews"].append(v)
        return len(self.g["bufferViews"]) - 1

    def acc(self, arr, comp, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = {"bufferView": self.view(arr.tobytes(), target), "componentType": comp, "count": int(len(arr)),
             "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(0)]
            a["max"] = [float(x) for x in arr.max(0)]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def done(self):
        self.blob += b"\x00" * (-len(self.blob) % 4)
        self.g["buffers"][0]["byteLength"] = len(self.blob)
        return bytes(self.blob)


def _copy_materials(gg, gblob, g, out):
    """Copy the garment's materials (and their textures, samplers and embedded images) into g; returns the map."""
    mat_map, tex_map, img_map, smp_map = {}, {}, {}, {}

    def image(i):
        if i not in img_map:
            im = dict(gg["images"][i])
            if "bufferView" in im:
                v = gg["bufferViews"][im["bufferView"]]
                o = v.get("byteOffset", 0)
                im["bufferView"] = out.view(bytes(gblob[o:o + v["byteLength"]]))
            g.setdefault("images", []).append(im)
            img_map[i] = len(g["images"]) - 1
        return img_map[i]

    def texture(i):
        if i not in tex_map:
            t = dict(gg["textures"][i])
            if "sampler" in t:
                si = t["sampler"]
                if si not in smp_map:
                    g.setdefault("samplers", []).append(dict(gg["samplers"][si]))
                    smp_map[si] = len(g["samplers"]) - 1
                t["sampler"] = smp_map[si]
            if "source" in t:
                t["source"] = image(t["source"])
            g.setdefault("textures", []).append(t)
            tex_map[i] = len(g["textures"]) - 1
        return tex_map[i]

    def remap(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.endswith("Texture") and isinstance(v, dict) and "index" in v:
                    v["index"] = texture(v["index"])
                remap(v)
        elif isinstance(o, list):
            for v in o:
                remap(v)

    for i, m in enumerate(gg.get("materials", [])):
        m = copy.deepcopy(m)
        remap(m)
        g.setdefault("materials", []).append(m)
        mat_map[i] = len(g["materials"]) - 1
    for key in ("extensionsUsed", "extensionsRequired"):
        for e in gg.get(key, []):
            if e not in g.setdefault(key, []):
                g[key].append(e)
    return mat_map


def merge(body_raw, garment, J, W, name="Garment", cull_faces=None, rig=None):
    """The body GLB with the garment added as a second mesh node on skin 0. cull_faces: per body triangle (rig.F
    order, the rig's skinned mesh), True to remove it (rewritten in place in each primitive's index accessor)."""
    g, blob = read_glb(body_raw)
    g = copy.deepcopy(g)
    out = _Bin(g, blob)
    if cull_faces is not None and cull_faces.any():
        rig = rig or ea.Rig(body_raw)
        start_face = 0
        for p in rig.prims:
            pr = g["meshes"][rig.mesh_index]["primitives"][p["primitive"]]
            if "indices" not in pr:
                raise GarmentError("culling needs indexed body primitives")
            a = g["accessors"][pr["indices"]]
            nf = a["count"] // 3
            keep = ~cull_faces[start_face:start_face + nf]
            start_face += nf
            if keep.all():
                continue
            if not keep.any():
                raise GarmentError(f"culling would empty body primitive {p['primitive']}")
            v = g["bufferViews"][a["bufferView"]]
            dt = np.dtype(_COMP[a["componentType"]])
            o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
            idx = np.frombuffer(bytes(out.blob[o:o + a["count"] * dt.itemsize]), dt).reshape(-1, 3)[keep]
            out.blob[o:o + idx.nbytes] = idx.astype(dt).tobytes()
            a["count"] = int(idx.size)
            if "min" in a:
                a["min"], a["max"] = [int(idx.min())], [int(idx.max())]
    mat_map = _copy_materials(garment["g"], garment["blob"], g, out)
    njoints = len(g["skins"][0]["joints"])
    jt = (np.uint8, 5121) if njoints <= 256 else (np.uint16, 5123)
    prims = []
    for p in garment["prims"]:
        s, c = p["start"], len(p["P"])
        Nn = safe_normals(p["P"], p["F"], p["N"])
        at = {"POSITION": out.acc(p["P"].astype("<f4"), 5126, "VEC3", 34962, True),
              "NORMAL": out.acc(Nn.astype("<f4"), 5126, "VEC3", 34962),
              "JOINTS_0": out.acc(J[s:s + c].astype(jt[0]), jt[1], "VEC4", 34962),
              "WEIGHTS_0": out.acc(W[s:s + c].astype("<f4"), 5126, "VEC4", 34962)}
        if p["UV"] is not None:
            at["TEXCOORD_0"] = out.acc(p["UV"].astype("<f4"), 5126, "VEC2", 34962)
        pr = {"attributes": at, "indices": out.acc(p["F"].reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}
        if p["material"] is not None:
            pr["material"] = mat_map[p["material"]]
        prims.append(pr)
    g["meshes"].append({"name": name, "primitives": prims})
    g["nodes"].append({"name": name, "mesh": len(g["meshes"]) - 1, "skin": 0})
    g["scenes"][g.get("scene", 0)]["nodes"].append(len(g["nodes"]) - 1)
    return write_glb(g, out.done())


# ---------------------------------------------------------------- the whole fit
def _apply_geometry(gar, P, F, vflip, moved):
    """Write new garment positions/faces back into its primitives (faces stay in primitive order); normals are
    negated where the winding was flipped, recomputed (None) where the cloth moved."""
    nf = np.cumsum([0] + [len(p["F"]) for p in gar["prims"]])
    for i, p in enumerate(gar["prims"]):
        s, c = p["start"], len(p["P"])
        p["P"] = P[s:s + c]
        p["F"] = F[nf[i]:nf[i + 1]] - s
        if p["N"] is not None:
            p["N"] = np.where(vflip[s:s + c, None], -p["N"], p["N"])
            if moved[s:s + c].any():
                p["N"] = None
    gar["P"], gar["F"] = P, F


def fit(body_raw, garment_raw, name="Garment", smooth=3, cull=False, clips=None, pose_fps=5.0, source_raw=None,
        out_name=None, orient=False, push=False, cover_normals=False, cull_shells=False):
    """orient (V9.10.3): turn each garment component's winding to face away from the body (orient_outward) and write
    it so; push (V9.10.3): move the cloth out where the body pokes through at rest (push_out). Both off = V9.7.
    cover_normals (V9.10.4): a body vertex is under the cloth only when it faces the way the cloth does (correspond);
    cull_shells (V9.10.4, with cull): a small body shell (SHELL_FRAC) with at least half its vertices under the cloth's
    interior is culled whole (a pendant under a shirt). Both off = V9.10.3."""
    rig = ea.Rig(body_raw)
    H = rig.height
    body_N = vertex_normals(rig.P, rig.F) if cover_normals else None
    gar = load_garment(garment_raw)
    gP, gF = gar["P"], gar["F"]
    fixes = {}
    if orient or push:
        vflip = np.zeros(len(gP), bool)
        newF = gF
        if orient:
            newF, vflip, fixes["orient"] = orient_outward(gP, gF, rig.P, H)
        newP = gP
        if push:
            newP, fixes["push_out"] = push_out(gP, newF, rig.P, H, body_N=body_N)
        _apply_geometry(gar, newP, newF, vflip, np.linalg.norm(newP - gP, axis=1) > 0)
        gP, gF = gar["P"], gar["F"]
    J, W, tdist = transfer_weights(gP, gF, rig, smooth)
    corr = correspond(rig.P, gP, gF, H, body_N)
    zone = hem_zone(gP, gF)
    interior = corr["covered"] & ~zone[corr["tri"]]
    cull_faces = interior[rig.F].all(1) if cull else np.zeros(len(rig.F), bool)
    shells_culled = 0
    if cull and cull_shells:
        lab, small = small_shells(rig.P, rig.F)
        for c in np.unique(lab[small]):
            fm = lab == c
            vs = np.unique(rig.F[fm])
            if interior[vs].mean() >= SHELL_UNDER_FRAC:
                cull_faces |= fm
                shells_culled += 1
    keep_v = np.zeros(len(rig.P), bool)
    keep_v[rig.F[~cull_faces].ravel()] = True
    eps = POKE_EPS_FRAC * H
    rest_poke = corr["covered"] & keep_v & (corr["s"] > eps)
    sel = [c for c in rig.clips if clips is None or c.name in clips]
    poked, per_clip = pose_pokes(rig, gF, J, W, gP, corr, keep_v, sel, pose_fps, eps)
    src = None
    if source_raw is not None:
        s = load_garment(source_raw)
        src = (s["P"], s["F"])
    hems = hem_report(gP, gF, H, src)
    knees = knee_report(rig, gP, gF, H, J, W)
    rep = {"tool": "garment_studio", "version": VERSION, "name": name, "height_m": round(H, 4),
           "body": {"vertices": int(len(rig.P)), "triangles": int(len(rig.F)), "joints": int(len(rig.joints)),
                    "clips": len(rig.clips)},
           "garment": {"vertices": int(len(gP)), "triangles": int(len(gF)), "primitives": len(gar["prims"]),
                       "materials": len(gar["g"].get("materials", [])),
                       "winding_flipped_for_measuring": bool(corr["flipped"])},
           "weights": {"smooth_iterations": smooth, "top4": "continuous",
                       "transfer_distance_p50_frac": round(float(np.median(tdist)) / H, 5),
                       "transfer_distance_max_frac": round(float(tdist.max()) / H, 5)},
           "body_under_garment": {"vertices": int(corr["covered"].sum()), "interior_vertices": int(interior.sum()),
                                  "faces_culled": int(cull_faces.sum()), "small_shells_culled": shells_culled,
                                  "cover_normals": bool(cover_normals)},
           "poke_through": {"eps_m": round(eps, 5), "rest_vertices": int(rest_poke.sum()),
                            "rest_max_outside_m": round(float(max(corr["s"][corr["covered"] & keep_v].max(initial=0.0),
                                                                  0.0)), 5),
                            "pose_vertices": int(poked.sum()), "clips_audited": len(sel), "per_clip": per_clip},
           "hems": hems, "knees": knees, "fixes": fixes}
    gates = {"poke_rest": rep["poke_through"]["rest_vertices"] == 0,
             "poke_poses": rep["poke_through"]["pose_vertices"] == 0,
             "hems_closed": all(h["closed"] and h["vertices"] >= HEM_MIN_VERTICES for h in hems),
             "knees": all(k.get("pass", True) for k in knees.values()),
             "weights_near_body": rep["weights"]["transfer_distance_max_frac"] <= 2 * COVER_FRAC}
    if src is not None:
        gates["hems_match_source"] = all(h.get("source_offset_frac") is not None and
                                         h["source_offset_frac"] <= HEM_TOL_FRAC for h in hems)
    out = merge(body_raw, gar, J, W, name, cull_faces, rig)
    g_out, _ = read_glb(out)
    hits = name_hits(g_out) + ([f"file name {out_name}"] if out_name and any(f in out_name.lower()
                                                                             for f in FORBIDDEN) else [])
    rep["name_gate_hits"] = hits[:20]
    gates["names"] = not hits
    rep["gates"] = gates
    rep["result"] = "PASS" if all(gates.values()) else "FAIL"
    return rep, out


# ---------------------------------------------------------------- variants (same topology, other texture)
def variant(raw, mesh_name, png_bytes):
    """A copy whose garment mesh's base-colour texture shows another PNG. Only a new image (and a new texture and
    material for the garment) is added: every vertex, index and weight byte stays as it was."""
    if png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        raise GarmentError("the variant texture must be a PNG")
    g, blob = read_glb(raw)
    g = copy.deepcopy(g)
    out = _Bin(g, blob)
    meshes = [m for m in g["meshes"] if m.get("name") == mesh_name]
    if not meshes:
        raise GarmentError(f"no mesh named {mesh_name!r}")
    g.setdefault("images", []).append({"bufferView": out.view(png_bytes), "mimeType": "image/png"})
    tex = {"source": len(g["images"]) - 1}
    if g.get("samplers"):
        tex["sampler"] = 0
    g.setdefault("textures", []).append(tex)
    ti = len(g["textures"]) - 1
    done = {}
    for pr in meshes[0]["primitives"]:
        mi = pr.get("material")
        if mi not in done:
            m = copy.deepcopy(g["materials"][mi]) if mi is not None else {"pbrMetallicRoughness": {}}
            m.setdefault("pbrMetallicRoughness", {})["baseColorTexture"] = {"index": ti}
            m["name"] = (m.get("name") or mesh_name) + "_variant"
            g.setdefault("materials", []).append(m)
            done[mi] = len(g["materials"]) - 1
        pr["material"] = done[mi]
    return write_glb(g, out.done())


def png_rgb(w, h, rgb):
    """A plain PNG of one colour (stdlib zlib; for variant tests and swatches)."""
    import zlib
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


__all__ = ["fit", "variant", "load_garment", "boundary_loops", "hem_report", "knee_report", "name_hits", "merge",
           "GarmentError", "png_rgb"]
