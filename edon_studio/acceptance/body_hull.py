"""Body hull (V9.10.5, Round 3): the outside of a dressed rigged body as one closed shell, skinned like the body.

A garment grown from a dressed body copies the body's inner layers. On the playtest hero (b16822f959c5: thigh tubes
inside the pelvis, arm tubes inside the torso, inner layers under the cuffs) every El Roble garment crossed the body
57-241 times at rest (docs/evidence/v9104_round2). The hull is the surface a tailor would measure:

1. voxels (`--voxel`, metres) that touch the body's surface; cracks narrower than `--crack` voxels are closed, the
   outside air is flood-filled from the grid's corner, everything else is solid, then eroded back by `--crack`;
2. the solid smoothed (`--sigma` voxels, Gaussian) and cut at 0.5 by marching cubes (scikit-image);
3. quadric decimation to `--faces` (fast-simplification); a decimation fold leaves the same triangle twice with
   opposite windings: every repeated face is removed (the fold closes up); a bubble the decimation pinched off at a
   vertex (a shell under 1% of the faces) is removed;
4. weights from the body's outer faces (faces that touch the outside air; closest point, barycentric, top 4).

The GLB keeps the body's nodes, skin, clips and materials; only the skinned mesh's primitives are replaced by the hull
(POSITION, NORMAL, JOINTS_0, WEIGHTS_0, indices; no UVs, no material: it is a growth body for `garment_grow.py
--wrap 12`, not drawn). Needs scikit-image and fast-simplification (pip, in a venv like ipctk's): exit 2 without
them. ipctk, when importable, counts the hull's self-crossings at rest (else NOT RUN). Nothing here is learned: the
hull is a deterministic function of the body's bytes and the options.

  python3 acceptance/body_hull.py build BODY.glb OUT.glb [--voxel 0.0075] [--crack 1] [--sigma 0.6] [--faces 6000]
                                        [--json REPORT.json]

Exit 0 when the hull is one closed shell (every edge on exactly two faces) with no self-crossing found, 3 when it is
not, 2 on bad input or missing libraries. Round 3 on the hero (voxel 0.0075, sigma 0.6, 6,000 faces): 5,994 faces,
one shell, Euler 2, 0 self-crossings; garments grown from it with `--wrap 12` had 0 crossings at rest (6 of 7).
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402
from edon_gltf_fix import write_glb  # noqa: E402

VERSION = "9.10.5"
VOXEL, CRACK, SIGMA, FACES = 0.0075, 1, 0.6, 6000


class HullError(Exception):
    pass


def _libs():
    try:
        from scipy import ndimage  # noqa: F401
        from skimage import measure  # noqa: F401
        import fast_simplification  # noqa: F401
    except ImportError as e:
        raise HullError(f"needs scipy, scikit-image and fast-simplification (pip install scikit-image "
                        f"fast-simplification): {e}") from None


def samples(P, F, step):
    """Points on every face no farther apart than `step` along its edges: (points, face of each point)."""
    out, fid = [], []
    L = np.max(np.linalg.norm(P[F[:, [1, 2, 0]]] - P[F], axis=2), axis=1)
    nn = np.maximum(1, np.ceil(L / step)).astype(int)
    for n in np.unique(nn):
        sel = np.where(nn == n)[0]
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
        m = (i + j) <= n
        b = np.stack([i[m], j[m]], 1) / n
        w = np.c_[1 - b.sum(1), b]
        out.append(np.einsum("kc,scd->skd", w, P[F[sel]]).reshape(-1, 3))
        fid.append(np.repeat(sel, len(w)))
    return np.vstack(out), np.concatenate(fid)


def solid(P, F, h, crack, pad=6):
    """(solid voxels, grid origin, outside air, voxel of each surface sample, face of each sample)."""
    from scipy import ndimage
    lo = P.min(0) - (crack + pad) * h
    pts, fid = samples(P, F, h / 2)
    ijk = np.floor((pts - lo) / h).astype(int)
    shape = tuple(int(v) for v in ijk.max(0) + crack + pad + 1)
    surf = np.zeros(shape, bool)
    surf[tuple(ijk.T)] = True
    wall = ndimage.binary_dilation(surf, iterations=crack) if crack else surf
    lab, _ = ndimage.label(~wall)
    air = lab == lab[0, 0, 0]
    sol = ~air
    if crack:
        sol = ndimage.binary_erosion(sol, iterations=crack, border_value=0) | surf
    return sol, lo, air, ijk, fid


def outer_faces(air, ijk, fid, n_faces, crack):
    """Faces with a sample next to the outside air (within crack + 1 voxels)."""
    from scipy import ndimage
    near = ndimage.binary_dilation(air, iterations=crack + 1)
    out = np.zeros(n_faces, bool)
    np.logical_or.at(out, fid, near[tuple(ijk.T)])
    return out


def signed_volume(P, F):
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def drop_folds(V, F):
    """Remove every face whose vertex set repeats (both copies), then unused vertices: (V, F, faces removed)."""
    removed = 0
    while True:
        _, inv, cnt = np.unique(np.sort(F, 1), axis=0, return_inverse=True, return_counts=True)
        dup = cnt[inv.ravel()] > 1
        if not dup.any():
            break
        removed += int(dup.sum())
        F = F[~dup]
    used = np.unique(F)
    remap = -np.ones(len(V), np.int64)
    remap[used] = np.arange(len(used))
    return V[used], remap[F], removed


def drop_crumbs(V, F, frac=0.01):
    """Shells (joined over edges) smaller than frac of all faces are removed: a decimation can pinch a bubble off the
    hull at one vertex. Returns (V, F, faces removed)."""
    lab, k = eg._edge_shells(V, F)
    if k <= 1:
        return V, F, 0
    size = np.bincount(lab, minlength=k)
    keep = size[lab] >= frac * len(F)
    if keep.all() or not keep.any():
        return V, F, 0
    F = F[keep]
    used = np.unique(F)
    remap = -np.ones(len(V), np.int64)
    remap[used] = np.arange(len(used))
    return V[used], remap[F], int((~keep).sum())


def surface(P, F, voxel=VOXEL, crack=CRACK, sigma=SIGMA, faces=FACES):
    """The hull's triangles (outward winding) and the input's outer-face mask: (V, F, outer, report)."""
    _libs()
    from scipy import ndimage
    from skimage import measure
    import fast_simplification as fsim
    sol, lo, air, ijk, fid = solid(P, F, voxel, crack)
    fld = ndimage.gaussian_filter(sol.astype(np.float32), sigma) if sigma > 0 else sol.astype(np.float32)
    V, T, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(voxel,) * 3, allow_degenerate=False)
    V = V.astype(np.float64) + lo + 0.5 * voxel
    T = T.astype(np.int64)
    if signed_volume(V, T) < 0:                  # outward winding before the decimation as well as after it
        T = T[:, ::-1]
    mc = len(T)
    if faces and len(T) > faces:
        V2, T2 = fsim.simplify(V.astype(np.float32), T.astype(np.int32), target_reduction=1.0 - faces / len(T))
        V, T = V2.astype(np.float64), T2.astype(np.int64)
    V, T, folds = drop_folds(V, T)
    V, T, crumbs = drop_crumbs(V, T)
    if signed_volume(V, T) < 0:
        T = T[:, ::-1]
    rep = {"voxel_m": voxel, "crack_voxels": crack, "sigma_voxels": sigma, "grid": [int(v) for v in sol.shape],
           "solid_voxels": int(sol.sum()), "marching_cubes_faces": int(mc), "fold_faces_removed": folds,
           "crumb_faces_removed": crumbs}
    return V, T, outer_faces(air, ijk, fid, len(F), crack), rep


def skin(Pb, Fb, Jb, Wb, X, n_joints):
    """Weights at the closest point of (Pb, Fb): barycentric blend of the corners' dense weights, top 4, normalized."""
    tri, bary, dist = eg.closest_points(X, Pb, Fb)
    dense = np.zeros((len(Pb), n_joints))
    np.add.at(dense, (np.repeat(np.arange(len(Pb)), Jb.shape[1]), Jb.reshape(-1)), Wb.reshape(-1))
    Wx = np.einsum("vk,vkj->vj", bary, dense[Fb[tri]])
    top = np.argsort(-Wx, 1)[:, :4]
    w = np.take_along_axis(Wx, top, 1)
    return top, w / np.maximum(w.sum(1, keepdims=True), 1e-12), dist


def topology(V, F):
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), 1)
    _, cnt = np.unique(e, axis=0, return_counts=True)
    _, k = eg._edge_shells(V, F)
    euler = int(len(V) - len(cnt) + len(F))
    closed = bool((cnt == 2).all())
    return {"edges_not_2": int((cnt != 2).sum()), "edge_shells": int(k), "euler": euler,
            "genus": (2 - euler) // 2 if closed and k == 1 else None, "closed": closed}


def self_crossings(V, F):
    """ipctk edge-triangle crossings at rest (pairs sharing a vertex skipped); None when ipctk is not importable."""
    try:
        import ipctk
    except ImportError:
        return None
    import cloth_ipc_check as cic
    ipctk.set_num_threads(1)
    return len(cic._crossings(ipctk, V.astype(np.float64), ea.edges_of(F).astype(np.int32), F.astype(np.int32)))


def write(raw, rig, V, F, J, W):
    g, blob = ea.read_glb(raw)
    g = copy.deepcopy(g)
    out = eg._Bin(g, blob)
    nj = len(g["skins"][g["nodes"][rig.mesh_node]["skin"]]["joints"])
    jt = (np.uint8, 5121) if nj <= 256 else (np.uint16, 5123)
    at = {"POSITION": out.acc(V.astype("<f4"), 5126, "VEC3", 34962, True),
          "NORMAL": out.acc(eg.vertex_normals(V, F).astype("<f4"), 5126, "VEC3", 34962),
          "JOINTS_0": out.acc(J.astype(jt[0]), jt[1], "VEC4", 34962),
          "WEIGHTS_0": out.acc(W.astype("<f4"), 5126, "VEC4", 34962)}
    m = g["meshes"][rig.mesh_index]
    m["primitives"] = [{"attributes": at,
                        "indices": out.acc(F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}]
    m["name"] = (m.get("name") or "body") + "_hull"
    return write_glb(g, out.done())


def build(raw: bytes, voxel=VOXEL, crack=CRACK, sigma=SIGMA, faces=FACES, mesh=None):
    """(hull GLB bytes, report). The report says where the body still lies outside the hull (thin parts the smoothing
    rounds off: fingers, dreadlocks, a pendant) and how far the hull lies outside the body."""
    rig = ea.Rig(raw, mesh=mesh)
    inv, n = ea.weld(rig.P, 1e-5)
    rep_v = np.zeros(n, np.int64)
    rep_v[inv[::-1]] = np.arange(len(inv))[::-1]
    P, F = rig.P[rep_v], inv[rig.F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    V, T, outer, rep = surface(P, F, voxel, crack, sigma, faces)
    J, W, d = skin(P, F[outer], rig.J[rep_v], rig.W[rep_v], V, len(rig.joint_names))
    glb = write(raw, rig, V, T, J, W)
    pts, _ = samples(P, F[outer], max(voxel / 2, 0.002))
    tri, bary, _ = eg.closest_points(pts, V, T)
    N = eg.vertex_normals(V, T)
    sd = np.einsum("ij,ij->i", pts - np.einsum("vk,vkd->vd", bary, V[T[tri]]),
                   np.einsum("vk,vkd->vd", bary, N[T[tri]]))
    sx = self_crossings(V, T)
    rep.update({"tool": "body_hull", "version": VERSION, "input_sha256": hashlib.sha256(raw).hexdigest(),
                "body_mesh": rig.names[rig.mesh_node], "body_faces": int(len(F)),
                "body_outer_faces": int(outer.sum()), "body_inner_faces": int((~outer).sum()),
                "faces": int(len(T)), "vertices": int(len(V)), **topology(V, T),
                "volume_m3": round(signed_volume(V, T), 6), "self_crossings_rest": sx,
                "self_crossings_note": None if sx is not None else "NOT RUN: ipctk not importable",
                "weights_from_body_m": {"max": round(float(d.max()), 4), "p95": round(float(np.percentile(d, 95)), 4)},
                "body_outside_hull": {"samples": int(len(pts)), "frac_over_1mm": round(float((sd > 0.001).mean()), 4),
                                      "max_m": round(float(sd.max()), 4)},
                "hull_outside_body_median_m": round(float(np.median(-sd)), 4),
                "joints": len(rig.joint_names), "clips": len(rig.clips), "output_sha256": hashlib.sha256(glb).hexdigest(),
                "source_type": "synthetic (made by rule from the body's bytes)"})
    rep["result"] = "PASS" if rep["closed"] and rep["edge_shells"] == 1 and (sx in (0, None)) else "FAIL"
    return glb, rep


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 3 or a[0] != "build":
        print(__doc__.split("\n\n")[-2])
        return 2

    def opt(k, d, cast):
        return cast(a[a.index(k) + 1]) if k in a else d
    try:
        raw = Path(a[1]).read_bytes()
        glb, rep = build(raw, voxel=opt("--voxel", VOXEL, float), crack=opt("--crack", CRACK, int),
                         sigma=opt("--sigma", SIGMA, float), faces=opt("--faces", FACES, int))
    except (HullError, ea.AnimError, OSError, ValueError, KeyError) as e:
        print(f"BODY HULL: refused: {e}")
        return 2
    Path(a[2]).write_bytes(glb)
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    print(f"BODY HULL {Path(a[1]).name}: {rep['result']}; {rep['faces']} faces, {rep['edge_shells']} shell(s), "
          f"edges not on 2 faces {rep['edges_not_2']}, Euler {rep['euler']}, self-crossings "
          f"{rep['self_crossings_rest'] if rep['self_crossings_rest'] is not None else 'NOT RUN'}; inner faces left "
          f"out {rep['body_inner_faces']} of {rep['body_faces']}; body outside the hull by > 1 mm "
          f"{rep['body_outside_hull']['frac_over_1mm']:.2%} (max {rep['body_outside_hull']['max_m'] * 1000:.1f} mm)")
    return 0 if rep["result"] == "PASS" else 3


if __name__ == "__main__":
    sys.exit(main())
