"""Whole-island audit (V9.11.1, Steven 12-23: one seamless, playable island): what a player on foot or in a car
meets on the round-2 island, measured from the island's own data file.

  python3 -I map_maker/island_audit.py ISLAND_JSON [--anchors ANCHORS] [--json OUT] [--png OUT] [--cell 250]
                                       [--max-slope 46] [--water-y 3.5]

ISLAND_JSON is Sigma's boriken_real.json (edon-boriken-real/2) as round 2's island script draws it: the terrain grid
(drawn with no collision), the water plane at --water-y, the coast ribbons, the highways (motorway / trunk / primary,
ribbons flat across their width at the road points' heights), the box buildings, trees, rocks and lamps. ANCHORS
(boriken_anchors.py) adds the scan tiles' plates. Nothing is edited.

Measured:
  terrain   the grid (spacing, extent), land area (the part of each triangle above the water), slope classes of land
            (walkable <= --max-slope, the hero's floor_max_angle 46; steep up to 60; cliff above), and which land
            the hero can reach on foot (cells of two walkable triangles, 4-neighbours) and on foot + swimming
            (water cells link the shores; a shore cell needs a walkable triangle)
  roads     per class: count, length; the ribbon's height against the terrain every 2 m along the centre line and
            at both edges: floating (ribbon more than 0.30 m over the ground: a gap under it), buried (ground more
            than 0.05 m over the ribbon: the road is drawn under the terrain); the network (points merged within
            --merge m) as components, and the cities whose nearest road point is in the largest one
  items     buildings, trees, rocks and lamps: over water, base floating (> 0.30 m over the highest ground under
            it) or sunk (top under the lowest ground), standing on a road ribbon
  coverage  land cells of --cell m: empty (no building, tree, rock, lamp or road), and the land the scan tiles'
            plates cover
Exit 0 = report written, 2 = bad input. The numbers are the baseline the playable island is graded against.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

VERSION = "9.11.1"
FLOAT_GAP = 0.30
BURY_GAP = 0.05
SAMPLE_STEP = 2.0


class AuditError(ValueError):
    pass


class Terrain:
    """Round 2's terrain grid, read exactly as drawn: x fastest, triangles (v, v+nx, v+1) and (v+1, v+nx, v+nx+1)."""

    def __init__(self, t: dict):
        V = np.asarray(t.get("verts", []), float)
        idx = np.asarray(t.get("indices", []), np.int64)
        if V.ndim != 2 or V.shape[1] != 3 or len(V) < 4 or idx.size % 3:
            raise AuditError("terrain: verts/indices missing or malformed")
        xs = np.unique(np.round(V[:, 0], 2))
        zs = np.unique(np.round(V[:, 2], 2))
        nx, nz = len(xs), len(zs)
        if nx * nz != len(V):
            raise AuditError(f"terrain is not a regular grid ({len(V)} vertices, {nx} x {nz} positions)")
        X, Z = V[:, 0].reshape(nz, nx), V[:, 2].reshape(nz, nx)
        if not (np.all(np.diff(X, axis=1) > 0) and np.all(np.diff(Z, axis=0) > 0)):
            raise AuditError("terrain vertices are not ordered x fastest, then z")
        self.nx, self.nz = nx, nz
        self.H = V[:, 1].reshape(nz, nx)
        self.x0, self.z0 = float(X[0, 0]), float(Z[0, 0])
        self.dx = float((X[0, -1] - X[0, 0]) / (nx - 1))
        self.dz = float((Z[-1, 0] - Z[0, 0]) / (nz - 1))
        gx = self.x0 + self.dx * np.arange(nx)
        gz = self.z0 + self.dz * np.arange(nz)
        self.grid_error = float(max(np.abs(X - gx[None, :]).max(), np.abs(Z - gz[:, None]).max()))
        if self.grid_error > 0.25 * min(self.dx, self.dz):
            raise AuditError(f"terrain grid uneven by {self.grid_error:.2f}")
        j, i = np.meshgrid(np.arange(nz - 1), np.arange(nx - 1), indexing="ij")
        v = (j * nx + i).ravel()
        want = np.concatenate([np.stack([v, v + nx, v + 1], 1), np.stack([v + 1, v + nx, v + nx + 1], 1)])
        got = idx.reshape(-1, 3)
        same = len(got) == len(want) and \
            np.array_equal(np.unique(np.sort(got, 1), axis=0), np.unique(np.sort(want, 1), axis=0))
        if not same:
            raise AuditError("terrain triangles are not the grid's (v, v+nx, v+1) / (v+1, v+nx, v+nx+1) pattern")
        self.V = V
        self.tris = got
        self.X, self.Z = X[0].copy(), Z[:, 0].copy()          # the columns and rows as drawn (round 2 rounds them to 0.1 m)
        self.even = bool(np.abs(X - self.X[None, :]).max() < 1e-6 and np.abs(Z - self.Z[:, None]).max() < 1e-6)

    def height(self, x, z):
        """Height of the drawn terrain at (x, z); NaN off the grid."""
        x = np.asarray(x, float)
        z = np.asarray(z, float)
        if self.even:
            i = np.clip(np.searchsorted(self.X, x, side="right") - 1, 0, self.nx - 2)
            j = np.clip(np.searchsorted(self.Z, z, side="right") - 1, 0, self.nz - 2)
            fu = (x - self.X[i]) / (self.X[i + 1] - self.X[i])
            fw = (z - self.Z[j]) / (self.Z[j + 1] - self.Z[j])
            out = ~((x >= self.X[0]) & (x <= self.X[-1]) & (z >= self.Z[0]) & (z <= self.Z[-1]))
        else:
            u, w = (x - self.x0) / self.dx, (z - self.z0) / self.dz
            out = ~((u >= 0) & (w >= 0) & (u <= self.nx - 1) & (w <= self.nz - 1))
            i = np.clip(np.nan_to_num(np.floor(u)).astype(np.int64), 0, self.nx - 2)
            j = np.clip(np.nan_to_num(np.floor(w)).astype(np.int64), 0, self.nz - 2)
            fu, fw = u - i, w - j
        H = self.H
        h00, h10, h01, h11 = H[j, i], H[j, i + 1], H[j + 1, i], H[j + 1, i + 1]
        ha = h00 + fu * (h10 - h00) + fw * (h01 - h00)
        hb = h11 + (1 - fu) * (h01 - h11) + (1 - fw) * (h10 - h11)
        h = np.where(fu + fw <= 1.0, ha, hb)
        return np.where(out, np.nan, h)

    def triangle_slopes(self):
        """Slope in degrees of each grid cell's two triangles, shape (nz-1, nx-1, 2): [lower (u+w<=1), upper]."""
        H, dx, dz = self.H, self.dx, self.dz
        h00, h10, h01, h11 = H[:-1, :-1], H[:-1, 1:], H[1:, :-1], H[1:, 1:]
        ga = np.stack([(h10 - h00) / dx, (h01 - h00) / dz], -1)          # gradient of the lower triangle
        gb = np.stack([(h11 - h01) / dx, (h11 - h10) / dz], -1)          # and of the upper one
        sa = np.degrees(np.arctan(np.linalg.norm(ga, axis=-1)))
        sb = np.degrees(np.arctan(np.linalg.norm(gb, axis=-1)))
        return np.stack([sa, sb], -1)

    def land_fraction(self, water_y: float, n: int = 4):
        """Share of each triangle above the water, from n x n sub-samples (shape (nz-1, nx-1, 2))."""
        s = (np.arange(n) + 0.5) / n
        fu, fw = np.meshgrid(s, s, indexing="ij")
        fu, fw = fu.ravel(), fw.ravel()
        H = self.H
        h00, h10, h01, h11 = (a[..., None] for a in (H[:-1, :-1], H[:-1, 1:], H[1:, :-1], H[1:, 1:]))
        h = np.where(fu + fw <= 1.0, h00 + fu * (h10 - h00) + fw * (h01 - h00),
                     h11 + (1 - fu) * (h01 - h11) + (1 - fw) * (h10 - h11))
        above = h > water_y
        lower = (fu + fw <= 1.0)
        fa = (above & lower).sum(-1) / max(int(lower.sum()), 1)
        fb = (above & ~lower).sum(-1) / max(int((~lower).sum()), 1)
        return np.stack([fa, fb], -1)


def _components(mask: np.ndarray, links=None):
    """4-neighbour components of a boolean grid; labels (-1 off the mask) and sizes."""
    lab = -np.ones(mask.shape, np.int64)
    sizes = []
    nzc, nxc = mask.shape
    for s in zip(*np.nonzero(mask)):
        if lab[s] >= 0:
            continue
        k = len(sizes)
        lab[s] = k
        stack = [s]
        n = 0
        while stack:
            j, i = stack.pop()
            n += 1
            for jj, ii in ((j + 1, i), (j - 1, i), (j, i + 1), (j, i - 1)):
                if 0 <= jj < nzc and 0 <= ii < nxc and mask[jj, ii] and lab[jj, ii] < 0:
                    lab[jj, ii] = k
                    stack.append((jj, ii))
        sizes.append(n)
    return lab, sizes


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[b] = a


def _ribbon_samples(pts: np.ndarray, width: float):
    """Points every SAMPLE_STEP along a road's ribbon as round 2's script draws it: centre and both edges, at the
    ribbon's height (flat across its width, linear between points). Returns (xz centre, xz left, xz right, y, seg len)."""
    n = len(pts)
    p = pts[:, [0, 2]]
    nxt = p[np.minimum(np.arange(n) + 1, n - 1)]
    prv = p[np.maximum(np.arange(n) - 1, 0)]
    d = nxt - prv
    L = np.linalg.norm(d, axis=1)
    d = np.where(L[:, None] < 0.1, np.array([[1.0, 0.0]]), d / np.maximum(L[:, None], 1e-9))
    side = np.stack([-d[:, 1], d[:, 0]], 1) * (width / 2.0)
    cs, ls, rs, ys = [], [], [], []
    total = 0.0
    for a in range(n - 1):
        seg = float(np.linalg.norm(p[a + 1] - p[a]))
        total += seg
        k = max(1, int(math.ceil(seg / SAMPLE_STEP)))
        t = (np.arange(k) + 0.5) / k
        c = p[a][None] + t[:, None] * (p[a + 1] - p[a])[None]
        sl = (p[a] - side[a])[None] + t[:, None] * ((p[a + 1] - side[a + 1]) - (p[a] - side[a]))[None]
        sr = (p[a] + side[a])[None] + t[:, None] * ((p[a + 1] + side[a + 1]) - (p[a] + side[a]))[None]
        cs.append(c)
        ls.append(sl)
        rs.append(sr)
        ys.append(pts[a, 1] + t * (pts[a + 1, 1] - pts[a, 1]))
    if not cs:
        e = np.zeros((0, 2))
        return e, e, e, np.zeros(0), 0.0
    return np.concatenate(cs), np.concatenate(ls), np.concatenate(rs), np.concatenate(ys), total


def _pct(a, b):
    return round(100.0 * a / b, 2) if b else None


def audit(data: dict, anchors: dict | None = None, cell: float = 250.0, max_slope: float = 46.0,
          water_y: float = 3.5, merge: float = 3.0, keep_maps: bool = False) -> dict:
    T = Terrain(data.get("terrain", {}))
    cell_area = T.dx * T.dz / 2.0
    slopes = T.triangle_slopes()
    landf = T.land_fraction(water_y)
    land_area = float((landf * cell_area).sum())
    walk_t = slopes <= max_slope
    steep_t = (slopes > max_slope) & (slopes <= 60.0)
    cliff_t = slopes > 60.0
    rep: dict = {"format": "edon-island-audit/1", "version": VERSION, "water_y": water_y, "max_slope_deg": max_slope}
    rep["terrain"] = {
        "grid": [T.nx, T.nz], "spacing": [round(T.dx, 3), round(T.dz, 3)], "grid_error": round(T.grid_error, 4),
        "extent_x": [round(T.x0, 1), round(T.x0 + T.dx * (T.nx - 1), 1)],
        "extent_z": [round(T.z0, 1), round(T.z0 + T.dz * (T.nz - 1), 1)],
        "height_range": [round(float(T.H.min()), 2), round(float(T.H.max()), 2)],
        "land_area_m2": round(land_area, 0),
        "land_walkable_m2": round(float((landf * walk_t * cell_area).sum()), 0),
        "land_steep_m2": round(float((landf * steep_t * cell_area).sum()), 0),
        "land_cliff_m2": round(float((landf * cliff_t * cell_area).sum()), 0),
        "collision": "none in round 2's island script (drawn mesh only)",
    }
    t = rep["terrain"]
    t["walkable_pct"] = _pct(t["land_walkable_m2"], land_area)
    t["steep_pct"] = _pct(t["land_steep_m2"], land_area)
    t["cliff_pct"] = _pct(t["land_cliff_m2"], land_area)

    # reachability on foot (and with swimming) over grid cells
    land_cell = landf.max(-1) > 0.0
    wet_cell = landf.min(-1) < 1.0
    walk_cell = land_cell & walk_t.all(-1)
    lab, sizes = _components(walk_cell)
    order = np.argsort(sizes)[::-1] if sizes else np.array([], int)
    main = int(order[0]) if len(order) else -1
    land_cells = int(land_cell.sum())
    reach_foot = (lab == main) if main >= 0 else np.zeros_like(walk_cell)
    # swimming: open water links every shore cell that has a walkable triangle
    shore = land_cell & wet_cell & walk_t.any(-1)
    swim_ok = (~land_cell) | shore
    lab_s, sizes_s = _components(walk_cell | swim_ok)
    big_s = int(np.argmax(sizes_s)) if sizes_s else -1
    reach_swim = land_cell & (lab_s == big_s) & (walk_cell | shore)
    rep["reach"] = {
        "land_cells": land_cells, "walkable_cells": int(walk_cell.sum()),
        "foot_components": len(sizes), "foot_largest_cells": int(sizes[main]) if main >= 0 else 0,
        "foot_largest_pct_of_land_cells": _pct(sizes[main] if main >= 0 else 0, land_cells),
        "foot_components_over_10_cells": int(sum(1 for s in sizes if s >= 10)),
        "foot_plus_swim_reachable_cells": int(reach_swim.sum()),
        "foot_plus_swim_pct_of_land_cells": _pct(int(reach_swim.sum()), land_cells),
        "unreachable_land_cells": int((land_cell & ~reach_swim).sum()),
        "cell_size_m": [round(T.dx, 1), round(T.dz, 1)],
    }

    # roads
    roads = data.get("roads", [])
    by_cls: dict = {}
    pts_all, owner = [], []
    float_samples, bury_samples = [], []
    for ri, r in enumerate(roads):
        p = np.asarray(r.get("pts", []), float)
        if p.ndim != 2 or len(p) < 2:
            continue
        c, sl, sr, y, length = _ribbon_samples(p, float(r.get("width", 0)))
        hc, hl, hr = T.height(c[:, 0], c[:, 1]), T.height(sl[:, 0], sl[:, 1]), T.height(sr[:, 0], sr[:, 1])
        gap = np.stack([y - hc, y - hl, y - hr], 1)
        fl = np.nanmax(gap, 1) > FLOAT_GAP
        bu = np.nanmin(gap, 1) < -BURY_GAP
        over_water = hc < water_y
        k = by_cls.setdefault(r.get("cls", "?"), {"roads": 0, "length_m": 0.0, "samples": 0, "floating": 0,
                                                  "buried": 0, "over_water": 0, "max_float": 0.0,
                                                  "max_bury": 0.0, "width": r.get("width")})
        k["roads"] += 1
        k["length_m"] += length
        k["samples"] += len(y)
        k["floating"] += int(fl.sum())
        k["buried"] += int(bu.sum())
        k["over_water"] += int(over_water.sum())
        if len(y):
            k["max_float"] = max(k["max_float"], float(np.nanmax(gap)))
            k["max_bury"] = max(k["max_bury"], float(-np.nanmin(gap)))
        if keep_maps:
            float_samples.append(c[fl])
            bury_samples.append(c[bu])
        for q in p[:, [0, 2]]:
            pts_all.append(q)
            owner.append(ri)
    tot = {"roads": 0, "length_m": 0.0, "samples": 0, "floating": 0, "buried": 0, "over_water": 0}
    for k in by_cls.values():
        for key in tot:
            tot[key] += k[key]
        k["length_m"] = round(k["length_m"], 0)
        k["floating_pct"] = _pct(k["floating"], k["samples"])
        k["buried_pct"] = _pct(k["buried"], k["samples"])
        k["max_float"] = round(k["max_float"], 2)
        k["max_bury"] = round(k["max_bury"], 2)
    tot["length_m"] = round(tot["length_m"], 0)
    tot["floating_pct"] = _pct(tot["floating"], tot["samples"])
    tot["buried_pct"] = _pct(tot["buried"], tot["samples"])
    rep["roads"] = {"by_class": by_cls, "total": tot, "collision": "none (drawn ribbons only)",
                    "float_gap_m": FLOAT_GAP, "bury_gap_m": BURY_GAP, "sample_step_m": SAMPLE_STEP}

    # road network components (points merged within `merge` m) and the cities on the largest one
    net = {"points": len(pts_all), "components": 0, "largest_pct_of_points": None, "cities": 0,
           "cities_on_largest": 0, "cities_off_network": []}
    if pts_all:
        P = np.asarray(pts_all)
        uf = _UF(len(P))
        start = 0
        for ri, r in enumerate(roads):
            n = len(r.get("pts", [])) if len(r.get("pts", [])) >= 2 else 0
            for a in range(start, start + n - 1):
                uf.union(a, a + 1)
            start += n
        from scipy.spatial import cKDTree
        tree = cKDTree(P)
        for a, b in tree.query_pairs(merge):
            uf.union(a, b)
        roots = np.array([uf.find(a) for a in range(len(P))])
        uniq, counts = np.unique(roots, return_counts=True)
        big = uniq[np.argmax(counts)]
        net["components"] = int(len(uniq))
        net["largest_pct_of_points"] = _pct(int(counts.max()), len(P))
        # a city's distance to the road itself (its centre line every SAMPLE_STEP m), not to the road's data points:
        # a straight stretch has points only at its ends
        line, line_root = [], []
        at = 0
        for r in roads:
            n = len(r.get("pts", [])) if len(r.get("pts", [])) >= 2 else 0
            if n:
                c, _, _, _, _ = _ribbon_samples(np.asarray(r["pts"], float), 0.0)
                line.append(c)
                line_root.append(np.full(len(c), roots[at]))
            at += n
        ltree, lroot = cKDTree(np.concatenate(line)), np.concatenate(line_root)
        cities = data.get("cities", [])
        net["cities"] = len(cities)
        for cty in cities:
            pos = cty.get("pos", [0, 0])
            dist, at = ltree.query([pos[0], pos[1]])
            on = lroot[at] == big and dist <= 150.0
            if on:
                net["cities_on_largest"] += 1
            else:
                net["cities_off_network"].append({"name": cty.get("name"), "real": cty.get("real"),
                                                  "nearest_road_m": round(float(dist), 1),
                                                  "on_largest": bool(lroot[at] == big)})
        net["merge_m"] = merge
    rep["road_network"] = net

    # items
    def _items(name, arr, kind):
        width = {"box": 7, "tree": 4, "rock": 4, "lamp": 3}[kind]       # buildings carry a colour list at [7]
        a = np.asarray([row[:width] for row in arr], float) if len(arr) else np.zeros((0, width))
        out = {"count": int(len(a))}
        if not len(a):
            return out, np.zeros((0, 2))
        x, y, z = a[:, 0], a[:, 1], a[:, 2]
        if kind == "box":
            sx, sy, sz, ry = a[:, 3], a[:, 4], a[:, 5], a[:, 6]
            base, top = y - sy / 2, y + sy / 2
            c, s = np.cos(ry), np.sin(ry)
            hs = []
            for ex, ez in ((-0.5, -0.5), (0.5, -0.5), (-0.5, 0.5), (0.5, 0.5), (0, 0)):
                # Basis(UP, ry) maps local x to (cos, 0, -sin) and local z to (sin, 0, cos)
                wx = x + ex * sx * c + ez * sz * s
                wz = z - ex * sx * s + ez * sz * c
                hs.append(T.height(wx, wz))
            hs = np.stack(hs, 1)
            hmax, hmin, hc = np.nanmax(hs, 1), np.nanmin(hs, 1), hs[:, -1]
            out["floating"] = int((base - hmax > FLOAT_GAP).sum())
            out["sunk"] = int((top < hmin).sum())
            out["max_float"] = round(float(np.nanmax(base - hmax)), 2)
            rad = 0.5 * np.hypot(sx, sz)
        else:
            hc = T.height(x, z)
            base = y - 0.8 * a[:, 3] if kind == "rock" else y          # a rock's y is its middle, 0.8 s over its base
            out["floating"] = int((base - hc > FLOAT_GAP).sum())
            out["sunk"] = int(((y + 0.8 * a[:, 3] < hc) if kind == "rock" else (base - hc < -1.0)).sum())
            out["max_float"] = round(float(np.nanmax(base - hc)), 2) if len(a) else 0.0
            rad = a[:, 3] * 0.6 if kind in ("tree", "rock") else np.full(len(a), 0.3)
        out["over_water"] = int((hc < water_y).sum())
        return out, np.stack([x, z, rad], 1)

    items = {}
    item_xz = {}
    for name, kind in (("buildings", "box"), ("trees", "tree"), ("extra_trees", "tree"), ("rocks", "rock"),
                       ("lamps", "lamp")):
        items[name], item_xz[name] = _items(name, data.get(name, []), kind)
    # standing on a road ribbon: within half the road's width plus the item's radius of a road's centre samples
    centre, halfw = [], []
    for r in roads:
        p = np.asarray(r.get("pts", []), float)
        if p.ndim != 2 or len(p) < 2:
            continue
        c, _, _, _, _ = _ribbon_samples(p, float(r.get("width", 0)))
        centre.append(c)
        halfw.append(np.full(len(c), float(r.get("width", 0)) / 2.0))
    if centre:
        from scipy.spatial import cKDTree
        C, W = np.concatenate(centre), np.concatenate(halfw)
        ct = cKDTree(C)
        for name, xzr in item_xz.items():
            if not len(xzr):
                items[name]["on_road"] = 0
                continue
            hit = 0
            for (x, z, rad), near in zip(xzr, ct.query_ball_point(xzr[:, :2], r=float(W.max() + xzr[:, 2].max()))):
                if near and np.any(np.hypot(C[near, 0] - x, C[near, 1] - z) < W[near] + rad - 0.5):
                    hit += 1
            items[name]["on_road"] = hit
    rep["items"] = items

    # coverage by --cell m land cells
    nxc = int(math.ceil((T.dx * (T.nx - 1)) / cell))
    nzc = int(math.ceil((T.dz * (T.nz - 1)) / cell))
    ci = np.minimum(((np.arange(T.nx - 1) + 0.5) * T.dx // cell).astype(int), nxc - 1)
    cj = np.minimum(((np.arange(T.nz - 1) + 0.5) * T.dz // cell).astype(int), nzc - 1)
    landc = np.zeros((nzc, nxc))
    jj, ii = np.meshgrid(cj, ci, indexing="ij")
    np.add.at(landc, (jj, ii), landf.sum(-1) * cell_area)
    content = np.zeros((nzc, nxc), np.int64)

    def _bin(xz):
        if not len(xz):
            return
        i = np.clip(((xz[:, 0] - T.x0) // cell).astype(int), 0, nxc - 1)
        j = np.clip(((xz[:, 1] - T.z0) // cell).astype(int), 0, nzc - 1)
        np.add.at(content, (j, i), 1)

    for xzr in item_xz.values():
        _bin(xzr[:, :2])
    if centre:
        _bin(np.concatenate(centre))
    land_cells_c = landc > 0.25 * cell * cell
    empty = land_cells_c & (content == 0)
    rep["coverage"] = {"cell_m": cell, "land_cells": int(land_cells_c.sum()), "empty_land_cells": int(empty.sum()),
                       "empty_pct": _pct(int(empty.sum()), int(land_cells_c.sum())),
                       "median_items_per_land_cell": float(np.median(content[land_cells_c])) if land_cells_c.any()
                       else None}
    if anchors:
        plates = {}
        tot_plate = 0.0
        for name, a in anchors.get("tiles", {}).items():
            pl = a.get("plate", {})
            plates[name] = round(float(pl.get("area_world", 0.0)), 0)
            tot_plate += float(pl.get("area_world", 0.0))
        rep["coverage"]["scan_tile_plates_m2"] = plates
        rep["coverage"]["scan_tile_plates_pct_of_land"] = _pct(tot_plate, land_area)
    rep["landmarks"] = {k: len(data.get(k, [])) for k in ("landmarks", "cities", "rivers", "lakes", "beaches", "falls",
                                                         "boats")}
    if keep_maps:
        rep["_maps"] = {"T": T, "slopes": slopes, "landf": landf, "reach_swim": reach_swim, "walk_cell": walk_cell,
                        "float": np.concatenate(float_samples) if float_samples else np.zeros((0, 2)),
                        "bury": np.concatenate(bury_samples) if bury_samples else np.zeros((0, 2)),
                        "roads": centre, "anchors": anchors, "data": data}
    return rep


def _png(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].astype(np.uint8).tobytes() for y in range(h))
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def draw_map(rep: dict, path: Path, px: float = 4.0) -> None:
    """Map of the audit (north up: -z at the top): sea, land by reach, steep/cliff, roads ok / floating / buried,
    plates, cities."""
    m = rep["_maps"]
    T = m["T"]
    W, Hh = int((T.nx - 1) * px), int((T.nz - 1) * px)
    img = np.zeros((Hh, W, 3), np.uint8)
    img[:] = (18, 52, 92)
    slopes, landf = m["slopes"], m["landf"]
    yy, xx = np.mgrid[0:Hh, 0:W]
    ci, cj = (xx / px).astype(int), (yy / px).astype(int)                  # row 0 = north = smallest z (-z is north)
    land = landf.max(-1)[cj, ci] > 0.5
    s = slopes.max(-1)[cj, ci]
    h = T.H[cj, ci]
    shade = np.clip(70 + h * 0.6, 70, 230).astype(np.uint8)
    reach = m["reach_swim"][cj, ci]
    img[land] = np.stack([shade[land] // 3, shade[land], shade[land] // 3], -1)
    unreach = land & ~reach
    img[unreach] = (150, 60, 170)
    img[land & (s > rep["max_slope_deg"])] = (220, 170, 40)
    img[land & (s > 60)] = (200, 40, 40)

    def put(xz, col, r=0):
        if not len(xz):
            return
        X = ((xz[:, 0] - T.x0) / T.dx * px).astype(int)
        Y = ((xz[:, 1] - T.z0) / T.dz * px).astype(int)
        for oy in range(-r, r + 1):
            for ox in range(-r, r + 1):
                ok = (X + ox >= 0) & (X + ox < W) & (Y + oy >= 0) & (Y + oy < Hh)
                img[Y[ok] + oy, X[ok] + ox] = col

    for c in m["roads"]:
        put(c, (40, 40, 40))
    put(m["float"], (255, 140, 0))
    put(m["bury"], (255, 0, 200))
    anchors = m["anchors"] or {}
    for a in anchors.get("tiles", {}).values():
        g = a.get("plate", {}).get("give_way", {})
        if not g:
            continue
        ox, oz = g["origin"]
        cellg, gnx, gnz = float(g["cell"]), int(g["nx"]), int(g["nz"])
        v = np.asarray(g.get("v", []), float)
        if v.size != gnx * gnz:
            continue
        v = v.reshape(gnz, gnx)
        jj, ii = np.nonzero(v == 0.0)
        put(np.stack([ox + (ii + 0.5) * cellg, oz + (jj + 0.5) * cellg], 1), (0, 220, 230))
    cities = m["data"].get("cities", [])
    if cities:
        put(np.asarray([c["pos"] for c in cities], float), (255, 255, 255), 1)
    _png(path, img)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("island")
    ap.add_argument("--anchors")
    ap.add_argument("--json")
    ap.add_argument("--png")
    ap.add_argument("--cell", type=float, default=250.0)
    ap.add_argument("--max-slope", type=float, default=46.0)
    ap.add_argument("--water-y", type=float, default=3.5)
    ap.add_argument("--merge", type=float, default=3.0)
    a = ap.parse_args(argv)
    try:
        data = json.loads(Path(a.island).read_text())
        anchors = json.loads(Path(a.anchors).read_text()) if a.anchors else None
        rep = audit(data, anchors, cell=a.cell, max_slope=a.max_slope, water_y=a.water_y, merge=a.merge,
                    keep_maps=bool(a.png))
    except (OSError, ValueError, KeyError) as e:
        print(f"island_audit: {e}", file=sys.stderr)
        return 2
    if a.png:
        draw_map(rep, Path(a.png))
    rep.pop("_maps", None)
    txt = json.dumps(rep, indent=1, ensure_ascii=False)
    if a.json:
        Path(a.json).write_text(txt)
    t, r, n = rep["terrain"], rep["roads"]["total"], rep["road_network"]
    print(f"ISLAND_AUDIT land {t['land_area_m2'] / 1e6:.2f} km2 walkable {t['walkable_pct']}% steep {t['steep_pct']}% "
          f"cliff {t['cliff_pct']}% | reach on foot {rep['reach']['foot_largest_pct_of_land_cells']}% "
          f"+swim {rep['reach']['foot_plus_swim_pct_of_land_cells']}% | roads {r['length_m'] / 1000:.1f} km "
          f"floating {r['floating_pct']}% buried {r['buried_pct']}% | network {n['components']} parts, cities on "
          f"largest {n['cities_on_largest']}/{n['cities']} | empty land cells {rep['coverage']['empty_pct']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
