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
PAD_MARGIN, PAD_BANK = 13.0, math.tan(math.radians(27.0))      # level this far round a city: its ring road lies there
CITY_CLOSE = 75.0                                  # a bay in a city's outline narrower than twice this is its ground too
CITY_OVER = {"vsj": 5.0}                           # metres a city stands over the sea at least (2 if not named)
TOWN_R, TOWN_BANK = 60.0, math.tan(math.radians(16.0))
STEEPEST = 42.0                                    # degrees, between neighbours: the hero climbs 46
STEEPEST_FACE = 45.0                               # and of any triangle
RIVER_KM2 = 30.0                                   # rivers drain at least this much real land
LAKE_CELLS, LAKE_SPREAD, LAKE_EASE = 12, 5.0, 100.0 # smallest lake; metres its real elevations lie within; metres
                                                   # over which the raised land levels out towards one
RIVER_SIDE = 6.0                                   # metres a river's sheet of water reaches past its width, into the bank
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


def raise_land(H, land, cell=CELL, broad=BROAD, detail=DETAIL, sigma=BROAD_SIGMA, lakes=None):
    """Game heights of the land: its broad shape x broad, the rest x detail. lakes: the broad shape is level across each
    (raising it tilted the mountain reservoirs by up to 7.6 m) and runs back into the land's own over 100 m."""
    from scipy import ndimage as ndi
    w = land.astype(np.float32)
    H = np.maximum(H, 0) * w
    L = _smooth(H, sigma / cell) / np.maximum(_smooth(w, sigma / cell), 1e-3)
    r = int(math.ceil(LAKE_EASE / cell))
    for k, sl in enumerate(ndi.find_objects(lakes) if lakes is not None else [], 1):
        if sl is None:
            continue
        box = tuple(slice(max(a.start - r, 0), a.stop + r) for a in sl)
        m = lakes[box] == k
        if m.sum() < LAKE_CELLS or np.ptp(np.percentile(H[box][m], [5, 95])) > LAKE_SPREAD:
            continue
        t = 1 - _step(0.0, LAKE_EASE, ndi.distance_transform_edt(~m) * cell)
        L[box] += t * (float(L[box][m].mean()) - L[box])
    return SEA_Y + LIFT + SCALE * (detail * H + (broad - detail) * L * w)


def set_lakes(y, lakes, cell, H=None):
    """Level water, a bed under it and a rim over it. Long steep strips are rivers, not lakes: left to the rivers. H: the
    real elevations, which tell the two apart (a lake's lie within 5 m)."""
    from scipy import ndimage as ndi
    out = []
    kept = np.zeros(lakes.shape, np.int16)
    for k, sl in enumerate(ndi.find_objects(lakes), 1):
        if sl is None:
            continue
        a, b = sl
        box = (slice(max(a.start - 4, 0), a.stop + 4), slice(max(b.start - 4, 0), b.stop + 4))
        m = lakes[box] == k
        if m.sum() < LAKE_CELLS:
            continue
        v = y[box]
        lo, hi = np.percentile((v if H is None else H[box])[m], [5, 95])
        if hi - lo > (1.5 if H is None else LAKE_SPREAD):
            continue
        level = float(np.percentile(v[m], 20))
        inside = ndi.distance_transform_edt(m) * cell
        ring = ndi.distance_transform_edt(~m) * cell
        depth = np.minimum(0.4 + 0.16 * inside, 4.5)
        v[m] = level - depth[m]
        rim = (ring > 0) & (ring <= 2.5 * cell)
        v[rim] = np.maximum(v[rim], level + 0.3)
        out.append({"level": round(level, 3), "cells": int(m.sum())})
        kept[box][m] = len(out)
    return out, kept


def rects(on):
    """The True cells of a mask as few rectangles: [i0, j0, i1, j1], upper ends past the last cell."""
    on = on.copy()
    out = []
    for j in range(on.shape[0]):
        i = 0
        while i < on.shape[1]:
            if not on[j, i]:
                i += 1
                continue
            e = i
            while e < on.shape[1] and on[j, e]:
                e += 1
            b = j + 1
            while b < on.shape[0] and on[b, i:e].all():
                b += 1
            on[j:b, i:e] = False
            out.append([i, j, e, b])
            i = e
    return out


def lake_surfaces(lakes, ids, pads):
    """Each lake's water as rectangles of cells, every cell with a corner on its bed (the rim round it stands over the
    water and hides the rest); a lake a city's pad has covered is gone."""
    from scipy import ndimage as ndi
    out = []
    boxes = ndi.find_objects(ids)
    for k, lk in enumerate(lakes, 1):
        a, b = boxes[k - 1]
        m = (ids[a, b] == k) & ~pads[a, b]
        if m.sum() < max(12, 0.5 * lk["cells"]):
            ids[a, b][ids[a, b] == k] = 0
            continue
        m = np.pad(m, 1)
        c = m[:-1, :-1] | m[1:, :-1] | m[:-1, 1:] | m[1:, 1:]            # cell (j, i) has corners (j..j+1, i..i+1)
        r = [[i0 + b.start - 1, j0 + a.start - 1, i1 + b.start - 1, j1 + a.start - 1] for i0, j0, i1, j1 in rects(c)]
        out.append({"level": lk["level"], "cells": int(m.sum()), "rects": r})
    return out


def patch_bounds(h, patch=16):
    """Lowest and highest point of every patch x patch cells (their edge points included), for the drawing's culling."""
    nz, nx = (h.shape[0] - 1) // patch, (h.shape[1] - 1) // patch
    lo, hi = np.empty((nz, nx), np.float32), np.empty((nz, nx), np.float32)
    for j in range(nz):
        row = h[j * patch:(j + 1) * patch + 1]
        a, b = row.min(0), row.max(0)
        i = np.arange(nx) * patch
        lo[j] = np.minimum(np.minimum.reduceat(a[:-1], i), a[i + patch])
        hi[j] = np.maximum(np.maximum.reduceat(b[:-1], i), b[i + patch])
    return np.stack([lo, hi], -1)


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
    """Lays each river into the ground: its water always falls and ends at the level of the river or the sea it joins, its
    bed follows under it (cut, or filled where a smoothed fall would hang over a ledge), its banks stand over the water
    for RIVER_SIDE metres past its width, no steeper than 32 degrees. keep_off: cells no river touches (city pads, lakes'
    beds). Returns the rivers as drawn: x, z, water level, width."""
    from scipy.spatial import cKDTree
    nz, nx = y.shape
    out, bed = [], np.zeros(y.shape, bool)
    laid = []
    for ln in sorted(lines, key=lambda l: -l[-1, 2]):       # the big ones first: a feeder ends at its receiver's level
        p = smooth_line(ln)
        seg = np.hypot(np.diff(p[:, 0]), np.diff(p[:, 1])) * cell
        s = np.concatenate([[0], np.cumsum(seg)])
        if s[-1] < 40:
            continue
        t = np.linspace(0, s[-1], max(int(s[-1] / (0.75 * cell)), 8))
        q = np.stack([np.interp(t, s, p[:, k]) for k in range(3)], 1)
        w = river_width(q[:, 2])
        into = None                                         # the level it falls to: a bigger river's
        if laid:                                            # where their channels first touch it turns into that river
            P = np.concatenate(laid)                        # x cell, z cell, level, half width, which river
            dd, m = cKDTree(P[:, :2]).query(q[:, :2])
            hit = np.flatnonzero(dd * cell < P[m, 3] + w / 2 + 2.0)
            if len(hit):
                e = int(hit[0])
                if e < 8:
                    continue
                g = m[e] + 3 if m[e] + 3 < len(P) and P[m[e] + 3, 4] == P[m[e], 4] else m[e]      # a little way down it
                a, b = q[e], P[g]
                k = max(2, int(math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / 0.75)))
                u = np.linspace(0, 1, k + 1)[1:, None]
                q = np.concatenate([q[:e + 1], np.concatenate([a[:2] + (b[:2] - a[:2]) * u, np.full((k, 1), a[2])], 1)])
                into = float(b[2])
                t = np.concatenate([[0], np.cumsum(np.hypot(np.diff(q[:, 0]), np.diff(q[:, 1])) * cell)])
                w = river_width(q[:, 2])
        j = np.clip(np.rint(q[:, 1]).astype(int), 1, nz - 2)
        i = np.clip(np.rint(q[:, 0]).astype(int), 1, nx - 2)
        ground = np.min([y[j + a, i + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], axis=0)
        level = np.minimum.accumulate(ground - 0.25)
        level = np.maximum(_running_mean(level, 9), SEA_Y - 0.05)
        if into is not None:                                # down to it in rapids, its last metre just under that water
            level = np.maximum(np.minimum(level, into - 0.06 + 0.30 * np.maximum(t[-1] - 6.0 - t, 0)), into - 0.06)
        level = np.minimum.accumulate(level)
        laid.append(np.stack([q[:, 0], q[:, 1], level, w / 2, np.full(len(q), float(len(laid)))], 1))
        depth = 0.7 + 0.07 * w
        tree = cKDTree(q[:, :2])
        reach = int(math.ceil((w.max() / 2 + 40.0) / cell))
        near = np.zeros(y.shape, bool)
        for a, b in {(int(a) // 4, int(b) // 4) for a, b in zip(j, i)}:
            near[max(a * 4 - reach, 0):a * 4 + reach + 4, max(b * 4 - reach, 0):b * 4 + reach + 4] = True
        near &= ~keep_off & ~bed & (sea_d > -20)
        jj, ii = np.nonzero(near)
        d, k = tree.query(np.stack([ii, jj], 1), workers=1)
        d = d * cell
        half, lv, dp = w[k] / 2, level[k], depth[k]
        v = y[jj, ii]
        inside = d <= half + 0.35 * cell
        cut = np.where(inside, lv - dp * np.clip(1.25 - d / (half + 0.35 * cell), 0.45, 1.0),
                       lv + 0.35 + 0.62 * (d - half - 0.35 * cell))
        new = np.where(inside & (sea_d[jj, ii] > 0), cut, np.minimum(v, cut))
        lip = (~inside) & (d <= half + RIVER_SIDE + 0.9 * cell) & (sea_d[jj, ii] > 0)
        y[jj, ii] = np.where(lip, np.maximum(new, lv + 0.3), new)
        bed[jj[inside], ii[inside]] = True
        shown = ~keep_off[j, i] & (sea_d[j, i] > -8)
        for a, b in _runs(shown):                             # not drawn through a city, a lake or the open sea
            if b - a >= 3:
                out.append({"x": x0 + q[a:b, 0] * cell, "z": z0 + q[a:b, 1] * cell, "y": level[a:b], "w": w[a:b],
                            "km2": float(q[b - 1, 2]), "cut": float((ground - level)[a:b].max())})
    return out, bed


def river_sides(field, rivers):
    """How far each river's sheet of water reaches to its left and right at every point: just into the bank, where the
    ground first stands over the water; only as far as the bed where a lower channel lies beside it."""
    for r in rivers:
        x, z, y, w = (np.asarray(r[k], float) for k in ("x", "z", "y", "w"))
        t = np.stack([np.gradient(x), np.gradient(z)], 1)
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-6)[:, None]
        off = np.arange(0.0, w.max() / 2 + RIVER_SIDE + 0.25, 0.5)
        for name, sg in (("l", 1.0), ("r", -1.0)):          # left: water.gd's a = p - side, side = (-dir.z, dir.x)
            g = field.height(x[:, None] + sg * t[:, 1:] * off, z[:, None] - sg * t[:, :1] * off)
            up = (g > y[:, None] + 0.02) & (off[None] <= (w / 2 + RIVER_SIDE)[:, None])
            r[name] = np.where(up.any(1), off[up.argmax(1)] + 0.8, w / 2 + 0.5)
    return rivers


def _runs(on):
    """[start, end) of each run of True."""
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(on, np.int8), [0]])))
    return list(zip(e[::2].tolist(), e[1::2].tolist()))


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


class CityShape:
    """The ground a streamed city stands on: its plate, the bays and gaps in its outline closed. Called with the columns
    x and rows z of a grid it gives the metres from each point to that outline, negative inside; inf far off."""

    def __init__(self, a, close=CITY_CLOSE, px=1.0, reach=200.0):
        from scipy import ndimage as ndi
        p = a["plate"]
        if "f" in p:                                        # the outline Godot builds (plate_trim.Plate), scan units
            k = float(a["tile_scale"]) / 0.1
            f = np.asarray(p["f"], float).reshape(int(p["nz"]), int(p["nx"]))
            c = np.array(p["cell"], float) * k
            o = np.array(a["anchor"], float) + (-0.5 * np.array(p["ground"], float) * k - np.array(p["m"], float) * c)
        else:                                               # the give-way grid: metres to the plate at cells' centres
            g = p["give_way"]
            f = 1e-3 - np.asarray(g["values"], float).reshape(int(g["nz"]), int(g["nx"]))
            c = np.array([g["cell"], g["cell"]], float)
            o = np.array(g["origin"], float) + 0.5 * c
        size = c * [f.shape[1] - 1, f.shape[0] - 1]
        self.px, self.o = px, np.floor(o - reach)
        n = np.ceil((o + size + reach - self.o) / px).astype(int) + 1
        x, z = self.o[0] + px * np.arange(n[0]), self.o[1] + px * np.arange(n[1])
        zz, xx = np.meshgrid((z - o[1]) / c[1], (x - o[0]) / c[0], indexing="ij")
        on = ndi.map_coordinates(f, [zz, xx], order=1, mode="constant", cval=-1.0) >= 0
        self.plate = on
        wide = ndi.distance_transform_edt(~on) * px <= close
        shut = ndi.binary_fill_holes(ndi.distance_transform_edt(wide) * px > close + 0.5 * px) | on
        self.d = ndi.distance_transform_edt(~shut) * px - ndi.distance_transform_edt(shut) * px
        self.d -= np.sign(self.d) * 0.5 * px
        self.reach = reach

    def __call__(self, x, z):
        from scipy import ndimage as ndi
        zz, xx = np.meshgrid((np.asarray(z) - self.o[1]) / self.px, (np.asarray(x) - self.o[0]) / self.px, indexing="ij")
        return ndi.map_coordinates(self.d, [zz, xx], order=1, mode="constant", cval=np.inf)


def city_shapes(anchors) -> dict:
    return {n: CityShape(a) for n, a in (anchors or {"tiles": {}})["tiles"].items()}


def city_distance(shapes, x, z):
    """Metres from each point of the grid x by z to the nearest city's outline, negative inside; inf far from all."""
    out = np.full((len(z), len(x)), np.inf)
    x, z = np.asarray(x, float), np.asarray(z, float)
    for s in shapes.values():
        hi = s.o + s.px * (np.array(s.d.shape[::-1]) - 1)
        i, j = np.flatnonzero((x >= s.o[0]) & (x <= hi[0])), np.flatnonzero((z >= s.o[1]) & (z <= hi[1]))
        if len(i) and len(j):
            w = np.ix_(j, i)
            out[w] = np.minimum(out[w], s(x[i], z[j]))
    return out


def city_pads(y, shapes, land, cell, x0, z0):
    """Each streamed city's ground: level under it and PAD_MARGIN round it, banked into the land and the sea. Returns
    where the city now stands (its plate's top), the cells of the pads and how far every cell is from a city."""
    nz, nx = y.shape
    out, on = {}, np.zeros(y.shape, bool)
    near = np.full(y.shape, np.inf)
    for name, s in shapes.items():
        hi = s.o + s.px * (np.array(s.d.shape[::-1]) - 1)
        i0, i1 = max(int(math.ceil((s.o[0] - x0) / cell)), 0), min(int((hi[0] - x0) / cell) + 1, nx)
        j0, j1 = max(int(math.ceil((s.o[1] - z0) / cell)), 0), min(int((hi[1] - z0) / cell) + 1, nz)
        d = s(x0 + cell * np.arange(i0, i1), z0 + cell * np.arange(j0, j1))
        v, l = y[j0:j1, i0:i1], land[j0:j1, i0:i1]
        under = (d <= 0) & l
        top = max(float(np.median(v[under])) if under.any() else SEA_Y, SEA_Y + CITY_OVER.get(name, 2.0))
        y[j0:j1, i0:i1] = np.where(np.isfinite(d), valley(v, top - PAD_UNDER, np.clip(d, 0, 1e4), PAD_MARGIN, PAD_BANK,
                                                         cell), v)
        on[j0:j1, i0:i1] |= d <= PAD_MARGIN
        near[j0:j1, i0:i1] = np.minimum(near[j0:j1, i0:i1], d)
        out[name] = {"top": round(top, 3), "land_under": round(float(under.sum() / max((d <= 0).sum(), 1)), 4)}
    return out, on, near


def ease_faces(y, cell, limit=STEEPEST_FACE, passes=120):
    """No triangle steeper than `limit` degrees: a steeper one is flattened towards its lowest corner. Two neighbours of a
    point can each be within ease()'s limit and their triangle still be up to 52 degrees: a ledge nobody can climb."""
    y = np.array(y, np.float32)
    t = math.tan(math.radians(limit)) * cell
    a, b, c, d = (slice(None, -1), slice(None, -1)), (slice(None, -1), slice(1, None)), (slice(1, None), slice(None, -1)), (slice(1, None), slice(1, None))
    for done in range(1, passes + 1):
        cut = y.copy()
        for p, q, r in ((a, b, c), (d, c, b)):               # the corner with the right angle, then the other two
            s = np.hypot(y[q] - y[p], y[r] - y[p])
            on = s > t
            if not on.any():
                continue
            lo = np.minimum(np.minimum(y[p], y[q]), y[r])[on]
            f = (t * 0.999 / s[on]).astype(np.float32)
            for k in (p, q, r):
                v = cut[k]                                   # a view: written through
                v[on] = np.minimum(v[on], lo + (y[k][on] - lo) * f)
        if (cut == y).all():
            break
        y = cut
    return y, done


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
    # a steep bank: green in the forest, bare clay in the wet hills, rock in the dry south and along the sea cliffs
    bank = (steep >= 0.72) & ~np.isin(s, (FOREST, SAND, MUD))
    s[bank] = np.where(dry[bank] > 0.4, ROCK, DIRT)
    s[(steep >= 0.80) & (speckle > 2.3)] = ROCK            # and an outcrop here and there anywhere
    s[(d > -2) & (d < 26) & (steep >= 0.7)] = ROCK
    s[lakes_bed] = MUD
    s[river_bed] = RIVERBED
    s[pads] = URBAN
    s[(d <= -2) & ~pads] = SEABED
    return s


def ripple(shape, cell, seed=20261223):
    """A soft unevenness, about 0.2 m over 12-50 m, so level land is not a table."""
    return sum(a * noise(shape, w / cell / 2.4, seed + k) for k, (w, a) in enumerate(((12.0, 0.10), (26.0, 0.14),
                                                                                    (50.0, 0.16))))


def compose(H, cover, island=None, anchors=None, cell=CELL, x0=X0, z0=Z0, lon=None, lat=None, min_km2=RIVER_KM2,
            roads=None, log=lambda *a: None):
    """The whole ground from elevations and cover: a dict with h, surface, dry, rivers, lakes, towns, cities, d. roads:
    the road lines of island_roads.lines(), laid into the ground last (then also net, the roads as they lie, and road:
    metres from every point to a pavement's edge)."""
    island = island or {}
    land, sea, lakes = split_water(cover, H)
    d = coast_distance(sea, cell)
    y = raise_land(H, land | (lakes > 0), cell, lakes=lakes)
    y = np.where(sea, SEA_Y, y).astype(np.float32)
    if lon is None:
        lon, lat = np.full(H.shape[1], -66.45), np.full(H.shape[0], 18.4)
    wander = 0.7 * noise(H.shape, 40.0 / cell * 4, 7) + 0.3 * noise(H.shape, 24.0 / cell, 8)
    dry = dryness(H, lon, lat, wander)
    cover = calm_cover(cover, ~land)
    calm = np.where(sea | (lakes > 0), 0, _step(10, 40, d)) * np.where(cover == 50, 0.4, 1.0)
    y += ripple(H.shape, cell) * calm
    log("heights")
    lake_list, lake_id = set_lakes(y, lakes, cell, H)
    lake_bed = lake_id > 0
    log("lakes", len(lake_list))
    town_list = towns_level(y, [c for c in island.get("cities", [])], land, d, cell, x0, z0)
    log("towns", sum(t["levelled"] for t in town_list), "levelled of", len(town_list))
    wet = land | (lakes > 0)
    # on flat land the elevation says nothing about where a river winds: let it wander there, 1.5 m of real height
    shape, order, par, acc = flow(np.where(wet, H + 1.5 * noise(H.shape, 24.0 / cell, 9), 0), wet)
    lines = river_lines(shape, order, par, acc, 2, cell, min_km2)
    log("river lines", len(lines))
    shapes = city_shapes(anchors)
    pad_near = city_distance(shapes, x0 + cell * np.arange(H.shape[1]), z0 + cell * np.arange(H.shape[0])) < PAD_MARGIN + 6
    # the beach and the cities' pads before the rivers: a river falls with the beach it ends on, and a pad's bank does not
    # cut through a river's
    y = shore(y, d, land).astype(np.float32)
    cities, pads, near = ({}, np.zeros(H.shape, bool), None)
    if anchors:
        cities, pads, near = city_pads(y, shapes, land, cell, x0, z0)
    rivers, river_bed = cut_rivers(y, lines, pad_near | lake_bed, d, cell, x0, z0)
    log("rivers", len(rivers))
    lake_list = lake_surfaces(lake_list, lake_id, pads)
    lake_bed = lake_id > 0
    y, passes = ease(y, cell)
    net = None
    if roads is not None:
        import island_roads
        net = island_roads.lay(roads, y, cell, x0, z0, d=d, rivers=rivers, river_bed=river_bed, lakes=lake_list, lake_id=lake_id,
                               shapes=shapes, cities=cities, log=log)
        y, more = ease(y, cell)
        passes += more
    y, faces = ease_faces(y, cell)
    log("eased in", passes, "and", faces, "passes")
    if net is not None:
        log("ground cut from under the roads in", island_roads.clear(y, net, cell, x0, z0), "passes")
        island_roads.settle(net, HeightField(y, x0, z0, cell), log=log)
    river_sides(HeightField(y, x0, z0, cell), rivers)
    s = surfaces(y, cover, land, d, lake_bed, river_bed & (d > 0), pads, dry, cell, sea, noise(H.shape, 1.2, 11))
    return {"h": y, "surface": s, "dry": dry, "d": d, "rivers": rivers, "lakes": lake_list, "towns": town_list,
            "cities": cities, "land": (y > SEA_Y), "was_land": land, "cover": cover, "lake_bed": lake_bed, "river_bed": river_bed, "pads": pads,
            **({"net": net, "road": island_roads.paint(net, y.shape, cell, x0, z0),
                "roadside": island_roads.paint(net, y.shape, cell, x0, z0, bridges=True)} if net is not None else {})}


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


def waves(h, sea_y=SEA_Y, cell=CELL, step=4, channel=70.0, reach=150.0):
    """Where the sea's waves reach, one byte per step x step cells: 0 in a lagoon or up a channel, 255 on an open coast.
    The open sea is the water a disc of `channel` metres can roll through from the map's edge; a coast is open when a
    good part of the water within `reach` belongs to it (a straight shore has half)."""
    from scipy import ndimage as nd
    s = cell * step
    n = int(math.ceil(channel / s)) + 2
    wet = np.pad(h[::step, ::step] < sea_y, n, mode="edge")
    core, _ = nd.label(nd.distance_transform_edt(wet) * s > channel)
    rim = np.concatenate([core[0], core[-1], core[:, 0], core[:, -1]])
    core = np.isin(core, np.unique(rim[rim > 0]))
    sea = (wet & (nd.distance_transform_edt(~core) * s <= channel + s))[n:-n, n:-n] if core.any() else np.zeros(h[::step, ::step].shape, bool)
    r = int(round(reach / s))
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    k = (x * x + y * y <= r * r).astype(np.float32)
    from scipy.signal import fftconvolve
    share = fftconvolve(np.pad(sea.astype(np.float32), r, mode="edge"), k / k.sum(), mode="valid")
    return np.rint(255 * np.clip((share - 0.22) / 0.16, 0, 1)).astype(np.uint8)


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
    patch_bounds(h).astype("<f4").tofile(out / "bounds.f32")
    np.rint(res["dry"] * 255).astype(np.uint8).tofile(out / "dry.u8")
    np.asarray(res["pads"], np.uint8).tofile(out / "keep.u8")            # where nothing may grow: 1 a city's pad
    if res.get("roadside") is not None:                                 # nor beside a road: metres past its pavement x 16 + 128
        np.rint(np.clip(res["roadside"] * 16 + 128, 0, 255)).astype(np.uint8).tofile(out / "roadside.u8")
    else:
        (out / "roadside.u8").unlink(missing_ok=True)
    wv = waves(h, SEA_Y, meta["cell"])
    wv.tofile(out / "waves.u8")
    if res.get("tint") is not None:
        res["tint"].tofile(out / "tint.rgb8")
    water = {"lakes": res["lakes"], "rivers": [{**{k: np.round(r[k], 2).tolist() for k in ("x", "z", "y", "w", "l", "r")},
                                                "km2": round(r["km2"], 1)} for r in res["rivers"]]}
    (out / "water.json").write_text(json.dumps(water, separators=(",", ":")))
    m = {"format": "edon-island-terrain/1", **meta, "nx": int(h.shape[1]), "nz": int(h.shape[0]), "sea_y": SEA_Y,
         "waves": [int(wv.shape[1]), int(wv.shape[0])], "surfaces": SURFACES, "cities": res["cities"], "towns": res["towns"], "credits": CREDITS,
         "files": {f: sha(out / f) for f in ("height.f32", "surface.u8", "normal.rg8", "bounds.f32", "dry.u8", "tint.rgb8", "waves.u8", "water.json")
                   if (out / f).is_file()}}
    (out / "terrain.json").write_text(json.dumps(m, indent=1))
    return m


def build(src, out, island_json, anchors_json=None, photo=None, log=print, roads=None):
    lon, lat = lonlat_grid()
    H, cover = read_dem(src), read_cover(src)
    log("read", "highest", round(float(H.max()), 1), "m")
    island = json.loads(Path(island_json).read_text())
    anchors = json.loads(Path(anchors_json).read_text()) if anchors_json else None
    lines = dict(np.load(roads)) if roads else None
    res = compose(H, cover, island, anchors, lon=lon, lat=lat, roads=lines, log=log)
    own = res["was_land"] & (res["d"] > 6) & ~res["pads"]
    res["tint"] = tint(photo, lon, lat, own, res["surface"]) if photo else None
    f = HeightField(res["h"])
    sj = next((c for c in island.get("cities", []) if c.get("real") == "Caguas"), {"pos": [0.0, 0.0]})
    stats = reach(f, sj["pos"])
    stats["highest"] = round(float(f.h.max()), 2)
    stats["surface_share"] = {SURFACES[k]: round(float((res["surface"][res["land"]] == k).mean()), 4) for k in range(12)}
    src_f = {p.name: sha(p) for p in sorted(Path(src).glob("*.tif"))}
    Path(out).mkdir(parents=True, exist_ok=True)
    for old in Path(out).glob("isla_road*"):               # a road of another ground would float over this one
        if "tiles" not in old.name:
            old.unlink()
    if "net" in res:
        import island_road_mesh
        stats["roads"] = {k: v for k, v in island_road_mesh.write(res["net"], f, res["road"], out, log).items() if k != "hulls"}
    return save(res, out, {"x0": X0, "z0": Z0, "cell": CELL, "scale": SCALE, "broad": BROAD, "detail": DETAIL,
                           "inputs_sha256": {**src_f, "island": sha(island_json),
                                             **({"anchors": sha(anchors_json)} if anchors_json else {}),
                                             **({"roads": sha(roads)} if roads else {}),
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
    p.add_argument("--roads", help="island_roads.py lines' roads.npz: the roads laid into the ground")
    p = sub.add_parser("report")
    p.add_argument("out")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        for n, r in fetch(a.dir).items():
            print(n, r["bytes"], r["sha256"][:16])
        return 0
    if a.cmd == "build":
        m = build(a.dir, a.out, a.island, a.anchors, a.photo, roads=a.roads)
    else:
        m = json.loads((Path(a.out) / "terrain.json").read_text())
    print(json.dumps({"stats": m["stats"], "cities": m["cities"],
                      "towns_levelled": sum(t["levelled"] for t in m["towns"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
