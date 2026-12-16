"""UV island coverage: which triangles sample the atlas gutter (V9.6, numpy only; runs inside Blender too).

A texture atlas only has meaningful texels inside its UV islands; the gutter between islands is filler (often white
or black). When a decimator simplifies the border of an island that is not convex (a jagged hem, a sleeve cuff), a
new edge cuts across a notch of the island and the triangle behind it samples the gutter: a "white triangle".

coverage_mask(UV, F, res)  -> bool [res, res]: texels whose centre lies in a source triangle, grown by `grow` texels
                              (V9.9: rows=H gives [H, res] for a texture that is not square; corners=False
                              keeps only texel centres, without the corner texels of thin triangles)
                              (a texture normally bleeds a little past its islands; 1 texel at the shipped size).
off_island(mask, UV, F)    -> per triangle, the share of interior sample points that land outside the mask.
report(mask, UV, F, P)     -> counts for the build report: triangles with at least OFF_SHARE of their interior off.

The mask comes from the SOURCE mesh's UVs, never from the texture, so the check does not depend on the gutter's
colour. Rows are v (glTF: v down from the top-left), columns u; both clipped into [0, 1).
"""
import numpy as np

RES = 512                 # the shipped texture size (V9.5: 512, NEAREST)
GROW = 1                  # texels of bleed allowed past an island
OFF_SHARE = 0.2           # a triangle with this share of its interior off the islands is counted


def _texel(UV, res, rows=None):
    return np.clip(np.asarray(UV, float), 0.0, 1.0 - 1e-9) * np.array([res, res if rows is None else rows], float)


def coverage_mask(UV, F, res=RES, grow=GROW, rows=None, corners=True):
    nr = res if rows is None else int(rows)                       # V9.9: texture height when it is not square
    top = np.array([res - 1, nr - 1])
    T = _texel(UV, res, nr)[np.asarray(F, np.int64)]             # [n, 3, 2] in texels, (u, v)
    mask = np.zeros((nr, res), bool)
    lo = np.clip(np.floor(T.min(axis=1) - 0.5).astype(int), 0, top)
    hi = np.clip(np.ceil(T.max(axis=1) + 0.5).astype(int), 0, top)
    for t, (u0, v0), (u1, v1) in zip(T, lo, hi):
        us, vs = np.meshgrid(np.arange(u0, u1 + 1) + 0.5, np.arange(v0, v1 + 1) + 0.5)
        a, b, c = t
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:                                        # degenerate in UV: mark its corners only
            for p in t if corners else ():
                mask[min(nr - 1, int(p[1])), min(res - 1, int(p[0]))] = True
            continue
        l1 = ((b[1] - c[1]) * (us - c[0]) + (c[0] - b[0]) * (vs - c[1])) / d
        l2 = ((c[1] - a[1]) * (us - c[0]) + (a[0] - c[0]) * (vs - c[1])) / d
        inside = (l1 >= -1e-9) & (l2 >= -1e-9) & (1 - l1 - l2 >= -1e-9)
        mask[v0:v1 + 1, u0:u1 + 1] |= inside
        for p in t if corners else ():                            # thin triangles still own their corner texels
            mask[min(nr - 1, int(p[1])), min(res - 1, int(p[0]))] = True
    for _ in range(max(0, int(grow))):
        g = mask.copy()
        g[1:, :] |= mask[:-1, :]
        g[:-1, :] |= mask[1:, :]
        g[:, 1:] |= mask[:, :-1]
        g[:, :-1] |= mask[:, 1:]
        mask = g
    return mask


def _bary(level=6):
    """Strictly interior barycentric points (i, j, k >= 1, sum = level): 10 points at level 6."""
    pts = [(i, j, level - i - j) for i in range(1, level) for j in range(1, level - i)]
    return np.array(pts, float) / level


def off_island(mask, UV, F, level=6):
    res = mask.shape[0]
    T = _texel(UV, res)[np.asarray(F, np.int64)]
    B = _bary(level)
    S = np.einsum("pk,nkd->npd", B, T)                            # [n, points, 2]
    ui = S[..., 0].astype(int).clip(0, res - 1)
    vi = S[..., 1].astype(int).clip(0, res - 1)
    return 1.0 - mask[vi, ui].mean(axis=1)


def report(mask, UV, F, P=None, off_share=OFF_SHARE):
    F = np.asarray(F, np.int64)
    if len(F) == 0:
        return {"triangles": 0, "off_island_triangles": 0, "off_island_area_share": 0.0}
    off = off_island(mask, UV, F)
    bad = off >= off_share
    out = {"res": int(mask.shape[0]), "off_share": off_share, "triangles": int(len(F)),
           "off_island_triangles": int(bad.sum())}
    if P is not None:
        P = np.asarray(P, float)
        area = 0.5 * np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1)
        out["off_island_area_share"] = round(float((area * off).sum() / max(area.sum(), 1e-12)), 6)
    return out
