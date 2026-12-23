#!/usr/bin/env python3
"""The island's real ground (V9.12, island loop 2): a 4 m height grid of all of Puerto Rico, Vieques and Culebra included.

Round 2's terrain was 230 x 96 points, 50 m apart, with everything under about 60 m of real elevation on one flat shelf.
This builds the ground from the public elevation model itself:

  heights   USGS 3DEP 1 arc-second (public domain): one sample per 1.8 game metres, averaged to 4 m cells
  cover     ESA WorldCover 2021 v200, 10 m (CC-BY 4.0): the coast, the lakes and what grows where
  projection and scale as Sigma's island: 0.06 across. Up: the broad shape of the land x 3.2 (round 2's), its fine
  detail x 1.6: at x 3.2 all through, 12% of the land is steeper than the hero can climb (46 degrees). What is still
  too steep is cut back to 42 degrees (ease()), so the whole island can be walked.

then, in this order: lakes (level water, a bed, a rim), towns (level ground for streets), rivers (traced from the
elevation, always falling, cut into the valley floor), the beach and the sea bed, the streamed cities' level pads, the
surface of every cell. WorldCover marks some open sea as land (a strip off the north coast): land is what both agree on.
Everything downstream (collision, drawing, seats, plants) reads the one grid this writes.

  island_terrain.py fetch DIR
  island_terrain.py build DIR OUT --island boriken_real.json [--anchors anchors.json] [--photo naip_island.png]
  island_terrain.py report OUT

rasterio is needed by `build` only, to read the GeoTIFFs; compose() and HeightField need numpy and scipy."""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import sys
import urllib.request
from pathlib import Path

import numpy as np

LON0, LAT0 = -66.45, 18.22                         # Sigma's projection (boriken_anchors.py)
M_PER_DEG_LON, M_PER_DEG_LAT = 105800.0, 110600.0
SCALE = 0.06
SEA_Y = 3.5                                        # round 2's sea plane
X0, Z0, CELL, NX, NZ = -5632.0, -2304.0, 4.0, 3457, 1217      # 54 x 19 chunks of 256 m
BROAD, DETAIL, BROAD_SIGMA = 3.2, 1.6, 100.0
LIFT = 0.35                                        # land at elevation 0 stands this far over the sea
BEACH_SLOPE, BEACH_WIDE, BEACH_BLEND = 0.10, 12.0, 10.0
SEA_FLOOR = -14.0
PAD_UNDER = 0.12                                   # a city's pad lies this far under its plate's top
PAD_MARGIN, PAD_BANK = 10.0, math.tan(math.radians(27.0))
TOWN_R, TOWN_BANK = 60.0, math.tan(math.radians(16.0))
STEEPEST = 42.0                                    # degrees, between neighbours: the hero climbs 46
RIVER_KM2 = 30.0                                   # rivers drain at least this much real land
KM2_PER_M2 = 1e-6 / SCALE ** 2                     # a game square metre in real square kilometres

GRASS, DRYGRASS, FOREST, SCRUB, CROP, URBAN, DIRT, SAND, ROCK, MUD, SEABED, RIVERBED = range(12)
SURFACES = ["grass", "dry_grass", "forest_floor", "scrub", "crops", "urban", "dirt", "sand", "rock", "mud", "seabed",
            "riverbed"]
COVER_SURFACE = {10: FOREST, 20: SCRUB, 30: GRASS, 40: CROP, 50: URBAN, 60: DIRT, 90: MUD, 95: MUD, 100: GRASS}

DEM_URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{t}/USGS_1_{t}.tif"
DEM_TILES = ["n19w068", "n19w067", "n19w066", "n18w068", "n18w067", "n18w066"]
COVER_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif"
COVER_TILES = ["N18W069", "N18W066", "N15W069", "N15W066"]
CREDITS = ["Elevation: U.S. Geological Survey 3D Elevation Program, 1 arc-second (public domain)",
           "Land cover: (c) ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed "
           "by ESA WorldCover consortium (CC-BY 4.0)",
           "Towns, roads and coast names: (c) OpenStreetMap contributors (ODbL)"]


# ---------------------------------------------------------------------------------------------- the grid everyone reads
class HeightField:
    """Heights on an even grid, with Godot's HeightMapShape3D triangles: each cell is cut from (x+1, z) to (x, z+1)."""

    def __init__(self, h, x0=X0, z0=Z0, cell=CELL, surface=None):
        self.h, self.x0, self.z0, self.cell, self.surface = np.asarray(h, np.float32), x0, z0, cell, surface

    @classmethod
    def load(cls, folder):
        d = Path(folder)
        m = json.loads((d / "terrain.json").read_text())
        shape = (m["nz"], m["nx"])
        h = np.fromfile(d / "height.f32", "<f4").reshape(shape)
        s = np.fromfile(d / "surface.u8", np.uint8).reshape(shape)
        f = cls(h, m["x0"], m["z0"], m["cell"], s)
        f.meta = m
        return f

    def height(self, x, z):
        x, z = np.asarray(x, float), np.asarray(z, float)
        nz, nx = self.h.shape
        u, w = (x - self.x0) / self.cell, (z - self.z0) / self.cell
        i, j = np.clip(np.floor(u).astype(int), 0, nx - 2), np.clip(np.floor(w).astype(int), 0, nz - 2)
        u, w = u - i, w - j
        a, b, c, d = self.h[j, i], self.h[j, i + 1], self.h[j + 1, i], self.h[j + 1, i + 1]
        y = np.where(u + w <= 1, a + u * (b - a) + w * (c - a), d + (1 - u) * (c - d) + (1 - w) * (b - d))
        out = (u < 0) | (w < 0) | (u > 1) | (w > 1)
        return np.where(out, np.nan, y)

    def slope(self):
        """The steeper of each cell's two triangles, in degrees: (nz - 1, nx - 1)."""
        h, c = self.h, self.cell
        a, b, e, d = h[:-1, :-1], h[:-1, 1:], h[1:, :-1], h[1:, 1:]
        s = np.maximum(np.hypot(b - a, e - a), np.hypot(d - e, d - b)) / c
        return np.degrees(np.arctan(s))


def lonlat_grid():
    x = X0 + CELL * np.arange(NX)
    z = Z0 + CELL * np.arange(NZ)
    return LON0 + x / (M_PER_DEG_LON * SCALE), LAT0 - z / (M_PER_DEG_LAT * SCALE)


# ---------------------------------------------------------------------------------------------- sources
def fetch(folder) -> dict:
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for url, name in ([(DEM_URL.format(t=t), f"USGS_1_{t}.tif") for t in DEM_TILES]
                      + [(COVER_URL.format(t=t), f"ESA_WorldCover_{t}.tif") for t in COVER_TILES]):
        p = d / name
        if not p.is_file():
            tmp = p.with_suffix(".part")
            with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            tmp.rename(p)
        out[name] = {"url": url, "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    (d / "SOURCES.json").write_text(json.dumps(out, indent=1))
    return out


def read_dem(folder):
    import rasterio
    from scipy import ndimage as ndi
    lon, lat = lonlat_grid()
    H = np.zeros((NZ, NX), np.float32)
    for t in DEM_TILES:
        with rasterio.open(Path(folder) / f"USGS_1_{t}.tif") as d:
            b, a = d.bounds, d.read(1).astype(np.float32)
            a[(a == d.nodata) | (a < -100)] = 0
            i = np.nonzero((lon >= round(b.left)) & (lon < round(b.right)))[0]
            j = np.nonzero((lat > round(b.bottom)) & (lat <= round(b.top)))[0]
            if not len(i) or not len(j):
                continue
            k = CELL / SCALE / 30.8                          # source pixels under one cell: average them
            a = ndi.gaussian_filter(a, 0.35 * k, mode="nearest")
            cx = (lon[i] - b.left) / d.res[0] - 0.5
            cy = (b.top - lat[j]) / d.res[1] - 0.5
            yy, xx = np.meshgrid(cy, cx, indexing="ij")
            H[np.ix_(j, i)] = ndi.map_coordinates(a, [yy, xx], order=1, mode="nearest")
    return H


def read_cover(folder):
    """The commonest WorldCover class among 3 x 3 samples of each cell."""
    import rasterio
    lon, lat = lonlat_grid()
    dlon, dlat = CELL / (M_PER_DEG_LON * SCALE) / 3, CELL / (M_PER_DEG_LAT * SCALE) / 3
    votes = {}
    for t in COVER_TILES:
        with rasterio.open(Path(folder) / f"ESA_WorldCover_{t}.tif") as d:
            b = d.bounds
            i = np.nonzero((lon >= b.left) & (lon < b.right))[0]
            j = np.nonzero((lat > b.bottom) & (lat <= b.top))[0]
            if not len(i) or not len(j):
                continue
            c0 = max(int((lon[i[0]] - b.left) / d.res[0]) - 4, 0)
            r0 = max(int((b.top - lat[j[0]]) / d.res[1]) - 4, 0)
            c1 = min(int((lon[i[-1]] - b.left) / d.res[0]) + 5, d.width)
            r1 = min(int((b.top - lat[j[-1]]) / d.res[1]) + 5, d.height)
            a = d.read(1, window=((r0, r1), (c0, c1)))
            for oz in (-1, 0, 1):
                for ox in (-1, 0, 1):
                    cx = np.clip(((lon[i] + ox * dlon - b.left) / d.res[0]).astype(int) - c0, 0, a.shape[1] - 1)
                    cy = np.clip(((b.top - lat[j] - oz * dlat) / d.res[1]).astype(int) - r0, 0, a.shape[0] - 1)
                    s = a[np.ix_(cy, cx)]
                    for k in np.unique(s):
                        votes.setdefault(int(k), np.zeros((NZ, NX), np.uint8))[np.ix_(j, i)] += (s == k).astype(np.uint8)
    keys = sorted(votes)
    return np.array(keys, np.uint8)[np.argmax(np.stack([votes[k] for k in keys]), axis=0)]


# ---------------------------------------------------------------------------------------------- shaping
def _smooth(a, sigma):
    from scipy import ndimage as ndi
    return ndi.gaussian_filter(a, sigma, mode="nearest")


def _step(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def split_water(cover, H, min_land=8):
    """(land, sea, lakes): the sea is the water joined to the map's border and low; lakes are labelled 1.."""
    from scipy import ndimage as ndi
    water = (cover == 80) | (cover == 0) | (ndi.maximum_filter(H, 5) < 0.3)
    lab, n = ndi.label(~water, structure=np.ones((3, 3)))
    if n:
        size = ndi.sum_labels(np.ones_like(lab), lab, np.arange(n + 1))
        water |= (size < min_land)[lab] & (lab > 0)                  # rocks and specks: open water
    low = water & (H < 2.5)
    lab, n = ndi.label(low)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    sea = np.isin(lab, edge[edge > 0])
    lakes, n = ndi.label(water & ~sea)
    # 3DEP has false ridges, 5 m high, in open water: high water with a third of its rim on the sea is the sea
    for k, sl in enumerate(ndi.find_objects(lakes), 1):
        box = tuple(slice(max(a.start - 1, 0), a.stop + 1) for a in sl)
        m = lakes[box] == k
        ring = ndi.binary_dilation(m) & ~m
        if ring.any() and sea[box][ring].mean() > 0.3:
            sea[box] |= m
            lakes[box][m] = 0
    return ~water, sea, lakes


def coast_distance(sea, cell):
    """Metres to the shoreline: positive on land, negative at sea; smoothed so the coast is not cut in steps."""
    from scipy import ndimage as ndi
    if not sea.any():
        return np.full(sea.shape, 1e6)
    d = ndi.distance_transform_edt(~sea) - ndi.distance_transform_edt(sea)
    d -= np.sign(d) * 0.5
    return np.where(np.abs(d) < 12, _smooth(np.clip(d, -20, 20), 1.0), d) * cell


def raise_land(H, land, cell=CELL, broad=BROAD, detail=DETAIL, sigma=BROAD_SIGMA):
    """Game heights of the land: its broad shape x broad, the rest x detail."""
    w = land.astype(np.float32)
    H = np.maximum(H, 0) * w
    L = _smooth(H, sigma / cell) / np.maximum(_smooth(w, sigma / cell), 1e-3)
    return SEA_Y + LIFT + SCALE * (detail * H + (broad - detail) * L * w)


def set_lakes(y, lakes, cell, min_cells=12):
    """Level water, a bed under it and a rim over it. Long steep strips are rivers, not lakes: left to the rivers."""
    from scipy import ndimage as ndi
    out, n = [], int(lakes.max())
    bed = np.zeros(lakes.shape, bool)
    for k, sl in enumerate(ndi.find_objects(lakes), 1):
        if sl is None:
            continue
        a, b = sl
        box = (slice(max(a.start - 4, 0), a.stop + 4), slice(max(b.start - 4, 0), b.stop + 4))
        m = lakes[box] == k
        if m.sum() < min_cells:
            continue
        v = y[box]
        lo, hi = np.percentile(v[m], [5, 95])
        if hi - lo > 1.5:
            continue
        level = float(np.percentile(v[m], 20))
        inside = ndi.distance_transform_edt(m) * cell
        ring = ndi.distance_transform_edt(~m) * cell
        depth = np.minimum(0.4 + 0.16 * inside, 4.5)
        v[m] = level - depth[m]
        rim = (ring > 0) & (ring <= 2.5 * cell)
        v[rim] = np.maximum(v[rim], level + 0.3)
        bed[box] |= m
        jj, ii = np.nonzero(m)
        out.append({"level": round(level, 3), "cells": int(m.sum()), "box": [int(box[1].start + ii.min()),
                    int(box[0].start + jj.min()), int(box[1].start + ii.max()), int(box[0].start + jj.max())]})
    return out, bed


def flow(H, land, step=2):
    """Where the land's water runs: every land cell's way down to the sea (Barnes' priority flood), on step x step
    blocks of cells held at their lowest point. Returns (order, parent, blocks draining through each)."""
    nz, nx = H.shape[0] // step, H.shape[1] // step
    B = H[:nz * step, :nx * step].reshape(nz, step, nx, step).min(axis=(1, 3)).astype(float)
    L = land[:nz * step, :nx * step].reshape(nz, step, nx, step).mean(axis=(1, 3)) >= 0.5
    b, l = B.ravel().tolist(), L.ravel()
    parent = np.full(nz * nx, -1, np.int64)
    seen = ~l.copy()
    q = []
    lf = l.tolist()
    edge = np.zeros_like(L)
    edge[1:] |= ~L[:-1]
    edge[:-1] |= ~L[1:]
    edge[:, 1:] |= ~L[:, :-1]
    edge[:, :-1] |= ~L[:, 1:]
    for c in np.nonzero((edge & L).ravel())[0].tolist():
        q.append((b[c], c))
        seen[c] = True
    heapq.heapify(q)
    seen, par, order = seen.tolist(), parent.tolist(), []
    nb = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    while q:
        h, c = heapq.heappop(q)
        order.append(c)
        j, i = divmod(c, nx)
        for dj, di in nb:
            jj, ii = j + dj, i + di
            if 0 <= jj < nz and 0 <= ii < nx:
                n = jj * nx + ii
                if not seen[n] and lf[n]:
                    seen[n] = True
                    par[n] = c
                    heapq.heappush(q, (b[n] if b[n] > h else h, n))
    acc = np.ones(nz * nx)
    a = acc.tolist()
    for c in reversed(order):
        if par[c] >= 0:
            a[par[c]] += a[c]
    return (nz, nx), order, par, np.array(a)


def river_lines(shape, order, par, acc, step, cell, min_km2=RIVER_KM2):
    """The rivers as lines of (x cell, z cell, km2 of real land drained), each from its source to the sea or to the
    river it joins (the bigger one keeps its line)."""
    nz, nx = shape
    km = acc * (step * cell) ** 2 * KM2_PER_M2
    up = {}                                                 # cell -> its biggest feeder that is a river
    river = [c for c in order if km[c] >= min_km2]
    rs = set(river)
    for c in river:
        p = par[c]
        if p >= 0 and (p not in up or km[c] > km[up[p]]):
            up[p] = c
    lines = []
    for c in river:                                         # from the sea up: outlets first
        p = par[c]
        if p in rs and up.get(p) == c:
            continue                                        # part of its receiver's line
        run = [c]
        while run[-1] in up:
            run.append(up[run[-1]])
        if p in rs:
            run.insert(0, p)                                # joins there
        run.reverse()
        if len(run) >= 6:
            lines.append(np.array([[(q % nx + 0.5) * step - 0.5, (q // nx + 0.5) * step - 0.5, km[q]] for q in run]))
    return lines


def smooth_line(p, passes=3):
    p = np.array(p, float)
    for _ in range(passes):
        if len(p) > 2:
            p[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
    return p


def river_width(km2):
    return np.clip(2.4 * (np.asarray(km2) / 30.0) ** 0.5 + 3.0, 5.5, 13.0)


def cut_rivers(y, lines, keep_off, sea_d, cell, x0=0.0, z0=0.0):
    """Cuts each river into the ground: its water always falls, its bed under it, banks no steeper than 32 degrees.
    keep_off: cells no river touches (city pads, lakes' beds). Returns the rivers as drawn: x, z, water level, width."""
    from scipy.spatial import cKDTree
    nz, nx = y.shape
    out, bed = [], np.zeros(y.shape, bool)
    for ln in sorted(lines, key=lambda l: -l[-1, 2]):       # the big ones first: a feeder ends at its receiver's level
        p = smooth_line(ln)
        seg = np.hypot(np.diff(p[:, 0]), np.diff(p[:, 1])) * cell
        s = np.concatenate([[0], np.cumsum(seg)])
        if s[-1] < 40:
            continue
        t = np.linspace(0, s[-1], max(int(s[-1] / (0.75 * cell)), 8))
        q = np.stack([np.interp(t, s, p[:, k]) for k in range(3)], 1)
        w = river_width(q[:, 2])
        j = np.clip(np.rint(q[:, 1]).astype(int), 1, nz - 2)
        i = np.clip(np.rint(q[:, 0]).astype(int), 1, nx - 2)
        ground = np.min([y[j + a, i + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], axis=0)
        level = np.minimum.accumulate(ground - 0.25)
        level = np.maximum(_running_mean(level, 9), SEA_Y - 0.05)
        level = np.minimum.accumulate(level)
        depth = 0.7 + 0.07 * w
        tree = cKDTree(q[:, :2])
        reach = int(math.ceil((w.max() / 2 + 40.0) / cell))
        near = np.zeros(y.shape, bool)
        for a, b in {(int(a) // 4, int(b) // 4) for a, b in zip(j, i)}:
            near[max(a * 4 - reach, 0):a * 4 + reach + 4, max(b * 4 - reach, 0):b * 4 + reach + 4] = True
        near &= ~keep_off & (sea_d > -20)
        jj, ii = np.nonzero(near)
        d, k = tree.query(np.stack([ii, jj], 1), workers=1)
        d = d * cell
        half, lv, dp = w[k] / 2, level[k], depth[k]
        v = y[jj, ii]
        inside = d <= half + 0.35 * cell
        cut = np.where(inside, lv - dp * np.clip(1.25 - d / (half + 0.35 * cell), 0.45, 1.0),
                       lv + 0.35 + 0.62 * (d - half - 0.35 * cell))
        new = np.minimum(v, cut)
        lip = (~inside) & (d <= half + 1.6 * cell)
        new = np.where(lip, np.maximum(new, lv + 0.3), new)
        y[jj, ii] = np.where(inside, np.minimum(new, cut), new)
        bed[jj[inside], ii[inside]] = True
        out.append({"x": x0 + q[:, 0] * cell, "z": z0 + q[:, 1] * cell, "y": level, "w": w, "km2": float(q[-1, 2]),
                    "cut": float((ground - level).max())})
    return out, bed


def _running_mean(a, n):
    k = n // 2
    p = np.concatenate([np.full(k, a[0]), a, np.full(k, a[-1])])
    return np.convolve(p, np.ones(n) / n, "valid")


def cone(y, level, d, flat, bank):
    """Level within `flat` metres (d: distance), and from there no further from it than a bank of that slope."""
    r = np.maximum(d - flat, 0) * bank
    return np.clip(y, level - r, level + r)


def valley(y, level, d, flat, bank, cell):
    """cone(), with the land's own gullies kept on the banks so they do not read as cut with a knife."""
    fine = y - _smooth(y, 24.0 / cell)
    return cone(y, level, d, flat, bank) + np.where(np.abs(y - level) > np.maximum(d - flat, 0) * bank,
                                                    0.75 * np.clip(fine, -9, 9) * _step(flat, flat + 45.0, d), 0.0)


def towns_level(y, towns, land, sea_d, cell, x0, z0, r=TOWN_R, bank=TOWN_BANK, relief=3.0):
    """Level ground for each town's streets where the land under it is not already."""
    nz, nx = y.shape
    out = []
    for t in towns:
        ci, cj = (t["pos"][0] - x0) / cell, (t["pos"][1] - z0) / cell
        k = int(math.ceil((r + 120.0) / cell))
        i0, i1, j0, j1 = max(int(ci) - k, 0), min(int(ci) + k + 1, nx), max(int(cj) - k, 0), min(int(cj) + k + 1, nz)
        if i1 <= i0 or j1 <= j0:
            continue
        jj, ii = np.mgrid[j0:j1, i0:i1]
        d = np.hypot(ii - ci, jj - cj) * cell
        v = y[j0:j1, i0:i1]
        m = (d <= r) & land[j0:j1, i0:i1] & (sea_d[j0:j1, i0:i1] > 8)
        if m.sum() < 20:
            continue
        lo, mid, hi = np.percentile(v[m], [10, 50, 90])
        row = {"name": t.get("name", ""), "relief": round(float(hi - lo), 2), "level": round(float(mid), 2),
               "levelled": bool(hi - lo > relief)}
        if hi - lo > relief:
            on = land[j0:j1, i0:i1] & (sea_d[j0:j1, i0:i1] > 8)
            t_ = _step(r + 20.0, r + 110.0, d)               # wholly the land's own again before the window ends
            v[on] = (valley(v, mid, d, r, bank, cell) * (1 - t_) + v * t_)[on]
        out.append(row)
    return out


def shore(y, d, land):
    """The beach and the sea bed: the land comes down to the water in 12 m, and the bed goes on down."""
    beach = SEA_Y + BEACH_SLOPE * d
    t = _step(BEACH_WIDE, BEACH_WIDE + BEACH_BLEND, d)
    on = np.minimum(y, beach) * (1 - t) + y * t
    out = np.where(d > -21, SEA_Y + BEACH_SLOPE * d, SEA_Y - 2.1 + 0.05 * (d + 21))
    return np.where(d > 0, on, np.maximum(out, SEA_FLOOR))


def plate_distance(plate, x, z):
    """Metres from each (x, z) to a city's plate (0 on it), from its give-way grid; inf past the grid."""
    from scipy import ndimage as ndi
    g = plate["give_way"]
    v = np.asarray(g["values"], float).reshape(int(g["nz"]), int(g["nx"]))
    c = float(g["cell"])
    cx, cz = (np.asarray(x) - g["origin"][0]) / c, (np.asarray(z) - g["origin"][1]) / c
    zz, xx = np.meshgrid(cz, cx, indexing="ij")
    return ndi.map_coordinates(v, [zz, xx], order=1, mode="constant", cval=np.inf)


def city_pads(y, anchors, land, cell, x0, z0):
    """Each streamed city's ground: level under its plate and 10 m round it, banked into the land and the sea. Returns
    where the city now stands (its plate's top) and the cells of the pads."""
    nz, nx = y.shape
    out, on = {}, np.zeros(y.shape, bool)
    near = np.full(y.shape, np.inf)
    for name, a in anchors["tiles"].items():
        g = a["plate"]["give_way"]
        i0 = max(int((g["origin"][0] - x0) / cell) + 1, 0)
        i1 = min(int((g["origin"][0] + (g["nx"] - 1) * g["cell"] - x0) / cell), nx)
        j0 = max(int((g["origin"][1] - z0) / cell) + 1, 0)
        j1 = min(int((g["origin"][1] + (g["nz"] - 1) * g["cell"] - z0) / cell), nz)
        d = plate_distance(a["plate"], x0 + cell * np.arange(i0, i1), z0 + cell * np.arange(j0, j1))
        v, l = y[j0:j1, i0:i1], land[j0:j1, i0:i1]
        under = (d <= 0) & l
        top = max(float(np.median(v[under])) if under.any() else SEA_Y, SEA_Y + 2.0)
        y[j0:j1, i0:i1] = np.where(np.isfinite(d), valley(v, top - PAD_UNDER, np.minimum(d, 1e4), PAD_MARGIN, PAD_BANK,
                                                         cell), v)
        on[j0:j1, i0:i1] |= d <= PAD_MARGIN
        near[j0:j1, i0:i1] = np.minimum(near[j0:j1, i0:i1], d)
        out[name] = {"top": round(top, 3), "land_under": round(float(under.sum() / max((d <= 0).sum(), 1)), 4)}
    return out, on, near


def ease(y, cell, limit=STEEPEST, passes=80):
    """The land with nothing steeper than `limit` degrees from one point to another: what stands over that is cut down,
    nothing is filled, so water stays contained and pads stay level."""
    y = np.array(y, np.float32)
    t = math.tan(math.radians(limit)) * cell
    way = [(0, 1), (1, 0), (1, 1), (1, -1), (1, 2), (2, 1), (1, -2), (2, -1)]
    nz, nx = y.shape
    done = 0
    for done in range(1, passes + 1):
        before = y.copy()
        for a, b in way:
            k = np.float32(t * math.hypot(a, b))
            lo = (slice(0, nz - a), slice(max(-b, 0), nx - max(b, 0)))
            hi = (slice(a, nz), slice(max(b, 0), nx - max(-b, 0)))
            np.minimum(y[hi], y[lo] + k, out=y[hi])
            np.minimum(y[lo], y[hi] + k, out=y[lo])
        if float((before - y).max()) < 1e-3:
            break
    return y, done


def noise(shape, sigma, seed):
    n = _smooth(np.random.default_rng(seed).standard_normal(shape).astype(np.float32), sigma)
    return n / max(float(n.std()), 1e-6)


def dryness(H, lon, lat, wander=0.0):
    """0 wet .. 1 dry: the south coast's rain shadow, Vieques and Culebra half. wander: noise that keeps its edge from
    running along a parallel."""
    la, lo = np.meshgrid(lat, lon, indexing="ij")
    d = _step(-0.05, 0.11, 18.07 - la + 0.028 * wander) * (1 - _step(90, 380, H + 45 * wander)) * (
        1 - _step(-66.14, -65.95, lo + 0.03 * wander))
    return np.maximum(d, 0.5 * _step(-65.62, -65.58, lo)).astype(np.float32)


def calm_cover(cover, water):
    """The commonest class of each 3 x 3 cells, twice (single cells of forest or town are specks 4 m wide in the game);
    built-up only where at least 45% of the 5 x 5 cells round it are."""
    from scipy import ndimage as ndi
    out = cover.copy()
    out[(out == 80) | (out == 0)] = 255
    keys = [k for k in np.unique(out) if k != 255]
    for _ in range(2):
        votes = np.stack([ndi.uniform_filter((out == k).astype(np.float32), 3) for k in keys])
        best = np.array(keys, np.uint8)[votes.argmax(0)]
        out = np.where(votes.max(0) > 0, best, out)
    if 50 in keys and len(keys) > 1:
        town = ndi.uniform_filter((cover == 50).astype(np.float32), 5)
        others = [k for k in keys if k != 50]
        votes = np.stack([ndi.uniform_filter((cover == k).astype(np.float32), 7) for k in others])
        out = np.where(town >= 0.45, 50, np.where(out == 50, np.array(others, np.uint8)[votes.argmax(0)], out))
    return np.where(water, cover, out).astype(np.uint8)


def surfaces(y, cover, land, d, lakes_bed, river_bed, pads, dry, cell, sea=None, speckle=0.0):
    from scipy import ndimage as ndi
    s = np.full(y.shape, GRASS, np.uint8)
    for c, k in COVER_SURFACE.items():
        s[cover == c] = k
    s[(s == GRASS) & (dry + 0.10 * speckle > 0.5)] = DRYGRASS
    s[(s == FOREST) & (dry + 0.10 * speckle > 0.72)] = SCRUB
    gz, gx = np.gradient(y, cell)
    steep = np.hypot(gx, gz)
    beach = (d > -2) & (d < 13) & (y < SEA_Y + 1.9) & (cover != 95) & (steep < 0.45)
    if sea is not None and sea.any():                       # sand by the open sea, not up a river's mouth
        wide = ndi.distance_transform_edt(sea) * cell >= 22.0
        near = (ndi.distance_transform_edt(~wide) * cell < 40.0) if wide.any() else np.zeros_like(sea)
        s[beach & ~near & (s != URBAN)] = MUD
        beach &= near
    s[beach] = SAND
    s[(d > -2) & (d < 26) & (steep >= 0.7)] = ROCK
    s[pads] = URBAN
    s[lakes_bed] = MUD
    s[river_bed] = RIVERBED
    s[(d <= -2) & ~pads] = SEABED
    return s


def ripple(shape, cell, seed=20261223):
    """A soft unevenness, about 0.2 m over 12-50 m, so level land is not a table."""
    return sum(a * noise(shape, w / cell / 2.4, seed + k) for k, (w, a) in enumerate(((12.0, 0.10), (26.0, 0.14),
                                                                                    (50.0, 0.16))))


def compose(H, cover, island=None, anchors=None, cell=CELL, x0=X0, z0=Z0, lon=None, lat=None, min_km2=RIVER_KM2,
            log=lambda *a: None):
    """The whole ground from elevations and cover: a dict with h, surface, dry, rivers, lakes, towns, cities, d."""
    island = island or {}
    land, sea, lakes = split_water(cover, H)
    d = coast_distance(sea, cell)
    y = raise_land(H, land | (lakes > 0), cell)
    y = np.where(sea, SEA_Y, y).astype(np.float32)
    if lon is None:
        lon, lat = np.full(H.shape[1], -66.45), np.full(H.shape[0], 18.4)
    wander = 0.7 * noise(H.shape, 40.0 / cell * 4, 7) + 0.3 * noise(H.shape, 24.0 / cell, 8)
    dry = dryness(H, lon, lat, wander)
    cover = calm_cover(cover, ~land)
    calm = np.where(sea | (lakes > 0), 0, _step(10, 40, d)) * np.where(cover == 50, 0.4, 1.0)
    y += ripple(H.shape, cell) * calm
    log("heights")
    lake_list, lake_bed = set_lakes(y, lakes, cell)
    log("lakes", len(lake_list))
    town_list = towns_level(y, [c for c in island.get("cities", [])], land, d, cell, x0, z0)
    log("towns", sum(t["levelled"] for t in town_list), "levelled of", len(town_list))
    wet = land | (lakes > 0)
    # on flat land the elevation says nothing about where a river winds: let it wander there, 1.5 m of real height
    shape, order, par, acc = flow(np.where(wet, H + 1.5 * noise(H.shape, 24.0 / cell, 9), 0), wet)
    lines = river_lines(shape, order, par, acc, 2, cell, min_km2)
    log("river lines", len(lines))
    pad_near = np.zeros(H.shape, bool)
    if anchors:
        for a in anchors["tiles"].values():
            pd = plate_distance(a["plate"], x0 + cell * np.arange(H.shape[1]), z0 + cell * np.arange(H.shape[0]))
            pad_near |= pd < PAD_MARGIN + 6
    rivers, river_bed = cut_rivers(y, lines, pad_near | lake_bed, d, cell, x0, z0)
    log("rivers", len(rivers))
    y = shore(y, d, land).astype(np.float32)
    cities, pads, near = ({}, np.zeros(H.shape, bool), None)
    if anchors:
        cities, pads, near = city_pads(y, anchors, land, cell, x0, z0)
    y, passes = ease(y, cell)
    log("eased in", passes, "passes")
    s = surfaces(y, cover, land, d, lake_bed, river_bed & (d > 0), pads, dry, cell, sea, noise(H.shape, 1.2, 11))
    return {"h": y, "surface": s, "dry": dry, "d": d, "rivers": rivers, "lakes": lake_list, "towns": town_list,
            "cities": cities, "land": (y > SEA_Y), "was_land": land, "cover": cover, "lake_bed": lake_bed, "river_bed": river_bed, "pads": pads}


# ---------------------------------------------------------------------------------------------- measuring
def reach(field: HeightField, start, limit=46.0, water_y=SEA_Y, wet=None):
    """How much of the land a walker who climbs up to `limit` degrees reaches from start (x, z): on foot, and with
    swimming (the sea and every water cell)."""
    from scipy import ndimage as ndi
    s = field.slope()
    h = field.h
    top = np.maximum.reduce([h[:-1, :-1], h[1:, :-1], h[:-1, 1:], h[1:, 1:]])
    land = top > water_y
    ok = s < limit
    foot = ndi.label(ok & land)[0]
    swim = ndi.label(ok | ~land)[0]
    i, j = int((start[0] - field.x0) / field.cell), int((start[1] - field.z0) / field.cell)
    n = int(land.sum())
    return {"land_cells": n, "walkable": round(float((ok & land).sum() / n), 5),
            "on_foot": round(float(((foot == foot[j, i]) & land & (foot > 0)).sum() / n), 5) if foot[j, i] else 0.0,
            "with_swimming": round(float(((swim == swim[j, i]) & land & (swim > 0)).sum() / n), 5) if swim[j, i] else 0.0,
            "slope_median": round(float(np.median(s[land])), 2), "slope_p95": round(float(np.percentile(s[land], 95)), 2)}


def tint(photo, lon, lat, land, surface):
    """The island photo's broad colour over each surface's own mean, 128 = no change (public-domain NAIP)."""
    from PIL import Image
    from scipy import ndimage as ndi
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import island_texture as it
    im = np.asarray(Image.open(photo).convert("RGB"), np.float32) / 255.0
    w, s, e, n = it.export_extent(it.ASKED_BOX, it.NAIP_SIZE)
    cx, cy = (lon - w) / (e - w) * im.shape[1] - 0.5, (n - lat) / (n - s) * im.shape[0] - 0.5
    yy, xx = np.meshgrid(cy, cx, indexing="ij")
    inside = (xx >= 0) & (xx <= im.shape[1] - 1) & (yy >= 0) & (yy <= im.shape[0] - 1) & land
    out = np.full((*land.shape, 3), 128, np.uint8)
    m = inside.astype(np.float32)
    mw = np.maximum(_smooth(m, 4.0), 1e-3)
    rgb = [_smooth(ndi.map_coordinates(im[..., c], [yy, xx], order=1, mode="nearest") * m, 4.0) / mw for c in range(3)]
    for k in np.unique(surface[inside]):
        q = inside & (surface == k)
        for c in range(3):
            r = rgb[c][q] / max(float(rgb[c][q].mean()), 1e-3)
            out[..., c][q] = np.clip(128 * np.clip(r, 0.62, 1.5), 0, 255).astype(np.uint8)
    # one tone per place, not one per class cell; outside the photo's land it runs out to no change
    k = np.maximum(_smooth(m, 2.0), 1e-3)
    fade = np.clip(_smooth(m, 3.0) * 2 - 1, 0, 1)
    for c in range(3):
        v = _smooth(out[..., c].astype(np.float32) * m, 2.0) / k
        out[..., c] = np.rint(128 + (v - 128) * fade).astype(np.uint8)
    return out


def normals(h, cell):
    gz, gx = np.gradient(h, cell)
    n = np.sqrt(gx * gx + gz * gz + 1)
    return np.stack([np.rint((-gx / n * 0.5 + 0.5) * 255), np.rint((-gz / n * 0.5 + 0.5) * 255)], -1).astype(np.uint8)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def save(res, out, meta):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    h = res["h"].astype("<f4")
    h.tofile(out / "height.f32")
    res["surface"].astype(np.uint8).tofile(out / "surface.u8")
    normals(h, meta["cell"]).tofile(out / "normal.rg8")
    if res.get("tint") is not None:
        np.concatenate([res["tint"], np.rint(res["dry"] * 255).astype(np.uint8)[..., None]], -1).tofile(out / "tint.rgba8")
    water = {"lakes": res["lakes"], "rivers": [{**{k: np.round(r[k], 2).tolist() for k in ("x", "z", "y", "w")},
                                                "km2": round(r["km2"], 1)} for r in res["rivers"]]}
    (out / "water.json").write_text(json.dumps(water, separators=(",", ":")))
    m = {"format": "edon-island-terrain/1", **meta, "nx": int(h.shape[1]), "nz": int(h.shape[0]), "sea_y": SEA_Y,
         "surfaces": SURFACES, "cities": res["cities"], "towns": res["towns"], "credits": CREDITS,
         "files": {f: sha(out / f) for f in ("height.f32", "surface.u8", "normal.rg8", "tint.rgba8", "water.json")
                   if (out / f).is_file()}}
    (out / "terrain.json").write_text(json.dumps(m, indent=1))
    return m


def build(src, out, island_json, anchors_json=None, photo=None, log=print):
    lon, lat = lonlat_grid()
    H, cover = read_dem(src), read_cover(src)
    log("read", "highest", round(float(H.max()), 1), "m")
    island = json.loads(Path(island_json).read_text())
    anchors = json.loads(Path(anchors_json).read_text()) if anchors_json else None
    res = compose(H, cover, island, anchors, lon=lon, lat=lat, log=log)
    own = res["was_land"] & (res["d"] > 6) & ~res["pads"]
    res["tint"] = tint(photo, lon, lat, own, res["surface"]) if photo else None
    f = HeightField(res["h"])
    sj = next((c for c in island.get("cities", []) if c.get("real") == "Caguas"), {"pos": [0.0, 0.0]})
    stats = reach(f, sj["pos"])
    stats["highest"] = round(float(f.h.max()), 2)
    stats["surface_share"] = {SURFACES[k]: round(float((res["surface"][res["land"]] == k).mean()), 4) for k in range(12)}
    src_f = {p.name: sha(p) for p in sorted(Path(src).glob("*.tif"))}
    return save(res, out, {"x0": X0, "z0": Z0, "cell": CELL, "scale": SCALE, "broad": BROAD, "detail": DETAIL,
                           "inputs_sha256": {**src_f, "island": sha(island_json),
                                             **({"anchors": sha(anchors_json)} if anchors_json else {}),
                                             **({"photo": sha(photo)} if photo else {})}, "stats": stats})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fetch")
    p.add_argument("dir")
    p = sub.add_parser("build")
    p.add_argument("dir")
    p.add_argument("out")
    p.add_argument("--island", required=True)
    p.add_argument("--anchors")
    p.add_argument("--photo")
    p = sub.add_parser("report")
    p.add_argument("out")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        for n, r in fetch(a.dir).items():
            print(n, r["bytes"], r["sha256"][:16])
        return 0
    if a.cmd == "build":
        m = build(a.dir, a.out, a.island, a.anchors, a.photo)
    else:
        m = json.loads((Path(a.out) / "terrain.json").read_text())
    print(json.dumps({"stats": m["stats"], "cities": m["cities"],
                      "towns_levelled": sum(t["levelled"] for t in m["towns"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
