#!/usr/bin/env python3
"""The second opinion on a baked city (V9.14, island loop 4): isla_casas_<tile>.json, _plan.json and .bin against the file
format and the criteria frozen in docs/evidence/island_l4/CRITERIA.md (A2 to A9), measured from the bytes, not from what
the bake says of itself. Written without reading the generator.

  island_casas_check.py DIR TILE --scan SCAN.json [--tiles DIR/isla_casas_tiles.json] [--block X0,Z0,X1,Z1 (world metres)]
                        [--anchors ANCHORS.json] [--json OUT] [--ref v2]

Ten checks, each with its numbers and the first 20 offenders of every kind (building number, world position):
  format      sizes, offsets, SHA-256, indices, finite numbers, UV2 decodes to a known layer, paint and light
  triangles   none without area; normal, winding and outside agree; no duplicates; no flicker; no piece open to the view
  plan        every scan building once, in order, within 5 cm, roofed; wall tops at `h`; real heights kept
  neighbours  no piece in another's footprint or piece; nothing low over the street; `relief` lists what is drawn
  scale       doors, storeys, steps; a door's foot, its free ground and its way to the street
  ground      walls reach the plate; nothing floats
  solid       what is solid is drawn, what is drawn within reach is solid, walls closed all round
  budget      triangles, bytes and draw calls, per part and square and at each fixed camera of isla/shots.gd
  variety     types, roofs, colours, windows; buildings like their nearest neighbour; the list says what is drawn
  names       every named building has its sign on its own wall, to be read from outside
--block: only buildings whose middle is in the box count (format and budget stay the whole city's). --ref v2: the same
numbers for exterior v2 (exterior_v2.gd's rules on the same scan), the "before". Exit codes: 0 every check holds, 3 one
fails, 2 usage."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

HERE = Path(__file__).resolve().parent
FAR, NEAR, CUT = 0, 1, 2
PARTS = ("far", "near", "cut")
SCAN = 2.5                                      # metres a scan unit
V2_H = 0.55                                     # exterior v2's metres of height for one of the scan's
PLATE = 0.02                                    # the plate's top, local
TOL = 0.05                                      # what counts as "the same place"
FLICKER = 0.01                                  # planes closer than this in the depth buffer's eyes are one
DOOR_W, DOOR_H, STOREY = 0.85, 2.0, 2.2         # A2
STOREY_MAX = 6.0                                # a storey drawn taller than this is a texture stretched
STEP_H = 0.36                                   # the hero's (mom_player.gd STEP_H)
HERO_R, HERO_H = 0.215, 1.80
REACH = (0.3, 1.9)                              # what the hero can touch, over the ground
HEAD, OUT = 2.1, 0.15                           # over the street: lower than HEAD sticks out at most OUT
CLEAR = 2.20                                    # over a door's step higher than 8 cm: nothing solid lower than this
FREE = 0.6                                      # ground in front of a door
PARAPET = 1.3                                   # over `h` on a flat roof
PLACEHOLDER = (6.2, 9.3, 12.4)                  # the three heights whoever drew the map filled in ...
PLACEHOLDER_IN = {"mayaguez": (1, 10 ** 9), "ponce": (1, 10 ** 9), "vsj": (878, 1232)}          # ... in these buildings
SHORT_INDEX = 65536                                     # corners from which a surface's indices take four bytes in the game, not two
ONE_STOREY = 2.75                                       # what a real height too low for a person is raised to, give or take 6 cm
LEVEL, LEVEL_COUNTS = 3.1, {"vsj": 877}                 # Old San Juan's buildings 1 to 877: the scan's height is a level count x 3.1 m
DRAWS, TRIS = {"calle": 160, "aire": 200}, {"calle": 400_000, "aire": 500_000}      # A9
BUFFER_MB, TEXTURE_MB = 24.0, 16.0
V2_MB = 26.67                                   # facade_atlas.png and its normals, 2560 x 1024 each, with mipmaps: v3 needs neither
FOV, ASPECT = 55.0, 16 / 9                      # shots.gd's camera: 55 degrees up and down, 1280 x 720
FEW = 20
# the opening inside the frame of each door tile (island_casas_tiles.py, 32 layers): pixels of 256 wide, and from which row
# down to the floor. An arch is as high as it is at its sides (its crown is at row 26)
DOOR_TILES = {"puerta_alta": (104, 29), "puerta": (108, 38), "puerta_vidrio": (110, 51), "puerta_reja": (104, 51), "tablas_puerta": (100, 38),
              "arco": (100, 64), "garaje": (228, 42), "corrediza": (172, 44), "cortina": (224, 56)}
CROWN = {"arco": 26}
WINDOW_TILES = tuple(DOOR_TILES) + ("persiana", "postigos", "rejas", "celosia", "vitrina", "corrida", "tablas_ventana")
KINDS = ("balcony", "rail", "awning", "canopy", "porch", "post", "step", "cornice", "sill", "frame", "brow", "fin", "pilaster",
         "pediment", "eave", "ac", "tank", "heater", "room", "sign", "pipe")
# draw calls and triangles counted in the running game with exterior v2 at 6ca413b (shots.gd ISLA_DRAWN)
BEFORE = {"50_maya_calle_hotel": (89, 275915), "51_maya_catedral": (91, 268105), "52_maya_calle_farmacia": (89, 278055),
          "53_maya_calle_casita": (81, 267673), "54_maya_calle_plaza": (73, 255935), "55_maya_barrio_calle": (73, 294067),
          "56_maya_manzana_aire": (93, 282465), "57_maya_plaza_aire": (96, 243959), "58_maya_barrio_aire": (86, 301926),
          "59_maya_ciudad_aire": (75, 366497), "60_ponce_calle_libre": (103, 227749), "61_ponce_aire": (96, 240240),
          "62_viejo_san_juan_calle": (93, 163484), "63_viejo_san_juan_aire": (97, 153029), "64_santurce_calle": (116, 261798),
          "65_santurce_aire": (76, 232415)}


class Refused(Exception):
    """The files cannot be read at all: only the format check can be reported."""


class Check:
    """One check: numbers, and what is wrong by kind (how many, the first FEW)."""

    def __init__(self, name: str, city=None):
        self.name, self.city = name, city
        self.numbers, self.bad = {}, {}

    def fail(self, kind: str, b=None, at=None, value=None) -> int:
        """Count offenders: one, or arrays of building numbers, local places and values. Returns how many counted."""
        many = np.ndim(b) > 0 or (at is not None and np.ndim(at) > 1)
        n = 1 if not many else (len(b) if np.ndim(b) > 0 else len(at))
        if n == 0:
            return 0
        bs = np.full(n, 0 if b is None else b) if np.ndim(b) == 0 else np.asarray(b)
        ps = None if at is None else np.asarray(at, float).reshape(n, -1)
        vs = [value] * n if not many or np.ndim(value) == 0 else list(value)
        keep = np.arange(n)
        if self.city is not None and self.city.block is not None and (b is not None or at is not None):
            keep = keep[self.city.in_block(bs, ps)]
        if len(keep) == 0:
            return 0
        e = self.bad.setdefault(kind, {"count": 0, "first": []})
        e["count"] += len(keep)
        for i in keep[:max(0, FEW - len(e["first"]))]:
            o = {"b": int(bs[i])}
            if ps is not None:
                p = ps[i] if ps.shape[1] == 3 else np.array([ps[i][0], PLATE, ps[i][1]])
                o["at"] = [round(float(x), 2) for x in p + (self.city.origin if self.city is not None else 0)]
            if vs[i] is not None:
                o["value"] = _plain(vs[i])
            e["first"].append(o)
        return len(keep)

    @property
    def ok(self) -> bool:
        return not self.bad

    def out(self) -> dict:
        return {"ok": self.ok, "numbers": _plain(self.numbers), "bad": self.bad}


def _plain(v):
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_plain(x) for x in v]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return round(float(v), 4) if math.isfinite(v) else str(float(v))
    return v


# ------------------------------------------------------------------------------------------------ geometry, many at a time
def expand(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For counts n: which item each of the sum(n) rows belongs to, and its place among that item's rows."""
    n = np.asarray(n, np.int64)
    i = np.repeat(np.arange(len(n)), n)
    return i, np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)


def cross(a, b):
    return np.stack([a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1], a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2],
                     a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]], -1)


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


class Grid:
    """Boxes on the ground plan, binned in squares: which boxes may hold a point, or touch another box."""

    def __init__(self, lo: np.ndarray, hi: np.ndarray, cell: float):
        self.cell, self.lo, self.hi = cell, lo, hi
        self.o = (lo.min(0) if len(lo) else np.zeros(2)) - cell
        self.n = (((hi.max(0) if len(hi) else np.zeros(2)) - self.o) // cell).astype(np.int64) + 2
        i, key = self._keys(lo, hi)
        order = np.argsort(key, kind="stable")
        self.item = i[order]
        self.start = np.searchsorted(key[order], np.arange(self.n[0] * self.n[1] + 1))

    def _keys(self, lo, hi):
        a = np.clip((lo - self.o) // self.cell, 0, self.n - 1).astype(np.int64)
        b = np.clip((hi - self.o) // self.cell, 0, self.n - 1).astype(np.int64)
        w = b - a + 1
        i, k = expand(w[:, 0] * w[:, 1])
        return i, (a[i, 1] + k // w[i, 0]) * self.n[0] + a[i, 0] + k % w[i, 0]

    def count(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        c = ((p - self.o) // self.cell).astype(np.int64)
        on = ((c >= 0) & (c < self.n)).all(1)
        key = np.where(on, c[:, 1] * self.n[0] + c[:, 0], 0)
        s = self.start[key]
        return s, np.where(on, self.start[key + 1] - s, 0)

    def at(self, p: np.ndarray, grow: float = 0.0):
        """(points, boxes) of every point [x, z] in a box (grown by `grow`, at most what the boxes were binned with)."""
        s, n = self.count(p)
        i, k = expand(n)
        j = self.item[s[i] + k]
        on = ((p[i] >= self.lo[j] - grow) & (p[i] <= self.hi[j] + grow)).all(1)
        return i[on], j[on]

    def boxes(self, lo: np.ndarray, hi: np.ndarray):
        """(box asked, box held) of every pair that touches, once."""
        q, key = self._keys(lo, hi)
        n = self.start[key + 1] - self.start[key]
        i, k = expand(n)
        a, b = q[i], self.item[self.start[key][i] + k]
        on = ((lo[a] <= self.hi[b]) & (hi[a] >= self.lo[b])).all(1)
        u = np.unique(a[on] * max(len(self.lo), 1) + b[on])
        return u // max(len(self.lo), 1), u % max(len(self.lo), 1)


def chunks(n: np.ndarray, most: int = 6_000_000):
    """Slices of the items whose rows (n each) add up to at most `most`."""
    c = np.concatenate([[0], np.cumsum(n)])
    a = 0
    while a < len(n):
        b = max(a + 1, int(np.searchsorted(c, c[a] + most, "right")) - 1)
        yield slice(a, b)
        a = b


def point_triangle(p, a, b, c):
    """How far each point is from its triangle."""
    ab, ac, ap = b - a, c - a, p - a
    n = cross(ab, ac)
    nn = np.maximum(dot(n, n), 1e-18)
    v, w = dot(cross(ap, ac), n) / nn, dot(cross(ab, ap), n) / nn

    def seg(u, d):
        t = np.clip(dot(p - u, d) / np.maximum(dot(d, d), 1e-18), 0, 1)
        q = p - u - t[:, None] * d
        return dot(q, q)
    e = np.minimum(np.minimum(seg(a, ab), seg(b, c - b)), seg(a, ac))
    return np.where((v >= 0) & (w >= 0) & (v + w <= 1), np.abs(dot(ap, n)) / np.sqrt(nn), np.sqrt(e))


class Skin:
    """A soup of triangles that can be asked what is within a hand's breadth of a point, and what a ray meets first."""

    def __init__(self, T: np.ndarray, cell: float = 1.0):
        self.T = T
        self.lo, self.hi = (T.min(1), T.max(1)) if len(T) else (np.zeros((0, 3)), np.zeros((0, 3)))
        self.grid = Grid(self.lo[:, [0, 2]] - 0.06, self.hi[:, [0, 2]] + 0.06, cell)
        self.n = unit(cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])) if len(T) else np.zeros((0, 3))

    def near(self, p: np.ndarray, tol: float, skip=None):
        """(points, triangles) closer than tol; skip(i, j) says which pairs do not count."""
        pi, tj = [], []
        s, n = self.grid.count(p[:, [0, 2]])
        for sl in chunks(n):
            i, k = expand(n[sl])
            j = self.grid.item[s[sl][i] + k]
            i = i + sl.start
            on = ((p[i] >= self.lo[j] - tol) & (p[i] <= self.hi[j] + tol)).all(1)
            i, j = i[on], j[on]
            on = np.abs(dot(p[i] - self.T[j, 0], self.n[j])) <= tol
            i, j = i[on], j[on]
            if skip is not None and len(i):
                on = ~skip(i, j)
                i, j = i[on], j[on]
            if len(i):
                on = point_triangle(p[i], self.T[j, 0], self.T[j, 1], self.T[j, 2]) <= tol
                pi.append(i[on])
                tj.append(j[on])
        return (np.concatenate(pi), np.concatenate(tj)) if pi else (np.zeros(0, np.int64), np.zeros(0, np.int64))

    def touched(self, p: np.ndarray, tol: float, skip=None) -> np.ndarray:
        on = np.zeros(len(p), bool)
        on[self.near(p, tol, skip)[0]] = True
        return on

    def cast(self, o: np.ndarray, d: np.ndarray, far) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The first triangle each ray o + t d (d of length 1, t <= far) meets: t (inf: none), which, whether from its front."""
        R = len(o)
        far = np.broadcast_to(np.asarray(far, float), (R,)).copy()
        t0, tri, front = np.full(R, np.inf), np.full(R, -1), np.zeros(R, bool)
        if R == 0 or len(self.T) == 0:
            return t0, tri, front
        c, g = self.grid.cell, self.grid
        p = o[:, [0, 2]] - g.o
        v = d[:, [0, 2]]
        cuts_r, cuts_t = [np.arange(R)], [np.zeros(R)]
        for ax in (0, 1):
            a, b = np.floor(p[:, ax] / c), np.floor((p[:, ax] + v[:, ax] * far) / c)
            i, k = expand(np.abs(b - a).astype(np.int64))
            line = np.where(v[i, ax] > 0, a[i] + 1 + k, a[i] - k) * c
            cuts_r.append(i)
            cuts_t.append((line - p[i, ax]) / v[i, ax])
        r, t = np.concatenate(cuts_r), np.concatenate(cuts_t)
        order = np.lexsort((t, r))
        r, t = r[order], np.maximum(t[order], 0)
        e = np.append(np.where(r[1:] == r[:-1], t[1:], far[r[:-1]]), far[r[-1]])
        m = p[r] + v[r] * ((t + e) / 2)[:, None]
        s, n = g.count(m + g.o)
        for sl in chunks(n):
            i, k = expand(n[sl])
            j = g.item[s[sl][i] + k]
            i = i + sl.start
            ry = o[r[i], 1]
            y0, y1 = ry + d[r[i], 1] * t[i], ry + d[r[i], 1] * e[i]
            on = (np.minimum(y0, y1) <= self.hi[j, 1] + 1e-6) & (np.maximum(y0, y1) >= self.lo[j, 1] - 1e-6)
            q, j = r[i[on]], j[on]
            A = self.T[j, 0]
            e1, e2, D = self.T[j, 1] - A, self.T[j, 2] - A, d[q]
            h = cross(D, e2)
            det = dot(e1, h)
            with np.errstate(divide="ignore", invalid="ignore"):
                f = 1 / det
                w = o[q] - A
                u = f * dot(w, h)
                x = cross(w, e1)
                z = f * dot(D, x)
                tt = f * dot(e2, x)
                on = (np.abs(det) > 1e-12) & (u >= -1e-9) & (z >= -1e-9) & (u + z <= 1 + 1e-9) & (tt > 1e-9) & (tt <= far[q])
            q, j, tt, det = q[on], j[on], tt[on], det[on]
            if not len(q):
                continue
            order = np.lexsort((tt, q))
            q, j, tt, det = q[order], j[order], tt[order], det[order]
            first = np.append(True, q[1:] != q[:-1])
            q, j, tt, det = q[first], j[first], tt[first], det[first]
            on = tt < t0[q]
            t0[q[on]], tri[q[on]], front[q[on]] = tt[on], j[on], det[on] < 0      # clockwise from the front
        return t0, tri, front


def lattice(T: np.ndarray, step: float, most: int = 24) -> tuple[np.ndarray, np.ndarray]:
    """Points all over each triangle, no further than `step` apart (at most `most` a side): (triangle, point)."""
    if not len(T):
        return np.zeros(0, np.int64), np.zeros((0, 3))
    L = np.linalg.norm(T - np.roll(T, -1, 1), axis=2).max(1)
    n = np.clip(np.ceil(L / step), 1, most).astype(np.int64)
    out_i, out_p = [], []
    for k in np.unique(n):
        a, b = np.meshgrid(np.arange(k), np.arange(k), indexing="ij")
        on = a + b < k
        u, v = (a[on] + 0.31) / (k + 0.05), (b[on] + 0.36) / (k + 0.05)          # never on an edge or a diagonal
        t = T[n == k]
        out_p.append((t[:, None, 0] * (1 - u - v)[None, :, None] + t[:, None, 1] * u[None, :, None] + t[:, None, 2] * v[None, :, None]).reshape(-1, 3))
        out_i.append(np.repeat(np.flatnonzero(n == k), len(u)))
    return np.concatenate(out_i), np.concatenate(out_p)


def ring_area(p: np.ndarray) -> float:
    q = np.roll(p, -1, 0)
    return 0.5 * float(np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]))


def clean_ring(p) -> np.ndarray:
    """A scan ring in metres, walked with a positive area, without corners said twice."""
    p = np.asarray(p, float) * SCAN
    p = p[np.hypot(*(np.roll(p, -1, 0) - p).T) > 1e-6]
    return p if len(p) < 3 or ring_area(p) > 0 else p[::-1]


class Plans:
    """Footprints as edges: which building a point is in, how deep, and which wall is nearest."""

    def __init__(self, rings: list):
        self.rings = [np.asarray(r, float).reshape(-1, 2) for r in rings]
        self.count = np.array([len(r) for r in self.rings], np.int64)
        self.first = np.cumsum(self.count) - self.count
        self.A = np.concatenate(self.rings) if self.rings else np.zeros((0, 2))
        self.B = np.concatenate([np.roll(r, -1, 0) for r in self.rings]) if self.rings else np.zeros((0, 2))
        self.D = self.B - self.A
        self.L = np.hypot(*self.D.T)
        self.n = np.stack([self.D[:, 1], -self.D[:, 0]], 1) / np.maximum(self.L, 1e-9)[:, None]
        self.b = np.repeat(np.arange(len(self.rings)), self.count)
        self.k = np.arange(len(self.A)) - self.first[self.b]
        self.lo = np.array([r.min(0) for r in self.rings]) if self.rings else np.zeros((0, 2))
        self.hi = np.array([r.max(0) for r in self.rings]) if self.rings else np.zeros((0, 2))
        self.area = np.array([ring_area(r) for r in self.rings])
        self.mid = (self.lo + self.hi) / 2
        self.grid = Grid(self.lo - 2.0, self.hi + 2.0, 4.0)

    def signed(self, p: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """How far each point is outside its building b (negative: inside), and the nearest of that building's walls."""
        if not len(p):
            return np.zeros(0), np.zeros(0, np.int64)
        out_d, out_e = [], []
        for sl in chunks(self.count[b], 4_000_000):
            c = self.count[b[sl]]
            i, k = expand(c)
            e = self.first[b[sl]][i] + k
            q, a, d = p[sl][i], self.A[e], self.D[e]
            t = np.clip(((q - a) * d).sum(1) / np.maximum(self.L[e] ** 2, 1e-12), 0, 1)
            r = q - a - t[:, None] * d
            r2 = (r * r).sum(1)
            az, bz = a[:, 1], self.B[e, 1]                        # exactly the next corner's: a sum would be a hair off, and count it twice
            over = (az > q[:, 1]) != (bz > q[:, 1])
            x = a[:, 0] + (q[:, 1] - az) * d[:, 0] / np.where(d[:, 1] != 0, d[:, 1], 1)
            st = np.cumsum(c) - c
            odd = np.add.reduceat((over & (q[:, 0] < x)).astype(np.int64), st) % 2 == 1
            m = np.minimum.reduceat(r2, st)
            hit = np.flatnonzero(r2 <= m[i])
            out_e.append(e[hit[np.searchsorted(i[hit], np.arange(len(c)))]])
            out_d.append(np.where(odd, -1, 1) * np.sqrt(m))
        return np.concatenate(out_d), np.concatenate(out_e)

    def about(self, p: np.ndarray, grow: float = 0.0):
        """(points, buildings, how far outside, nearest wall) for every building whose box, grown, holds the point."""
        i, b = self.grid.at(p, grow - 2.0)
        d, e = self.signed(p[i], b)
        return i, b, d, e

    def inside(self, p: np.ndarray, deeper: float = 0.0):
        """(points, buildings) of every point that lies in a footprint deeper than `deeper`."""
        i, b, d, _ = self.about(p)
        on = d < -deeper
        return i[on], b[on]


def union(col: np.ndarray, y0: np.ndarray, y1: np.ndarray, n: int, need0: np.ndarray, need1: np.ndarray):
    """Columns 0..n-1 each covered by spans y0..y1 (col says whose): the longest stretch of need0..need1 left bare, where it
    starts, and how high and low the spans go."""
    c = np.concatenate([col, np.arange(n), np.arange(n)])
    a = np.concatenate([y0, np.full(n, -400.0), np.maximum(need1, need0)])
    b = np.concatenate([y1, need0, np.full(n, 400.0)])
    order = np.lexsort((a, c))
    c, a, b = c[order], a[order] + c[order] * 1000.0, b[order] + c[order] * 1000.0
    top = np.maximum.accumulate(b)
    gap = np.where(c[1:] == c[:-1], a[1:] - top[:-1], 0.0)
    bare, at = np.zeros(n), np.zeros(n)
    o = np.argsort(gap, kind="stable")
    bare[c[1:][o]], at[c[1:][o]] = gap[o], top[:-1][o] - c[1:][o] * 1000.0
    hi, lo = np.full(n, -np.inf), np.full(n, np.inf)
    np.maximum.at(hi, col, y1)
    np.minimum.at(lo, col, y0)
    return np.maximum(bare, 0), at, hi, lo


# ---------------------------------------------------------------------------------------------------------- the baked city
class City:
    def __init__(self):
        self.block, self.origin, self.notes = None, np.zeros(3), []

    def in_block(self, b: np.ndarray, p) -> np.ndarray:
        got = np.zeros(len(b), bool)
        has = (b > 0) & (b <= len(self.block))
        got[has] = self.block[b[has] - 1]
        if p is not None and (~has).any():                       # nobody's: by its place
            q = p[:, [0, -1]] + self.origin[[0, 2]]
            r = self.rect
            got |= ~has & (q[:, 0] >= r[0]) & (q[:, 0] <= r[2]) & (q[:, 1] >= r[1]) & (q[:, 1] <= r[3])
        return got

    def set_block(self, rect):
        self.rect = rect
        m = self.plans.mid + self.origin[[0, 2]]
        self.block = (m[:, 0] >= rect[0]) & (m[:, 0] <= rect[2]) & (m[:, 1] >= rect[1]) & (m[:, 1] <= rect[3])

    def of(self, items: list) -> list:
        """The items (doors, signs, buildings) of the buildings asked about."""
        return items if self.block is None else [x for x in items if 0 < int(x["b"]) <= len(self.block) and self.block[int(x["b"]) - 1]]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for x in iter(lambda: f.read(1 << 20), b""):
            h.update(x)
    return h.hexdigest()


def decode(uv2: np.ndarray):
    """UV2 as whole numbers: normals, layer, wall paint, accent, light; and whether each was one."""
    ok = np.isfinite(uv2).all(1) & (uv2 == np.rint(uv2)).all(1) & (uv2 >= 0).all(1) & (uv2 < 2 ** 24).all(1)
    w = np.where(ok[:, None], uv2, 0).astype(np.int64)
    n = (np.stack([w[:, 0] & 255, (w[:, 0] >> 8) & 255, w[:, 0] >> 16], 1) - 128) / 127.0
    return n, w[:, 1] & 31, (w[:, 1] >> 5) & 63, (w[:, 1] >> 11) & 63, w[:, 1] >> 17, ok


def load(d: Path, tile: str, scan: Path, tiles: Path | None, anchors: Path | None, F: Check) -> City:
    c = City()
    F.city = c
    c.tile, c.dir = tile, d
    names = {k: d / f"isla_casas_{tile}{e}" for k, e in (("head", ".json"), ("plan", "_plan.json"), ("bin", ".bin"))}
    lack = [p.name for p in names.values() if not p.is_file()]
    if lack:
        F.fail("missing file", value=lack)
        raise Refused(", ".join(lack))
    try:
        c.head, c.plan = json.loads(names["head"].read_text()), json.loads(names["plan"].read_text())
        c.scan = json.loads(Path(scan).read_text())
    except ValueError as e:
        F.fail("not JSON", value=str(e)[:200])
        raise Refused(str(e))
    h, blob = c.head, names["bin"].read_bytes()
    for k, want, got in (("format", "edon-island-casas/1", h.get("format")), ("tile", tile, h.get("tile")), ("scale", SCAN, h.get("scale")),
                         ("plate_y", PLATE, h.get("plate_y")), ("plan format", "edon-island-casas-plan/1", c.plan.get("format")),
                         ("plan tile", tile, c.plan.get("tile"))):
        if got != want:
            F.fail(f"{k} is not {want}", value=got)
    need = ("origin", "chunk", "paint", "parts", "near_m", "doors", "signs", "ground", "counts", "inputs_sha256", "files")
    for k in need:
        if k not in h:
            F.fail("key missing", value=k)
    for k in ("buildings", "relief"):
        if k not in c.plan:
            F.fail("key missing", value=f"{k} in _plan.json")
    if any(k not in h for k in ("origin", "chunk", "paint", "parts", "doors", "signs")) or any(k not in c.plan for k in ("buildings", "relief")):
        raise Refused("keys missing")
    c.origin = np.array(h["origin"], float)
    c.listed, c.relief, c.doors, c.signs = c.plan["buildings"], c.plan["relief"], h["doors"], h["signs"]
    c.street = c.plan.get("street", [])                           # lamps and monuments, which belong to no building
    c.buildings = _by_number(c.listed, c.scan["buildings"])
    c.near_m = float(h.get("near_m", 90.0))
    # the files it was made of and made
    for n, s in h.get("files", {}).items():
        if not (d / n).is_file():
            F.fail("listed file missing", value=n)
        elif sha256(d / n) != s:
            F.fail("SHA-256 is another", value=n)
    if names["bin"].name not in h.get("files", {}):
        F.fail("key missing", value=f"files: {names['bin'].name}")
    if sha256(Path(scan)) not in str(h.get("inputs_sha256")):
        F.fail("not made from this scan file", value=Path(scan).name)
    g = h.get("ground") or {}
    if g.get("file"):
        p = d / g["file"]
        if not p.is_file():
            F.fail("listed file missing", value=g["file"])
        else:
            if p.stat().st_size != 4 * int(g["nx"]) * int(g["nz"]):
                F.fail("ground picture is not nx x nz x 4 bytes", value=[p.stat().st_size, g["nx"], g["nz"]])
            if sha256(p) != g.get("sha256"):
                F.fail("SHA-256 is another", value=g["file"])
    else:
        F.fail("key missing", value="ground: file")
    if anchors is not None and anchors.is_file():
        a = json.loads(anchors.read_text())["tiles"].get(tile, {})
        want = [a["anchor"][0], a["tile_origin_y"], a["anchor"][1]] if a else None
        if want and np.abs(c.origin - want).max() > 1e-3:
            F.fail("origin is not the tile's anchor", value=[c.origin.tolist(), want])
    paint = np.asarray(h["paint"], float).reshape(-1, 3) if h["paint"] else np.zeros((0, 3))
    c.paint = paint
    if not 0 < len(paint) <= 64 or paint.min(initial=0) < 0 or paint.max(initial=0) > 255:
        F.fail("paint is not 1 to 64 colours of 0..255", value=len(paint))
    c.tiles = None
    if tiles is not None and tiles.is_file():
        t = json.loads(tiles.read_text())
        c.tiles = list(t["names"])
        c.tiles_meta = t
        if len(c.tiles) > 32:
            F.fail("more than 32 layers do not fit UV2", value=len(c.tiles))
    else:
        F.fail("missing file", value="isla_casas_tiles.json (--tiles)")
    # the parts
    V, UV, U2, I, vp, vs, tp, ts, blocks = [], [], [], [], [], [], [], [], []
    c.squares = {p: {} for p in PARTS + ("solid",)}
    S, ss = [], []
    nv = 0
    for part in PARTS + ("solid",):
        if part not in h["parts"]:
            F.fail("key missing", value=f"parts: {part}")
            continue
        side = float(h["chunk"][part])
        for key, e in h["parts"][part].items():
            who = f"{part} {key}"
            if len(e) != (4 if part == "solid" else 5) or not re.fullmatch(r"-?\d+,-?\d+", key):
                F.fail("square's entry is not the contract's", value=who)
                continue
            at, size, raw = (int(x) for x in e[:3])
            blocks.append((at, at + size, who))
            if at < 0 or at + size > len(blob):
                F.fail("block outside the file", value=[who, at, size, len(blob)])
                continue
            try:
                data = zlib.decompress(blob[at:at + size])
            except zlib.error as x:
                F.fail("block does not inflate", value=[who, str(x)[:60]])
                continue
            want = int(e[3]) * 36 if part == "solid" else int(e[3]) * 28 + int(e[4]) * 4
            if len(data) != raw or raw != want:
                F.fail("block's size is another", value=[who, len(data), raw, want])
                continue
            i, j = (int(x) for x in key.split(","))
            mid = np.array([(i + 0.5) * side, (j + 0.5) * side])
            if part == "solid":
                q = np.frombuffer(data, "<f4").reshape(-1, 3, 3).astype(float)
                if not np.isfinite(q).all():
                    F.fail("number that is not finite", value=who)
                    q = q[np.isfinite(q).all((1, 2))]
                c.squares[part][key] = {"tris": len(q), "raw": raw, "bytes": size, "lo": q.min((0, 1), initial=9e9), "hi": q.max((0, 1), initial=-9e9)}
                S.append(q)
                m = q.mean(1)[:, [0, 2]]
                ss.append(np.abs(m - mid).max(1) - side / 2)
                continue
            n, k = int(e[3]), int(e[4])
            v = np.frombuffer(data, "<f4", n * 3).reshape(n, 3).astype(float)
            uv = np.frombuffer(data, "<f4", n * 2, n * 12).reshape(n, 2).astype(float)
            u2 = np.frombuffer(data, "<f4", n * 2, n * 20).reshape(n, 2).astype(float)
            ix = np.frombuffer(data, "<u4", k, n * 28).astype(np.int64)
            if k % 3 or (k and ix.max() >= n):
                F.fail("index out of range", value=[who, int(ix.max(initial=0)), n, k])
                continue
            if not (np.isfinite(v).all() and np.isfinite(uv).all() and np.isfinite(u2).all()):
                F.fail("number that is not finite", value=who)
                v, uv, u2 = (np.nan_to_num(x, posinf=0, neginf=0) for x in (v, uv, u2))
            c.squares[part][key] = {"tris": k // 3, "verts": n, "raw": raw, "bytes": size, "lo": v.min(0, initial=9e9), "hi": v.max(0, initial=-9e9)}
            V.append(v)
            UV.append(uv)
            U2.append(u2)
            I.append(ix + nv)
            m = v[ix.reshape(-1, 3)].mean(1)[:, [0, 2]]
            ts.append(np.abs(m - mid).max(1) - side / 2)
            tp.append(np.full(k // 3, PARTS.index(part)))
            nv += n
    blocks.sort()
    for a, b in zip(blocks, blocks[1:]):
        if b[0] < a[1]:
            F.fail("blocks overlap in the file", value=[a[2], b[2]])
    if blocks and max(b[1] for b in blocks) != len(blob):
        F.fail("bytes in the file that belong to no block", value=len(blob) - max(b[1] for b in blocks))
    if not V:
        F.fail("no mesh at all")
        raise Refused("no mesh")
    c.V, c.UV, c.U2, c.I = np.concatenate(V), np.concatenate(UV), np.concatenate(U2), np.concatenate(I).reshape(-1, 3)
    c.part = np.concatenate(tp)
    c.S = np.concatenate(S) if S else np.zeros((0, 3, 3))
    out = np.concatenate(ts)
    F.numbers.update(bytes=len(blob), blocks=len(blocks), vertices=len(c.V), triangles=len(c.I), solid_triangles=len(c.S), paints=len(paint),
                     vertices_no_triangle_uses=int(len(c.V) - len(np.unique(c.I))), doors=len(c.doors), signs=len(c.signs), relief=len(c.relief), street=len(c.street),
                     max_metres_a_triangle_lies_outside_its_square=max(0.0, float(out.max(initial=0))))
    n, layer, wall, acc, light, ok = decode(c.U2)
    c.vn, c.vlayer, c.vwall, c.vacc, c.vlight = n, layer, wall, acc, light
    T = c.V[c.I]
    bad = ~ok[c.I].all(1)
    F.fail("UV2 is not a whole number under 2^24", at=T[bad].mean(1), b=np.zeros(bad.sum(), int))
    ln = np.linalg.norm(n, axis=1)
    bad = (np.abs(ln - 1) > 0.012)[c.I].any(1) & ~bad
    F.fail("normal is not of length 1", at=T[bad].mean(1), b=np.zeros(bad.sum(), int), value=ln[c.I[bad][:, 0]])
    if c.tiles is not None:
        bad = (layer >= len(c.tiles))[c.I].any(1)
        F.fail("layer nobody drew", at=T[bad].mean(1), b=np.zeros(bad.sum(), int), value=layer[c.I[bad]].max(1))
    bad = ((wall >= len(paint)) | (acc >= len(paint)))[c.I].any(1)
    F.fail("paint that is not in the list", at=T[bad].mean(1), b=np.zeros(bad.sum(), int), value=np.maximum(wall, acc)[c.I[bad]].max(1))
    tag = (layer + 32 * wall + 2048 * acc)[c.I]
    bad = (tag != tag[:, :1]).any(1)
    F.fail("layer or paint changes inside a triangle", at=T[bad].mean(1), b=np.zeros(bad.sum(), int))
    F.numbers["light"] = [int(light.min()), float(light.mean()), int(light.max())]
    for r in c.relief:
        if r.get("kind") not in KINDS or len(r.get("q", [])) != 4 or len(r.get("y", [])) != 2 or not isinstance(r.get("solid"), bool):
            F.fail("relief entry is not the contract's", b=r.get("b", 0), at=_mid(r.get("q")), value=r.get("kind"))
    prepare(c)
    return c


def _mid(q):
    try:
        return np.asarray(q, float).mean(0)
    except (TypeError, ValueError):
        return None


def _by_number(listed: list, scan: list) -> list:
    """The buildings as the scan counts them, 1 first: what is listed under each number, or the scan's own where nothing is,
    so that every other check can still speak of the rest (the plan check says what is missing)."""
    has = {}
    for b in listed:
        has.setdefault(int(b.get("b", 0)), b)
    lack = lambda i, b: {"b": i, "name": b.get("name", ""), "type": "", "floors": 1, "h": b["h"] * V2_H, "scan_h": b["h"] * V2_H, "roof": "", "wall": -1,
                         "accent": -1, "window": "", "front": -1, "porch": 0, "terrace": 0, "poly": clean_ring(b["poly"]).tolist()}
    return [has.get(i, None) or lack(i, b) for i, b in enumerate(scan, 1)]


def prepare(c: City) -> None:
    """What several checks ask for: footprints, who owns each triangle, corners welded, the relief's prisms."""
    c.T = c.V[c.I]
    c.N = c.vn[c.I]
    c.layer, c.wall, c.acc = c.vlayer[c.I[:, 0]], c.vwall[c.I[:, 0]], c.vacc[c.I[:, 0]]
    g = cross(c.T[:, 1] - c.T[:, 0], c.T[:, 2] - c.T[:, 0])
    c.twice = np.linalg.norm(g, axis=1)
    c.front = -g / np.maximum(c.twice, 1e-12)[:, None]                       # clockwise seen from the front
    c.mid = c.T.mean(1)
    c.plans = Plans([b["poly"] if len(b.get("poly", [])) >= 3 else [[0, 0], [0.01, 0], [0, 0.01]] for b in c.buildings])
    c.h = np.array([float(b["h"]) for b in c.buildings])
    c.storey = c.h / np.array([max(int(b.get("floors", 1) or 1), 1) for b in c.buildings])
    c.storey_low, c.storey_top = c.storey.copy(), c.storey.copy()                    # the lowest storey and the highest: as listed, else all alike
    for i, b in enumerate(c.buildings):
        if b.get("storeys"):
            c.storey_low[i], c.storey_top[i] = float(b["storeys"][0]), float(b["storeys"][-1])
    c.rings = [clean_ring(b["poly"]) for b in c.scan["buildings"]]
    key = np.rint((c.V + 1000.0) * 1000.0).astype(np.int64)                 # corners a millimetre apart are one
    _, c.weld = np.unique((key[:, 0] << 42) | (key[:, 1] << 21) | key[:, 2], return_inverse=True)
    c.W = c.weld[c.I]
    _prisms(c)
    _owners(c)
    c.skin = Skin(c.T)
    c.hi_y = float(c.V[:, 1].max())
    c.solid = Skin(c.S)
    c.overlaps = _scan_overlaps(c)


def _prisms(c: City) -> None:
    R = [r for r in c.relief if len(r.get("q", [])) == 4 and len(r.get("y", [])) == 2]
    R += [{**r, "b": 0} for r in c.street if len(r.get("q", [])) == 4 and len(r.get("y", [])) == 2]
    c.R = R
    c.rq = np.array([r["q"] for r in R], float).reshape(-1, 4, 2)
    c.ry = np.array([sorted(r["y"]) for r in R], float).reshape(-1, 2)
    c.rb = np.array([int(r["b"]) for r in R], np.int64)
    c.rkind = np.array([r["kind"] for r in R]) if R else np.zeros(0, "U8")
    c.rsolid = np.array([bool(r.get("solid")) for r in R], bool)
    if not R:
        c.rgrid = None
        return
    turn = np.array([ring_area(q) < 0 for q in c.rq])
    c.rq[turn] = c.rq[turn][:, ::-1]
    d = np.roll(c.rq, -1, 1) - c.rq
    L = np.linalg.norm(d, axis=2)
    c.rn = np.stack([d[..., 1], -d[..., 0]], -1) / np.maximum(L, 1e-9)[..., None]     # outward
    c.rn[L < 1e-4] = 0
    c.rarea = np.array([ring_area(q) for q in c.rq])
    c.rgrid = Grid(c.rq.min(1) - 0.06, c.rq.max(1) + 0.06, 2.0)


def _in_prism(c: City, p: np.ndarray, r: np.ndarray, tol: float) -> np.ndarray:
    d = (((p[:, None, [0, 2]] - c.rq[r]) * c.rn[r]).sum(2)).max(1)
    return (d <= tol) & (p[:, 1] >= c.ry[r, 0] - tol) & (p[:, 1] <= c.ry[r, 1] + tol)


def _owners(c: City) -> None:
    """The building (1..) each drawn triangle belongs to and, for relief, the smallest listed piece that holds it (-1: none)."""
    n = len(c.T)
    c.piece = np.full(n, -1)
    if c.rgrid is not None:
        i, r = c.rgrid.at(c.mid[:, [0, 2]])
        on = np.ones(len(i), bool)
        for k in range(3):
            on[on] = _in_prism(c, c.T[i[on], k], r[on], 0.03)
        i, r = i[on], r[on]
        size = c.rarea[r] * (c.ry[r, 1] - c.ry[r, 0])
        order = np.lexsort((size, i))
        i, r = i[order], r[order]
        first = np.append(True, i[1:] != i[:-1]) if len(i) else np.zeros(0, bool)
        c.piece[i[first]] = r[first]
    # by its place: on a wall that looks its way, in a footprint, or the nearest one
    p = c.mid[:, [0, 2]]
    i, b, d, e = c.plans.about(p, 1.9)
    flat = np.abs(c.front[i, 1]) > 0.3
    face = (c.plans.n[e] * c.front[i][:, [0, 2]]).sum(1)
    score = np.where(np.abs(d) < 0.03, np.where(flat, 0.0, 0.5 - 0.5 * face), np.where(d < 0, 0.4, 1 + d))
    score = np.where(flat & (d < 0), 0.1 + 0.02 * np.minimum(np.abs(c.mid[i, 1] - PLATE - c.h[b]), 10), score)
    order = np.lexsort((score, i))
    i, b, e, d = i[order], b[order], e[order], d[order]
    first = np.append(True, i[1:] != i[:-1]) if len(i) else np.zeros(0, bool)
    c.owner, c.edge, c.off = np.zeros(n, np.int64), np.full(n, -1), np.full(n, np.inf)
    c.owner[i[first]], c.edge[i[first]], c.off[i[first]] = b[first] + 1, e[first], d[first]
    rel = (c.piece >= 0) & ((c.part != FAR) | (c.off > 0.03))
    c.owner[rel] = c.rb[c.piece[rel]]
    # a lamp is listed by its post: its foot, its arm and its head go with it
    c.beside = np.zeros(n, bool)
    lamp = np.flatnonzero((c.rb == 0) & (c.rkind == "lamp")) if c.rgrid is not None else []
    if len(lamp):
        m = c.rq[lamp].mean(1)
        g = Grid(m - 1.4, m + 1.4, 3.0)
        q = np.flatnonzero((c.piece < 0) & ((c.part != FAR) | (c.off > 0.03)))
        i, r = g.at(p[q])
        d2 = np.hypot(*(p[q[i]] - m[r]).T)
        on = d2 < 1.4
        i, r, d2 = i[on], r[on], d2[on]
        order = np.lexsort((d2, i))
        i, r = i[order], r[order]
        first = np.append(True, i[1:] != i[:-1]) if len(i) else np.zeros(0, bool)
        c.piece[q[i[first]]], c.owner[q[i[first]]], c.beside[q[i[first]]] = lamp[r[first]], 0, True
    # a far triangle on the plane of its building's wall, looking out: a wall proper
    on = (c.edge >= 0) & (c.part == FAR) & (np.abs(c.front[:, 1]) < 0.1)
    e = np.where(on, c.edge, 0)
    for k in range(3):
        q = c.T[:, k][:, [0, 2]] - c.plans.A[e]
        on &= np.abs((q * c.plans.n[e]).sum(1)) < 0.02
    on &= (c.plans.n[e] * c.front[:, [0, 2]]).sum(1) > 0.98
    c.onwall = on


def _scan_overlaps(c: City) -> dict:
    """Pairs of the scan's footprints that reach into each other more than 2 cm: what comes of that is the scan's, not the bake's."""
    P = Plans([r if len(r) >= 3 else np.array([[0, 0], [0.01, 0], [0, 0.01]]) for r in c.rings])
    a, b = P.grid.boxes(P.lo, P.hi)
    on = (a != b) & ((P.lo[a] < P.hi[b]) & (P.hi[a] > P.lo[b])).all(1)
    a, b = a[on], b[on]
    e, k = expand(np.maximum(np.ceil(P.L / 0.25), 1).astype(np.int64))           # points along every outline
    n = np.bincount(P.b[e], minlength=len(P.count))
    st = np.cumsum(n) - n
    p = P.A[e] + P.D[e] * (k / np.maximum(np.ceil(P.L[e] / 0.25), 1))[:, None]
    i, q = expand(n[a])
    d = P.signed(p[st[a][i] + q], b[i])[0]
    deep = np.zeros(len(a))
    np.maximum.at(deep, i, -d)
    got = {}
    for x in np.flatnonzero(deep > 0.02):
        t = (int(min(a[x], b[x])) + 1, int(max(a[x], b[x])) + 1)
        got[t] = max(got.get(t, 0.0), round(float(deep[x]), 3))
    return got


def from_the_scan(c: City, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if not c.overlaps:
        return np.zeros(len(a), bool)
    M = 1 << 20
    k = np.array([x * M + y for x, y in c.overlaps])
    return np.isin(np.minimum(a, b) * M + np.maximum(a, b), k)


def recess(c: City, p: np.ndarray, b: np.ndarray, more: float = 0.0) -> np.ndarray:
    """Whether a point in building b (0 first) is in its porch or on its terrace: in the footprint, but in the open air."""
    fr, porch, terrace = _set_back(c)
    e = np.maximum(fr[b], 0)
    q = p[:, [0, 2]] - c.plans.A[e]
    deep = -(q * c.plans.n[e]).sum(1)
    y = p[:, 1] - PLATE
    low = y < c.storey_low[b] + more
    top = y > c.h[b] - c.storey_top[b] - more
    return (fr[b] >= 0) & (deep > -0.02 - more) & (((porch[b] > 0) & (deep < porch[b] + more) & low) | ((terrace[b] > 0) & (deep < terrace[b] + more) & top))


def buried(c: City, p: np.ndarray, deeper: float = 0.0) -> np.ndarray:
    """Whether a point is inside a building: under its roof, within its walls."""
    out = np.zeros(len(p), bool)
    i, b = c.plans.inside(p[:, [0, 2]], deeper)
    on = p[i, 1] < PLATE + c.h[b]
    i, b = i[on], b[on]
    out[i[~recess(c, p[i], b)]] = True
    return out


# ------------------------------------------------------------------------------------------------------------ the checks
def triangles(c: City) -> Check:
    k = Check("triangles", c)
    T, L = c.T, c.twice
    side = np.linalg.norm(T - np.roll(T, -1, 1), axis=2)
    none = (L / 2 < 1e-6) | (L / np.maximum(side.max(1), 1e-9) < 1e-4)
    k.fail("no area", c.owner[none], c.mid[none], L[none] / 2)
    g = np.linalg.norm(cross(c.S[:, 1] - c.S[:, 0], c.S[:, 2] - c.S[:, 0]), axis=1) / 2 if len(c.S) else np.zeros(0)
    k.fail("no area (solid)", np.zeros((g < 1e-6).sum(), int), c.S[g < 1e-6].mean(1))
    d = np.einsum("nki,ni->nk", c.N, c.front).min(1)
    bad = ~none & (d < 0.7)                                       # rounded things lean their normals, not by 45 degrees
    k.fail("normal and winding do not agree", c.owner[bad], c.mid[bad], d[bad])
    # walls look out, roofs look up
    e = np.maximum(c.edge, 0)
    on = (c.part == FAR) & (np.abs(c.off) < 0.02) & (np.abs(c.front[:, 1]) < 0.1) & (c.piece < 0)
    into = on & ((c.plans.n[e] * c.front[:, [0, 2]]).sum(1) < -0.98)
    into[into] = ~recess(c, c.mid[into] + c.front[into] * 0.02, c.owner[into] - 1, 0.02)     # the cheeks of a porch do
    k.fail("wall looks into its building", c.owner[into], c.mid[into])
    # the same three corners twice
    w = np.sort(c.W, 1)
    key = w[:, 0] * (1 << 42) + w[:, 1] * (1 << 21) + w[:, 2]
    order = np.argsort(key, kind="stable")
    same = key[order][1:] == key[order][:-1]
    a, b = order[:-1][same], order[1:][same]
    twice = ((c.front[a] * c.front[b]).sum(1) > 0) | (c.part[a] == CUT) | (c.part[b] == CUT)
    k.fail("the same triangle twice", c.owner[a[twice]], c.mid[a[twice]])
    k.numbers.update(checked=len(T), smallest_area=float((L / 2).min()), drawn_on_both_sides=int((~twice).sum()))
    _flicker(c, k)
    _open(c, k)
    _inside_out(c, k)
    return k


def _flicker(c: City, k: Check) -> None:
    """Two faces drawn from one side in one plane, one over the other."""
    n = len(c.T)
    good = c.twice > 2e-6
    side = np.concatenate([np.flatnonzero(good), np.flatnonzero(good & (c.part == CUT))])
    m = np.concatenate([c.front[good], -c.front[good & (c.part == CUT)]])
    lo, hi = c.T.min(1), c.T.max(1)
    cell = 3.0
    a, b = np.floor(lo[side] / cell).astype(np.int64), np.floor(hi[side] / cell).astype(np.int64)
    w = b - a + 1
    i, q = expand(w.prod(1))
    cx, cy, cz = a[i, 0] + q % w[i, 0], a[i, 1] + (q // w[i, 0]) % w[i, 1], a[i, 2] + q // (w[i, 0] * w[i, 1])
    C = (np.stack([cx, cy, cz], 1) + 0.5) * cell
    # only squares the triangle's plane goes through
    dist = ((c.T[side[i], 0] - C) * m[i]).sum(1)
    on = np.abs(dist) < cell * 0.87 + 0.02
    i, cx, cy, cz, dist = i[on], cx[on], cy[on], cz[on], dist[on]
    ax = np.argmax(np.abs(m), 1)
    ax = ax * 2 + (m[np.arange(len(m)), ax] > 0)
    bin0 = np.floor(dist / 0.2).astype(np.int64)
    again = dist / 0.2 - bin0 > 0.8                               # near the next bin: in both
    near2 = np.sort(np.abs(m), 1)
    tilt = (near2[:, 2] - near2[:, 1] < 0.02)[i]                  # as much one way as the other: looked up both ways
    alt = np.argsort(np.abs(m), 1)[:, 1]
    alt = alt * 2 + (m[np.arange(len(m)), alt] > 0)
    key = lambda x, d: ((((cx + 512) << 10 | (cz + 512)) << 8 | (cy + 16)) << 3 | x) << 8 | (d + 64)
    ks = np.concatenate([key(ax[i], bin0), key(ax[i], bin0 + 1)[again], key(alt[i], bin0)[tilt], key(alt[i], bin0 + 1)[tilt & again]])
    it = np.concatenate([i, i[again], i[tilt], i[tilt & again]])
    order = np.argsort(ks, kind="stable")
    ks, it = ks[order], it[order]
    start = np.flatnonzero(np.append(True, ks[1:] != ks[:-1]))
    size = np.diff(np.append(start, len(ks)))
    pos = np.arange(len(ks)) - np.repeat(start, size)
    later = np.repeat(size, size) - 1 - pos
    got = []
    for sl in chunks(later, 8_000_000):
        u, q = expand(later[sl])
        u = u + sl.start
        x, y = it[u], it[u + 1 + q]
        s, t = side[x], side[y]
        on = (s != t) & ((lo[s] + 0.003 < hi[t] + 0.013) & (lo[t] + 0.003 < hi[s] + 0.013)).all(1)
        x, y, s, t = x[on], y[on], s[on], t[on]
        on = (m[x] * m[y]).sum(1) > 0.99996                       # half a degree
        x, y, s, t = x[on], y[on], s[on], t[on]
        M = (np.maximum(lo[s], lo[t]) + np.minimum(hi[s], hi[t])) / 2
        gap = ((c.T[s, 0] - M) * m[x]).sum(1) - ((c.T[t, 0] - M) * m[y]).sum(1)
        on = np.abs(gap) < FLICKER
        got.append(np.stack([np.minimum(s, t)[on], np.maximum(s, t)[on]], 1))
    p = np.unique(np.concatenate(got), axis=0) if got else np.zeros((0, 2), np.int64)
    s, t = p[:, 0], p[:, 1]
    deep, where = overlap(c.T[s], c.T[t], c.front[s])
    on = deep > FLICKER
    s, t, where = s[on], t[on], where[on]
    gap = np.abs(((c.T[s, 0] - c.T[t, 0]) * c.front[s]).sum(1))
    hid = buried(c, where + c.front[s] * 0.03, 0.0) & ((c.part[s] != CUT) | buried(c, where - c.front[s] * 0.03, 0.0))
    scan = from_the_scan(c, c.owner[s], c.owner[t])
    alike = _alike(c, s, t, where)
    show = ~hid & ~scan & ~alike
    kind = np.array([" on ".join(sorted((PARTS[a], PARTS[b]))) for a, b in zip(c.part[s], c.part[t])], dtype=object)
    k.numbers["flicker"] = {"pairs_in_one_plane": len(p), "overlapping": len(s), "hidden_in_a_building": int(hid.sum()), "from_the_scan": int((scan & ~hid).sum()),
                            "the_same_to_the_eye": int((alike & ~hid & ~scan).sum()), "seen": int(show.sum())}
    what = {}
    for a, b in zip(s[show], t[show]):
        w = " on ".join(sorted((_kind(c, a), _kind(c, b))))
        what[w] = what.get(w, 0) + 1
    k.numbers["flicker"]["seen_by_kind"] = dict(sorted(what.items(), key=lambda z: -z[1])[:24])
    for x in np.unique(kind[show]) if len(s) else []:
        on = show & (kind == x)
        k.fail(f"flicker: {x}", c.owner[s[on]], where[on], [[int(o), _kind(c, u), _kind(c, v), round(float(z), 4)] for o, u, v, z in
                                                            zip(c.owner[t[on]], s[on], t[on], gap[on])])


def _alike(c: City, s: np.ndarray, t: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Two faces in one place that show the same: one picture at the same spot of it (any spot of a plain one), one paint, one light."""
    names = np.array((c.tiles or []) + ["?"] * (64 - len(c.tiles or [])))
    same = (c.layer[s] == c.layer[t]) & (c.wall[s] == c.wall[t]) & (c.acc[s] == c.acc[t])
    uv = [spot(c, x, p, c.UV) for x in (s, t)]
    d = np.abs((uv[0] - uv[1] + 0.5) % 1 - 0.5).max(1) if len(s) else np.zeros(0)
    li = [spot(c, x, p, c.vlight[:, None].astype(float))[:, 0] for x in (s, t)]
    return same & ((d < 0.02) | np.isin(names[c.layer[s]], ("liso", "moldura", "pintura"))) & (np.abs(li[0] - li[1]) < 3.5)


def spot(c: City, t: np.ndarray, p: np.ndarray, v: np.ndarray) -> np.ndarray:
    """What the corners' values v come to at a point p of triangle t."""
    A, B, D = c.T[t, 0], c.T[t, 1], c.T[t, 2]
    n = cross(B - A, D - A)
    nn = np.maximum(dot(n, n), 1e-18)
    b, d = dot(cross(p - A, D - A), n) / nn, dot(cross(B - A, p - A), n) / nn
    w = np.stack([1 - b - d, b, d], 1)
    return np.einsum("nk,nkj->nj", w, v[c.I[t]])


def _kind(c: City, t: int) -> str:
    """What a triangle is, in a word."""
    if c.piece[t] >= 0:
        return str(c.rkind[c.piece[t]])
    if c.part[t] != FAR:
        return "unlisted"
    return "wall" if abs(c.front[t, 1]) < 0.3 else "roof"


def overlap(A: np.ndarray, B: np.ndarray, n: np.ndarray):
    """Two triangles in one plane: how deep they lie in each other (0: they only touch), and the middle of what they share."""
    if not len(A):
        return np.zeros(0), np.zeros((0, 3))
    u = unit(A[:, 1] - A[:, 0])
    v = cross(n, u)
    o = A[:, 0]
    a = np.stack([np.einsum("nki,ni->nk", A - o[:, None], u), np.einsum("nki,ni->nk", A - o[:, None], v)], -1)
    b = np.stack([np.einsum("nki,ni->nk", B - o[:, None], u), np.einsum("nki,ni->nk", B - o[:, None], v)], -1)
    deep = np.full(len(A), np.inf)
    for q in (a, b):
        for i in range(3):
            d = q[:, (i + 1) % 3] - q[:, i]
            x = np.stack([d[:, 1], -d[:, 0]], 1) / np.maximum(np.hypot(*d.T), 1e-12)[:, None]
            pa, pb = np.einsum("nki,ni->nk", a, x), np.einsum("nki,ni->nk", b, x)
            deep = np.minimum(deep, np.minimum(pa.max(1), pb.max(1)) - np.maximum(pa.min(1), pb.min(1)))
    lo, hi = np.maximum(a.min(1), b.min(1)), np.minimum(a.max(1), b.max(1))
    m = (lo + hi) / 2
    some = np.flatnonzero(deep > 0)[:20000]                       # the true middle, not the boxes'
    for i in some:
        p = _clip(a[i], b[i])
        if len(p):
            m[i] = p.mean(0)
    return deep, o + u * m[:, :1] + v * m[:, 1:]


def _clip(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The part of triangle a inside triangle b (plan coordinates)."""
    p = [tuple(x) for x in a]
    s = 1 if (b[1, 0] - b[0, 0]) * (b[2, 1] - b[0, 1]) - (b[2, 0] - b[0, 0]) * (b[1, 1] - b[0, 1]) > 0 else -1
    for i in range(3):
        o, d = b[i], b[(i + 1) % 3] - b[i]
        f = [s * (d[0] * (y - o[1]) - d[1] * (x - o[0])) for x, y in p]
        q = []
        for j in range(len(p)):
            (x0, y0), (x1, y1), f0, f1 = p[j - 1], p[j], f[j - 1], f[j]
            if (f0 >= 0) != (f1 >= 0):
                t = f0 / (f0 - f1)
                q.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
            if f1 >= 0:
                q.append((x1, y1))
        p = q
        if not p:
            break
    return np.array(p)


def _open(c: City, k: Check) -> None:
    """An edge with a face on one side only, out in the air: from beyond it one looks at the backs of faces, which are not
    drawn. Against a wall, a roof, another piece or the plate, and inside a building, it is no hole."""
    t = np.flatnonzero((c.part != CUT) & (c.twice > 2e-6))
    W = c.W[t]
    a = np.concatenate([W[:, 0], W[:, 1], W[:, 2]])
    b = np.concatenate([W[:, 1], W[:, 2], W[:, 0]])
    who = np.tile(t, 3)
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    key = lo * (1 << 31) + hi
    u, inv, n = np.unique(key, return_inverse=True, return_counts=True)
    ways = np.zeros(len(u), np.int64)
    np.add.at(ways, inv, np.where(a < b, 1, -1))
    lone = (n[inv] == 1) & (a != b)
    a, b, who = a[lone], b[lone], who[lone]
    at = np.zeros((len(np.unique(c.weld)), 3))
    at[c.weld] = c.V
    A, B = at[a], at[b]
    L = np.linalg.norm(B - A, axis=1)
    on = L > 0.05
    A, B, a, b, who = A[on], B[on], a[on], b[on], who[on]
    m = len(A)
    f = np.array([0.23, 0.51, 0.77])
    p = (A[:, None] + (B - A)[:, None] * f[None, :, None]).reshape(-1, 3)
    e = np.repeat(np.arange(m), 3)
    free = p[:, 1] > PLATE + 0.01
    free[free] = ~buried(c, p[free], -0.005)
    q = np.flatnonzero(free)

    def own(i, j):                                                # the face the edge belongs to does not close it
        x = e[q[i]]
        w = c.W[j]
        return (w == a[x][:, None]).any(1) & (w == b[x][:, None]).any(1)
    free[q[c.skin.touched(p[q], 0.012, own)]] = False
    hole = free.reshape(-1, 3).any(1)
    x = np.flatnonzero(hole)
    k.numbers["edges_with_one_face"] = {"all": int(m), "closed_by_what_they_touch": int(m - hole.sum()), "open": int(len(x))}
    if not len(x):
        return
    A, B, who = A[x], B[x], who[x]
    M, L = (A + B) / 2, np.linalg.norm(B - A, axis=1)
    along = unit(B - A)
    C3 = c.T[who].mean(1)
    w = M - C3
    w = unit(w - dot(w, along)[:, None] * along)                  # the way the face that is not there would look
    way = np.where(w[:, 1] < -0.7, "below", np.where(w[:, 1] > 0.7, "above", "the side"))
    kinds = np.array([_kind(c, t) for t in who], dtype=object)
    group = np.array([f"{a}, from {b}" for a, b in zip(kinds, way)], dtype=object)
    inb = np.arange(len(x)) if c.block is None else np.flatnonzero(c.in_block(c.owner[who], M))
    take = []
    for g in np.unique(group[inb]) if len(inb) else []:           # a few hundred of each are enough to know
        q = inb[group[inb] == g]
        take.append(q[::max(1, -(-len(q) // 400))])
    take = np.sort(np.concatenate(take)) if take else np.zeros(0, np.int64)
    p = M[take] + w[take] * 0.004 - c.front[who[take]] * 0.006
    # from the street: eyes 2.5 m and 6 m out, before it and to both sides
    out = c.plans.n[np.maximum(c.edge[who[take]], 0)]
    street, air = np.zeros(len(take), bool), np.zeros(len(take), bool)
    for dist, turn, eye in ((2.5, 0, 1.6), (2.5, 50, 1.6), (2.5, -50, 1.6), (6.0, 0, 2.2), (6.0, 35, 2.2), (6.0, -35, 2.2)):
        a, b = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        h = np.stack([out[:, 0] * a - out[:, 1] * b, out[:, 0] * b + out[:, 1] * a], 1)
        v = np.column_stack([p[:, 0] + h[:, 0] * dist, np.full(len(p), PLATE + eye), p[:, 2] + h[:, 1] * dist])
        street |= _sees(c, v, p, w[take])
    near = c.part[who[take]] == NEAR
    for eye, at in _air(c):
        v = np.tile(eye, (len(p), 1))
        ok = ~near | (np.linalg.norm(p - eye, axis=1) < c.near_m)
        y = np.flatnonzero(ok)
        air[y] |= _sees(c, v[y], p[y], w[take][y])
    table = {}
    for g in np.unique(group[take]):
        q = group[take] == g
        i = np.flatnonzero(q & (street | air))
        table[g] = {"open": int((group[inb] == g).sum()), "looked_at": int(q.sum()), "seen_from_the_street": int((q & street).sum()), "seen_by_a_camera_above": int((q & air).sum())}
        if len(i):
            table[g]["for_one"] = {"b": int(c.owner[who[take[i[0]]]]), "at": (M[take[i[0]]] + c.origin).round(2).tolist()}
    k.numbers["edges_with_one_face"]["by_kind"] = dict(sorted(table.items(), key=lambda z: -z[1]["seen_from_the_street"] - z[1]["seen_by_a_camera_above"] / 1e4))
    for on, what in ((street, "a face left out where the street sees it"), (air & ~street, "a face left out where only a camera in the air sees it")):
        y = take[on]
        k.fail(what, c.owner[who[y]], M[y], [[str(group[i]), round(float(L[i]), 2)] for i in y])


def _sees(c: City, v: np.ndarray, p: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Whether an eye at v looks at p from the side w, with nothing between."""
    d = v - p
    L = np.linalg.norm(d, axis=1)
    on = np.flatnonzero((dot(d, w) > 0.08 * L) & ~buried(c, v, -0.1))
    far = L[on]                                                   # over the roofs there is nothing in the way
    up = d[on, 1] / np.maximum(L[on], 1e-9)
    clear = np.where(up > 0.05, (c.hi_y + 0.1 - p[on, 1]) / np.maximum(up, 0.05), np.inf)
    t, _, _ = c.skin.cast(p[on], d[on] / L[on][:, None], np.maximum(np.minimum(far, clear) - 0.01, 0.01))
    out = np.zeros(len(p), bool)
    out[on[~np.isfinite(t)]] = True
    return out


def _air(c: City) -> list:
    """The fixed cameras over this city, local."""
    shots = HERE / "godot" / "isla" / "shots.gd"
    if not shots.is_file():
        return []
    lo, hi = c.V.min(0) + c.origin - 250, c.V.max(0) + c.origin + 250
    return [(eye - c.origin, at - c.origin) for n, (eye, at) in cameras(shots).items() if int(n[:2]) >= 50 and eye[1] - at[1] >= 5 and
            (eye[[0, 2]] > lo[[0, 2]]).all() and (eye[[0, 2]] < hi[[0, 2]]).all()]


def _inside_out(c: City, k: Check) -> None:
    """A listed piece of closed boxes whose faces look into it: a ray off its front meets the piece again, one off its back
    does not."""
    t = np.flatnonzero((c.part == NEAR) & (c.piece >= 0) & (c.twice > 2e-6))
    t = t[np.argsort(c.piece[t], kind="stable")]
    r = c.piece[t]
    if not len(t):
        return
    start = np.flatnonzero(np.append(True, r[1:] != r[:-1]))
    size = np.diff(np.append(start, len(r)))
    n = np.repeat(size, size)
    first = np.repeat(start, size)
    p = (c.T[t] * np.array([0.43, 0.34, 0.23])[None, :, None]).sum(1)
    odd = {1: np.zeros(len(t), np.int64), -1: np.zeros(len(t), np.int64)}
    n = np.where(n > 1500, 0, n)
    for sl in chunks(n, 3_000_000):
        i, q = expand(n[sl])
        i = i + sl.start
        j = t[first[i] + q]
        on = j != t[i]
        i, j = i[on], j[on]
        A = c.T[j, 0]
        e1, e2, D = c.T[j, 1] - A, c.T[j, 2] - A, c.front[t[i]]
        h = cross(D, e2)
        det = dot(e1, h)
        with np.errstate(divide="ignore", invalid="ignore"):
            f = 1 / det
            w = p[i] - A
            u = f * dot(w, h)
            x = cross(w, e1)
            v = f * dot(D, x)
            tt = f * dot(e2, x)
            on = (np.abs(det) > 1e-9) & (u >= 0) & (v >= 0) & (u + v <= 1)
        for s in (1, -1):
            np.add.at(odd[s], i[on & (s * tt > 1e-4)], 1)
    bad = (odd[1] % 2 == 1) & (odd[-1] % 2 == 0)
    part = np.repeat(np.arange(len(start)), size)
    share = np.bincount(part, c.twice[t] * bad, len(start)) / np.bincount(part, c.twice[t], len(start))
    x = t[start[share > 0.5]]
    k.fail("inside out", c.owner[x], c.mid[x], [_kind(c, y) for y in x])
    k.numbers["pieces_looked_into"] = len(start)


def columns(c: City, T: np.ndarray, edge: np.ndarray, step: float = 0.3):
    """Upright lines every `step` m along every wall of every footprint: (wall, metres along it) and, of the triangles T that lie
    in wall edge[i], (line, from, to) of what each covers."""
    P = c.plans
    m = np.maximum(np.ceil(P.L / step), 1).astype(np.int64)
    first = np.cumsum(m) - m
    e, k = expand(m)
    s = (k + 0.5) / m[e] * P.L[e]
    d = P.D / np.maximum(P.L, 1e-9)[:, None]
    q = np.stack([((T[:, i][:, [0, 2]] - P.A[edge]) * d[edge]).sum(1) for i in range(3)], 1)
    y = T[:, :, 1]
    w = P.L[edge] / m[edge]
    a = np.clip(np.ceil(q.min(1) / w - 0.5 - 1e-6), 0, None).astype(np.int64)
    b = np.minimum(np.floor(q.max(1) / w - 0.5 + 1e-6), m[edge] - 1).astype(np.int64)
    i, j = expand(np.maximum(b - a + 1, 0))
    x = (a[i] + j + 0.5) * w[i]
    lo, hi = np.full(len(i), np.inf), np.full(len(i), -np.inf)
    for u in range(3):
        v = (u + 1) % 3
        s0, s1 = q[i, u], q[i, v]
        dq = s1 - s0
        on = (np.minimum(s0, s1) - 1e-6 <= x) & (x <= np.maximum(s0, s1) + 1e-6)
        t = np.clip(np.where(np.abs(dq) > 1e-9, (x - s0) / np.where(np.abs(dq) > 1e-9, dq, 1), 0), 0, 1)
        z = y[i, u] + t * (y[i, v] - y[i, u])
        lo, hi = np.where(on, np.minimum(lo, z), lo), np.where(on, np.maximum(hi, z), hi)
        up = on & (np.abs(dq) <= 1e-9)
        lo, hi = np.where(up, np.minimum(lo, y[i, v]), lo), np.where(up, np.maximum(hi, y[i, v]), hi)
    on = np.isfinite(lo)
    return e, s, (first[edge[i]] + a[i] + j)[on], lo[on], hi[on]


def _wall_lines(c: City):
    """The lines along the walls with what stands before them: how high another building hides each from the plate up."""
    if hasattr(c, "lines"):
        return c.lines
    P = c.plans
    w = np.flatnonzero(c.onwall)
    e, s, col, y0, y1 = columns(c, c.T[w], c.edge[w])
    d = P.D / np.maximum(P.L, 1e-9)[:, None]
    foot = P.A[e] + d[e] * s[:, None]
    hid = np.full(len(e), -np.inf)
    i, b = P.inside(foot + P.n[e] * 0.03, 0.0)
    on = b != P.b[e[i]]
    np.maximum.at(hid, i[on], PLATE + c.h[b[on]])
    c.lines = {"edge": e, "s": s, "foot": foot, "hidden_to": hid, "col": col, "y0": y0, "y1": y1, "b": P.b[e]}
    return c.lines


def _set_back(c: City):
    """For each building: the front wall's number, its porch and its terrace."""
    P = c.plans
    front = np.array([int(b.get("front", -1)) for b in c.buildings])
    porch = np.array([float(b.get("porch", 0) or 0) for b in c.buildings])
    terrace = np.array([float(b.get("terrace", 0) or 0) for b in c.buildings])
    return np.where((front >= 0) & (front < P.count), P.first + front, -1), porch, terrace


def _behind_front(c: City, W: dict) -> np.ndarray:
    """How far each wall line stands behind the line of its house's front."""
    e = np.maximum(_set_back(c)[0][W["b"]], 0)
    return -((W["foot"] - c.plans.A[e]) * c.plans.n[e]).sum(1)


def _beside(c: City, W: dict, deep: np.ndarray) -> np.ndarray:
    """The wall lines before and beside a recess of that depth behind the front wall."""
    ib = W["b"]
    return (_set_back(c)[0][ib] >= 0) & (deep[ib] > 0) & (_behind_front(c, W) < deep[ib] + TOL)


def plan(c: City) -> Check:
    k = Check("plan", c)
    S, B, P = c.scan["buildings"], c.buildings, c.plans
    nb = [int(b.get("b", -1)) for b in c.listed]
    if nb != list(range(1, len(S) + 1)):
        lack, extra = sorted(set(range(1, len(S) + 1)) - set(nb)), sorted(set(nb) - set(range(1, len(S) + 1)))
        k.fail("buildings are not the scan's, once each and in order", value={"scan": len(S), "bake": len(nb), "missing": lack[:FEW],
                                                                             "unknown": extra[:FEW], "twice": len(nb) - len(set(nb))})
    n = len(B)
    R = Plans([r if len(r) >= 3 else np.zeros((3, 2)) for r in c.rings])
    # every corner of one on the other's outline, both ways
    i = P.b
    d1 = np.abs(R.signed(P.A, i)[0])
    d2 = np.abs(P.signed(R.A, R.b)[0])
    k.fail("corner off the scan's footprint", P.b[d1 > TOL] + 1, P.A[d1 > TOL], d1[d1 > TOL])
    k.fail("the scan's corner is off the footprint", R.b[d2 > TOL] + 1, R.A[d2 > TOL], d2[d2 > TOL])
    k.fail("area is not positive", np.flatnonzero(P.area <= 0) + 1, P.mid[P.area <= 0], P.area[P.area <= 0])
    short = np.array([len(b.get("poly", [])) < 3 for b in B])
    k.fail("no footprint", np.flatnonzero(short) + 1, P.mid[short])
    names = [(x, S[x].get("name", ""), B[x].get("name", "")) for x in range(n) if S[x].get("name", "") != B[x].get("name", "")]
    for x, want, got in names:
        k.fail("name is another", x + 1, P.mid[x], [want, got])
    k.numbers.update(buildings=n, corners=len(P.A), corners_in_the_scan=len(R.A), max_off=max(float(d1.max(initial=0)), float(d2.max(initial=0))),
                     footprints_that_overlap_in_the_scan={f"{a},{b}": v for (a, b), v in c.overlaps.items()})
    # heights
    raw = np.array([float(b["h"]) for b in S])
    sh = np.array([float(b.get("scan_h", -1)) for b in B])
    bad = np.abs(sh - raw * V2_H) > 0.011
    k.fail("scan_h is not the scan's height x 0.55", np.flatnonzero(bad) + 1, P.mid[bad], np.stack([sh, raw * V2_H], 1)[bad])
    a, b = PLACEHOLDER_IN.get(c.tile, (0, -1))
    num = np.arange(1, n + 1)
    real = ~(np.isin(np.round(raw, 2), PLACEHOLDER) & (num >= a) & (num <= b))
    moved = np.abs(c.h - raw * V2_H) > TOL
    # Old San Juan inside the walls: the scan knows levels, not metres (level x 3.1 m). A level may stand as a storey a person
    # fits in: 0.5 + 2.65 m x levels, to four levels, never lower than the scan (criterion A4 as changed on 12-30, CRITERIA.md)
    levels = np.rint(raw / LEVEL)
    counted = (num <= LEVEL_COUNTS.get(c.tile, 0)) & (levels >= 1) & (np.abs(raw - levels * LEVEL) < 0.005)
    by_level = counted & moved & (np.abs(c.h - np.maximum(raw * V2_H, 0.5 + 2.65 * np.minimum(levels, 4))) < TOL)
    raised = real & moved & ~by_level & (raw * V2_H < STOREY + 0.01) & (np.abs(c.h - ONE_STOREY) < 0.06)
    lost = real & moved & ~raised & ~by_level
    k.fail("a real height was changed", num[lost], P.mid[lost], np.stack([raw * V2_H, c.h], 1)[lost])
    k.numbers["heights"] = {"real_in_the_scan": int(real.sum()), "kept": int((real & ~moved).sum()), "raised_to_a_storey": int(raised.sum()), "a_storey_for_each_level": int(by_level.sum()),
                            "placeholder": int((~real).sum()), "set_by_type": int((~real & moved).sum()),
                            "scan": [float(raw.min() * V2_H), float(np.median(raw) * V2_H), float(raw.max() * V2_H)],
                            "bake": [float(c.h.min()), float(np.median(c.h)), float(c.h.max())]}
    # what stands on the footprint: wall lines up to h, over it only a parapet or a gable
    fr, porch, terrace = _set_back(c)
    bad = (fr < 0) & ((porch > 0) | (terrace > 0))
    k.fail("a porch or a terrace but no front (-1): nobody can tell where", num[bad], P.mid[bad], np.stack([porch, terrace], 1)[bad])
    k.numbers["fronts"] = {"with": int((fr >= 0).sum()), "without": int((fr < 0).sum())}
    W = _wall_lines(c)
    e, ib = W["edge"], W["b"]
    top = np.full(len(e), -np.inf)
    np.maximum.at(top, W["col"], W["y1"])
    want = PLATE + c.h[ib]
    seen = W["hidden_to"] < want - TOL
    back = _beside(c, W, terrace)
    low = seen & ~back & (top < want - TOL)
    at = np.column_stack([W["foot"][:, 0], np.where(np.isfinite(top), top, PLATE), W["foot"][:, 1]])
    k.fail("wall ends under h", ib[low] + 1, at[low], (want - top)[low])
    roof = _roofs(c)
    peak = np.maximum(PLATE + c.h + PARAPET, np.where(roof["pitched"], roof["high"] + 0.3, -np.inf))
    tower = np.array([b.get("roof") == "catedral" for b in B])
    k.numbers["towers_over_h"] = {str(i + 1): round(float((top - want)[(ib == i) & np.isfinite(top)].max()), 2) for i in np.flatnonzero(tower)}
    high = seen & (top > peak[ib] + 0.02) & ~tower[ib]
    k.fail("wall goes higher than its roof's form", ib[high] + 1, at[high], (top - want)[high])
    k.numbers["wall_lines"] = {"seen": int(seen.sum()), "hidden_by_a_neighbour": int((~seen).sum()), "at_h": int((seen & (np.abs(top - want) <= TOL)).sum()),
                               "over_h": int((seen & (top > want + TOL)).sum()), "under_h": int(low.sum()),
                               "max_over_h": float(np.where(seen, top - want, 0).max(initial=0))}
    e2 = np.flatnonzero(P.L > 0.6)
    q = P.A[e2] + P.D[e2] * 0.5 - P.n[e2] * 0.04
    q = np.column_stack([q[:, 0], np.full(len(e2), 200.0), q[:, 1]])
    b2 = P.b[e2]
    ok = (P.signed(q[:, [0, 2]], b2)[0] < -0.02) & ~recess(c, np.column_stack([q[:, 0], PLATE + c.h[b2] - 0.3, q[:, 2]]), b2, 0.1)
    i, x = P.inside(q[:, [0, 2]], 0.0)
    ok[i[x != b2[i]]] = False
    t, _, _ = c.skin.cast(q, np.tile([0.0, -1.0, 0.0], (len(q), 1)), 220.0)
    over = 200.0 - t - PLATE - c.h[b2]
    off = ok & (over < -TOL)
    k.fail("the roof lies under the top of the wall", b2[off] + 1, np.column_stack([q[off][:, 0], (200.0 - t)[off], q[off][:, 2]]), over[off])
    k.numbers["roof_at_the_walls_over_h"] = _range(over[ok])
    bare = roof["bare"] > 0
    k.fail("no roof over it", num[bare], roof["where"][bare], roof["bare"][bare])
    k.numbers["roofs"] = {"points_looked_at_from_above": roof["points"], "open": int(roof["bare"].sum()), "pitched": int(roof["pitched"].sum())}
    return k


def _roofs(c: City) -> dict:
    """From above: what a plumb line meets over each footprint, how high the roof is at its edge and at its highest."""
    if hasattr(c, "roofs"):
        return c.roofs
    P = c.plans
    n = len(P.count)
    st = np.clip(np.sqrt(np.maximum(P.area, 0.01) / 12), 0.12, 1.0)
    w = np.maximum(np.ceil((P.hi - P.lo) / st[:, None]), 1).astype(np.int64)
    b, k = expand(w[:, 0] * w[:, 1])
    p = P.lo[b] + (np.stack([k % w[b, 0], k // w[b, 0]], 1) + [0.47, 0.53]) * st[b][:, None]
    d, _ = P.signed(p, b)
    on = d < -0.02
    b, p, d = b[on], p[on], d[on]
    lost = np.setdiff1d(np.arange(n), b)                          # too thin for the raster: the middle of its longest wall, a step in
    for x in lost:
        e = P.first[x] + int(np.argmax(P.L[P.first[x]:P.first[x] + P.count[x]]))
        q = P.A[e] + P.D[e] * 0.5 - P.n[e] * 0.02
        b, p, d = np.append(b, x), np.vstack([p, q]), np.append(d, -0.02)
    o = np.column_stack([p[:, 0], np.full(len(p), 200.0), p[:, 1]])
    t, tri, front = c.skin.cast(o, np.tile([0.0, -1.0, 0.0], (len(p), 1)), 220.0)
    y = np.where(tri >= 0, 200.0 - t, -np.inf)
    i, q = P.inside(p, 0.0)                                       # under another building's roof (footprints that overlap)
    over = np.zeros(len(p), bool)
    over[i[q != b[i]]] = True
    hole = ~over & ((y < PLATE + 1.8) | ~front)
    bare = np.bincount(b[hole], minlength=n)
    where = np.column_stack([P.mid[:, 0], np.full(n, PLATE), P.mid[:, 1]])
    where[b[hole][::-1], 0], where[b[hole][::-1], 2] = p[hole][::-1, 0], p[hole][::-1, 1]
    # the roof itself: far, looking up, in the footprint and not a listed piece
    r = np.flatnonzero((c.part == FAR) & (c.front[:, 1] > 0.05) & (c.piece < 0) & (c.off < 0.02))
    ib = c.owner[r] - 1
    r, ib = r[ib >= 0], ib[ib >= 0]
    high = np.full(n, -np.inf)
    np.maximum.at(high, ib, c.T[r, :, 1].max(1))
    steep = np.zeros(n)
    np.add.at(steep, ib, np.where(c.front[r, 1] < 0.995, c.twice[r], 0))
    flat = np.zeros(n)
    np.add.at(flat, ib, np.where(c.front[r, 1] >= 0.995, c.twice[r], 0))
    pitched = steep > flat
    # its edge: the height most of the roof's own rim is at (within 0.45 m of a wall), the lowest for a pitched one
    v = c.T[r].reshape(-1, 3)
    vb = np.repeat(ib, 3)
    dv, _ = P.signed(v[:, [0, 2]], vb)
    rim = (dv > -0.45) & (v[:, 1] > PLATE + 1.5)
    _, _, terrace = _set_back(c)
    eave = np.full(n, np.nan)
    order = np.lexsort((np.abs(v[rim][:, 1] - PLATE - c.h[vb[rim]]), vb[rim]))
    x = vb[rim][order]
    first = np.append(True, x[1:] != x[:-1]) if len(x) else np.zeros(0, bool)
    eave[x[first]] = v[rim][order][first][:, 1]
    c.roofs = {"bare": bare, "where": where, "points": len(p), "high": high, "pitched": pitched, "eave": eave, "seen": np.isfinite(eave), "flat": flat}
    return c.roofs


def neighbours(c: City) -> Check:
    k = Check("neighbours", c)
    P = c.plans
    # anything of one building in another's footprint
    t = np.flatnonzero((c.part != FAR) | (c.off > 0.03) | (c.piece >= 0))
    i, b = Grid(P.lo + 0.02, P.hi - 0.02, 4.0).boxes(c.T[t].min(1)[:, [0, 2]], c.T[t].max(1)[:, [0, 2]])
    t = t[np.unique(i[b + 1 != c.owner[t[i]]])]
    i, p = lattice(c.T[t], 0.25)
    i = np.concatenate([i, np.repeat(np.arange(len(t)), 3)])
    p = np.concatenate([p, c.T[t].reshape(-1, 3)])
    q, b, d, _ = P.about(p[:, [0, 2]])
    on = (d < -0.02) & (b + 1 != c.owner[t[i[q]]])
    q, b, d = q[on], b[on], d[on]
    tri = t[i[q]]
    order = np.lexsort((d, tri))
    q, b, d, tri = q[order], b[order], d[order], tri[order]
    first = np.append(True, tri[1:] != tri[:-1]) if len(tri) else np.zeros(0, bool)
    q, b, d, tri = q[first], b[first], d[first], tri[first]
    scan = from_the_scan(c, c.owner[tri], b + 1)
    one = _once(np.column_stack([np.where(c.piece[tri] >= 0, c.piece[tri], -c.owner[tri] - 1), b]))      # a piece once a neighbour
    k.fail("a piece in another building's footprint", c.owner[tri][one & ~scan], p[q][one & ~scan],
           [[int(x) + 1, _kind(c, y), round(float(-z), 3)] for x, y, z in zip(b[one & ~scan], tri[one & ~scan], d[one & ~scan])])
    k.numbers["triangles_in_another_footprint"] = int((~scan).sum())
    k.numbers["from_the_scan"] = {"triangles_in_another_footprint": int(scan.sum())}
    # one building's piece through another's
    if len(c.R):
        a, b = c.rgrid.boxes(c.rq.min(1), c.rq.max(1))
        on = (a < b) & (c.rb[a] != c.rb[b]) & (np.minimum(c.ry[a, 1], c.ry[b, 1]) - np.maximum(c.ry[a, 0], c.ry[b, 0]) > 0.02)
        a, b = a[on], b[on]
        deep = np.full(len(a), np.inf)
        for x in (a, b):
            for e in range(4):
                nn = c.rn[x, e]
                pa, pb = np.einsum("nki,ni->nk", c.rq[a], nn), np.einsum("nki,ni->nk", c.rq[b], nn)
                ov = np.minimum(pa.max(1), pb.max(1)) - np.maximum(pa.min(1), pb.min(1))
                deep = np.minimum(deep, np.where(np.abs(nn).sum(1) > 0, ov, np.inf))
        on = deep > 0.02
        a, b, deep = a[on], b[on], deep[on]
        m = (np.maximum(c.rq[a].min(1), c.rq[b].min(1)) + np.minimum(c.rq[a].max(1), c.rq[b].max(1))) / 2
        y = np.maximum(c.ry[a, 0], c.ry[b, 0])
        scan = from_the_scan(c, c.rb[a], c.rb[b])
        k.numbers["from_the_scan"]["pieces_through_another"] = int(scan.sum())
        a, b, deep, m, y = (x[~scan] for x in (a, b, deep, m, y))
        k.fail("a piece through another building's piece", c.rb[a], np.column_stack([m[:, 0], y, m[:, 1]]),
               [[int(c.rb[v]), str(c.rkind[u]), str(c.rkind[v]), round(float(z), 3)] for u, v, z in zip(a, b, deep)])
    _street(c, k)
    _listed(c, k)
    return k


def _once(rows: np.ndarray) -> np.ndarray:
    on = np.zeros(len(rows), bool)
    if len(rows):
        on[np.unique(rows, axis=0, return_index=True)[1]] = True
    return on


def _street(c: City, k: Check) -> None:
    """Lower than a head over the street: what sticks out further than a hand must be a step or solid."""
    y1 = PLATE + HEAD
    t = np.flatnonzero((c.T[:, :, 1].min(1) < y1 - 0.005) & ((c.part != FAR) | (c.off > 0.02)) & (c.owner > 0))
    p, i = [], []
    for u in range(3):
        a, b = c.T[t, u], c.T[t, (u + 1) % 3]
        p.append(a)
        i.append(np.where(a[:, 1] < y1, np.arange(len(t)), -1))
        x = (a[:, 1] - y1) * (b[:, 1] - y1) < 0
        f = np.where(x, (y1 - a[:, 1]) / np.where(x, b[:, 1] - a[:, 1], 1), 0)
        p.append(a + (b - a) * f[:, None])
        i.append(np.where(x, np.arange(len(t)), -1))
    p, i = np.concatenate(p), np.concatenate(i)
    p, i = p[i >= 0], i[i >= 0]
    d, _ = c.plans.signed(p[:, [0, 2]], c.owner[t[i]] - 1)
    out, where = np.full(len(t), -np.inf), np.zeros((len(t), 3))
    order = np.argsort(d, kind="stable")
    out[i[order]], where[i[order]] = d[order], p[order]
    r = c.piece[t]
    step = (r >= 0) & np.isin(np.where(r >= 0, c.rkind[np.maximum(r, 0)] if len(c.R) else "", ""), ["step"])
    solid = (r >= 0) & (c.rsolid[np.maximum(r, 0)] if len(c.R) else False)
    bad = (out > OUT + 0.005) & ~step & ~solid
    order = np.lexsort((-out, np.where(r >= 0, r, -c.owner[t] - 1)))        # the furthest of each piece
    x = np.where(r >= 0, r, -c.owner[t] - 1)[order]
    first = order[np.append(True, x[1:] != x[:-1])] if len(x) else order
    f = first[bad[first]]
    k.fail("low over the street and not solid", c.owner[t[f]], where[f], [[_kind(c, x), round(float(z), 3)] for x, z in zip(t[f], out[f])])
    k.numbers["low_over_the_street"] = {"triangles": int((out > OUT + 0.005).sum()), "steps": int((step & (out > OUT + 0.005)).sum()),
                                        "solid": int((solid & ~step & (out > OUT + 0.005)).sum()), "max_out": float(out[~step].max(initial=0))}


def _listed(c: City, k: Check) -> None:
    """The list of pieces against the mesh, both ways."""
    # A wall or roof on no list stands over its own house: not by its middle alone, a tower may stand over a notch or over the
    # house next door with one corner. Whose it is was guessed: on the line between two houses it may be either's, but one's whole.
    far, off = np.flatnonzero((c.piece < 0) & (c.part == FAR) & (c.owner > 0)), c.off.copy()
    p = np.stack([0.2 * c.mid[far] + 0.8 * c.T[far, u] for u in range(3)] + [c.mid[far]], 1)[..., [0, 2]]
    over = lambda x, b: c.plans.signed(p[x].reshape(-1, 2), np.repeat(b, 4))[0].reshape(-1, 4).max(1)
    d = over(np.arange(len(far)), c.owner[far] - 1)
    x = np.flatnonzero(d > 0.03)
    i, b = c.plans.inside(p[x].reshape(-1, 2), -0.03)             # the other houses it stands over with a corner
    if len(i):
        i, b = np.unique(np.stack([i // 4, b], 1), axis=0).T
        np.minimum.at(d, x[i], over(x[i], b))
    off[far] = d
    t = np.flatnonzero((c.piece < 0) & ((c.part != FAR) | (off > 0.03)))
    if len(t):
        n = int(c.W.max()) + 1
        e = np.concatenate([c.W[t][:, [0, 1]], c.W[t][:, [1, 2]]])
        _, lab = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)), directed=False)
        one = _once(lab[c.W[t, 0]][:, None])
        k.fail("drawn but not in `relief`", c.owner[t[one]], c.mid[t[one]], [f"{PARTS[c.part[x]]}, {round(float(off[x]), 2)} m out" for x in t[one]])
    k.numbers["relief"] = {"listed": len(c.R), "triangles_not_listed": len(t)}
    if not len(c.R):
        return
    # each entry: the triangles that lie whole inside it fill it, side to side and top to bottom
    x = np.flatnonzero((c.part != FAR) | ~c.onwall)
    i, r = c.rgrid.at(c.mid[x][:, [0, 2]])
    on = np.ones(len(i), bool)
    for u in range(3):
        on[on] = _in_prism(c, c.T[x[i[on]], u], r[on], 0.03)
    i, r = x[i[on]], r[on]
    u = unit(c.rq[:, 1] - c.rq[:, 0])
    v = np.stack([-u[:, 1], u[:, 0]], 1)
    worst, seen = np.zeros(len(c.R)), np.zeros(len(c.R), bool)
    seen[r] = True
    for ax in (u, v, None):
        if ax is None:
            q = c.T[i][:, :, 1]
            want = c.ry
        else:
            q = np.einsum("nki,ni->nk", c.T[i][:, :, [0, 2]], ax[r])
            w = np.einsum("nki,ni->nk", c.rq, ax)
            want = np.stack([w.min(1), w.max(1)], 1)
        lo, hi = np.full(len(c.R), np.inf), np.full(len(c.R), -np.inf)
        np.minimum.at(lo, r, q.min(1))
        np.maximum.at(hi, r, q.max(1))
        worst = np.maximum(worst, np.where(seen, np.maximum(lo - want[:, 0], want[:, 1] - hi), 0))
    m = np.column_stack([c.rq.mean(1)[:, 0], c.ry.mean(1), c.rq.mean(1)[:, 1]])
    k.fail("in `relief` but not drawn", c.rb[~seen], m[~seen], c.rkind[~seen].tolist())
    bad = seen & (worst > TOL)
    k.fail("drawn smaller than `relief` says", c.rb[bad], m[bad], [[str(a), round(float(b), 3)] for a, b in zip(c.rkind[bad], worst[bad])])
    k.numbers["relief"]["by_kind"] = {str(a): int(b) for a, b in zip(*np.unique(c.rkind, return_counts=True))}
    d, _ = c.plans.signed(c.rq.reshape(-1, 2), np.repeat(np.clip(c.rb - 1, 0, len(c.plans.count) - 1), 4))
    k.numbers["relief"]["max_out_of_its_footprint"] = float(np.where(np.repeat(c.rb, 4) > 0, d, 0).max(initial=0))
    ours = np.arange(len(c.R)) < len(c.R) - len(c.street)
    wrong = ours & ((c.rb < 1) | (c.rb > len(c.buildings)))
    k.fail("relief of a building there is not", c.rb[wrong], m[wrong])


def scale(c: City) -> Check:
    k = Check("scale", c)
    P = c.plans
    fl = np.array([int(b.get("floors", 0)) for b in c.buildings])
    num = np.arange(1, len(fl) + 1)
    bad = (fl < 1) | (c.h / np.maximum(fl, 1) < STOREY - 0.01)
    k.fail("a storey lower than 2.2 m (h / floors)", num[bad], P.mid[bad], (c.h / np.maximum(fl, 1))[bad])
    listed = [b.get("storeys") for b in c.buildings]              # where every storey's height is listed: as many as floors, together `h`, none under 2.2 m
    bad = np.array([v is not None and (len(v) != n or abs(sum(v) - h) > 0.01 or min(v, default=0) < STOREY - 0.01) for v, n, h in zip(listed, fl, c.h)], bool)
    k.fail("storeys that are not the building's", num[bad], P.mid[bad], [listed[i] for i in np.flatnonzero(bad)])
    # as drawn: how many metres of wall one tile covers, up and along
    names = np.array((c.tiles or []) + ["?"] * (64 - len(c.tiles or [])))
    t = np.flatnonzero((c.part != CUT) & (np.abs(c.front[:, 1]) < 0.1) & (c.twice > 2e-6) & np.isin(names[c.layer], WINDOW_TILES))
    up, along = metres_a_tile(c.T[t], c.UV[c.I[t]], c.front[t])
    nm = names[c.layer[t]]
    bad = (up < STOREY - 0.01) | (up > STOREY_MAX)
    k.fail("a storey drawn lower than 2.2 m or over 6 m", c.owner[t[bad]], c.mid[t[bad]], np.round(up[bad], 3))
    # the list against the drawing: below the roof a storey's picture stands on a floor of the list, on the ground or on a step
    each = [b.get("storeys") or [h / max(n, 1)] * max(n, 1) for b, n, h in zip(c.buildings, fl, c.h)]
    floor = np.full((len(each), max(map(len, each), default=0) + 1), np.inf)
    for i, v in enumerate(each):
        floor[i, :len(v) + 1] = np.concatenate([[0.0], np.cumsum(v)])
    own = np.maximum(c.owner[t], 1) - 1
    v = c.UV[c.I[t]][:, :, 1].mean(1)
    with np.errstate(invalid="ignore"):
        foot = c.mid[t, 1] - PLATE - (np.ceil(v - 1e-3) - v) * up
        off = np.where((foot > -TOL) & (foot < STEP_H + TOL), 0.0, np.abs(foot[:, None] - floor[own]).min(1))
        bad = (c.owner[t] > 0) & (foot < c.h[own] - TOL) & (off > TOL)
    k.fail("a storey drawn elsewhere than listed", c.owner[t[bad]], c.mid[t[bad]], np.round(foot[bad], 3))
    ow = np.array([DOOR_TILES.get(x, (0, 0))[0] / 256 for x in nm])
    oh = np.array([(256 - DOOR_TILES[x][1]) / 256 if x in DOOR_TILES else 0 for x in nm])
    dr = ow > 0
    with np.errstate(invalid="ignore"):
        dw, dh = ow * along, oh * up
    belfry = np.array([b.get("roof") == "catedral" for b in c.buildings])[np.maximum(c.owner[t], 1) - 1] & (c.mid[t, 1] > PLATE + c.h[np.maximum(c.owner[t], 1) - 1])
    dr &= ~belfry & np.isfinite(dw) & np.isfinite(dh)
    bad = dr & ((dw < DOOR_W - 0.01) | (dh < DOOR_H - 0.01))
    k.fail("a door drawn under 0.85 x 2.0 m", c.owner[t[bad]], c.mid[t[bad]], [[a, round(float(b), 3), round(float(d), 3)] for a, b, d in zip(nm[bad], dw[bad], dh[bad])])
    k.numbers["storeys"] = {"floors": {str(a): int(b) for a, b in zip(*np.unique(fl, return_counts=True))}, "h_a_floor": _range(c.h / np.maximum(fl, 1)),
                            "drawn_m": _range(up), "bay_drawn_m": _range(along)}
    k.numbers["doors_drawn"] = {"triangles": int(dr.sum()), "wide_m": _range(dw[dr]), "high_m": _range(dh[dr])}
    _doors(c, k, names)
    return k


def metres_a_tile(T: np.ndarray, uv: np.ndarray, n: np.ndarray):
    """On an upright face: the metres one tile covers up it and along it."""
    d = unit(np.stack([n[:, 2], np.zeros(len(n)), -n[:, 0]], 1))
    s = np.einsum("nki,ni->nk", T - T[:, :1], d)
    y = T[:, :, 1] - T[:, :1, 1]
    det = s[:, 1] * y[:, 2] - s[:, 2] * y[:, 1]
    du, dv = uv[:, 1:] - uv[:, :1], uv[:, 1:] - uv[:, :1]
    with np.errstate(divide="ignore", invalid="ignore"):
        us = (du[:, 0, 0] * y[:, 2] - du[:, 1, 0] * y[:, 1]) / det
        vy = (s[:, 1] * dv[:, 1, 1] - s[:, 2] * dv[:, 0, 1]) / det
        return np.where(np.abs(vy) > 1e-6, 1 / np.abs(vy), np.inf), np.where(np.abs(us) > 1e-6, 1 / np.abs(us), np.inf)


def _range(v) -> list:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [round(float(x), 3) for x in (v.min(), np.median(v), v.max())] if len(v) else []


def _doors(c: City, k: Check, names) -> None:
    P = c.plans
    D = [d for d in c.of(c.doors)]
    k.numbers["doors"] = {"listed": len(D), "buildings_without": len(c.of(c.buildings)) - len({int(d["b"]) for d in D})}
    if not D:
        if len(c.of(c.buildings)):
            k.fail("no doors at all")
        return
    b = np.array([int(d["b"]) for d in D])
    known = (b >= 1) & (b <= len(P.count))
    k.fail("door of a building there is not", b[~known], np.array([d["at"] for d in D], float)[~known])
    D = [d for d, x in zip(D, known) if x]
    b = b[known]
    at, out = np.array([d["at"] for d in D], float), np.array([d["out"] for d in D], float)
    w, h, step = (np.array([float(d.get(x, 0) or 0) for d in D]) for x in ("w", "h", "step"))
    k.numbers["doors"].update(wide_m=_range(w), high_m=_range(h), step_m=_range(step[step > 0]), with_step=int((step > 0).sum()),
                              kinds={str(a): int(n) for a, n in zip(*np.unique([d.get("kind", "") for d in D], return_counts=True))})
    bad = (w < DOOR_W - 1e-6) | (h < DOOR_H - 1e-6)
    k.fail("a door under 0.85 x 2.0 m", b[bad], at[bad], np.stack([w, h], 1)[bad])
    bad = step > STEP_H + 1e-6
    k.fail("a step higher than the hero's 0.36 m", b[bad], at[bad], step[bad])
    bad = np.abs(np.hypot(*out.T) - 1) > 0.01
    k.fail("`out` is not of length 1", b[bad], at[bad])
    # on a wall of its own that looks its way, or set back in the porch behind the front one
    fr, porch, _ = _set_back(c)
    wall = np.full(len(D), -1)
    i, j = expand(P.count[b - 1])
    e = P.first[b - 1][i] + j
    q = at[i][:, [0, 2]] - P.A[e]
    dn = (q * P.n[e]).sum(1)
    s = (q * P.D[e]).sum(1) / np.maximum(P.L[e], 1e-9)
    in_porch = (e == fr[b[i] - 1]) & (porch[b[i] - 1] > 0) & (np.abs(dn + porch[b[i] - 1]) < TOL + 0.02)
    on = ((np.abs(dn) < TOL + 0.02) | in_porch) & ((P.n[e] * out[i]).sum(1) > 0.98) & (s - w[i] / 2 > -TOL) & (s + w[i] / 2 < P.L[e] + TOL)
    wall[i[on]] = e[on]
    bad = wall < 0
    k.fail("a door that is not on a wall of its building, or wider than it", b[bad], at[bad])
    # its foot: at the height the list says, and on what is solid there; from there out to the street no rise over a step
    foot = np.abs(at[:, 1] - PLATE - step)
    k.fail("a door's foot is not at its step or the plate", b[foot > 0.03], at[foot > 0.03], foot[foot > 0.03])
    o3 = np.column_stack([out[:, 0], np.zeros(len(D)), out[:, 1]])
    side = np.column_stack([-out[:, 1], np.zeros(len(D)), out[:, 0]])
    far = np.array([0.12, 0.3, 0.45, 0.6, 0.8, 1.0, 1.3, 1.6, 2.0, 2.5, 3.0])
    q = (at[:, None] + o3[:, None] * far[None, :, None]).reshape(-1, 3)
    q[:, 1] = np.repeat(at[:, 1], len(far)) + 0.45
    t, _, _ = c.solid.cast(q, np.tile([0.0, -1.0, 0.0], (len(q), 1)), q[:, 1] - PLATE + 1e-6)
    floor = np.maximum(np.where(np.isfinite(t), q[:, 1] - t, PLATE), PLATE).reshape(len(D), -1) - PLATE
    bad = np.abs(floor[:, 0] + PLATE - at[:, 1]) > 0.03
    k.fail("a door that does not open onto solid ground at its foot", b[bad], at[bad], np.stack([at[:, 1] - PLATE, floor[:, 0]], 1)[bad])
    rise = np.maximum(-np.diff(floor, axis=1), 0).max(1)
    k.fail("a step higher than the hero's 0.36 m", b[rise > STEP_H + 1e-3], at[rise > STEP_H + 1e-3], rise[rise > STEP_H + 1e-3])
    up = np.cumprod(floor > 0.03, axis=1).astype(bool)            # how far the raised ground goes on without a break
    deep = np.where(up.any(1), far[np.maximum(up.sum(1) - 1, 0)], 0.0)
    # what is drawn there: a ray at the door's middle meets a door's picture where the door is said to be
    eye = at + o3 * 0.30 + [0, 1.0, 0] + side * 0.07
    t, tri, front = c.skin.cast(eye, -o3, 0.45)
    lay = np.where(tri >= 0, names[c.layer[np.maximum(tri, 0)]], "")
    isdoor = np.isin(lay, list(DOOR_TILES))
    bad = ~isdoor | (np.abs(t - 0.30) > 0.12)
    k.fail("no door drawn where one is listed", b[bad], at[bad], lay[bad].tolist())
    u = np.flatnonzero(~bad)
    if len(u):
        up, along = metres_a_tile(c.T[tri[u]], c.UV[c.I[tri[u]]], c.front[tri[u]])
        ow = np.array([DOOR_TILES[x][0] / 256 for x in lay[u]]) * along
        oh = np.array([(256 - DOOR_TILES[x][1]) / 256 for x in lay[u]]) * up
        crown = np.array([(256 - CROWN.get(x, DOOR_TILES[x][1])) / 256 for x in lay[u]]) * up
        off = (np.abs(ow - w[u]) > 0.10) | ((np.abs(oh - h[u]) > 0.10) & (np.abs(crown - h[u]) > 0.10))
        k.fail("a door listed in another size than it is drawn", b[u][off], at[u][off], np.stack([w[u], ow, h[u], oh], 1)[off])
        k.numbers["doors"]["drawn_and_listed_agree"] = int((~off).sum())
    _over_steps(c, k, b, at, o3, side, w, step, deep)
    # free ground: from the wall, or from the edge of a step too short to stand on, FREE metres out and the hero's width
    # beside the middle, nothing solid; what narrows the door's own width further out is counted
    reach = np.where(deep < FREE, deep, 0.0) + FREE
    hw = np.minimum(w, 1.0) / 2 - 0.04
    lat = np.array([-1.0, -0.5, 0.02, 0.5, 1.0])
    ys = np.array([STEP_H + 0.06, 0.9, 1.35, 1.72])
    base = at + o3 * 0.03
    o = (base[:, None, None] + side[:, None, None] * (hw[:, None] * lat)[:, :, None, None]).repeat(len(ys), 2)
    o[..., 1] = at[:, 1][:, None, None] + ys[None, None, :]
    n = len(D)
    t, tri, _ = c.solid.cast(o.reshape(-1, 3), np.repeat(o3, len(lat) * len(ys), 0), np.repeat(reach - 0.03, len(lat) * len(ys)))
    room = np.where(np.isfinite(t), t + 0.03, np.inf).reshape(n, len(lat), len(ys)).min(2)
    mid = np.abs(hw[:, None] * lat) <= HERO_R + 0.03
    bad = np.where(mid, room, np.inf).min(1) < reach - 1e-6
    near_ = np.where(mid[:, :, None], np.where(np.isfinite(t), t + 0.03, np.inf).reshape(n, len(lat), len(ys)), np.inf).reshape(n, -1)
    j = near_.argmin(1) + np.arange(n) * near_.shape[1]
    block = _nearest(c, (o.reshape(-1, 3) + np.repeat(o3, len(lat) * len(ys), 0) * (np.where(np.isfinite(t), t, 0) + 0.01)[:, None])[j])
    k.fail("less than 0.6 m of free ground in front of a door", b[bad], at[bad], [[round(float(x), 3), "to building", int(y)] for x, y in zip(near_.min(1)[bad], block[bad])])
    k.numbers["doors"]["narrowed_at_one_side"] = int((~bad & (room.min(1) < reach - 1e-6)).sum())
    f = (at[:, None] + o3[:, None] * np.linspace(0.05, 1, 8)[None, :, None] * reach[:, None, None])[..., [0, 2]].reshape(-1, 2)
    i, x = P.inside(f, 0.01)
    d = i // 8
    other = x + 1 != b[d]
    into = np.zeros(n, bool)
    into[d[other]] = True
    k.fail("a door that opens into another building", b[into & ~bad], at[into & ~bad])
    # and a way there from the street, as wide as the hero
    way = c.walk = getattr(c, "walk", None) or Walk(c)
    p = at + o3 * (reach - FREE + 0.32)[:, None]
    r = way.region(p[:, [0, 2]])
    cut_off = ~np.isin(r, way.street) & ~bad
    k.fail("no way from the street to a door", b[cut_off], at[cut_off])
    k.numbers["doors"]["reached_from_the_street"] = int(np.isin(r, way.street).sum())
    # a front door that looks at a wall a few steps away
    t, _, _ = c.solid.cast(at + o3 * 0.05 + [0, 1.2, 0], o3, 3.0)
    nm = np.array([bool(c.buildings[x - 1].get("name")) for x in b])
    k.numbers["doors"]["another_wall_within_3_m"] = {"all": int(np.isfinite(t).sum()), "named": [[int(x), round(float(y) + 0.05, 2)] for x, y, z in zip(b, t, nm) if z and np.isfinite(y)]}
    # one front door a building with a wall long enough, on the wall said to be the front
    front_edge = np.where(fr[b - 1] >= 0, fr[b - 1], -2)
    onfront = np.zeros(len(P.count), bool)
    onfront[b[(wall == front_edge)] - 1] = True
    has_front = fr >= 0
    bad = has_front & ~onfront
    if c.block is not None:
        bad &= c.block
    k.fail("no door on the wall said to be the front", num_of(bad), P.mid[bad])
    longest = np.maximum.reduceat(P.L, P.first)
    nodoor = np.ones(len(P.count), bool)
    nodoor[b - 1] = False
    if c.block is not None:
        nodoor &= c.block
    k.numbers["doors"]["none_though_a_wall_is_over_1.5_m"] = int((nodoor & (longest > 1.5)).sum())


def _over_steps(c: City, k: Check, b, at, o3, side, w, step, deep) -> None:
    """Over a door's step higher than 8 cm, and half a metre round it, nothing solid lower than 2.20 m but the step, a post or a
    railing (hero-qa found it: lifted by the step, the hero's head meets it)."""
    x = np.flatnonzero(step > 0.08)
    k.numbers["doors"]["steps_over_8_cm"] = len(x)
    if not len(x):
        return
    u = np.arange(-1.2, 1.21, 0.12)
    v = np.concatenate([[0.04], np.arange(0.12, 3.6, 0.12)])
    U, V = np.meshgrid(u, v)
    U, V = U.ravel(), V.ravel()
    i = np.repeat(x, len(U))
    U, V = np.tile(U, len(x)), np.tile(V, len(x))
    on = (np.abs(U) <= w[i] / 2 + 0.5) & (V <= np.minimum(np.maximum(deep[i], 0.3), 3.0) + 0.5)
    i, U, V = i[on], U[on], V[on]
    o = at[i] * [1, 0, 1] + o3[i] * V[:, None] + side[i] * U[:, None]
    o[:, 1] = PLATE + 0.45
    t, tri, _ = c.solid.cast(o, np.tile([0.0, 1.0, 0.0], (len(o), 1)), CLEAR - 0.45 - 0.005)
    hit = np.flatnonzero(tri >= 0)
    hit = hit[~buried(c, o[hit], 0.0)]
    top = o[hit] + np.column_stack([np.zeros(len(hit)), t[hit], np.zeros(len(hit))])
    a, tr = c.skin.near(top, 0.06)                                # what is drawn there
    slim = np.zeros(len(hit), bool)
    pc = c.piece[tr]
    slim[a[(pc >= 0) & np.isin(c.rkind[np.maximum(pc, 0)] if len(c.R) else np.zeros(len(pc), "U1"), ["post", "rail", "step", "lamp"])]] = True
    hit, top = hit[~slim], top[~slim]
    order = np.lexsort((top[:, 1], i[hit]))
    hit, top = hit[order], top[order]
    one = np.append(True, i[hit][1:] != i[hit][:-1]) if len(hit) else np.zeros(0, bool)
    k.fail("something solid lower than 2.20 m over a door's step", b[i[hit[one]]], top[one], top[one][:, 1] - PLATE)


def num_of(mask: np.ndarray) -> np.ndarray:
    return np.flatnonzero(mask) + 1


class Walk:
    """The plate as the hero finds it: squares of 0.1 m he can stand in, and which of them hang together."""

    CELL = 0.1

    def __init__(self, c: City):
        P, k = c.plans, self.CELL
        self.o = np.minimum(P.lo.min(0), 0) * 0 + P.lo.min(0) - 6.0
        n = np.ceil((P.hi.max(0) + 6.0 - self.o) / k).astype(int)
        self.n = n
        wall = np.zeros((n[1], n[0]), bool)
        for y in (0.45, 0.75, 1.05, 1.4, 1.75):
            a, b = slice_at(c.S, PLATE + y)
            L = np.hypot(*(b - a).T)
            i, q = expand(np.maximum(np.ceil(L / (k * 0.4)), 1).astype(np.int64) + 1)
            m = np.maximum(np.ceil(L / (k * 0.4)), 1)
            p = ((a[i] + (b - a)[i] * (q / m[i])[:, None] - self.o) / k).astype(np.int64)
            on = ((p >= 0) & (p < n)).all(1)
            wall[p[on, 1], p[on, 0]] = True
        self.wall = wall
        lab, _ = ndimage.label(~wall)
        self.out = lab == lab[0, 0]                               # what the open air reaches, however narrow
        y, x = np.mgrid[-2:3, -2:3]
        body = ndimage.binary_dilation(wall, x * x + y * y <= (HERO_R / k) ** 2 + 0.5)
        self.lab, m = ndimage.label(~body)
        size = np.bincount(self.lab.ravel())
        road = []
        for r in c.scan.get("roads", []):
            p = np.asarray(r["pts"], float) * SCAN
            for u, v in zip(p[:-1], p[1:]):
                q = max(int(np.hypot(*(v - u)) / 1.0), 1)
                road.append(u + (v - u) * (np.arange(q) / q)[:, None])
        got = self.region(np.concatenate(road)) if road else np.zeros(0, int)
        n_road = np.bincount(got, minlength=len(size))
        size[0] = n_road[0] = 0
        self.street = np.unique(np.append(np.flatnonzero((n_road >= 5) & (size > 2000)), int(np.argmax(size)) if m else -1))
        self.free_m2 = float((~body).sum()) * k * k

    def region(self, p: np.ndarray) -> np.ndarray:
        q = ((p - self.o) / self.CELL).astype(np.int64)
        on = ((q >= 0) & (q < self.n)).all(1)
        q = np.where(on[:, None], q, 0)
        r = np.where(on, self.lab[q[:, 1], q[:, 0]], 0)
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):              # a square that a corner grazes: its neighbour
            z = np.clip(q + d, 0, self.n - 1)
            r = np.where((r == 0) & on, self.lab[z[:, 1], z[:, 0]], r)
        return r


def slice_at(T: np.ndarray, y: float) -> tuple[np.ndarray, np.ndarray]:
    """The segments [x, z] where a level plane cuts the triangles."""
    if not len(T):
        return np.zeros((0, 2)), np.zeros((0, 2))
    d = T[:, :, 1] - y
    up = d > 0
    t = np.flatnonzero(up.any(1) & ~up.all(1))
    T, d, up = T[t], d[t], up[t]
    lone = np.where(up.sum(1) == 1, np.argmax(up, 1), np.argmin(up, 1))
    r = np.arange(len(t))
    a = T[r, lone]
    da = d[r, lone]
    out = []
    for k in (1, 2):
        o = (lone + k) % 3
        f = da / (da - d[r, o])
        out.append((a + (T[r, o] - a) * f[:, None])[:, [0, 2]])
    return out[0], out[1]


def ground(c: City) -> Check:
    k = Check("ground", c)
    W = _wall_lines(c)
    e, ib = W["edge"], W["b"]
    fr, porch, terrace = _set_back(c)
    need0 = np.maximum(PLATE + 0.005, np.where(np.isfinite(W["hidden_to"]), W["hidden_to"], -np.inf))
    need1 = PLATE + c.h[ib] - TOL
    front = e == fr[ib]
    bare, at, _, low = union(W["col"], W["y0"], W["y1"], len(e), need0, np.maximum(need1, need0))
    # the opening of a porch begins at its floor, or where the wall of a lower neighbour ends that hides the rest of it
    is_porch = (bare > 0.02) & _beside(c, W, porch) & (at < np.maximum(PLATE + STEP_H, need0) + 0.02) & (at + bare < PLATE + c.storey_low[ib] + TOL)
    # beside the front it is open as high as the front is, and over its whole depth (all but the corners' posts): else it is a hole
    lintel = np.full(len(c.buildings), np.inf)
    for b in np.unique(ib[is_porch & front]):
        lintel[b] = np.median((at + bare)[is_porch & front & (ib == b)])
    is_porch &= front | (np.abs(at + bare - lintel[ib]) < 0.02)
    inside = _beside(c, W, porch - 2 * TOL) & ~front & (_behind_front(c, W) > 0.2) & (need0 < lintel[ib] - 0.02)
    is_porch &= front | ~np.isin(e, np.unique(e[inside & ~is_porch]))
    is_terrace = _beside(c, W, terrace) & (at + bare > need1 - 0.02) & (at > PLATE + c.h[ib] - c.storey_top[ib] - TOL)
    hole = (bare > 0.02) & ~is_porch & ~is_terrace
    foot = hole & (at < PLATE + 0.02)
    p = np.column_stack([W["foot"][:, 0], at, W["foot"][:, 1]])
    k.fail("a wall that does not reach the plate", ib[foot] + 1, p[foot], bare[foot])
    k.fail("a hole in a wall", ib[hole & ~foot] + 1, p[hole & ~foot], bare[hole & ~foot])
    k.numbers["wall_lines"] = {"looked_at": len(e), "hidden_by_a_neighbour": int((need0 >= need1).sum()), "open_porch": int(is_porch.sum()), "open_beside_it": int((is_porch & ~front).sum()),
                               "set_back": int((is_terrace & (bare > 0.02)).sum()), "lowest_m": float(np.min(low[np.isfinite(low)], initial=9))}
    walls = Skin(c.T[c.part == FAR])
    _behind(c, k, W, is_porch & front, porch, PLATE + 1.4, "no wall behind the porch", walls)
    _behind(c, k, W, (is_terrace & front & (bare > 0.02)), terrace, None, "no wall behind the terrace", walls)
    _floats(c, k)
    return k


def _behind(c: City, k: Check, W: dict, on: np.ndarray, deep: np.ndarray, y, what: str, skin: Skin) -> None:
    """Through an opening in the front: the wall set back must be met."""
    i = np.flatnonzero(on)
    if len(i):                                                    # beside a slanting corner a line runs out of the house before it gets there
        n = c.plans.n[W["edge"][i]]
        q, b = c.plans.inside(W["foot"][i] - n * (deep[W["b"][i]] + 0.03)[:, None], 0.0)
        there = np.zeros(len(i), bool)
        there[q[b == W["b"][i][q]]] = True
        i = i[there]
    if not len(i):
        return
    e, ib = W["edge"][i], W["b"][i]
    n = c.plans.n[e]
    into = -np.column_stack([n[:, 0], np.zeros(len(i)), n[:, 1]])
    o = np.column_stack([W["foot"][i][:, 0], np.full(len(i), y) if y is not None else PLATE + c.h[ib] - 0.45, W["foot"][i][:, 1]])
    t, tri, front = skin.cast(o + into * 0.05, into, deep[ib] + 0.6)                       # from inside the front's line: on it a neighbour's wall may stand
    t = t + 0.07                                                  # 2 cm more than from the front's line, as the lines below take it
    bad = ~np.isfinite(t) | ((tri >= 0) & ~front & (skin is not c.solid))
    k.fail(what, ib[bad] + 1, o[bad], np.where(np.isfinite(t), t - 0.02, -1)[bad])
    for x in np.unique(ib):
        m = float(np.median(t[ib == x])) - 0.02
        if np.isfinite(m) and abs(m - deep[x]) > TOL and (y is None or y > PLATE + 1.0):      # lower down a railing is met first
            k.fail(what.replace("no", "a") + " that stands elsewhere than listed", x + 1, o[ib == x][0], [m, float(deep[x])])


def _floats(c: City, k: Check) -> None:
    """Pieces by what they touch (2 cm): each must hang together with the plate, and relief with its own building."""
    # corners welded, but one building's relief never with another's: neighbours share corners
    who = np.where(c.part == FAR, 0, np.maximum(c.owner, 0))
    many = len(c.buildings) + 1
    key, W = np.unique(c.W * many + who[:, None], return_inverse=True)
    W = W.reshape(-1, 3)
    n = len(key)
    at = np.zeros((n, 3))
    at[W] = c.T
    e = np.concatenate([W[:, [0, 1]], W[:, [1, 2]]])
    m, lab = connected_components(coo_matrix((np.ones(len(e), np.int8), (e[:, 0], e[:, 1])), (n, n)), directed=False)
    tl = lab[W[:, 0]]
    first = np.zeros(m, np.int64)
    first[tl[::-1]] = np.arange(len(tl))[::-1]
    own = np.zeros(m, np.int64)                                   # 0: walls and roofs, else whose relief
    own[tl] = who
    # corners, and the middles of long edges, against every face of another piece
    u = np.unique(np.sort(np.concatenate([W[:, [0, 1]], W[:, [1, 2]], W[:, [2, 0]]]), 1), axis=0)
    lng = u[np.linalg.norm(at[u[:, 0]] - at[u[:, 1]], axis=1) > 0.4]
    p = np.concatenate([at, (at[lng[:, 0]] + at[lng[:, 1]]) / 2])
    pl = np.concatenate([lab, lab[lng[:, 0]]])
    i, j = c.skin.near(p, 0.02, lambda i, j: pl[i] == tl[j])
    low = p[:, 1] < PLATE + 0.02
    a, b = np.concatenate([pl[i], np.full(low.sum(), m)]), np.concatenate([tl[j], pl[low]])
    _, g = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, b)), (m + 1, m + 1)), directed=False)
    x = u[(g[lab[u[:, 0]]] != g[m])]                              # the edges of what hangs by nothing yet: do they go through a face?
    if len(x):
        d = at[x[:, 1]] - at[x[:, 0]]
        L = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
        far = L.copy()
        o = at[x[:, 0]].copy()
        for _ in range(4):                                        # its own faces do not count: go on behind them
            t, tri, _ = c.skin.cast(o, d / L[:, None], np.maximum(far, 1e-6))
            hit = tri >= 0
            other = hit & (tl[np.maximum(tri, 0)] != lab[x[:, 0]])
            a, b = np.append(a, lab[x[other, 0]]), np.append(b, tl[tri[other]])
            i = np.concatenate([i, x[other, 0]])                  # and it is held by it, as if a corner touched it
            j = np.concatenate([j, tri[other]])
            step = np.where(hit, t + 1e-4, 0)
            o, far = o + d / L[:, None] * step[:, None], np.where(hit & ~other, far - step, 0)
        _, g = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, b)), (m + 1, m + 1)), directed=False)
    loose = np.flatnonzero(g[:m] != g[m])
    lo = np.full(m, np.inf)
    np.minimum.at(lo, lab, at[:, 1])
    cen = np.stack([np.bincount(lab, at[:, i], m) / np.maximum(np.bincount(lab, minlength=m), 1) for i in range(3)], 1)[loose]
    cen[:, 1] = lo[loose] - 0.001
    fall, _, _ = c.skin.cast(cen, np.tile([0.0, -1.0, 0.0], (len(cen), 1)), np.maximum(cen[:, 1] - PLATE, 0.001) + 1e-6)
    fall = np.where(np.isfinite(fall), fall, cen[:, 1] - PLATE)
    k.fail("floats", c.owner[first[loose]], cen, [[_kind(c, x), "gap below", round(float(y), 3)] for x, y in zip(first[loose], fall)])
    # relief holds when it touches a wall or roof of its own building or stands on the plate, and what touches it holds too
    held = np.zeros(m, bool)
    held[pl[low & (own[pl] > 0)]] = True
    on = (own[pl[i]] > 0) & (c.part[j] == FAR) & (c.owner[j] == own[pl[i]])
    held[pl[i[on]]] = True
    f = np.flatnonzero(c.part == FAR)
    corner = np.zeros(n, np.int64)                                # whose wall a corner is of
    corner[W[f].ravel()] = np.repeat(c.owner[f], 3)
    corner = np.concatenate([corner, corner[lng[:, 0]]])
    on = (own[pl[i]] == 0) & (own[tl[j]] > 0) & (corner[i] == own[tl[j]])
    held[tl[j[on]]] = True
    rel = np.flatnonzero(own > 0)
    if len(rel):
        on = (own[pl[i]] > 0) & (own[pl[i]] == own[tl[j]])
        _, h = connected_components(coo_matrix((np.ones(on.sum(), np.int8), (pl[i[on]], tl[j[on]])), (m, m)), directed=False)
        good = np.zeros(h.max() + 1, bool)
        good[h[held]] = True
        bad = rel[~good[h[rel]] & (g[rel] == g[m])]
        k.fail("touches only another building", c.owner[first[bad]], c.mid[first[bad]], [_kind(c, x) for x in first[bad]])
    kinds = {}
    for x, y in zip(first[loose], fall):
        kinds.setdefault(_kind(c, x), []).append(float(y))
    k.numbers["pieces"] = {"all": int(m), "relief": int(len(rel)), "loose": {a: {"pieces": len(v), "gap_below_m": _range(v)} for a, v in kinds.items()}}


def solid(c: City) -> Check:
    k = Check("solid", c)
    P = c.plans
    k.numbers["triangles"] = len(c.S)
    if not len(c.S):
        k.fail("nothing is solid")
        return k
    # solid but not drawn (the plate is drawn too)
    i, p = lattice(c.S, 1.0, 14)
    q = np.array([[0.96, 0.02, 0.02], [0.02, 0.96, 0.02], [0.02, 0.02, 0.96]])          # and close to every corner
    i, p = np.concatenate([i, np.repeat(np.arange(len(c.S)), 3)]), np.concatenate([p, np.einsum("kj,njd->nkd", q, c.S).reshape(-1, 3)])
    q = p[:, 1] > PLATE + TOL
    on = np.zeros(len(p), bool)
    on[~q] = True
    on[np.flatnonzero(q)[c.skin.touched(p[q], TOL)]] = True
    hid = np.zeros(len(p), bool)
    bad = np.flatnonzero(~on)
    hid[bad] = buried(c, p[bad], 0.05)
    b = _nearest(c, p[bad])
    show = ~hid[bad]
    one = _once(i[bad][:, None])
    k.fail("solid where nothing is drawn", b[show & one], p[bad][show & one])
    k.numbers["solid_points"] = {"looked_at": len(p), "not_on_what_is_drawn": int(show.sum()), "of_those_inside_a_building": int(hid.sum())}
    k.fail("solid inside a building, where nothing is drawn", b[~show & one], p[bad][~show & one])
    # drawn within reach but not solid
    y0, y1 = PLATE + REACH[0], PLATE + REACH[1]
    t = np.flatnonzero((c.T[:, :, 1].max(1) > y0) & (c.T[:, :, 1].min(1) < y1) & (c.twice > 2e-6))
    i, p = lattice(c.T[t], 0.4, 24)
    i = t[i]
    on = (p[:, 1] >= y0) & (p[:, 1] <= y1)
    i, p = i[on], p[on]
    d = np.full(len(p), np.inf)
    wallish = (c.part[i] == FAR) & (np.abs(c.front[i, 1]) < 0.3)
    own = (c.owner[i] > 0) & ~wallish
    d[own] = P.signed(p[own][:, [0, 2]], c.owner[i[own]] - 1)[0]
    d[wallish] = 0.0
    ask = wallish | (d > TOL + 0.005)
    free = np.zeros(len(p), bool)
    x = np.flatnonzero(ask)
    front = p[x] + c.front[i[x]] * 0.06
    fr, porch, _ = _set_back(c)
    free[x] = ~_closed_in(c, front, fr, porch)
    x = np.flatnonzero(free)
    miss = x[~c.solid.touched(p[x], TOL)]
    one = _once(np.column_stack([np.where(c.piece[i[miss]] >= 0, c.piece[i[miss]], -c.owner[i[miss]] - 1), c.piece[i[miss]] * 0]))
    k.fail("drawn within the hero's reach but not solid", c.owner[i[miss]][one], p[miss][one], [[_kind(c, a), round(float(z), 3)] for a, z in zip(i[miss][one], d[miss][one])])
    k.numbers["drawn_points_in_reach"] = {"looked_at": int(len(x)), "not_solid": int(len(miss))}
    _as_listed(c, k)
    _round(c, k, fr, porch)
    # a roof the sky's ray meets: the game looks for free ground from above (free_spot), and would set the hero down inside
    n = len(P.count)
    o, b = [], []
    for z in range(n):
        q = P.mid[z]
        o.append(q)
        b.append(z)
    o, b = np.array(o), np.array(b)
    inn = P.signed(o, b)[0] < -0.05
    o, b = o[inn], b[inn]
    t, _, _ = c.solid.cast(np.column_stack([o[:, 0], np.full(len(o), 200.0), o[:, 1]]), np.tile([0.0, -1.0, 0.0], (len(o), 1)), 199.9 - PLATE)
    bad = ~np.isfinite(t) | (200.0 - t < PLATE + 1.8)
    k.fail("no solid roof: from above the inside looks like the street", b[bad] + 1, o[bad])
    k.numbers["roofs_solid"] = [int((~bad).sum()), len(b)]
    return k


def _as_listed(c: City, k: Check) -> None:
    """`relief` says of each piece whether it is solid: so it is, at any height; and a step always is."""
    if not len(c.R):
        return
    soft_step = (c.rkind == "step") & ~c.rsolid
    m = np.column_stack([c.rq.mean(1)[:, 0], c.ry.mean(1), c.rq.mean(1)[:, 1]])
    k.fail("a step that is not solid", c.rb[soft_step], m[soft_step])
    t = np.flatnonzero((c.piece >= 0) & (c.twice > 2e-6) & ~c.beside)
    i, p = lattice(c.T[t], 0.35, 12)
    r = c.piece[t[i]]
    up = p[:, 1] > PLATE + TOL
    x = np.flatnonzero(c.rsolid[r] & up)
    miss = x[~c.solid.touched(p[x], TOL)]
    miss = miss[~buried(c, p[miss] + c.front[t[i[miss]]] * 0.06)]
    one = _once(r[miss][:, None])
    k.fail("listed as solid but is not", c.rb[r[miss]][one], p[miss][one], c.rkind[r[miss]][one].tolist())
    # soft on the list: the solid must not lie on it, unless it lies on something else there too
    x = np.flatnonzero(~c.rsolid[r] & up & (c.rb[r] > 0))
    x = x[c.solid.touched(p[x], 0.01)]
    x = x[c.plans.signed(p[x][:, [0, 2]], c.rb[r[x]] - 1)[0] > TOL + 0.02]
    hard = lambda _, j: (c.piece[j] >= 0) & ~c.rsolid[np.maximum(c.piece[j], 0)]
    x = x[~c.skin.touched(p[x], TOL + 0.01, hard)]
    one = _once(r[x][:, None])
    k.fail("solid though the list says it is not", c.rb[r[x]][one], p[x][one], c.rkind[r[x]][one].tolist())


def _nearest(c: City, p: np.ndarray) -> np.ndarray:
    """The number of the building each point is in or next to (0: none within 1.9 m)."""
    out = np.zeros(len(p), np.int64)
    i, b, d, _ = c.plans.about(p[:, [0, 2]], 1.9)
    order = np.argsort(-d, kind="stable")
    out[i[order]] = b[order] + 1
    return out


def _closed_in(c: City, p: np.ndarray, fr: np.ndarray, porch: np.ndarray) -> np.ndarray:
    """Whether a point is inside a building where no hero comes: in its footprint, and not in its porch."""
    out = np.zeros(len(p), bool)
    i, b = c.plans.inside(p[:, [0, 2]], 0.0)
    e = np.maximum(fr[b], 0)
    q = p[i][:, [0, 2]] - c.plans.A[e]
    deep = -(q * c.plans.n[e]).sum(1)
    s = (q * c.plans.D[e]).sum(1) / np.maximum(c.plans.L[e], 1e-9)
    inp = (fr[b] >= 0) & (porch[b] > 0) & (deep < porch[b] + 0.01) & (deep > -0.01) & (s > 0) & (s < c.plans.L[e])
    out[i[~inp & (p[i, 1] < PLATE + c.h[b])]] = True
    return out


def _round(c: City, k: Check, fr: np.ndarray, porch: np.ndarray) -> None:
    """Walls closed all round: along every footprint, plate to head, with rays through a porch; and no leak anywhere."""
    P = c.plans
    # solid faces in the plane of a wall, whichever way they look
    m = c.S.mean(1)
    i, b, d, e = P.about(m[:, [0, 2]], 0.1)
    up = np.abs(c.solid.n[i, 1]) < 0.1
    i, b = i[up], b[up]
    j, q = expand(P.count[b])
    i, e = i[j], P.first[b][j] + q
    on = np.abs((P.n[e] * c.solid.n[i][:, [0, 2]]).sum(1)) > 0.985
    i, e = i[on], e[on]
    for u in range(3):
        on = np.abs(((c.S[i, u][:, [0, 2]] - P.A[e]) * P.n[e]).sum(1)) < TOL
        i, e = i[on], e[on]
    W = _wall_lines(c)
    _, _, col, y0, y1 = columns(c, c.S[i], e)
    ib, edge = W["b"], W["edge"]
    need0 = np.maximum(PLATE + 0.05, np.where(np.isfinite(W["hidden_to"]), W["hidden_to"], -np.inf))
    need1 = PLATE + np.minimum(c.h[ib] - TOL, REACH[1])
    bare, at, _, _ = union(col, y0, y1, len(edge), need0, np.maximum(need0, need1))
    is_porch = _beside(c, W, porch)
    hole = (bare > 0.02) & ~is_porch
    p = np.column_stack([W["foot"][:, 0], at, W["foot"][:, 1]])
    k.fail("a wall with a way through it", ib[hole] + 1, p[hole], bare[hole])
    k.numbers["wall_lines"] = {"looked_at": len(edge), "closed": int((bare <= 0.02).sum()), "open_porch": int((is_porch & (bare > 0.02)).sum()), "open": int(hole.sum())}
    for y in (0.4, 1.4):
        _behind(c, k, W, is_porch & (edge == fr[ib]) & (bare > 0.02), porch, PLATE + y, "no solid wall behind the porch", c.solid)
    # rays at the hero's chest from outside, square to every wall: what they meet is the wall, or something in front of it
    n3 = np.column_stack([P.n[edge][:, 0], np.zeros(len(edge)), P.n[edge][:, 1]])
    seen = need0 < PLATE + 0.3
    for y in (0.4, 1.4):
        x = np.flatnonzero(seen & (PLATE + y < need1) & ~is_porch)
        o = np.column_stack([W["foot"][x][:, 0], np.full(len(x), PLATE + y), W["foot"][x][:, 1]]) + n3[x] * 0.25
        t, tri, _ = c.solid.cast(o, -n3[x], 0.25 + TOL)
        bad = ~np.isfinite(t)
        k.fail("a ray at a wall goes through it", ib[x[bad]] + 1, o[bad], np.full(bad.sum(), y))
        k.numbers.setdefault("rays_at_walls", {})[str(y)] = {"rays": len(x), "through": int(bad.sum())}
    # the air: squares of 0.1 m it reaches from the street, and which of them are inside a footprint
    way = c.walk = getattr(c, "walk", None) or Walk(c)
    z, x = np.nonzero(way.out)
    g = Image.new("I", (int(way.n[0]), int(way.n[1])), 0)
    dr = ImageDraw.Draw(g)
    for q, r in enumerate(P.rings):
        dr.polygon([tuple(v) for v in ((r - way.o) / way.CELL)], fill=q + 1)
    g = np.asarray(g)[z, x]
    on = g > 0
    z, x, b = z[on], x[on], g[on].astype(np.int64) - 1
    p = np.column_stack([x + 0.5, z + 0.5]) * way.CELL + way.o
    d, _ = P.signed(p, b)
    on = d < -0.22
    p, b, d = p[on], b[on], d[on]
    inn = _closed_in(c, np.column_stack([p[:, 0], np.full(len(p), PLATE + 1.4), p[:, 1]]), fr, porch + 0.15)
    p, b = p[inn], b[inn]
    one = _once(b[:, None])
    k.fail("the street gets into a building", b[one] + 1, p[one], np.bincount(b, minlength=len(P.count))[b[one]] * way.CELL ** 2)
    k.numbers["buildings_the_street_gets_into"] = int(one.sum())


def cameras(path: Path) -> dict:
    """The fixed cameras of isla/shots.gd: name -> (from, at)."""
    v = r"Vector3\(\s*([-\d.]+),\s*([-\d.]+),\s*([-\d.]+)\)"
    return {m[0]: (np.array(m[1:4], float), np.array(m[4:7], float)) for m in re.findall(r'\["(\w+)",\s*' + v + r",\s*" + v, path.read_text())}


def in_view(lo: np.ndarray, hi: np.ndarray, eye: np.ndarray, at: np.ndarray) -> np.ndarray:
    """Which boxes a camera's five planes do not throw out (as the engine culls: by the box, not by what is in it)."""
    f = unit(at - eye)
    r = unit(cross(f, np.array([0.0, 1.0, 0.0])))
    u = cross(r, f)
    ty = math.tan(math.radians(FOV / 2))
    tx = ty * ASPECT
    on = np.ones(len(lo), bool)
    for n in (f, f * tx - r, f * tx + r, f * ty - u, f * ty + u):
        q = np.where(n > 0, hi, lo)
        on &= ((q - eye) * n).sum(1) >= 0
    return on


def budget(c: City) -> Check:
    k = Check("budget", None)
    k.city = None
    S = c.squares
    for p in PARTS + ("solid",):
        v = list(S[p].values())
        k.numbers[p] = {"squares": len(v), "triangles": sum(x["tris"] for x in v), "most_in_a_square": max((x["tris"] for x in v), default=0),
                        "raw_mb": round(sum(x["raw"] for x in v) / 1048576, 2), "file_mb": round(sum(x["bytes"] for x in v) / 1048576, 2),
                        "most_raw_mb_in_a_square": round(max((x["raw"] for x in v), default=0) / 1048576, 2)}
    # what the engine keeps: 28 bytes a corner; a surface of up to 65,535 corners has indices of two bytes, not four
    mb = sum(x["raw"] - (2 * 3 * x["tris"] if (x["raw"] - 12 * x["tris"]) // 28 < SHORT_INDEX else 0) for p in PARTS for x in S[p].values()) / 1048576
    k.numbers["buffers_mb"] = round(mb, 4)
    if mb > BUFFER_MB:
        k.fail("more than 24 MB of buffers", value=mb)
    # pictures: the shared tiles and mask with their mipmaps, and this city's streets
    g = c.head.get("ground") or {}
    t = getattr(c, "tiles_meta", None) or {}
    tex = {"tiles_and_mask_mb": round(len(t.get("names", [])) * int(t.get("size", 0)) ** 2 * 6 * 4 / 3 / 1048576, 2),
           "streets_mb": round((4.0 * int(g.get("nx", 0)) * int(g.get("nz", 0)) + 2.0 * int((g.get("light") or {}).get("nx", 0)) * int((g.get("light") or {}).get("nz", 0))) / 1048576, 2)}
    tex["all_mb"] = round(sum(tex.values()), 2)
    k.numbers["pictures"] = tex
    tex["exterior_v2_s_own_mb"] = V2_MB
    if tex["all_mb"] > TEXTURE_MB + V2_MB:
        k.fail("more than 16 MB of pictures over exterior v2's", value=tex)
    # what each fixed camera draws of it
    old = v2_share(c)
    k.numbers["v2_draws_and_triangles_always_drawn"] = old
    shots = HERE / "godot" / "isla" / "shots.gd"
    k.numbers["cameras"] = {}
    if not shots.is_file():
        k.fail("no cameras: isla/shots.gd is not there")
        return k
    box = {p: (np.array([x["lo"] for x in S[p].values()]).reshape(-1, 3), np.array([x["hi"] for x in S[p].values()]).reshape(-1, 3),
               np.array([x["tris"] for x in S[p].values()])) for p in PARTS}
    lo, hi = c.V.min(0) + c.origin, c.V.max(0) + c.origin
    for name, (eye, at) in cameras(shots).items():
        if (eye < lo - 250).any() or (eye[[0, 2]] > hi[[0, 2]] + 250).any() or int(name[:2]) < 50:
            continue
        e = eye - c.origin
        n = {}
        for p in PARTS:
            a, b, tris = box[p]
            on = in_view(a, b, e, at - c.origin)
            if p != "far" and len(a):
                on &= np.linalg.norm(np.maximum(np.maximum(a - e, e - b), 0), axis=1) < c.near_m      # the nearest of it: at least what is drawn
            n[p] = [int(on.sum()), int(tris[on].sum())]
        sg = np.array([s["at"] for s in c.signs], float).reshape(-1, 3)
        ns = int((in_view(sg - 0.5, sg + 0.5, e, at - c.origin) & (np.linalg.norm(sg - e, axis=1) < 120)).sum()) if len(sg) else 0
        draws, tris = sum(v[0] for v in n.values()) + 2 * ns, sum(v[1] for v in n.values())
        where = "calle" if eye[1] - at[1] < 5 else "aire"
        r = {"where": where, **n, "signs": ns, "draws": draws, "triangles": tris}
        if name in BEFORE:                                       # the rest of the world: what was counted, less v2's own
            r["with_the_rest_about"] = [BEFORE[name][0] - old["draws"] + draws, BEFORE[name][1] - old["triangles"] + tris]
        k.numbers["cameras"][name] = r
        d, z = r.get("with_the_rest_about", [draws, tris])
        if max(d, draws) > DRAWS[where]:
            k.fail(f"more than {DRAWS[where]} draw calls ({where})", value=[name, d])
        if max(z, tris) > TRIS[where]:
            k.fail(f"more than {TRIS[where]} triangles ({where})", value=[name, z])
    return k


def v2_share(c: City) -> dict:
    """What exterior v2 draws of this city from anywhere in it: its meshes are whole, so every camera draws them all."""
    quads = 0
    par = 0
    for b, r in zip(c.scan["buildings"], c.rings):
        L = np.hypot(*(np.roll(r, -1, 0) - r).T)
        u = np.concatenate([[0], np.cumsum(L)]) / 6.0
        a, z = u[:-1], u[1:]
        nu = np.ceil(z - 1e-6) - np.floor(a) - ((a == np.floor(a)) & (a > 0)) * 0
        nv = math.ceil(b["h"] * V2_H / 6.0 - 1e-6)
        quads += int(np.maximum(nu, 1).sum()) * max(nv, 1)
        par += len(r) * 4
    roof = sum(max(len(r) - 2, 0) for r in c.rings)
    n = len(c.rings)
    walls = quads * 2
    return {"triangles": walls + par + roof + n * 6, "draws": math.ceil(walls * 3 / 24576) + math.ceil(par * 3 / 24576) + 4}


def variety(c: City) -> Check:
    k = Check("variety", c)
    B = c.of(c.buildings)
    n = len(B)
    if not n:
        return k
    P = c.plans
    count = lambda x: {str(a): int(b) for a, b in sorted(zip(*np.unique([str(b.get(x)) for b in B], return_counts=True)), key=lambda z: -z[1])}
    for x in ("type", "roof", "window", "wall", "accent"):
        k.numbers[x] = count(x)
    whole = c.block is None
    if whole and len(k.numbers["type"]) < 6:
        k.fail("fewer than 6 types", value=len(k.numbers["type"]))
    if whole and len(k.numbers["roof"]) < 6:
        k.fail("fewer than 6 roof forms", value=len(k.numbers["roof"]))
    most = max(k.numbers["type"].values()) / n
    k.numbers["largest_type_share"] = most
    if whole and most > 0.5:
        k.fail("one type is more than half the city", value=[next(iter(k.numbers["type"])), most])
    # like the neighbour: the nearest footprint (all of them where several touch it), the same colours to the eye
    paint = c.paint
    one = lambda i, j: i == j or (0 <= i < len(paint) and 0 <= j < len(paint) and np.abs(paint[i] - paint[j]).max() < 8)
    near = nearest(P)
    same = []
    for b in B:
        i = int(b["b"]) - 1
        for j in near[i]:
            o = c.buildings[j]
            if b.get("type") == o.get("type") and b.get("window") == o.get("window") and b.get("roof") == o.get("roof") and \
                    one(int(b.get("wall", -1)), int(o.get("wall", -2))) and one(int(b.get("accent", -1)), int(o.get("accent", -2))):
                same.append((i, j))
                break
    share = len(same) / n
    k.numbers["like_the_nearest_neighbour"] = {"by_the_list": {"buildings": len(same), "share": share}, "most": 0.05}
    if share > 0.05:
        k.fail("too many buildings look like their neighbour", [a + 1 for a, _ in same], P.mid[[a for a, _ in same]], [b + 1 for _, b in same])
    # the list against the mesh: the paint most of a building's wall has, its accent, its windows, its roof's shape
    w = np.flatnonzero(c.onwall)
    names = np.array((c.tiles or []) + ["?"] * (64 - len(c.tiles or [])))
    said = {x: np.array([int(b.get(x, -1)) for b in c.buildings]) for x in ("wall", "accent")}
    got = most_of(c.owner[w] - 1, c.wall[w], c.twice[w], len(c.buildings))
    bad = (got >= 0) & (got != said["wall"])
    k.fail("the wall is painted another colour than the list says", num_of(bad), P.mid[bad], np.stack([said["wall"], got], 1)[bad])
    a = np.flatnonzero(c.onwall & np.isin(names[c.layer], ["postigos", "tablas_ventana", "vitrina", *(x for x in DOOR_TILES if x != "corrediza")]))
    got = most_of(c.owner[a] - 1, c.acc[a], c.twice[a], len(c.buildings))
    bad = (got >= 0) & (got != said["accent"])
    k.fail("doors and shutters are painted another colour than the list says", num_of(bad), P.mid[bad], np.stack([said["accent"], got], 1)[bad])
    # what is drawn: wall paint, accent, the pictures on the walls, storeys, roof; whatever the list calls them
    w_, a_ = most_of(c.owner[w] - 1, c.wall[w], c.twice[w], len(c.buildings)), got
    pic = np.zeros((len(c.buildings), 32), bool)
    pic[c.owner[w] - 1, c.layer[w]] = True
    look = [(tuple(np.flatnonzero(pic[i])), int(c.buildings[i].get("floors", 0)), c.buildings[i].get("roof")) for i in range(len(c.buildings))]
    alike = [(i, j) for i in (int(b["b"]) - 1 for b in B) for j in near[i][:1] or [] if look[i] == look[j] and one(w_[i], w_[j]) and (one(a_[i], a_[j]) or a_[i] < 0 and a_[j] < 0)]
    k.numbers["like_the_nearest_neighbour"]["as_drawn"] = {"buildings": len(alike), "share": len(alike) / n}
    if len(alike) > 0.05 * n:
        k.fail("too many buildings are drawn like their neighbour", [a + 1 for a, _ in alike], P.mid[[a for a, _ in alike]], [b + 1 for _, b in alike])
    win = np.array([str(b.get("window")) for b in c.buildings])
    has, some = np.zeros(len(win), bool), np.zeros(len(win), bool)
    q = np.flatnonzero((c.part != CUT) & (c.owner > 0) & np.isin(names[c.layer], [x for x in WINDOW_TILES if x not in DOOR_TILES]))
    some[c.owner[q] - 1] = True
    q = np.flatnonzero((c.part != CUT) & (c.owner > 0))
    hit = names[c.layer[q]] == win[c.owner[q] - 1]
    has[c.owner[q[hit]] - 1] = True
    k.numbers["buildings_with_no_window"] = int((~some & ~has).sum())
    k.numbers["listed_window_not_among_those_drawn"] = {"buildings": int((some & ~has).sum()), "first": num_of(some & ~has)[:FEW].tolist()}
    if whole:
        k.numbers["paints_on_walls"] = int(len(np.unique(c.wall[w])))
    _square_front(c, k)
    return k


def _square_front(c: City, k: Check) -> None:
    """A6: Mayaguez's cathedral looks at Plaza Colon, which is west of it."""
    if c.tile != "mayaguez" or len(c.scan["buildings"]) < 21 or "Catedral" not in c.scan["buildings"][20].get("name", ""):
        return
    d = [x for x in c.doors if int(x["b"]) == 21]
    k.numbers["catedral_front"] = [x["out"] for x in d]
    if not any(float(x["out"][0]) < -0.9 for x in d):
        k.fail("the Catedral does not face Plaza Colon", 21, c.plans.mid[20], [x["out"] for x in d])


def most_of(b: np.ndarray, v: np.ndarray, w: np.ndarray, n: int) -> np.ndarray:
    """For each building the value most of its area has, -1 where it has none."""
    out = np.full(n, -1)
    if len(b):
        s = np.zeros((n, int(v.max()) + 1))
        np.add.at(s, (b, v), w)
        out = np.where(s.sum(1) > 0, s.argmax(1), -1)
    return out


def nearest(P: Plans) -> list:
    """For each footprint the nearest other one, and every other as near (5 cm)."""
    n = len(P.count)
    got = [[] for _ in range(n)]
    left = np.arange(n)
    r = 3.0
    while len(left) and r < 2000:
        g = Grid(P.lo - r, P.hi + r, max(4.0, r))
        a, b = g.boxes(P.lo[left], P.hi[left])
        a = left[a]
        on = a != b
        a, b = a[on], b[on]
        # corner to outline, both ways
        i, k = expand(P.count[a])
        d1 = np.full(len(a), np.inf)
        np.minimum.at(d1, i, P.signed(P.A[P.first[a][i] + k], b[i])[0])
        i, k = expand(P.count[b])
        np.minimum.at(d1, i, P.signed(P.A[P.first[b][i] + k], a[i])[0])
        d1 = np.maximum(d1, 0)
        best = np.full(n, np.inf)
        np.minimum.at(best, a, d1)
        done = best[left] <= r
        for x, y, d in zip(a, b, d1):
            if best[x] <= r and d <= best[x] + TOL:
                got[x].append(int(y))
        left = left[~done]
        r *= 4
    return got


def names(c: City) -> Check:
    k = Check("names", c)
    P = c.plans
    S = c.scan["buildings"]
    want = {i + 1: b["name"] for i, b in enumerate(S) if b.get("name")}
    if c.block is not None:
        want = {b: v for b, v in want.items() if b <= len(c.block) and c.block[b - 1]}
    G = {}
    for s in c.signs:
        G.setdefault(int(s["b"]), []).append(s)
    k.numbers.update(named=len(want), signs=len(c.signs))
    for b, text in want.items():
        if b not in G:
            k.fail("a named building without its sign", b, P.mid[b - 1], text)
        elif all(s.get("text") != text for s in G[b]):
            k.fail("a sign that says something else", b, P.mid[b - 1], [text, [s.get("text") for s in G[b]]])
    for b in G:
        if b not in want and c.block is None:
            k.fail("a sign on a building without a name", b, np.array(G[b][0]["at"], float), G[b][0].get("text"))
    L = [s for b, v in G.items() for s in v if b in want]
    if not L:
        return k
    b = np.array([int(s["b"]) for s in L])
    at, out = np.array([s["at"] for s in L], float), np.array([s["out"] for s in L], float)
    w = np.array([float(s.get("w", 0)) for s in L])
    fr, porch, _ = _set_back(c)
    i, j = expand(P.count[b - 1])
    e = P.first[b - 1][i] + j
    q = at[i][:, [0, 2]] - P.A[e]
    dn, s = (q * P.n[e]).sum(1), (q * P.D[e]).sum(1) / np.maximum(P.L[e], 1e-9)
    face = (P.n[e] * out[i]).sum(1) > 0.98
    ok = face & (dn > -0.005) & (dn < 0.35) & (s - w[i] / 2 > -TOL) & (s + w[i] / 2 < P.L[e] + TOL)
    good = np.zeros(len(L), bool)
    good[i[ok]] = True
    k.fail("a sign that is not on a wall of its building, or wider than it", b[~good], at[~good], w[~good])
    y = at[:, 1] - PLATE
    bad = (y < 1.9) | (y > c.h[b - 1] + PARAPET)
    k.fail("a sign too low or over the roof", b[bad], at[bad], y[bad])
    size = w / np.array([max(max(map(len, s.get("lines") or [str(s.get("text", ""))])), 1) for s in L])        # of its longest line
    two = np.array([bool(s.get("lines")) and " ".join(s["lines"]) != s.get("text") for s in L])
    k.fail("a sign whose lines are not its name", b[two], at[two])
    k.fail("letters too small to read", b[size < 0.035], at[size < 0.035], size[size < 0.035])
    k.numbers.update(width_m=_range(w), metres_a_letter=_range(size), height_m=_range(y))
    # read from the street: some place 1.1 to 12 m away (1.1: across a lane), eye at 1.6 m, that sees its middle and both ends
    o3 = np.column_stack([out[:, 0], np.zeros(len(L)), out[:, 1]])
    side = np.column_stack([-out[:, 1], np.zeros(len(L)), out[:, 0]])
    spots = [(d, a) for d in (12.0, 9.0, 6.5, 5.0, 3.5, 2.2, 1.4, 1.1) for a in (0.0, 1.5, -1.5, 3.0, -3.0, 6.0, -6.0) if abs(a) <= d]
    iron = np.isin(np.array((c.tiles or []) + ["?"] * (64 - len(c.tiles or [])))[c.layer], ["hierro"])
    thick = Skin(c.T[~iron])
    clear = np.zeros((len(L), len(spots)), int)
    eye = np.stack([at + o3 * d + side * a for d, a in spots], 1)
    eye[..., 1] = PLATE + 1.6
    f = eye.reshape(-1, 3)
    free = ~buried(c, f, -0.15)
    for u in (0.0, -0.45, 0.45):
        tgt = (at + o3 * 0.03 + side * (u * w)[:, None])[:, None].repeat(len(spots), 1).reshape(-1, 3)
        d = tgt - f
        dist = np.linalg.norm(d, axis=1)
        ok = np.flatnonzero(free)
        t, _, _ = thick.cast(f[ok], (d / dist[:, None])[ok], dist[ok] - 0.01)
        clear[ok[~np.isfinite(t)] // len(spots), ok[~np.isfinite(t)] % len(spots)] += 1
    seen = (clear == 3).any(1)
    k.fail("a sign nobody can read from outside", b[~seen], at[~seen], [str(s.get("text")) for s, x in zip(L, seen) if not x])
    k.numbers["readable"] = int(seen.sum())
    return k


CHECKS = (triangles, plan, neighbours, scale, ground, solid, budget, variety, names)


# ------------------------------------------------------------------------------------------------------------ the "before"
def v2(c: City) -> dict:
    """Exterior v2 by its own rules (exterior_v2.gd) on the same scan: the numbers the criteria ask for."""
    S = c.scan["buildings"]
    n = len(S)
    P = Plans([r if len(r) >= 3 else np.array([[0, 0], [0.01, 0], [0, 0.01]]) for r in c.rings])
    cell = np.arange(1, n + 1) % 10
    same = sum(any(cell[j] == cell[i] for j in v) for i, v in enumerate(nearest(P)))
    h = np.array([b["h"] * V2_H for b in S])
    s = v2_share(c)
    return {"door_w_h_m": [0.35, 0.55], "storey_m": 1.5, "types": 1, "roof_forms": 1, "facade_pictures": 10,
            "same_facade_picture_as_the_nearest_neighbour": round(same / n, 4), "height_m": _range(h), "relief": 0,
            "triangles_always_drawn": s["triangles"], "draws_always": s["draws"], "signs": sum(1 for b in S if b.get("name"))}


def run(d: Path, tile: str, scan: Path, tiles: Path | None = None, block=None, anchors: Path | None = None, ref: str = "") -> dict:
    t0 = time.time()
    F = Check("format")
    rep = {"format": "edon-island-casas-check/1", "tile": tile, "block": list(block) if block else None, "checks": {}}
    try:
        c = load(Path(d), tile, Path(scan), tiles, anchors, F)
    except Refused as e:
        F.city = None
        rep.update(refused=str(e), checks={"format": F.out()}, failed=["format"], passed=False, seconds=round(time.time() - t0, 1))
        return rep
    if block:
        c.set_block(block)
        rep["buildings_in_block"] = num_of(c.block).tolist()
    rep["checks"]["format"] = F.out()
    took = {"format": round(time.time() - t0, 2)}
    for f in CHECKS:
        t1 = time.time()
        rep["checks"][f.__name__] = f(c).out()
        took[f.__name__] = round(time.time() - t1, 2)
    if ref == "v2":
        rep["before_v2"] = _plain(v2(c))
    rep["failed"] = [k for k, v in rep["checks"].items() if not v["ok"]]
    rep["passed"] = not rep["failed"]
    rep["seconds"], rep["seconds_each"] = round(time.time() - t0, 1), took
    return rep


def show(rep: dict) -> None:
    for k, v in rep["checks"].items():
        print(f"{'PASS' if v['ok'] else 'FAIL'}  {k:<11} {json.dumps(v['numbers'], ensure_ascii=False)[:900]}")
        for kind, e in v["bad"].items():
            print(f"      {e['count']:>7} x {kind}")
            for o in e["first"][:5]:
                print(f"                b {o['b']} at {o.get('at')} {json.dumps(o.get('value'), ensure_ascii=False) if 'value' in o else ''}")
    if "before_v2" in rep:
        print("BEFORE (exterior v2)", json.dumps(rep["before_v2"], ensure_ascii=False))
    print(f"ISLAND_CASAS_CHECK {rep['tile']} {'PASS' if rep['passed'] else 'FAIL'} failed={rep['failed']} in {rep['seconds']} s")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dir")
    ap.add_argument("tile")
    ap.add_argument("--scan", required=True)
    ap.add_argument("--tiles")
    ap.add_argument("--anchors")
    ap.add_argument("--block")
    ap.add_argument("--json")
    ap.add_argument("--ref", choices=("v2",), default="")
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--block" in argv[:-1]:                                    # world x is negative: not an option
        i = argv.index("--block")
        argv[i:i + 2] = [f"--block={argv[i + 1]}"]
    a = ap.parse_args(argv)
    d, scan = Path(a.dir), Path(a.scan)
    if not d.is_dir() or not scan.is_file():
        print(f"island_casas_check: no such {'folder' if not d.is_dir() else 'scan'}: {d if not d.is_dir() else scan}", file=sys.stderr)
        return 2
    try:
        block = [float(x) for x in a.block.split(",")] if a.block else None
        if block is not None and (len(block) != 4 or block[0] >= block[2] or block[1] >= block[3]):
            raise ValueError
    except ValueError:
        print("island_casas_check: --block X0,Z0,X1,Z1", file=sys.stderr)
        return 2
    tiles = Path(a.tiles) if a.tiles else d / "isla_casas_tiles.json"
    anchors = Path(a.anchors) if a.anchors else scan.parent / "anchors_isla.json"
    rep = run(d, a.tile, scan, tiles, block, anchors, a.ref)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    show(rep)
    return 0 if rep["passed"] else 3


if __name__ == "__main__":
    sys.exit(main())
