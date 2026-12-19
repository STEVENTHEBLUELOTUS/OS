"""Where round 2's island shows water, read from its own data the way boriken.gd draws it (V9.10.2, Steven 12-19: the
road strips are clipped "at the island's coast (and at water generally)"). numpy only; the island file is read, never
changed.

A point (x, z) of the island frame (round 2's world units) is over water when any of these holds; mask() returns the
reasons as bits:
- SEA (1): the terrain drawn there is below the sea plane (boriken.gd: a plane at y = WATER_Y), or there is no terrain.
  The terrain is the 230 x 96 vertex grid of terrain.verts with round 2's index list: each cell (i, j) is split along
  its (i + 1, j)-(i, j + 1) diagonal; the height is linear on each triangle (checked against the index list here);
- OFF_COAST (2): outside every OSM coast ring (even-odd over all rings, each closed by its last-to-first edge);
- LAKE (4): inside a lake disc as Godot draws it: a CylinderMesh of 28 radial segments, vertex k at
  (sin(2 pi k / 28), cos(2 pi k / 28)), scaled by (rx, rz) at the lake's position;
- RIVER (8): on a river ribbon as boriken.gd's ribbon() builds it: per point p the side (-dir.z, dir.x) * width / 2
  with dir = normalize(next - previous), two triangles per segment.
The beach ribbons along the coast rings are sand and surf drawn over the coast line; they are not water here.
Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP (public domain).
"""
from __future__ import annotations

import math

import numpy as np

SEA, OFF_COAST, LAKE, RIVER = 1, 2, 4, 8
NAMES = {SEA: "sea", OFF_COAST: "off_coast", LAKE: "lake", RIVER: "river"}
WATER_Y = 3.5            # round 2's sea plane (boriken.gd: water.position = Vector3(0, 3.5, 0))
LAKE_SEGMENTS = 28       # boriken.gd: CylinderMesh radial_segments = 28
CHUNK = 4096


class IslandRefused(ValueError):
    pass


def _cross_parity(px, pz, ex0, ez0, ex1, ez1) -> np.ndarray:
    """Even-odd count of edge crossings of the ray from each point towards +x (points sorted by z, in chunks)."""
    out = np.zeros(len(px), bool)
    if not len(px) or not len(ex0):
        return out
    order = np.argsort(pz, kind="stable")
    elo, ehi, exhi = np.minimum(ez0, ez1), np.maximum(ez0, ez1), np.maximum(ex0, ex1)
    for c in range(0, len(order), CHUNK):
        sel = order[c:c + CHUNK]
        x, z = px[sel], pz[sel]
        cand = np.flatnonzero((elo <= z.max()) & (ehi > z.min()) & (exhi >= x.min()))
        if not len(cand):
            continue
        ax, az, bx, bz = ex0[cand], ez0[cand], ex1[cand], ez1[cand]
        straddle = (az[None, :] > z[:, None]) != (bz[None, :] > z[:, None])
        with np.errstate(divide="ignore", invalid="ignore"):
            xc = ax[None, :] + (z[:, None] - az[None, :]) * (bx - ax)[None, :] / (bz - az)[None, :]
        out[sel] = (np.count_nonzero(straddle & (x[:, None] < xc), axis=1) % 2) == 1
    return out


def _in_triangles(px, pz, tri: np.ndarray) -> np.ndarray:
    """Points inside (or on) any of the x-z triangles tri (n, 3, 2), either winding."""
    out = np.zeros(len(px), bool)
    for c in range(0, len(tri), 256):
        t = tri[c:c + 256]
        a, b, cc = t[:, 0], t[:, 1], t[:, 2]

        def side(p, q):
            return ((q[:, 0] - p[:, 0])[None, :] * (pz[:, None] - p[:, 1][None, :])
                    - (q[:, 1] - p[:, 1])[None, :] * (px[:, None] - p[:, 0][None, :]))
        s0, s1, s2 = side(a, b), side(b, cc), side(cc, a)
        neg = (s0 < 0) | (s1 < 0) | (s2 < 0)
        pos = (s0 > 0) | (s1 > 0) | (s2 > 0)
        out |= (~(neg & pos)).any(axis=1)
    return out


def ribbon_triangles(pts, width) -> np.ndarray:
    """boriken.gd ribbon(): (n, 3, 2) x-z triangles of a ribbon along pts ([x, y, z] or [x, z] rows)."""
    p = np.asarray([[q[0], q[-1]] for q in pts], np.float64)
    n, w = len(p), float(width) / 2.0
    if n < 2:
        return np.zeros((0, 3, 2))
    left, right = [], []
    for i in range(n):
        d = p[min(i + 1, n - 1)] - p[max(i - 1, 0)]
        ln = math.hypot(*d)
        d = d / ln if ln > 0 else d
        if math.hypot(*d) < 0.1:
            d = np.array([1.0, 0.0])
        side = np.array([-d[1], d[0]]) * w
        left.append(p[i] - side)
        right.append(p[i] + side)
    tri = []
    for i in range(1, n):
        a0, a1, b0, b1 = left[i - 1], right[i - 1], left[i], right[i]
        tri += [[a0, a1, b0], [a1, b1, b0]]          # [a, a+1, a+2], [a+1, a+3, a+2]
    return np.asarray(tri, np.float64)


def lake_polygon(lake) -> np.ndarray:
    k = np.arange(LAKE_SEGMENTS) * 2 * math.pi / LAKE_SEGMENTS
    return np.stack([lake["pos"][0] + float(lake["rx"]) * np.sin(k), lake["pos"][2] + float(lake["rz"]) * np.cos(k)], 1)


class IslandWater:
    """Round 2's water, as drawn. mask(x, z) -> uint8 bits per point (0 = land)."""

    def __init__(self, island: dict, nx: int = 230, nz: int = 96, water_y: float = WATER_Y):
        t = island["terrain"]
        v = np.asarray(t["verts"], np.float64)
        if v.shape != (nx * nz, 3):
            raise IslandRefused(f"terrain has {len(v)} vertices, not {nx} x {nz}")
        gx, gz = v[:, 0].reshape(nz, nx), v[:, 2].reshape(nz, nx)
        if not ((gx == gx[0:1, :]).all() and (gz == gz[:, 0:1]).all()):
            raise IslandRefused("terrain vertices are not a grid")
        i, j = np.meshgrid(np.arange(nx - 1), np.arange(nz - 1))
        a = (j * nx + i).ravel()
        want = np.stack([a, a + nx, a + 1, a + 1, a + nx, a + nx + 1], 1).ravel()
        idx = np.asarray(t["indices"], np.int64)
        if idx.shape != want.shape or not (idx == want).all():
            raise IslandRefused("terrain indices are not round 2's grid split along (i+1, j)-(i, j+1)")
        self.xs, self.zs, self.y = gx[0].copy(), gz[:, 0].copy(), v[:, 1].reshape(nz, nx)
        if not ((np.diff(self.xs) > 0).all() and (np.diff(self.zs) > 0).all()):
            raise IslandRefused("terrain grid axes are not increasing")
        self.water_y = float(water_y)
        ex0, ez0, ex1, ez1 = [], [], [], []
        for ring in island.get("coast", []):
            r = np.asarray(ring, np.float64).reshape(-1, 2)
            if len(r) < 3:
                continue
            q = np.roll(r, -1, axis=0)
            ex0.append(r[:, 0]), ez0.append(r[:, 1]), ex1.append(q[:, 0]), ez1.append(q[:, 1])
        cat = (lambda s: np.concatenate(s) if s else np.zeros(0))
        self.coast = (cat(ex0), cat(ez0), cat(ex1), cat(ez1))
        self.rings = len(ex0)
        self.lakes = [lake_polygon(lk) for lk in island.get("lakes", [])]
        rt = [ribbon_triangles(r["pts"], r["width"]) for r in island.get("rivers", [])]
        self.river_tris = np.concatenate([r for r in rt if len(r)]) if any(len(r) for r in rt) else np.zeros((0, 3, 2))
        self.rivers = len(rt)

    def height(self, x, z) -> np.ndarray:
        """The drawn terrain height at (x, z); NaN off the grid."""
        x, z = np.atleast_1d(np.asarray(x, np.float64)), np.atleast_1d(np.asarray(z, np.float64))
        nx, nz = len(self.xs), len(self.zs)
        ok = (x >= self.xs[0]) & (x <= self.xs[-1]) & (z >= self.zs[0]) & (z <= self.zs[-1])
        i = np.clip(np.searchsorted(self.xs, x, side="right") - 1, 0, nx - 2)
        j = np.clip(np.searchsorted(self.zs, z, side="right") - 1, 0, nz - 2)
        tx = (x - self.xs[i]) / (self.xs[i + 1] - self.xs[i])
        tz = (z - self.zs[j]) / (self.zs[j + 1] - self.zs[j])
        y00, y10, y01, y11 = self.y[j, i], self.y[j, i + 1], self.y[j + 1, i], self.y[j + 1, i + 1]
        lower = tx + tz <= 1.0
        h = np.where(lower, y00 + tx * (y10 - y00) + tz * (y01 - y00),
                     y11 + (1.0 - tx) * (y01 - y11) + (1.0 - tz) * (y10 - y11))
        return np.where(ok, h, np.nan)

    def on_land_rings(self, x, z) -> np.ndarray:
        x, z = np.atleast_1d(np.asarray(x, np.float64)), np.atleast_1d(np.asarray(z, np.float64))
        return _cross_parity(x, z, *self.coast)

    def mask(self, x, z) -> np.ndarray:
        x, z = np.atleast_1d(np.asarray(x, np.float64)), np.atleast_1d(np.asarray(z, np.float64))
        m = np.zeros(len(x), np.uint8)
        h = self.height(x, z)
        m[~(h >= self.water_y)] |= SEA                       # NaN (off the grid) counts as sea
        m[~self.on_land_rings(x, z)] |= OFF_COAST
        for poly in self.lakes:
            lo, hi = poly.min(0), poly.max(0)
            near = np.flatnonzero((x >= lo[0]) & (x <= hi[0]) & (z >= lo[1]) & (z <= hi[1]))
            if len(near):
                tri = np.stack([np.repeat(poly[:1], len(poly) - 2, 0), poly[1:-1], poly[2:]], 1)
                m[near[_in_triangles(x[near], z[near], tri)]] |= LAKE
        if len(self.river_tris):
            lo, hi = self.river_tris.min(1), self.river_tris.max(1)
            near = np.flatnonzero((x >= lo[:, 0].min()) & (x <= hi[:, 0].max()) & (z >= lo[:, 1].min()) & (z <= hi[:, 1].max()))
            if len(near):
                bx0, bz0, bx1, bz1 = x[near].min(), z[near].min(), x[near].max(), z[near].max()
                keep = (hi[:, 0] >= bx0) & (lo[:, 0] <= bx1) & (hi[:, 1] >= bz0) & (lo[:, 1] <= bz1)
                if keep.any():
                    m[near[_in_triangles(x[near], z[near], self.river_tris[keep])]] |= RIVER
        return m


def reasons(bits: int) -> list:
    return [NAMES[b] for b in (SEA, OFF_COAST, LAKE, RIVER) if bits & b]
