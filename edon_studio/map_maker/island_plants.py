#!/usr/bin/env python3
"""The island's plants (V9.12): kinds that grow in Puerto Rico, as low-poly models with painted leaves, all made by this
file (no photo, no bought or borrowed model), each tree's picture for far off, and where every one of them stands.

  island_plants.py kinds OUT_DIR [--sheet models.png] [--atlas atlas.png]
  island_plants.py scatter TERRAIN_DIR [--seed N]

kinds writes isla_plants.rgba8 (one 1024 x 512 atlas with its mip chain, leaf coverage kept at every level),
isla_plants.bin (vertices and triangles) and isla_plants.json (each kind's name, size, trunk, triangles, places in the
files, SHA-256). scatter reads a terrain (island_terrain.py) and writes isla_plants.u8, one byte per 4 m cell (0 none,
k + 1 = kind k), and isla_shade.u8, the shade on the ground under them. Where in its cell a plant stands, its turn and
its size come from the cell's own number (stand()), the same here and in plants.gd, so a tree is always the same tree."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

CELL = 128
COLS, ROWS = 8, 4
BIG = 4                                            # cells are painted this many times larger, then averaged down
CELLS = ("bark_ring", "bark_rough", "palm_frond", "leaves_dark", "leaves_light", "flamboyan", "yagrumo", "banana",
         "fern", "bush", "bamboo", "grass", "tall_grass", "dry_twigs", "cactus", "hibiscus", "rock", "stem_green")
FIRST_PICTURE = len(CELLS)


# ---------------------------------------------------------------------------------------------- painting
class Cell:
    def __init__(self, seed, fill=(0, 0, 0, 0)):
        from PIL import Image, ImageDraw
        self.r = np.random.default_rng(seed)
        self.n = CELL * BIG
        self.im = Image.new("RGBA", (self.n, self.n), fill)
        self.d = ImageDraw.Draw(self.im)

    def shade(self, c, k):
        return tuple(int(min(255, max(0, v * k))) for v in c) + (255,)

    def leaf(self, x, y, a, length, width, c, lit=1.0, bend=0.0, rib=True, point=0.8):
        """One leaf from its stalk at (x, y) toward angle a, all in parts of the cell: two halves, one in the light."""
        n = self.n
        t = np.linspace(0, 1, 8)
        ang = a + bend * (t - 0.3)
        px = x + np.concatenate([[0], np.cumsum(np.cos(ang[:-1]))]) * length / 7
        py = y + np.concatenate([[0], np.cumsum(np.sin(ang[:-1]))]) * length / 7
        w = width * 0.5 * np.sin(np.pi * t ** point) ** 0.85
        nx, ny = -np.sin(ang) * w, np.cos(ang) * w
        mid = list(zip(px * n, py * n))
        for s, k in ((1, 0.80), (-1, 1.08)):
            edge = list(zip((px + s * nx) * n, (py + s * ny) * n))
            self.d.polygon(mid + edge[::-1], fill=self.shade(c, k * lit))
        if rib:
            self.d.line(mid, fill=self.shade(c, 1.3 * lit), width=max(1, int(n * width * 0.05)))

    def line(self, pts, width, c, lit=1.0):
        n = self.n
        self.d.line([(x * n, y * n) for x, y in pts], fill=self.shade(c, lit), width=max(1, int(width * n)), joint="curve")

    def dot(self, x, y, r, c, lit=1.0):
        n = self.n
        self.d.ellipse([(x - r) * n, (y - r) * n, (x + r) * n, (y + r) * n], fill=self.shade(c, lit))

    def done(self):
        """Averaged down with the colour weighed by coverage; the colour runs on under the clear part."""
        from scipy import ndimage as ndi
        a = np.asarray(self.im, np.float32) / 255.0
        a = a.reshape(CELL, BIG, CELL, BIG, 4)
        al = a[..., 3:]
        rgb = (a[..., :3] * al).sum((1, 3)) / np.maximum(al.sum((1, 3)), 1e-6)
        al = al.mean((1, 3))[..., 0]
        clear = al < 0.02
        if clear.any() and not clear.all():
            i = ndi.distance_transform_edt(clear, return_distances=False, return_indices=True)
            rgb = rgb[i[0], i[1]]
        return np.concatenate([rgb, al[..., None]], -1)


def cluster(seed, colors, count, length, width, reach=0.40, twigs=(96, 72, 48), extra=None, dark=0.5):
    """A spray of leaves that fills a card: back ones dark, front ones light, the edge ragged."""
    c = Cell(seed)
    r = c.r
    for _ in range(9):
        a = r.uniform(0, 2 * np.pi)
        c.line([(0.5, 0.5), (0.5 + 0.2 * math.cos(a), 0.5 + 0.2 * math.sin(a)),
                (0.5 + reach * math.cos(a + 0.15), 0.5 + reach * math.sin(a + 0.15))], 0.012, twigs, 0.8)
    for k in range(count):
        f = k / count
        a = r.uniform(0, 2 * np.pi)
        d = reach * math.sqrt(r.uniform(0.02, 1)) * (1.0 + 0.12 * math.sin(5 * a + seed))
        x, y = 0.5 + d * math.cos(a), 0.5 + d * math.sin(a)
        lit = dark + (1.12 - dark) * f + 0.10 * (0.5 - y) * 2 * f + r.uniform(-0.07, 0.07)
        col = colors[r.integers(len(colors))]
        c.leaf(x, y, a + r.normal(0, 0.75), length * r.uniform(0.7, 1.2), width * r.uniform(0.8, 1.2), col, lit, r.normal(0, 0.5))
        if extra is not None and f > 0.35:
            extra(c, x, y, lit)
    return c.done()


def paint_bark_ring(seed):
    c = Cell(seed, (150, 136, 116, 255))
    r = c.r
    for k in range(9):                                       # leaf scars round the trunk
        y = (k + 0.5) / 9 + r.normal(0, 0.008)
        c.line([(-0.1, y), (0.3, y + 0.012), (0.7, y - 0.008), (1.1, y)], 0.018, (108, 94, 78), r.uniform(0.85, 1.1))
        c.line([(-0.1, y + 0.022), (0.5, y + 0.03), (1.1, y + 0.022)], 0.012, (184, 170, 148), r.uniform(0.9, 1.1))
    for _ in range(170):
        x, y = r.random(2)
        c.line([(x, y), (x + r.normal(0, 0.01), y + r.uniform(0.02, 0.09))], 0.006, (124, 110, 92), r.uniform(0.75, 1.25))
    return c.done()


def paint_bark_rough(seed):
    c = Cell(seed, (106, 84, 62, 255))
    r = c.r
    for _ in range(420):
        x, y, m = r.random(), r.random() * 1.2 - 0.1, r.uniform(0.05, 0.22)
        w = r.normal(0, 0.02)
        c.line([(x, y), (x + w, y + m / 2), (x - w, y + m)], r.uniform(0.006, 0.02), (112, 88, 64), r.uniform(0.55, 1.35))
    for _ in range(40):
        c.dot(r.random(), r.random(), r.uniform(0.008, 0.024), (128, 132, 104), r.uniform(0.8, 1.1))      # lichen
    return c.done()


def paint_palm_frond(seed):
    c = Cell(seed)
    r = c.r
    n = 46
    for side in (1, -1):
        for k in range(n):
            t = (k + 0.5) / n
            m = 0.47 * (0.35 + 0.65 * math.sin(math.pi * min(1.0, 0.16 + 0.86 * t)) ** 0.7) * r.uniform(0.92, 1.04)
            a = side * (1.18 - 0.55 * t + r.normal(0, 0.05))
            col = [(86, 122, 44), (104, 140, 52), (72, 108, 40), (122, 150, 62)][r.integers(4)]
            c.leaf(0.01 + 0.95 * t, 0.5, a, m, 0.030, col, (0.82 if side > 0 else 1.05) * r.uniform(0.85, 1.1), side * 0.35, False, 0.6)
    c.line([(0, 0.5), (0.99, 0.5)], 0.016, (156, 158, 84))
    return c.done()


def paint_yagrumo(seed):
    c = Cell(seed)
    r = c.r
    for (cx, cy, s, l) in ((0.40, 0.62, 0.36, 0.72), (0.62, 0.42, 0.38, 1.0)):
        for k in range(9):
            a = 2 * math.pi * k / 9 + 0.2
            c.leaf(cx, cy, a, s * r.uniform(0.92, 1.05), 0.135, (92, 122, 62), l * r.uniform(0.9, 1.08), 0, True, 1.25)
        c.dot(cx, cy, 0.022, (196, 204, 150))
    return c.done()


def paint_banana(seed):
    c = Cell(seed)
    r = c.r
    n = c.n
    t = np.linspace(0, 1, 40)
    w = 0.40 * np.sin(np.pi * np.clip(0.06 + 0.92 * t, 0, 1)) ** 0.55
    for side, lit in ((1, 0.84), (-1, 1.06)):
        k = 0
        while k < 39:                                        # strips, some torn apart by the wind
            e = min(39, k + int(r.integers(3, 8)))
            gap = 0.010 if r.random() < 0.5 else 0.0
            p = [(t[k] + gap, 0.5), (t[e], 0.5), (t[e] + 0.02, 0.5 + side * w[e]), (t[k] + gap + 0.025, 0.5 + side * w[k])]
            c.d.polygon([(x * n, y * n) for x, y in p], fill=c.shade((104, 150, 58), lit * r.uniform(0.88, 1.1)))
            for q in range(k, e):
                c.line([(t[q], 0.5), (t[q] + 0.025, 0.5 + side * w[q] * 0.98)], 0.004, (78, 120, 44), lit)
            k = e
    c.line([(0, 0.5), (0.97, 0.5)], 0.022, (188, 196, 110))
    return c.done()


def paint_fern(seed):
    c = Cell(seed)
    r = c.r
    n = 17                                                   # whole leaflets with toothed edges: finer ones read as netting
    for side in (1, -1):
        for k in range(n):
            t = (k + 0.5) / n
            m = 0.46 * (1 - t) ** 0.75 * min(1.0, 0.45 + 3 * t)
            x0, a = 0.02 + 0.95 * t, side * 1.15
            lit = (0.8 if side > 0 else 1.04) * r.uniform(0.86, 1.12)
            c.leaf(x0, 0.5, a, m, 0.058, (92, 134, 50), lit, 0, False, 1.0)
            for q in range(2, max(3, int(m * 24))):
                f = q / max(1, m * 24)
                x, y = x0 + math.cos(a) * m * f, 0.5 + math.sin(a) * m * f
                for s2 in (1, -1):
                    c.leaf(x, y, a + s2 * 0.75, 0.044 * (1.1 - f), 0.020, (98, 142, 54), lit * r.uniform(0.92, 1.08), 0, False)
            c.line([(x0, 0.5), (x0 + math.cos(a) * m * 0.9, 0.5 + math.sin(a) * m * 0.9)], 0.005, (128, 150, 72))
    c.line([(0, 0.5), (0.98, 0.5)], 0.013, (122, 104, 58))
    return c.done()


def paint_bamboo(seed):
    c = Cell(seed)
    r = c.r
    for k in range(9):
        x0, lean = 0.36 + 0.035 * k + r.normal(0, 0.01), (k - 4) * 0.075 + r.normal(0, 0.02)
        p = [(x0 + lean * t ** 2.1, 1.0 - t * 0.98) for t in np.linspace(0, 1, 14)]
        for a, b in zip(p[:-1], p[1:]):
            c.line([a, b], 0.017, (142, 154, 72), r.uniform(0.8, 1.12))
            c.dot(b[0], b[1], 0.010, (104, 108, 56))
    for _ in range(420):
        t = r.uniform(0.24, 1.0)
        k = r.integers(9)
        lean = (k - 4) * 0.075
        x = 0.36 + 0.035 * k + lean * t ** 2.1 + r.normal(0, 0.05 + 0.06 * t)
        c.leaf(x, 1.0 - t * 0.96, r.uniform(0.3, 2.8), r.uniform(0.05, 0.11), 0.017, (116, 146, 58), r.uniform(0.62, 1.15), 0, False)
    return c.done()


def blades(seed, n, colors, height, spread, width, plume=None):
    c = Cell(seed)
    r = c.r
    for k in range(n):
        f = k / n
        x = 0.5 + r.normal(0, 0.10)
        h, s = height * r.uniform(0.55, 1.0), r.normal(0, spread)
        t = np.linspace(0, 1, 7)
        px, py = x + s * t ** 1.7, 1.0 - h * t * (1 - 0.16 * np.abs(s) * t)
        w = width * (1 - t) ** 0.7 + 0.002
        N = c.n
        c.d.polygon([(a * N, b * N) for a, b in zip(px - w / 2, py)] + [(a * N, b * N) for a, b in zip(px[::-1] + w[::-1] / 2, py[::-1])],
                    fill=c.shade(colors[r.integers(len(colors))], 0.55 + 0.55 * f + r.uniform(-0.06, 0.06)))
        if plume and f > 0.55 and r.random() < 0.5:
            for q in range(9):
                c.leaf(px[-1] - 0.02 * s * q, py[-1] + 0.012 * q, r.uniform(-2.6, -0.5), 0.035, 0.010, plume, r.uniform(0.85, 1.15), 0, False)
    return c.done()


def paint_cactus(seed):
    c = Cell(seed, (92, 124, 78, 255))
    r = c.r
    for k in range(8):
        x = (k + 0.5) / 8
        for q in range(9):
            c.line([(x - 0.055 + 0.0138 * q, -0.1), (x - 0.055 + 0.0138 * q, 1.1)], 0.015, (92, 126, 80), 0.68 + 0.09 * q)
        for y in np.arange(0.03, 1, 0.07):
            c.dot(x + 0.045, y + r.normal(0, 0.006), 0.012, (214, 204, 166), r.uniform(0.85, 1.1))
    return c.done()


def paint_rock(seed):
    from island_tiles import rock
    t = rock(seed)[:CELL, :CELL].astype(np.float32) / 255 * 1.12
    return np.concatenate([np.clip(t, 0, 1), np.ones((CELL, CELL, 1), np.float32)], -1)


def paint_stem(seed):
    c = Cell(seed, (126, 146, 74, 255))
    r = c.r
    for _ in range(220):
        x, y = r.random(), r.random() * 1.2 - 0.1
        c.line([(x, y), (x + r.normal(0, 0.012), y + r.uniform(0.1, 0.4))], 0.012, (126, 146, 72), r.uniform(0.76, 1.2))
    return c.done()


def flowers(colors, size, chance):
    def f(c, x, y, lit):
        if c.r.random() < chance:
            col = colors[c.r.integers(len(colors))]
            for k in range(5):
                a = 2 * math.pi * k / 5 + x * 9
                c.dot(x + size * 0.6 * math.cos(a), y + size * 0.6 * math.sin(a), size * 0.55, col, lit * c.r.uniform(0.85, 1.1))
            c.dot(x, y, size * 0.28, (250, 214, 90))
    return f


def cells(seed=912):
    dark = [(62, 98, 38), (74, 112, 44), (52, 84, 34), (88, 122, 50)]
    light = [(98, 138, 54), (116, 152, 62), (84, 122, 46), (134, 162, 72)]
    p = {
        "bark_ring": paint_bark_ring(seed), "bark_rough": paint_bark_rough(seed + 1), "palm_frond": paint_palm_frond(seed + 2),
        "leaves_dark": cluster(seed + 3, dark, 330, 0.135, 0.062),
        "leaves_light": cluster(seed + 4, light, 300, 0.150, 0.058),
        "flamboyan": cluster(seed + 5, [(92, 128, 50), (108, 142, 58)], 300, 0.10, 0.026,
                             extra=flowers([(214, 58, 28), (232, 86, 34), (196, 40, 26), (240, 112, 44)], 0.030, 0.72)),
        "yagrumo": paint_yagrumo(seed + 6), "banana": paint_banana(seed + 7), "fern": paint_fern(seed + 8),
        "bush": cluster(seed + 9, dark + light[:2], 420, 0.090, 0.046, 0.43),
        "bamboo": paint_bamboo(seed + 10),
        "grass": blades(seed + 11, 40, [(104, 146, 54), (122, 160, 64), (88, 128, 46), (142, 170, 80)], 0.92, 0.26, 0.036),
        "tall_grass": blades(seed + 12, 54, [(170, 162, 92), (150, 150, 78), (190, 176, 108), (132, 142, 70)], 0.96, 0.17, 0.026, (206, 190, 140)),
        "dry_twigs": cluster(seed + 13, [(126, 132, 74), (142, 144, 86), (108, 116, 64)], 105, 0.085, 0.036, 0.42, (134, 118, 98), dark=0.7),
        "cactus": paint_cactus(seed + 14),
        "hibiscus": cluster(seed + 15, dark, 340, 0.095, 0.050, 0.42,
                            extra=flowers([(222, 44, 66), (236, 92, 120), (226, 60, 40)], 0.044, 0.13)),
        "rock": paint_rock(seed + 16), "stem_green": paint_stem(seed + 17)}
    return [p[k] for k in CELLS]


# ---------------------------------------------------------------------------------------------- models
class Model:
    """Points as (x, y, z, normal, uv, sway, light), triangles. +y is up, the root at the origin, metres."""

    def __init__(self, seed):
        self.r = np.random.default_rng(seed)
        self.v, self.i = [], []

    def uv(self, cell, u, v):
        k = CELLS.index(cell) if isinstance(cell, str) else cell
        e = 0.006
        return ((k % COLS + e + (1 - 2 * e) * u) / COLS, (k // COLS + e + (1 - 2 * e) * v) / ROWS)

    def add(self, p, n, uv, sway=0.0, light=1.0):
        n = np.asarray(n, float)
        n = n / max(np.linalg.norm(n), 1e-9)
        self.v.append([*map(float, p), *n, *uv, float(sway), float(light)])
        return len(self.v) - 1

    def quad(self, a, b, c, d):
        self.i += [a, b, c, a, c, d]

    def tube(self, pts, radii, sides, cell, sway=(0, 0), light=(1, 1), tip=False):
        pts = [np.asarray(p, float) for p in pts]
        rings = []
        for k, p in enumerate(pts):
            d = pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]
            d /= np.linalg.norm(d)
            x = np.cross(d, [0, 0, 1.0]) if abs(d[2]) < 0.9 else np.cross(d, [1.0, 0, 0])
            x /= np.linalg.norm(x)
            z = np.cross(x, d)
            f = k / (len(pts) - 1)
            ring = []
            for s in range(sides + 1):
                a = 2 * np.pi * s / sides
                o = x * np.cos(a) + z * np.sin(a)
                ring.append(self.add(p + o * radii[k], o, self.uv(cell, s / sides, k % 2), sway[0] + f * (sway[1] - sway[0]),
                                     light[0] + f * (light[1] - light[0])))
            rings.append(ring)
        for a, b in zip(rings[:-1], rings[1:]):
            for s in range(sides):
                self.quad(a[s], b[s], b[s + 1], a[s + 1])
        if tip:
            d = pts[-1] - pts[-2]
            t = self.add(pts[-1] + d / np.linalg.norm(d) * radii[-1], d, self.uv(cell, 0.5, 0.5), sway[1], light[1])
            for s in range(sides):
                self.i += [rings[-1][s], t, rings[-1][s + 1]]

    def frond(self, base, yaw, rise, length, width, droop, segs, cell, fold=0.5, sway=1.0, light=1.0):
        """A bent, folded strip: palm, fern and banana leaves."""
        p = np.asarray(base, float)
        d = np.array([math.cos(yaw), 0, math.sin(yaw)])
        side = np.array([-d[2], 0, d[0]])
        rows = []
        for k in range(segs + 1):
            t = k / segs
            e = rise - droop * t
            fw = width * 0.5 * (1.0 if 0 < k else 0.55)
            up = np.array([0, 1.0, 0]) * math.cos(e) - d * math.sin(e)
            n = up + 0.35 * d
            L = light * (0.72 + 0.28 * t)
            rows.append([self.add(p + s * side * fw * math.cos(fold) - up * abs(s) * fw * math.sin(fold), n + s * 0.5 * side,
                                  self.uv(cell, t, 0.5 + 0.5 * s), sway * t * t, L) for s in (-1, 0, 1)])
            p = p + (d * math.cos(e) + np.array([0, math.sin(e), 0])) * length / segs
        for a, b in zip(rows[:-1], rows[1:]):
            self.quad(a[0], b[0], b[1], a[1])
            self.quad(a[1], b[1], b[2], a[2])

    def card(self, c, face, size, cell, spin, crown, sway=0.6, light=1.0):
        """A flat spray of leaves at c, its plane facing `face`; lit as part of the round crown it belongs to."""
        c, f = np.asarray(c, float), np.asarray(face, float)
        f = f / np.linalg.norm(f)
        x = np.cross([0, 1.0, 0], f) if abs(f[1]) < 0.95 else np.array([1.0, 0, 0])
        x /= np.linalg.norm(x)
        y = np.cross(f, x)
        x, y = x * math.cos(spin) + y * math.sin(spin), -x * math.sin(spin) + y * math.cos(spin)
        q = []
        for u, v in ((0, 1), (1, 1), (1, 0), (0, 0)):
            p = c + (u - 0.5) * size * x + (0.5 - v) * size * y
            o = p - np.asarray(crown[0], float)
            o = o / np.asarray(crown[1], float)
            r = np.linalg.norm(o)
            q.append(self.add(p, o / max(r, 1e-6) + np.array([0, 0.45, 0]), self.uv(cell, u, v), sway,
                              light * np.clip(0.50 + 0.34 * r + 0.18 * o[1], 0.42, 1.1)))
        self.quad(*q)

    def crown(self, centre, radii, n, size, cell, light=1.0, low=-0.55, lay=0.0, sway=0.6):
        """n sprays over an ellipsoid (golden angle), facing out; lay = how far they lie flat."""
        for k in range(n):
            y = 1 - (k + 0.5) / n * (1 - low)
            a = k * 2.39996 + self.r.uniform(-0.3, 0.3)
            q = math.sqrt(max(0.0, 1 - y * y))
            o = np.array([q * math.cos(a), y, q * math.sin(a)])
            p = np.asarray(centre) + o * np.asarray(radii) * self.r.uniform(0.62, 0.82)
            f = o + self.r.normal(0, 0.35, 3) + np.array([0, lay * (1 if y > -0.2 else -1), 0])
            self.card(p, f, size * self.r.uniform(0.88, 1.14), cell, self.r.uniform(0, 6.28), (centre, radii), sway, light)

    def cross(self, n, w, h, cell, sway=0.7, lean=0.0, y=0.0, light=(0.62, 1.08), spread=0.0):
        """Upright cards through one stem: shrubs, bamboo, grass."""
        for k in range(n):
            a = math.pi * k / n + self.r.uniform(-0.15, 0.15)
            d = np.array([math.cos(a), 0, math.sin(a)])
            o = np.array([-d[2], 0, d[0]])
            s = self.r.uniform(-1, 1) * lean
            c = o * self.r.uniform(-spread, spread)
            q = [self.add(c + d * (u - 0.5) * w + np.array([0, y + (1 - v) * h, 0]) + o * s * (1 - v), np.array([0, 1.0, 0]) + 0.5 * d * (u - 0.5),
                          self.uv(cell, u, v), sway * (1 - v), light[0] if v == 1 else light[1]) for u, v in ((0, 1), (1, 1), (1, 0), (0, 0))]
            self.quad(*q)

    def done(self):
        return np.array(self.v, np.float32), np.array(self.i, np.int32).reshape(-1, 3)


def curve(h, lean, bend, n, yaw=0.6):
    """A trunk's line: n + 1 points to height h, leaning and coming upright again."""
    t = np.linspace(0, 1, n + 1)
    x = lean * np.sin(t * np.pi * 0.5) ** 1.2 - bend * t ** 2
    return [(float(a * math.cos(yaw)), float(h * b), float(a * math.sin(yaw))) for a, b in zip(x, t)]


def palma(m):
    p = curve(8.2, 1.7, 0.2, 5)
    m.tube([(p[0][0], -0.5, p[0][2])] + p[1:], [0.26, 0.17, 0.15, 0.14, 0.13, 0.13], 6, "bark_ring", (0, 0.25), (0.8, 0.95))
    for k in range(13):
        m.frond(p[-1], k * 2.39996, 0.85 - 0.10 * k, 3.7 + 0.4 * math.sin(k * 3), 1.55, 1.25 + 0.03 * k, 3, "palm_frond", 0.55, 1.0, 1.08 - 0.03 * k)
    return 0.17


def palma_real(m):
    h = 11.0
    m.tube([(0, -0.5, 0), (0, 3.4, 0), (0, 7.0, 0), (0, h - 1.7, 0)], [0.30, 0.33, 0.30, 0.22], 7, "bark_ring", (0, 0.06), (1.05, 1.1))
    m.tube([(0, h - 1.7, 0), (0, h - 0.7, 0), (0, h, 0)], [0.23, 0.20, 0.10], 7, "stem_green", (0.06, 0.1), (1, 1))
    for k in range(13):
        m.frond((0, h - 0.1, 0), k * 2.39996, 1.05 - 0.11 * k, 3.5, 1.35, 1.35, 3, "palm_frond", 0.35, 0.9, 1.05 - 0.03 * k)
    return 0.33


def _branched(m, h, r, crown_c, branches, cell="bark_rough", sides=6, roots=0.0):
    p = [(0, -0.5, 0), (0.06, h * 0.5, 0.04), (0.02, h, 0.0)]
    m.tube(p, [r * (1.5 + roots), r * 1.05, r * 0.85], sides, cell, (0, 0.05), (0.75, 0.9))
    for k in range(branches):
        a = 2 * math.pi * k / branches + 0.5
        q = np.asarray(crown_c) + np.array([math.cos(a), 0.05 + 0.25 * (k % 2), math.sin(a)]) * m.r.uniform(0.9, 1.2) * h * 0.42
        m.tube([(0.02, h * 0.92, 0), ((q[0]) * 0.55, h + (q[1] - h) * 0.45, q[2] * 0.55), q], [r * 0.6, r * 0.42, r * 0.2], 4, cell, (0.05, 0.4), (0.7, 0.75))


def arbol(m):
    c, e = (0, 6.3, 0), (4.4, 3.0, 4.4)
    _branched(m, 3.4, 0.22, c, 4)
    m.crown(c, e, 19, 4.3, "leaves_light")
    return 0.27


def arbolito(m):
    """The forest's lower storey: a slim young tree, its leaves from head height up."""
    m.tube([(0, -0.4, 0), (0.1, 1.5, 0.05), (0.0, 3.4, 0.05)], [0.09, 0.07, 0.04], 4, "bark_ring", (0, 0.15), (0.7, 0.85))
    m.crown((0, 3.7, 0), (1.9, 1.7, 1.9), 9, 2.3, "leaves_light", 0.98, -0.5, 0.2, 0.7)
    return 0.09


def mango(m):
    c, e = (0, 5.2, 0), (4.4, 3.1, 4.4)
    _branched(m, 2.5, 0.30, c, 4)
    m.crown(c, e, 21, 4.1, "leaves_dark", 1.02, -0.7)
    return 0.36


def ceiba(m):
    c, e = (0, 11.5, 0), (6.6, 3.6, 6.6)
    _branched(m, 8.0, 0.62, c, 5, "bark_ring", 8, 0.5)
    for k in range(5):                                       # its buttresses
        a = 2 * math.pi * k / 5
        d = np.array([math.cos(a), 0, math.sin(a)])
        n = np.array([-d[2], 0, d[0]])
        for s in (1, -1):
            t = [m.add(d * 0.4 + np.array([0, 2.6, 0]), n * s, m.uv("bark_ring", 0, 0), 0, 0.9),
                 m.add(d * 1.75 + np.array([0, -0.5, 0]), n * s, m.uv("bark_ring", 1, 1), 0, 0.75),
                 m.add(d * 0.3 + np.array([0, -0.5, 0]), n * s, m.uv("bark_ring", 0, 1), 0, 0.7)]
            m.i += t if s > 0 else t[::-1]
    m.crown(c, e, 26, 5.2, "leaves_light", 0.98, -0.35, 0.5)
    return 0.85


def flamboyan(m):
    c, e = (0, 5.0, 0), (4.9, 1.5, 4.9)
    _branched(m, 2.6, 0.24, c, 5)
    m.crown(c, e, 18, 4.0, "flamboyan", 1.05, -0.2, 1.1)
    return 0.3


def yagrumo(m):
    m.tube([(0, -0.5, 0), (0.12, 4.0, 0.05), (0.05, 8.0, 0)], [0.17, 0.13, 0.10], 5, "bark_ring", (0, 0.15), (0.9, 1.0))
    for k in range(4):
        a = 2 * math.pi * k / 4 + 0.4
        q = np.array([1.5 * math.cos(a), 8.6 + 0.5 * (k % 2), 1.5 * math.sin(a)])
        m.tube([(0.05, 7.2 + 0.2 * k, 0), (q[0] * 0.7, 7.9 + 0.2 * k, q[2] * 0.7), q], [0.08, 0.06, 0.05], 3, "bark_ring", (0.1, 0.4), (0.8, 0.9))
        for j in range(3):
            b = a + (j - 1) * 1.3
            f = np.array([0.55 * math.cos(b), 1.0, 0.55 * math.sin(b)])
            m.card(q + np.array([0.75 * math.cos(b), -0.1 + 0.25 * j, 0.75 * math.sin(b)]), f, 2.0, "yagrumo", b, ((0, 8.2, 0), (3, 1.6, 3)), 0.8, 1.05)
    for j in range(3):
        m.card((0.1, 8.9 + 0.2 * j, 0), (0.5 * math.cos(j * 2.1), 1, 0.5 * math.sin(j * 2.1)), 2.1, "yagrumo", j, ((0, 8.2, 0), (3, 1.6, 3)), 0.8, 1.08)
    return 0.16


def helecho_arboreo(m):
    m.tube([(0, -0.5, 0), (0.1, 1.8, 0.05), (0.05, 3.6, 0)], [0.17, 0.13, 0.12], 6, "bark_rough", (0, 0.08), (0.7, 0.85))
    for k in range(13):
        m.frond((0.05, 3.6, 0), k * 2.39996, 0.85 - 0.07 * k, 2.7, 1.25, 1.35, 3, "fern", 0.25, 0.8, 1.05 - 0.02 * k)
    return 0.17


def bambu(m):
    m.cross(3, 6.4, 9.2, "bamboo", 1.0, 1.2, -0.3, (0.7, 1.08), 0.7)
    m.cross(2, 5.2, 7.4, "bamboo", 1.0, 1.7, -0.3, (0.62, 1.0), 1.1)
    return 0.55


def arbol_seco(m):
    p = [(0, -0.4, 0), (0.25, 1.1, 0.1), (0.05, 2.2, -0.1)]
    m.tube(p, [0.17, 0.12, 0.09], 5, "bark_ring", (0, 0.04), (0.8, 0.95))
    c, e = (0, 3.3, 0), (2.4, 1.2, 2.4)
    for k in range(5):
        a = 2 * math.pi * k / 5
        m.tube([(0.05, 1.9, -0.1), (1.0 * math.cos(a), 2.7 + 0.2 * (k % 2), 1.0 * math.sin(a)), (1.8 * math.cos(a + 0.3), 3.3 + 0.3 * (k % 2), 1.8 * math.sin(a + 0.3))],
               [0.07, 0.05, 0.025], 3, "bark_ring", (0.03, 0.25), (0.85, 1.0))
    m.crown(c, e, 11, 2.3, "dry_twigs", 1.1, -0.3, 0.6, 0.35)
    return 0.16


def cactus(m):
    m.tube([(0, -0.4, 0), (0, 1.7, 0), (0.04, 3.5, 0)], [0.17, 0.18, 0.15], 7, "cactus", (0, 0), (0.85, 1.05), True)
    for a, y, h in ((0.4, 1.0, 1.7), (2.6, 1.4, 1.5), (4.4, 0.8, 1.1)):
        x, z = 0.55 * math.cos(a), 0.55 * math.sin(a)
        m.tube([(x * 0.2, y - 0.1, z * 0.2), (x * 0.85, y + 0.12, z * 0.85), (x, y + 0.5, z), (x * 1.02, y + h, z * 1.02)], [0.11, 0.12, 0.13, 0.11], 6, "cactus", (0, 0), (0.8, 1.05), True)
    return 0.2


def mangle(m):
    c, e = (0, 3.9, 0), (2.7, 1.8, 2.7)
    m.tube([(0, 0.9, 0), (0.1, 2.2, 0), (0, 3.4, 0)], [0.13, 0.11, 0.07], 5, "bark_rough", (0, 0.05), (0.7, 0.8))
    for k in range(7):                                       # stilt roots into the mud
        a = 2 * math.pi * k / 7 + 0.2
        d = np.array([math.cos(a), 0, math.sin(a)])
        s = 1.2 + 0.35 * (k % 3)
        m.tube([(0, 1.0 + 0.12 * (k % 3), 0), d * s * 0.62 + np.array([0, 0.85, 0]), d * s + np.array([0, -0.7, 0])], [0.06, 0.05, 0.045], 3, "bark_rough", (0, 0), (0.75, 0.6))
    m.crown(c, e, 13, 2.7, "leaves_dark", 1.05, -0.45)
    return 0.3


def platano(m):
    m.tube([(0, -0.3, 0), (0.05, 1.0, 0), (0.02, 1.9, 0)], [0.17, 0.14, 0.09], 6, "stem_green", (0, 0.1), (0.75, 1.0))
    for k in range(8):
        m.frond((0.02, 1.8, 0), k * 2.39996, 1.25 - 0.13 * k, 2.3, 0.85, 1.5, 3, "banana", 0.3, 0.8, 1.08 - 0.03 * k)
    return 0.16


def uva_de_playa(m):
    c, e = (0, 1.15, 0), (1.7, 1.05, 1.7)
    for k in range(4):                                       # its stems lean out from one root
        a = 2 * math.pi * k / 4 + 0.5
        x, z = math.cos(a), math.sin(a)
        m.tube([(0.10 * x, -0.3, 0.10 * z), (0.35 * x, 0.5, 0.35 * z), (0.95 * x, 1.25, 0.95 * z)], [0.07, 0.055, 0.03], 3, "bark_ring", (0, 0.15), (0.7, 0.9))
    m.crown(c, e, 11, 1.9, "leaves_light", 1.05, -0.3, 0.2, 0.3)
    return 0.0


def arbusto(m):
    m.cross(3, 1.9, 1.5, "bush", 0.5, 0.1, -0.15, (0.6, 1.08), 0.25)
    m.card((0, 0.95, 0), (0.25, 1, 0.1), 1.7, "bush", 0.7, ((0, 0.5, 0), (1, 1, 1)), 0.5, 1.05)
    return 0.0


def amapola(m):
    m.cross(3, 1.8, 1.7, "hibiscus", 0.5, 0.1, -0.12, (0.65, 1.1), 0.25)
    m.card((0, 1.05, 0), (0.2, 1, -0.2), 1.6, "hibiscus", 0.3, ((0, 0.5, 0), (1, 1.2, 1)), 0.5, 1.08)
    return 0.0


def helecho(m):
    for k in range(9):
        m.frond((0, 0.05, 0), k * 2.39996, 1.05 - 0.05 * k, 1.25, 0.55, 1.45, 2, "fern", 0.2, 0.6, 1.05 - 0.03 * k)
    return 0.0


def yerba_alta(m):
    m.cross(4, 1.9, 1.75, "tall_grass", 1.0, 0.35, -0.08, (0.6, 1.08), 0.35)
    return 0.0


def piedra(m):
    _stone(m, 0.75, 0.62)
    return 0.62


def peña(m):
    _stone(m, 1.7, 0.8)
    return 1.45


def _stone(m, r, flat):
    """A lump: an icosahedron split once, its points pushed in and out."""
    g = (1 + 5 ** 0.5) / 2
    v = [np.array(p, float) / np.linalg.norm(p) for p in
         [(-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0), (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g), (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1)]]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
         (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    mid, out = {}, []

    def half(a, b):
        k = (min(a, b), max(a, b))
        if k not in mid:
            p = v[a] + v[b]
            v.append(p / np.linalg.norm(p))
            mid[k] = len(v) - 1
        return mid[k]
    for a, b, c in f:
        x, y, z = half(a, b), half(b, c), half(c, a)
        out += [(a, x, z), (b, y, x), (c, z, y), (x, y, z)]
    dirs = m.r.normal(0, 1, (7, 3))
    p = [q * (1 + 0.16 * sum(math.tanh(2.2 * float(q @ d)) for d in dirs) / 2.2) for q in v]
    p = [np.array([q[0] * r, max(q[1] * r * flat, -0.35 * r) + 0.12 * r, q[2] * r]) for q in p]
    for t in out:
        a, b, c = (p[k] for k in t)
        n = np.cross(b - a, c - a)
        if n @ (a + b + c) < 0:
            n, b, c = -n, c, b
        ln = np.linalg.norm(n)
        if ln < 1e-9:
            continue
        ax = 0 if abs(n[0]) > max(abs(n[1]), abs(n[2])) else (1 if abs(n[1]) > abs(n[2]) else 2)
        u = [k for k in range(3) if k != ax]
        # glTF and Godot differ in winding: triangles here run clockwise seen from outside (Godot's front)
        m.i += [m.add(q, n, m.uv("rock", (q[u[0]] / (2.6 * r) + 0.5) % 1, (q[u[1]] / (2.6 * r) + 0.5) % 1), 0, 0.72 + 0.28 * np.clip(q[1] / (r * flat), 0, 1.1)) for q in (a, c, b)]


# name -> (how it is made, layer: 0 a tree with a far picture, 1 a shrub or stone, 2 grass at the feet)
KINDS = [("palma", palma, 0), ("palma_real", palma_real, 0), ("arbol", arbol, 0), ("mango", mango, 0), ("ceiba", ceiba, 0),
         ("flamboyan", flamboyan, 0), ("yagrumo", yagrumo, 0), ("helecho_arboreo", helecho_arboreo, 0), ("bambu", bambu, 0),
         ("arbol_seco", arbol_seco, 0), ("mangle", mangle, 0), ("arbolito", arbolito, 0), ("cactus", cactus, 1), ("platano", platano, 1),
         ("uva_de_playa", uva_de_playa, 1), ("arbusto", arbusto, 1), ("amapola", amapola, 1), ("helecho", helecho, 1),
         ("yerba_alta", yerba_alta, 1), ("piedra", piedra, 1), ("pena", peña, 1)]
K = {n: k for k, (n, _, _) in enumerate(KINDS)}
FAR = {"arbolito": 230.0}                          # metres a tree's far picture is drawn to (440 unless said here)


# ---------------------------------------------------------------------------------------------- far pictures
SUN = np.array([-0.45, 0.72, 0.53])


def picture(v, tri, atlas, px=CELL, over=3, yaw=0.0, margin=1.03):
    """The model from the side as a square picture and its size in metres: (px, px, 4), side; the root's level is the
    bottom edge (0.4 m of trunk hidden in the ground is left out)."""
    v = v.copy()
    c, s = math.cos(yaw), math.sin(yaw)
    for a in (0, 3):
        x, z = v[:, a].copy(), v[:, a + 2].copy()
        v[:, a], v[:, a + 2] = c * x + s * z, -s * x + c * z
    size = margin * max(2 * np.abs(v[:, 0]).max(), v[:, 1].max())
    n = px * over
    X, Y, Z = (v[:, 0] / size + 0.5) * n, (1 - v[:, 1] / size) * n, v[:, 2]
    img, dep = np.zeros((n, n, 4), np.float32), np.full((n, n), -1e9)
    H, W = atlas.shape[:2]
    for t in tri:
        x, y = X[t], Y[t]
        i0, i1 = int(max(0, math.floor(x.min()))), int(min(n - 1, math.ceil(x.max())))
        j0, j1 = int(max(0, math.floor(y.min()))), int(min(n - 1, math.ceil(y.max())))
        den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if i1 < i0 or j1 < j0 or abs(den) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(i0, i1 + 1) + 0.5, np.arange(j0, j1 + 1) + 0.5)
        a = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
        b = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
        g = 1 - a - b
        z = a * Z[t[0]] + b * Z[t[1]] + g * Z[t[2]]
        sub = dep[j0:j1 + 1, i0:i1 + 1]
        on = (a >= -1e-6) & (b >= -1e-6) & (g >= -1e-6) & (z > sub)
        if not on.any():
            continue
        q = a[..., None] * v[t[0]] + b[..., None] * v[t[1]] + g[..., None] * v[t[2]]
        tx = atlas[np.clip((q[..., 7] * H).astype(int), 0, H - 1), np.clip((q[..., 6] * W).astype(int), 0, W - 1)]
        on &= tx[..., 3] >= 0.5
        nn = q[..., 3:6] / np.maximum(np.linalg.norm(q[..., 3:6], axis=-1, keepdims=True), 1e-6)
        lit = (0.58 + 0.50 * np.clip(nn @ SUN * 0.7 + 0.3, 0, 1)) * q[..., 9]
        im = img[j0:j1 + 1, i0:i1 + 1]
        im[on] = np.concatenate([tx[..., :3] * lit[..., None], np.ones(lit.shape + (1,))], -1)[on]
        sub[on] = z[on]
    a = img.reshape(px, over, px, over, 4)
    al = a[..., 3:]
    rgb = (a[..., :3] * al).sum((1, 3)) / np.maximum(al.sum((1, 3)), 1e-6)
    al = al.mean((1, 3))[..., 0]
    from scipy import ndimage as ndi
    clear = al < 0.02
    i = ndi.distance_transform_edt(clear, return_distances=False, return_indices=True)
    return np.clip(np.concatenate([rgb[i[0], i[1]], al[..., None]], -1), 0, 1), float(size)


def mips(a):
    """The whole chain, each level's leaves covering as much of their cell as in the full picture."""
    out, base = [a], a
    want = {}
    for j in range(ROWS):
        for i in range(COLS):
            want[j, i] = float((a[j * CELL:(j + 1) * CELL, i * CELL:(i + 1) * CELL, 3] >= 0.5).mean())
    k = 0
    while base.shape[0] > 1 or base.shape[1] > 1:
        h, w = base.shape[:2]
        b = base.reshape(h // 2 if h > 1 else 1, 2 if h > 1 else 1, w // 2 if w > 1 else 1, 2 if w > 1 else 1, 4)
        al = np.maximum(b[..., 3:], 1e-3)
        rgb = (b[..., :3] * al).sum((1, 3)) / al.sum((1, 3))
        base = np.concatenate([rgb, b[..., 3].mean((1, 3))[..., None]], -1)
        k += 1
        lev = base.copy()
        s = CELL >> k
        if s >= 2:
            for (j, i), w0 in want.items():
                c = lev[j * s:(j + 1) * s, i * s:(i + 1) * s, 3]
                if 0 < w0 < 1:
                    t = max(float(np.quantile(c, 1 - w0)), 1e-3)
                    c *= 0.5 / t
        out.append(np.clip(lev, 0, 1))
    return out


def make(seed=912):
    """(atlas mip chain, [dict per kind with v, tri, ...])"""
    atlas = np.zeros((ROWS * CELL, COLS * CELL, 4), np.float32)

    def put(k, c):
        atlas[k // COLS * CELL:(k // COLS + 1) * CELL, k % COLS * CELL:(k % COLS + 1) * CELL] = c
    for k, c in enumerate(cells(seed)):
        put(k, c)
    out, nxt = [], FIRST_PICTURE
    for k, (name, f, layer) in enumerate(KINDS):
        m = Model(seed + 100 + k)
        r = f(m)
        v, tri = m.done()
        d = {"name": name, "layer": layer, "v": v, "tri": tri, "trunk": float(r), "height": float(v[:, 1].max()),
             "radius": float(np.hypot(v[:, 0], v[:, 2]).max())}
        if layer == 0:
            pic, size = picture(v, tri, atlas)
            put(nxt, pic)
            d.update(cell=nxt, size=size)
            nxt += 1
        out.append(d)
    return mips(atlas), out


def write_kinds(out: Path, seed=912) -> dict:
    chain, kinds = make(seed)
    out.mkdir(parents=True, exist_ok=True)
    tex = b"".join(np.rint(m * 255).astype(np.uint8).tobytes() for m in chain)
    (out / "isla_plants.rgba8").write_bytes(tex)
    blob, rows = b"", []
    for d in kinds:
        row = {k: d[k] for k in ("name", "layer", "trunk", "height", "radius") if k in d}
        row.update({"vertices": len(d["v"]), "triangles": len(d["tri"]), "at": len(blob)})
        if "cell" in d:
            row.update(cell=d["cell"], size=round(d["size"], 3), far=FAR.get(d["name"], 440.0))
        blob += d["v"].astype("<f4").tobytes() + d["tri"].astype("<i4").tobytes()
        rows.append(row)
    (out / "isla_plants.bin").write_bytes(blob)
    meta = {"format": "edon-island-plants/1", "source": "generated by island_plants.py (original)", "seed": seed,
            "atlas": {"width": COLS * CELL, "height": ROWS * CELL, "cols": COLS, "rows": ROWS, "levels": len(chain)},
            "vertex": ["x", "y", "z", "nx", "ny", "nz", "u", "v", "sway", "light"], "kinds": rows,
            "grass_cells": [CELLS.index("grass"), CELLS.index("tall_grass"), CELLS.index("fern")],
            "sha256": {"isla_plants.rgba8": hashlib.sha256(tex).hexdigest(), "isla_plants.bin": hashlib.sha256(blob).hexdigest()}}
    (out / "isla_plants.json").write_text(json.dumps(meta, indent=1))
    return meta


# ---------------------------------------------------------------------------------------------- where they stand
def mix(i, j):
    """A cell's own number, 32 bits: the same in plants.gd."""
    h = (np.asarray(i, np.uint64) * np.uint64(374761393) + np.asarray(j, np.uint64) * np.uint64(668265263)) & np.uint64(0xffffffff)
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(1274126177)) & np.uint64(0xffffffff)
    return (h ^ (h >> np.uint64(16))).astype(np.int64)


def stand(i, j, x0, z0, cell):
    """Where in cell (i, j) its plant stands, its turn (radians) and its size (1 = as modelled)."""
    h = mix(i, j)
    return (x0 + (np.asarray(i) + 0.15 + 0.7 * (h & 255) / 255) * cell, z0 + (np.asarray(j) + 0.15 + 0.7 * (h >> 8 & 255) / 255) * cell,
            (h >> 16 & 255) / 255 * 2 * np.pi, 0.78 + 0.5 * (h >> 24 & 255) / 255)


def _pick(w, u):
    """One column of each row of weights, by the row's draw u in 0..1; -1 where a row has none."""
    c = np.cumsum(w, 1)
    k = (u[:, None] * c[:, -1:] >= c).sum(1)
    return np.where(c[:, -1] > 0, np.minimum(k, w.shape[1] - 1), -1)


def lake_level(water, shape, x0=0):
    """The water's level over each cell of a lake, NaN elsewhere."""
    a = np.full(shape, np.nan, np.float32)
    for lk in water.get("lakes", []):
        for i0, j0, i1, j1 in lk["rects"]:
            a[max(0, j0):j1, max(0, i0):i1] = lk["level"]
    return a


# metres between a pavement and what grows beside it: trees; shrubs and tall grass (KINDS' third field); a stone's edge
VERGE = {0: 2.6, 1: 1.7}
STONES = ("piedra", "pena")


def plant_map(h, surface, dry, keep, water=None, cell=4.0, x0=0.0, z0=0.0, sea_y=3.5, seed=20261223, roadside=None, radii=None):
    """One byte per cell: 0 nothing, k + 1 a plant of kind k. keep: True where nothing may grow (cities, houses);
    roadside: metres from every point to a road's pavement, which trunks and leaves stay clear of; radii: each kind's
    radius as modelled, so that a stone's side stays clear too, not only its middle."""
    from scipy import ndimage as ndi

    import island_terrain as T
    r = np.random.default_rng(seed)
    nz, nx = h.shape
    out = np.zeros((nz, nx), np.uint8)
    R = r.random((nz, nx), np.float32)
    big = T.noise((nz, nx), 60.0 / cell, seed + 1)
    mid = T.noise((nz, nx), 22.0 / cell, seed + 2)
    sea_d = ndi.distance_transform_edt(surface != T.SEABED).astype(np.float32) * cell if (surface == T.SEABED).any() else np.full((nz, nx), 1e6, np.float32)
    riv_d = ndi.distance_transform_edt(surface != T.RIVERBED).astype(np.float32) * cell if (surface == T.RIVERBED).any() else np.full((nz, nx), 1e6, np.float32)
    gz, gx = np.gradient(h, cell)
    ok = ~ndi.binary_dilation(np.asarray(keep) > 0, iterations=2) if np.any(keep) else np.ones((nz, nx), bool)
    ok &= np.hypot(gx, gz) < 0.97
    ok[:, -1] = ok[-1] = ok[0] = ok[:, 0] = False
    lake = lake_level(water or {}, (nz, nx))
    lake = np.where(np.isnan(lake), -1e9, lake)
    lake = np.maximum(lake, sea_y)
    coast_mud = (surface == T.MUD) & (sea_d < 90)

    peaks = {q: ndi.maximum_filter(R, size=2 * q + 1) == R for q in (1, 2, 3, 4, 5)}
    spread = {T.FOREST: 1, T.SCRUB: 2, T.SAND: 2, T.GRASS: 4, T.DRYGRASS: 5, T.URBAN: 5, T.DIRT: 3, T.CROP: 5, T.MUD: 3}
    tree = np.zeros((nz, nx), bool)
    for k, q in spread.items():
        tree |= (surface == k) & peaks[q]
    tree |= coast_mud & peaks[1]
    tree &= ~((surface == T.FOREST) & (big > 1.35) & ~peaks[2])              # clearings
    tree &= ~((surface == T.SAND) & (sea_d < 9))

    def take(mask):
        j, i = np.nonzero(mask & ok)
        x, z, _, _ = stand(i, j, x0, z0, cell)
        u, w = (x - x0) / cell - i, (z - z0) / cell - j
        a, b, c, d = h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]
        y = np.where(u + w <= 1, a + u * (b - a) + w * (c - a), d + (1 - u) * (c - d) + (1 - w) * (b - d))
        return j, i, y, surface[j, i], dry[j, i], sea_d[j, i], riv_d[j, i], big[j, i], mid[j, i], y - lake[j, i]
    step = T._step
    # trees
    j, i, y, s, d, sea, riv, nb, nm, over = take(tree)
    wet, w = 1 - d, np.zeros((len(j), len(KINDS)), np.float32)
    g = {n: np.clip(0.35 + 1.1 * (nb * math.cos(k * 1.7) + nm * math.sin(k * 1.7)), 0.08, 3) for k, n in enumerate(("arbol", "mango", "yagrumo", "palma_real", "bambu"))}
    on = (s == T.FOREST).astype(np.float32)
    high = step(105, 150, y)
    w[:, K["arbol"]] = on * wet * 3.4 * g["arbol"] * (1 - 0.6 * high)
    w[:, K["mango"]] = on * wet * 2.0 * g["mango"] * (1 - 0.8 * high)
    w[:, K["yagrumo"]] = on * wet * 1.5 * g["yagrumo"] * step(15, 60, y)
    w[:, K["palma_real"]] = on * wet * (0.45 * g["palma_real"] + 1.6 * high)
    w[:, K["helecho_arboreo"]] = on * wet * 2.4 * step(80, 140, y)
    w[:, K["ceiba"]] = on * wet * 0.16 * (1 - high)
    w[:, K["flamboyan"]] = on * 0.28 * (1 - high)
    w[:, K["bambu"]] = on * wet * (0.22 * g["bambu"] + 4.0 * (riv < 18))
    w[:, K["arbol_seco"]] = on * 7.0 * d ** 1.5
    w[:, K["palma"]] = on * wet * 3.5 * (sea < 70)
    for k, ws in {T.SCRUB: {"arbol_seco": 5, "flamboyan": 0.25, "mango": 0.2}, T.SAND: {"palma": 1},
                  T.GRASS: {"flamboyan": 1.0, "arbol": 1.2, "mango": 1.3, "palma_real": 0.8, "ceiba": 0.30},
                  T.DRYGRASS: {"arbol_seco": 2.6, "flamboyan": 0.8, "mango": 0.5, "palma_real": 0.2},
                  T.URBAN: {"palma_real": 1.0, "flamboyan": 0.8, "mango": 0.9, "arbol": 0.6},
                  T.DIRT: {"arbol": 1, "yagrumo": 1, "bambu": 0.4}, T.CROP: {"mango": 1, "palma_real": 1, "flamboyan": 0.4},
                  T.MUD: {"arbol": 1, "bambu": 0.8, "palma_real": 0.4}}.items():
        for n, v in ws.items():
            w[s == k, K[n]] = v
    w[(s == T.GRASS) & (riv < 18), K["bambu"]] = 6
    w[(s == T.URBAN) & (sea < 160), K["palma"]] = 2.5
    mg = coast_mud[j, i]
    w[mg] = 0
    w[mg, K["mangle"]] = 1
    kind = _pick(w, r.random(len(j)))
    good = (kind >= 0) & np.where(kind == K["mangle"], over > -0.55, over > 0.35)
    out[j[good], i[good]] = kind[good] + 1
    # the forest's lower storey, between the big trunks
    j, i, y, s, d, sea, riv, nb, nm, over = take((out == 0) & (surface == T.FOREST) & (r.random((nz, nx), np.float32) < 0.17))
    good = (over > 0.35) & (r.random(len(j)) > 0.15 + 1.1 * d)
    out[j[good], i[good]] = K["arbolito"] + 1
    # shrubs, tall grass and stones between them
    p = np.zeros(12, np.float32)
    p[[T.FOREST, T.SCRUB, T.DRYGRASS, T.URBAN, T.SAND, T.MUD, T.DIRT, T.ROCK, T.RIVERBED]] = (0.34, 0.24, 0.13, 0.016, 0.035, 0.26, 0.10, 0.12, 0.07)
    prob = p[np.minimum(surface, 11)]
    prob = np.where(surface == T.GRASS, 0.02 + 0.20 * step(0.6, 1.5, mid), prob)
    rows = (surface == T.CROP) & (np.arange(nx)[None] % 2 == 0)
    prob = np.where(rows, 0.93, np.where(surface == T.CROP, 0.0, prob))
    j, i, y, s, d, sea, riv, nb, nm, over = take((out == 0) & (r.random((nz, nx), np.float32) < prob))
    wet, w = 1 - d, np.zeros((len(j), len(KINDS)), np.float32)
    f = s == T.FOREST
    w[f] = 0
    w[:, K["helecho"]] = f * 4.0 * wet
    w[:, K["arbusto"]] = f * 2.4
    w[:, K["platano"]] = f * wet * 2.2 * step(0.5, 1.2, nm)
    w[:, K["amapola"]] = f * wet * 0.12
    w[:, K["yerba_alta"]] = f * (0.25 + 3.0 * d)
    w[:, K["cactus"]] = f * 1.6 * step(0.55, 0.9, d)
    w[:, K["piedra"]] = f * 0.14
    w[:, K["pena"]] = f * 0.05
    for k, ws in {T.SCRUB: {"yerba_alta": 3, "arbusto": 2, "cactus": 1.3, "piedra": 0.35, "pena": 0.1},
                  T.GRASS: {"yerba_alta": 3, "arbusto": 1.2, "amapola": 0.25, "helecho": 0.4, "piedra": 0.12},
                  T.DRYGRASS: {"yerba_alta": 5, "arbusto": 0.6, "cactus": 0.25, "piedra": 0.22},
                  T.URBAN: {"amapola": 2, "arbusto": 1, "platano": 0.7}, T.SAND: {"uva_de_playa": 3, "piedra": 0.25},
                  T.MUD: {"yerba_alta": 3, "helecho": 1, "arbusto": 0.7}, T.DIRT: {"arbusto": 1.5, "yerba_alta": 1.2, "helecho": 1},
                  T.ROCK: {"piedra": 2.2, "pena": 1.2, "arbusto": 0.8, "yerba_alta": 0.6}, T.RIVERBED: {"piedra": 3, "pena": 0.7}}.items():
        for n, v in ws.items():
            w[s == k, K[n]] = v
    w[(s == T.ROCK) & (d > 0.5), K["cactus"]] = 1.2
    crop = s == T.CROP
    w[crop, K["platano"]] = nm[crop] > 0
    w[crop, K["arbusto"]] = nm[crop] <= 0
    kind = _pick(w, r.random(len(j)))
    stone = (kind == K["piedra"]) | (kind == K["pena"])
    good = (kind >= 0) & (stone | (over > 0.30)) & (over > -1.0)
    out[j[good], i[good]] = kind[good] + 1
    if roadside is not None:
        j, i = np.nonzero(out)
        x, z, _, size = stand(i, j, x0, z0, cell)
        d = ndi.map_coordinates(np.asarray(roadside, np.float32), [(z - z0) / cell, (x - x0) / cell], order=1, mode="nearest")
        wide = np.array([0.0] + [float(r) if k[0] in STONES else 0.0 for k, r in zip(KINDS, radii or [0.0] * len(KINDS))])
        near = d < np.array([0.0] + [VERGE[k[2]] for k in KINDS])[out[j, i]] + wide[out[j, i]] * size
        out[j[near], i[near]] = 0
    return out


def shade_map(plants, radii, cell=4.0, most=0.36):
    """How much light reaches the ground, 255 = all: under each crown and a little round it, less."""
    from scipy import ndimage as ndi
    area = np.concatenate([[0], [math.pi * q * q if q > 1.5 else 0 for q in radii]]).astype(np.float32)
    rad = np.concatenate([[0], radii])
    f = np.zeros(plants.shape, np.float32)
    for lo, hi, sig in ((1.5, 3.4, 0.7), (3.4, 5.2, 1.0), (5.2, 99, 1.6)):
        m = (rad >= lo) & (rad < hi)
        f += ndi.gaussian_filter(np.where(m[plants], area[plants], 0) / cell ** 2, sig)
    return np.rint(255 * (1 - most * np.clip(f, 0, 1))).astype(np.uint8)


def scatter_dir(d: Path, seed=20261223) -> dict:
    from island_terrain import HeightField
    meta = json.loads((d / "terrain.json").read_text())
    f = HeightField.load(d)
    shape = f.h.shape
    keep = np.fromfile(d / "keep.u8", np.uint8).reshape(shape) if (d / "keep.u8").is_file() else np.zeros(shape, np.uint8)
    dry = np.fromfile(d / "dry.u8", np.uint8).reshape(shape) / np.float32(255)
    water = json.loads((d / "water.json").read_text())
    side = d / "roadside.u8"
    side = (np.fromfile(side, np.uint8).reshape(shape).astype(np.float32) - 128) / 16 if side.is_file() else None
    radii = [k["radius"] for k in json.loads((d / "isla_plants.json").read_text())["kinds"]]
    m = plant_map(f.h, f.surface, dry, keep, water, f.cell, f.x0, f.z0, meta["sea_y"], seed, side, radii)
    m.tofile(d / "isla_plants.u8")
    shade_map(m, radii, f.cell).tofile(d / "isla_shade.u8")
    n = np.bincount(m.ravel(), minlength=len(KINDS) + 1)[1:]
    return {"plants": int(n.sum()), "trees": int(sum(v for v, k in zip(n, KINDS) if k[2] == 0)),
            "kinds": {k[0]: int(v) for v, k in zip(n, KINDS)}}


def sheet(path, kinds, atlas, px=256):
    from PIL import Image, ImageDraw
    cols = 7
    im = Image.new("RGB", (cols * px, -(-len(kinds) // cols) * (px + 16)), (150, 190, 225))
    d = ImageDraw.Draw(im)
    for k, m in enumerate(kinds):
        p, size = picture(m["v"], m["tri"], atlas, px, 2, 0.4)
        q = Image.fromarray((p * 255).astype(np.uint8), "RGBA")
        q.putalpha(q.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
        x, y = k % cols * px, k // cols * (px + 16)
        im.paste(q, (x, y + 16), q)
        d.text((x + 4, y + 2), f"{m['name']} {len(m['tri'])} tri {m['height']:.1f} m", fill=(0, 0, 0))
    im.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("kinds")
    k.add_argument("out")
    k.add_argument("--seed", type=int, default=912)
    k.add_argument("--sheet")
    k.add_argument("--atlas")
    s = sub.add_parser("scatter")
    s.add_argument("terrain")
    s.add_argument("--seed", type=int, default=20261223)
    a = ap.parse_args(argv)
    if a.cmd == "kinds":
        meta = write_kinds(Path(a.out), a.seed)
        if a.sheet or a.atlas:
            chain, kinds = make(a.seed)
            if a.sheet:
                sheet(a.sheet, kinds, chain[0])
            if a.atlas:
                from PIL import Image
                q = chain[0]
                bg = np.array([0.55, 0.7, 0.85])
                Image.fromarray(((q[..., :3] * q[..., 3:] + bg * (1 - q[..., 3:])) * 255).astype(np.uint8)).save(a.atlas)
        print("ISLAND_PLANTS", {r["name"]: r["triangles"] for r in meta["kinds"]})
        return 0
    print(json.dumps(scatter_dir(Path(a.terrain), a.seed), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
