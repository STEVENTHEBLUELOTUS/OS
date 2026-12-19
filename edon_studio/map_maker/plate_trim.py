"""V9.10.1 trimmed base plates: each scan tile's ground cut to its buildings (Steven, 12-16: "Base plates: trim them to
the buildings"; quarter scale kept). numpy only; the round-5 files are read, never changed.

Round 5 lays a tile on its NAIP ground quad (gw x gh) over a water or grass slab (gw + 62 S by gh + 58 S): on the island
the slab shows as a rectangle of water or grass around the city. The trimmed plate is the ground within `dilate` scan
units (10 m each) of a building, with the holes it encloses (plazas, courtyards, parks inside the city) filled:

- f(p) = dilate - distance(p, buildings) at the samples of a grid aligned with the NAIP quad (cells of about `cell`
  scan units, each wholly inside or wholly outside the quad), clamped below at -2 cells (no crossing moves: the
  distance is 1-Lipschitz, so along a cell edge it changes by at most one cell);
- holes: samples with f < 0 that are not 4-connected to the grid's border get f = +cell;
- the plate = marching squares on f: per cell the convex polygon of its inside corners (f >= 0) and its edge
  crossings (linear in f along each edge; a saddle cell joins its two inside corners), walked c0 (i, j), c1 (i+1, j),
  c2 (i+1, j+1), c3 (i, j+1). Neighbouring cells share their edge points, so the plate has no cracks; its boundary is
  the crossing-to-crossing edges.
Godot builds the same polygons from the same f grid (scan_tile_node.gd); the stream test compares its triangle count,
area and boundary length with the numbers written here.

dist_grid() gives, for the island's give-way, the distance from each world cell to the plate less half the cell's
diagonal: a lower bound for every point of the cell, so the island is lowered at least as far as the exact rule needs.
V9.10.2 (Steven 12-19: Viejo San Juan kept 48 of 240 trees and 71% of its road segments): with `street` (the street
life round 5's scan_tile() builds, dumped from Godot by world.gd --street-dump) the plate also holds every road
segment, tree, car and lamp: f is the larger of the building field and STREET_MARGIN less the distance to each
item's x-z hull, then every street vertex the plate polygons still miss gets the four corners of its cell raised to
the smallest kept value (a cell whose corners are all inside is a whole square, so the vertex is on the plate), and
the holes are filled again. Every vertex Godot tests in trim_to_plate() is tested here the same way first. Without
`street` the plate is V9.10.1's, value for value.
Data: (c) OpenStreetMap contributors (ODbL); USGS NAIP (public domain).
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from pathlib import Path

import numpy as np

CELL = 1.0           # scan units (10 m) per grid cell, before aligning with the NAIP quad
DILATE = 3.0         # scan units: the plate reaches 30 m past every building
DIST_CELL = 10.0     # world units per cell of the give-way distance grid
DIST_MARGIN = 500.0  # world units of distance grid around the plate (give-way band + feather must fit inside)
F_DIGITS = 4
STREET_MARGIN = 0.5  # scan units (5 m) of plate around each street item's hull (V9.10.2)
STREET_KINDS = ("roads", "trees", "cars", "lamps")


class StreetDumpRefused(ValueError):
    pass


def hull(pts: np.ndarray) -> list:
    """Convex hull (monotone chain) of x-z points, counter-clockwise; fewer than 3 distinct points come back as-is."""
    q = sorted(set(map(tuple, np.asarray(pts, np.float64).tolist())))
    if len(q) < 3:
        return [list(v) for v in q]

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for v in q:
        while len(lo) >= 2 and turn(lo[-2], lo[-1], v) <= 0:
            lo.pop()
        lo.append(v)
    for v in reversed(q):
        while len(hi) >= 2 and turn(hi[-2], hi[-1], v) <= 0:
            hi.pop()
        hi.append(v)
    return [list(v) for v in lo[:-1] + hi[:-1]]


def load_street(dump_dir, tile: str, tile_scale: float) -> dict:
    """One tile's street life from world.gd --street-dump: {"polys": item hulls, "points": every vertex (k, 2),
    "items": {kind: n}, "sha256": {file: digest}}, in scan units (the dump holds Godot's 32-bit local positions;
    divided by the tile scale in 64 bits, as trim_to_plate() does)."""
    d = Path(dump_dir)
    try:
        meta = json.loads((d / "street_dump.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise StreetDumpRefused(f"no readable street_dump.json in {d}: {e}")
    if meta.get("format") != "edon-street-dump/1" or tile not in meta.get("tiles", {}):
        raise StreetDumpRefused(f"street dump has no tile {tile} (format {meta.get('format')})")
    t = meta["tiles"][tile]
    if float(t.get("tile_scale", -1)) != float(tile_scale):
        raise StreetDumpRefused(f"street dump tile scale {t.get('tile_scale')} is not {tile_scale}")
    polys, points, items, digests, per_kind = [], [], {}, {}, {}
    for kind in STREET_KINDS:
        r = t["street"].get(kind)
        if r is None:
            raise StreetDumpRefused(f"street dump of {tile} has no {kind}")
        b = (d / r["file"]).read_bytes()
        if hashlib.sha256(b).hexdigest() != r["sha256"]:
            raise StreetDumpRefused(f"{r['file']} does not match the dump's SHA-256")
        xz = np.frombuffer(b, "<f4").astype(np.float64).reshape(-1, 2) / float(tile_scale)
        per = int(r["per_item"])
        if len(xz) != int(r["vertices"]) or per <= 0 or len(xz) % per or len(xz) // per != int(r["items"]):
            raise StreetDumpRefused(f"{r['file']}: {len(xz)} vertices are not {r['items']} items of {per}")
        for i in range(len(xz) // per):
            polys.append(hull(xz[i * per:(i + 1) * per]))
        points.append(xz)
        items[kind] = int(r["items"])
        digests[r["file"]] = r["sha256"]
        per_kind[kind] = xz.reshape(-1, per, 2)
    return {"polys": polys, "points": np.concatenate(points) if points else np.zeros((0, 2)), "items": items,
            "sha256": digests, "scan_tile_sha256": meta.get("scan_tile_sha256"), "godot": meta.get("godot"),
            "xz": per_kind}


def street_subset(street: dict, keep: dict) -> dict:
    """The street life with only the items keep[kind] (a bool per item, in the dump's order) marks; the other fields are
    kept. Item i of a kind is street["xz"][kind][i]; polys and points follow the kinds in STREET_KINDS order."""
    polys, points, items, xz = [], [], {}, {}
    k = 0
    for kind in STREET_KINDS:
        arr = street["xz"].get(kind, np.zeros((0, 1, 2)))
        m = np.asarray(keep.get(kind, np.ones(len(arr), bool)), bool)
        if len(m) != len(arr):
            raise ValueError(f"{kind}: {len(m)} keep flags for {len(arr)} items")
        polys += [street["polys"][k + i] for i in np.flatnonzero(m)]
        k += len(arr)
        xz[kind] = arr[m]
        points.append(arr[m].reshape(-1, 2))
        items[kind] = int(m.sum())
    if k != len(street["polys"]):
        raise ValueError(f"{len(street['polys'])} hulls for {k} items")
    return {**street, "polys": polys, "points": np.concatenate(points) if points else np.zeros((0, 2)),
            "items": items, "xz": xz}


def grid_axes(ground: float, extent_lo: float, extent_hi: float, cell: float, dilate: float) -> tuple:
    """Sample positions along one axis: the NAIP quad [-g/2, g/2] in n whole cells, m more cells each side, enough
    to hold every building plus dilate plus two cells. Returns (samples, m, n)."""
    n = max(1, int(round(ground / cell)))
    c = ground / n
    reach = max(abs(extent_lo), abs(extent_hi), ground / 2) + dilate + 2 * c
    m = max(2, int(math.ceil((reach - ground / 2) / c)))
    return -ground / 2 + (np.arange(n + 2 * m + 1) - m) * c, m, n


def _seg_dist(px, pz, ax, az, bx, bz):
    """Distances from points (k,) to segments (m,): (k, m)."""
    dx, dz = bx - ax, bz - az
    ll = dx * dx + dz * dz
    t = ((px[:, None] - ax) * dx + (pz[:, None] - az) * dz) / np.where(ll > 0, ll, 1.0)
    t = np.clip(t, 0.0, 1.0)
    qx, qz = ax + t * dx - px[:, None], az + t * dz - pz[:, None]
    return np.sqrt(qx * qx + qz * qz)


def _inside_poly(px, pz, ax, az, bx, bz):
    """Even-odd rule for points (k,) against one closed polygon's edges (m,)."""
    cross = (az > pz[:, None]) != (bz > pz[:, None])
    with np.errstate(divide="ignore", invalid="ignore"):
        xi = ax + (pz[:, None] - az) * (bx - ax) / (bz - az)
    return (cross & (px[:, None] < xi)).sum(1) % 2 == 1


def building_distance(polys: list, xs: np.ndarray, zs: np.ndarray, clamp: float) -> np.ndarray:
    """(len(zs), len(xs)) distance from each sample to the nearest building (0 inside one), at most `clamp`."""
    d = np.full((len(zs), len(xs)), clamp, dtype=np.float64)
    for poly in polys:
        p = np.asarray(poly, dtype=np.float64)
        if p.ndim != 2 or len(p) < 2:
            continue
        ax, az = p[:, 0], p[:, 1]
        bx, bz = np.roll(ax, -1), np.roll(az, -1)
        i0, i1 = np.searchsorted(xs, [ax.min() - clamp, ax.max() + clamp])
        j0, j1 = np.searchsorted(zs, [az.min() - clamp, az.max() + clamp])
        if i0 >= i1 or j0 >= j1:
            continue
        gx, gz = np.meshgrid(xs[i0:i1], zs[j0:j1])
        px, pz = gx.ravel(), gz.ravel()
        dist = _seg_dist(px, pz, ax, az, bx, bz).min(1)
        if len(p) >= 3:
            dist[_inside_poly(px, pz, ax, az, bx, bz)] = 0.0
        sub = d[j0:j1, i0:i1]
        np.minimum(sub, dist.reshape(sub.shape), out=sub)
    return d


def fill_holes(f: np.ndarray, fill: float) -> int:
    """Samples with f < 0 not 4-connected to the border are set to +fill (in place). Returns how many."""
    nz, nx = f.shape
    out = f < 0
    seen = np.zeros_like(out)
    q = deque()
    for j in range(nz):
        for i in (0, nx - 1):
            if out[j, i] and not seen[j, i]:
                seen[j, i] = True
                q.append((j, i))
    for i in range(nx):
        for j in (0, nz - 1):
            if out[j, i] and not seen[j, i]:
                seen[j, i] = True
                q.append((j, i))
    while q:
        j, i = q.popleft()
        for jj, ii in ((j - 1, i), (j + 1, i), (j, i - 1), (j, i + 1)):
            if 0 <= jj < nz and 0 <= ii < nx and out[jj, ii] and not seen[jj, ii]:
                seen[jj, ii] = True
                q.append((jj, ii))
    holes = out & ~seen
    f[holes] = fill
    return int(holes.sum())


def cell_polygon(xs, zs, f, i: int, j: int) -> tuple:
    """(polygon [(x, z)], boundary segments [((x, z), (x, z))]) of cell (i, j): corners c0 (i, j), c1 (i+1, j),
    c2 (i+1, j+1), c3 (i, j+1); a corner is inside when f >= 0."""
    cx = (xs[i], xs[i + 1], xs[i + 1], xs[i])
    cz = (zs[j], zs[j], zs[j + 1], zs[j + 1])
    fv = (f[j, i], f[j, i + 1], f[j + 1, i + 1], f[j + 1, i])
    poly, kinds = [], []
    for k in range(4):
        a, b = k, (k + 1) % 4
        if fv[a] >= 0:
            poly.append((cx[a], cz[a]))
            kinds.append(False)
        if (fv[a] >= 0) != (fv[b] >= 0):
            t = fv[a] / (fv[a] - fv[b])
            poly.append((cx[a] + t * (cx[b] - cx[a]), cz[a] + t * (cz[b] - cz[a])))
            kinds.append(True)
    segs = [(poly[k], poly[(k + 1) % len(poly)]) for k in range(len(poly))
            if kinds[k] and kinds[(k + 1) % len(poly)]]
    return poly, segs


def _area(poly) -> float:
    s = 0.0
    for k in range(len(poly)):
        x0, z0 = poly[k]
        x1, z1 = poly[(k + 1) % len(poly)]
        s += x0 * z1 - x1 * z0
    return abs(s) / 2


def components(f: np.ndarray) -> int:
    """Plate pieces: inside samples (f >= 0), 8-connected (a saddle cell joins its diagonal inside corners)."""
    ins = f >= 0
    seen = np.zeros_like(ins)
    nz, nx = f.shape
    n = 0
    for j0 in range(nz):
        for i0 in range(nx):
            if ins[j0, i0] and not seen[j0, i0]:
                n += 1
                seen[j0, i0] = True
                q = deque([(j0, i0)])
                while q:
                    j, i = q.popleft()
                    for dj in (-1, 0, 1):
                        for di in (-1, 0, 1):
                            jj, ii = j + dj, i + di
                            if 0 <= jj < nz and 0 <= ii < nx and ins[jj, ii] and not seen[jj, ii]:
                                seen[jj, ii] = True
                                q.append((jj, ii))
    return n


class Plate:
    """One tile's trimmed plate in scan units around the tile centre (the frame of the scan JSON)."""

    def __init__(self, scan: dict, ground: tuple, dilate: float = DILATE, cell: float = CELL, street: dict | None = None,
                 street_margin: float = STREET_MARGIN):
        self.ground = (float(ground[0]), float(ground[1]))
        self.dilate, polys = float(dilate), [b["poly"] for b in scan["buildings"]]
        bx = [q[0] for p in polys for q in p] or [0.0]
        bz = [q[1] for p in polys for q in p] or [0.0]
        if street is not None and len(street["points"]):
            sp = np.asarray(street["points"], np.float64)
            bx, bz = bx + [float(sp[:, 0].min()), float(sp[:, 0].max())], bz + [float(sp[:, 1].min()), float(sp[:, 1].max())]
        self.xs, self.mx, self.nx_naip = grid_axes(self.ground[0], min(bx), max(bx), cell, self.dilate)
        self.zs, self.mz, self.nz_naip = grid_axes(self.ground[1], min(bz), max(bz), cell, self.dilate)
        self.cx, self.cz = float(self.xs[1] - self.xs[0]), float(self.zs[1] - self.zs[0])
        clamp = self.dilate + 2 * max(self.cx, self.cz)
        f = self.dilate - building_distance(polys, self.xs, self.zs, clamp)
        self.street = None
        if street is not None:
            if not 0 < float(street_margin) <= self.dilate:
                raise ValueError(f"street margin {street_margin} must be in (0, dilate {self.dilate}]")
            fs = float(street_margin) - building_distance(street["polys"], self.xs, self.zs, clamp)
            np.maximum(f, fs, out=f)
        f[f == 0] = 1e-6                                    # no crossing exactly on a corner
        self.holes_filled = fill_holes(f, max(self.cx, self.cz))
        self.f = np.round(f, F_DIGITS)
        self.f[self.f == 0] = 10.0 ** -F_DIGITS
        self._cells = None
        if street is not None:
            self._cover(street, float(street_margin))

    def _cover(self, street: dict, margin: float) -> None:
        """Raise the corners of every cell holding a street vertex the plate misses (exact test, as Godot's)."""
        pts = np.asarray(street["points"], np.float64).reshape(-1, 2)
        lo = 10.0 ** -F_DIGITS
        miss = np.flatnonzero(~self.inside(pts[:, 0], pts[:, 1])) if len(pts) else np.zeros(0, np.int64)
        raised = set()
        for k in miss:
            i = int(math.floor((pts[k, 0] - self.xs[0]) / self.cx))
            j = int(math.floor((pts[k, 1] - self.zs[0]) / self.cz))
            if not (0 <= i < len(self.xs) - 1 and 0 <= j < len(self.zs) - 1):
                raise ValueError(f"street vertex {pts[k].tolist()} is off the plate grid")
            for jj in (j, j + 1):
                for ii in (i, i + 1):
                    if self.f[jj, ii] < 0:
                        self.f[jj, ii] = lo
                        raised.add((jj, ii))
        refill = fill_holes(self.f, max(self.cx, self.cz)) if raised else 0
        self.f = np.round(self.f, F_DIGITS)
        self.f[self.f == 0] = lo
        self._cells = None
        left = int((~self.inside(pts[:, 0], pts[:, 1])).sum()) if len(pts) else 0
        self.street = {"margin": margin, "items": dict(street["items"]), "points": int(len(pts)),
                       "points_missed_by_the_field": int(len(miss)), "corners_raised": len(raised),
                       "holes_filled_after_raise": int(refill), "points_off_plate": left}
        if left:
            raise ValueError(f"{left} street vertices are still off the plate after the raise")

    def naip_cell(self, i: int, j: int) -> bool:
        return self.mx <= i < self.mx + self.nx_naip and self.mz <= j < self.mz + self.nz_naip

    def cells(self) -> list:
        """[(i, j, polygon, boundary segments)] for every cell with some plate in it."""
        if self._cells is None:
            out = []
            f, ins = self.f, self.f >= 0
            any_in = ins[:-1, :-1] | ins[1:, :-1] | ins[:-1, 1:] | ins[1:, 1:]
            for j, i in zip(*np.nonzero(any_in)):
                poly, segs = cell_polygon(self.xs, self.zs, f, int(i), int(j))
                out.append((int(i), int(j), poly, segs))
            self._cells = out
        return self._cells

    def segments(self) -> np.ndarray:
        s = [seg for _, _, _, segs in self.cells() for seg in segs]
        return np.array(s, dtype=np.float64).reshape(-1, 2, 2)

    def inside(self, x: np.ndarray, z: np.ndarray) -> np.ndarray:
        """Exact test against the plate polygons for scan-unit points."""
        x, z = np.atleast_1d(np.asarray(x, np.float64)), np.atleast_1d(np.asarray(z, np.float64))
        i = np.floor((x - self.xs[0]) / self.cx).astype(np.int64)
        j = np.floor((z - self.zs[0]) / self.cz).astype(np.int64)
        ok = (i >= 0) & (i < len(self.xs) - 1) & (j >= 0) & (j < len(self.zs) - 1)
        out = np.zeros(len(x), dtype=bool)
        for k in np.flatnonzero(ok):
            poly, _ = cell_polygon(self.xs, self.zs, self.f, int(i[k]), int(j[k]))
            out[k] = _in_convex(poly, x[k], z[k])
        return out

    def stats(self) -> dict:
        tris = area = naip_area = length = 0.0
        full = 0
        for i, j, poly, segs in self.cells():
            a = _area(poly)
            area += a
            naip_area += a if self.naip_cell(i, j) else 0.0
            tris += len(poly) - 2
            full += len(poly) == 4 and not segs
            length += sum(math.dist(p, q) for p, q in segs)
        return {"cells_with_plate": len(self.cells()), "full_cells": full, "triangles_fan": int(tris),
                "area": area, "area_in_naip": naip_area, "boundary_length": length,
                "pieces": components(self.f), "holes_filled_samples": self.holes_filled}


def _in_convex(poly, x: float, z: float) -> bool:
    if len(poly) < 3:
        return False
    sign = 0
    for k in range(len(poly)):
        x0, z0 = poly[k]
        x1, z1 = poly[(k + 1) % len(poly)]
        c = (x1 - x0) * (z - z0) - (z1 - z0) * (x - x0)
        if abs(c) < 1e-12:
            continue
        s = 1 if c > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


def dist_grid(plate: Plate, to_world, to_scan, world_cell: float = DIST_CELL, margin: float = DIST_MARGIN) -> dict:
    """Give-way grid in world units: origin (x0, z0) of cell (0, 0), cell size, nx, nz and per cell (row-major, z then
    x) max(0, distance from its centre to the plate - half its diagonal). to_world / to_scan map (x, z) arrays between
    the scan frame and the world."""
    seg = plate.segments()
    wa = np.stack(to_world(seg[:, 0, 0], seg[:, 0, 1]), 1)
    wb = np.stack(to_world(seg[:, 1, 0], seg[:, 1, 1]), 1)
    lo = np.minimum(wa, wb).min(0) - margin
    hi = np.maximum(wa, wb).max(0) + margin
    nx, nz = int(math.ceil((hi[0] - lo[0]) / world_cell)), int(math.ceil((hi[1] - lo[1]) / world_cell))
    cxs = lo[0] + (np.arange(nx) + 0.5) * world_cell
    czs = lo[1] + (np.arange(nz) + 0.5) * world_cell
    gx, gz = np.meshgrid(cxs, czs)
    px, pz = gx.ravel(), gz.ravel()
    d = np.empty(len(px))
    for k in range(0, len(px), 1500):
        d[k:k + 1500] = _seg_dist(px[k:k + 1500], pz[k:k + 1500], wa[:, 0], wa[:, 1], wb[:, 0], wb[:, 1]).min(1)
    sx, sz = to_scan(px, pz)
    d[plate.inside(sx, sz)] = 0.0
    half = world_cell * math.sqrt(2) / 2
    vals = np.floor(np.maximum(0.0, d - half) * 100) / 100          # rounded down: still a lower bound
    return {"origin": [round(float(lo[0]), 4), round(float(lo[1]), 4)], "cell": world_cell, "nx": nx, "nz": nz,
            "margin": margin, "values": [float(v) for v in vals]}


def grid_lookup(grid: dict, x, z) -> np.ndarray:
    """The give-way distance at world (x, z) as Godot reads it: the cell floor((x - x0) / cell); +inf outside."""
    x, z = np.atleast_1d(np.asarray(x, np.float64)), np.atleast_1d(np.asarray(z, np.float64))
    i = np.floor((x - grid["origin"][0]) / grid["cell"]).astype(np.int64)
    j = np.floor((z - grid["origin"][1]) / grid["cell"]).astype(np.int64)
    ok = (i >= 0) & (i < grid["nx"]) & (j >= 0) & (j < grid["nz"])
    v = np.asarray(grid["values"], np.float64)
    out = np.full(len(x), np.inf)
    out[ok] = v[j[ok] * grid["nx"] + i[ok]]
    return out


def grid_rect_min(grid: dict, x0: float, z0: float, x1: float, z1: float) -> float:
    """Smallest give-way distance over the cells a world rectangle covers (+inf if it misses the grid)."""
    c, ox, oz = grid["cell"], grid["origin"][0], grid["origin"][1]
    i0, i1 = max(0, int(math.floor((x0 - ox) / c))), min(grid["nx"] - 1, int(math.floor((x1 - ox) / c)))
    j0, j1 = max(0, int(math.floor((z0 - oz) / c))), min(grid["nz"] - 1, int(math.floor((z1 - oz) / c)))
    if i0 > i1 or j0 > j1:
        return math.inf
    v = np.asarray(grid["values"], np.float64).reshape(grid["nz"], grid["nx"])
    return float(v[j0:j1 + 1, i0:i1 + 1].min())
