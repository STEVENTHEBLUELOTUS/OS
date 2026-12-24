#!/usr/bin/env python3
"""Original ground textures for the island (V9.12): 13 seamless 256 x 256 tiles made by arithmetic, no photo and no
other game's art in them. One per surface of island_terrain.py, and the forest's canopy as seen from far off.

  island_tiles.py OUT_DIR [--seed N] [--sheet sheet.png]

Writes tiles.rgb8 (the tiles one after another) and tiles.json (names, metres a tile covers, mean colours, SHA-256).
Godot builds the texture array from them with full mipmap chains (terrain.gd), drawn NEAREST up close: the PS2 look."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

N = 256
TILES = [("grass", 3.0), ("dry_grass", 3.2), ("forest_floor", 3.4), ("scrub", 3.6), ("crops", 4.0), ("urban", 4.5),
         ("dirt", 3.2), ("sand", 3.4), ("rock", 5.0), ("mud", 3.4), ("seabed", 5.0), ("riverbed", 3.0), ("canopy", 30.0)]


def rgb(*c):
    return np.array(c, np.float32)


class Tile:
    """A seamless canvas: everything drawn past one edge comes in at the other."""

    def __init__(self, seed, base):
        self.r = np.random.default_rng(seed)
        self.a = np.ones((N, N, 3), np.float32) * rgb(*base)

    def noise(self, lo, hi, falloff=1.0):
        """Periodic noise with features between lo and hi pixels across, mean 0, spread 1."""
        f = np.fft.fft2(self.r.standard_normal((N, N)))
        k = np.hypot(*np.meshgrid(np.fft.fftfreq(N), np.fft.fftfreq(N), indexing="ij"))
        band = np.where(k > 0, np.exp(-(k * lo) ** 2) * (1 - np.exp(-(k * hi) ** 2)) / np.maximum(k, 1e-6) ** falloff, 0)
        n = np.real(np.fft.ifft2(f * band))
        return (n / n.std()).astype(np.float32)

    def cells(self, count, jitter=1.0):
        """Periodic cells: (distance to the nearest seed, to the second, the nearest seed's number)."""
        from scipy.spatial import cKDTree
        s = int(np.ceil(np.sqrt(count)))
        g = np.stack(np.meshgrid(np.arange(s), np.arange(s)), -1).reshape(-1, 2) + 0.5
        p = ((g + jitter * (self.r.random((s * s, 2)) - 0.5)) * N / s) % N
        q = np.stack(np.meshgrid(np.arange(N), np.arange(N)), -1).reshape(-1, 2) + 0.5
        d, i = cKDTree(p, boxsize=N).query(q % N, k=2)
        return d[:, 0].reshape(N, N), d[:, 1].reshape(N, N), i[:, 0].reshape(N, N), len(p)

    def mul(self, m):
        self.a *= np.asarray(m, np.float32)[..., None]

    def mix(self, color, t):
        t = np.clip(np.asarray(t, np.float32), 0, 1)[..., None]
        self.a += (rgb(*color) - self.a) * t

    def strokes(self, n, length, colors, angle=(0, 2 * np.pi), curve=0.0, width=1, fade=0.45, where=None):
        """Blades and twigs: n short strokes, light at the tip."""
        c = np.array(colors, np.float32)
        for _ in range(n):
            x, y = self.r.random(2) * N
            if where is not None and where[int(y), int(x)] < self.r.random():
                continue
            t = self.r.uniform(*angle)
            k = c[self.r.integers(len(c))] * self.r.uniform(0.86, 1.14)
            m = int(self.r.uniform(0.6, 1.2) * length)
            for s in range(m):
                t += curve * self.r.uniform(-1, 1)
                x, y = x + np.cos(t), y + np.sin(t)
                lum = 1 - fade + fade * s / max(m - 1, 1)
                for w in range(width):
                    self.a[int(y) % N, int(x + w) % N] = k * lum

    def blobs(self, n, size, colors, squash=(0.45, 1.0), shade=0.35, where=None):
        """Leaves, stones, crowns: n small ellipses lit from one side."""
        c = np.array(colors, np.float32)
        for _ in range(n):
            x, y = self.r.random(2) * N
            if where is not None and where[int(y), int(x)] < self.r.random():
                continue
            s = self.r.uniform(*size)
            q = self.r.uniform(*squash)
            t = self.r.uniform(0, np.pi)
            k = c[self.r.integers(len(c))] * self.r.uniform(0.85, 1.15)
            m = int(np.ceil(s)) + 1
            yy, xx = np.mgrid[-m:m + 1, -m:m + 1]
            u, v = xx * np.cos(t) + yy * np.sin(t), -xx * np.sin(t) + yy * np.cos(t)
            d = np.hypot(u / s, v / (s * q))
            on = d <= 1
            lit = 1 - shade * np.clip((xx + yy) / (1.6 * s), -0.6, 1) - 0.25 * d ** 3
            iy, ix = (yy[on] + int(y)) % N, (xx[on] + int(x)) % N
            self.a[iy, ix] = k * lit[on][:, None]

    def done(self):
        return np.clip(np.rint(self.a), 0, 255).astype(np.uint8)


def grass(s):
    t = Tile(s, (92, 122, 52))
    t.mul(1 + 0.13 * t.noise(8, 60))
    t.mix((74, 84, 40), 0.35 * np.clip(t.noise(20, 90), 0, 1.4))
    t.strokes(5200, 9, [(118, 150, 62), (100, 134, 54), (138, 164, 74), (84, 116, 46)], (np.pi * 1.2, np.pi * 1.8), 0.12)
    t.strokes(420, 7, [(170, 178, 98), (156, 160, 84)], (np.pi * 1.2, np.pi * 1.8), 0.1)
    return t.done()


def dry_grass(s):
    t = Tile(s, (158, 138, 88))
    t.mul(1 + 0.10 * t.noise(8, 60))
    t.mix((136, 104, 70), 0.55 * np.clip(t.noise(16, 70) - 0.3, 0, 1.2))
    t.strokes(4400, 10, [(196, 176, 112), (178, 156, 94), (208, 192, 132), (150, 132, 78)], (np.pi * 1.15, np.pi * 1.85), 0.14)
    t.strokes(500, 7, [(120, 130, 62), (132, 138, 70)], (np.pi * 1.2, np.pi * 1.8), 0.1)
    return t.done()


def forest_floor(s):
    t = Tile(s, (104, 100, 58))
    t.mul(1 + 0.10 * t.noise(6, 50))
    green = np.clip(t.noise(20, 90) + 0.45, 0, 1)
    t.mix((86, 110, 48), 0.9 * green)
    t.strokes(160, 13, [(112, 92, 64), (92, 76, 54)], curve=0.16)
    t.blobs(900, (1.3, 2.7), [(136, 108, 66), (150, 120, 70), (118, 94, 58), (112, 122, 62), (160, 134, 80)], (0.35, 0.6), 0.25,
            where=np.clip(1.1 - green, 0.12, 1))
    t.strokes(3400, 8, [(96, 128, 52), (112, 144, 60), (84, 114, 46), (126, 152, 70)], (np.pi * 1.2, np.pi * 1.8), 0.12,
              where=np.clip(green + 0.15, 0, 1))
    return t.done()


def scrub(s):
    t = Tile(s, (150, 124, 86))
    t.mul(1 + 0.11 * t.noise(5, 50))
    g = np.clip(t.noise(18, 80) + 0.1, 0, 1)
    t.blobs(260, (1.2, 2.8), [(172, 154, 124), (128, 110, 84)], (0.6, 1.0))
    t.mix((112, 112, 62), 0.55 * g)
    t.strokes(3400, 8, [(128, 132, 70), (146, 144, 84), (108, 116, 58), (170, 158, 98)], (np.pi * 1.15, np.pi * 1.85), 0.14, where=g)
    return t.done()


def crops(s):
    t = Tile(s, (112, 80, 54))
    t.mul(1 + 0.12 * t.noise(4, 40))
    y = np.arange(N)
    ridge = 0.5 + 0.5 * np.cos(2 * np.pi * y / (N / 4))                       # four rows, a metre apart
    t.mul(np.repeat((0.74 + 0.34 * ridge)[:, None], N, 1))
    for row in range(4):
        for k in range(26):
            cx, cy = (k + 0.5) * N / 26 + t.r.uniform(-2, 2), row * N / 4 + t.r.uniform(-2, 2)
            for _ in range(16):
                a, m = t.r.uniform(0, 2 * np.pi), int(t.r.uniform(6, 15))
                c = np.array([(92, 132, 50), (112, 152, 60), (76, 112, 42)], np.float32)[t.r.integers(3)] * t.r.uniform(0.88, 1.12)
                for q in range(m):
                    t.a[int(cy + np.sin(a) * q * 0.8) % N, int(cx + np.cos(a) * q) % N] = c * (0.6 + 0.4 * q / m)
    return t.done()


def urban(s):
    t = Tile(s, (134, 130, 122))
    t.mul(1 + 0.045 * t.noise(1.5, 6, 0.2) + 0.07 * t.noise(20, 110))
    d1, d2, i, n = t.cells(9, 0.35)
    slab = t.r.uniform(0.93, 1.06, n)
    t.mul(slab[i])
    t.mix((92, 88, 80), np.clip(1.5 - (d2 - d1) * 0.9, 0, 0.75))              # joints
    t.blobs(620, (0.7, 1.5), [(160, 156, 148), (110, 106, 100)], (0.7, 1.0), 0.1)
    t.strokes(16, 60, [(98, 94, 88)], curve=0.35, fade=0.05)                    # cracks
    t.mix((104, 96, 80), 0.35 * np.clip(t.noise(14, 60) - 0.8, 0, 1))
    t.strokes(260, 5, [(96, 118, 58), (112, 128, 66)], (np.pi * 1.2, np.pi * 1.8), 0.1,
              where=np.clip(1.2 - (d2 - d1) * 0.5, 0, 1))                       # weeds in the joints
    return t.done()


def dirt(s):
    t = Tile(s, (146, 96, 64))
    t.mul(1 + 0.12 * t.noise(4, 46) + 0.05 * t.noise(1.2, 5, 0.2))
    t.mix((118, 76, 52), 0.5 * np.clip(t.noise(20, 90), 0, 1.2))
    t.blobs(520, (1.0, 3.0), [(172, 128, 92), (120, 84, 62), (156, 116, 86)], (0.6, 1.0))
    t.strokes(120, 5, [(120, 126, 66)], (np.pi * 1.2, np.pi * 1.8), 0.1)
    return t.done()


def sand(s):
    t = Tile(s, (224, 204, 156))
    y, x = np.mgrid[0:N, 0:N] * 2 * np.pi / N
    w = np.sin(9 * y + 1.5 * np.sin(2 * x) + 0.7 * np.sin(3 * x + 2 * y) + 0.35 * t.noise(18, 70))
    t.mul(1 + 0.035 * w + 0.035 * t.noise(1.2, 4, 0.1) + 0.03 * t.noise(20, 90))
    t.blobs(150, (0.8, 1.9), [(246, 236, 210), (196, 166, 120), (232, 196, 170)], (0.5, 1.0), 0.2)
    return t.done()


def rock(s):
    t = Tile(s, (132, 124, 110))
    y, x = np.mgrid[0:N, 0:N] * 2 * np.pi / N
    strata = np.sin(6 * y + 1.1 * np.sin(x) + 0.6 * np.sin(2 * x + y) + 0.5 * t.noise(16, 60))
    t.mul(1 + 0.10 * strata + 0.12 * t.noise(4, 40) + 0.05 * t.noise(1.2, 4, 0.1))
    d1, d2, i, n = t.cells(22, 0.95)
    t.mul(t.r.uniform(0.86, 1.10, n)[i])
    t.mix((74, 68, 60), np.clip(1.4 - (d2 - d1) * 0.55, 0, 0.85))
    t.mix((92, 100, 64), 0.5 * np.clip(t.noise(12, 60) - 0.7, 0, 1))           # moss
    return t.done()


def mud(s):
    t = Tile(s, (86, 72, 52))
    n = t.noise(14, 70)
    t.mul(1 + 0.12 * t.noise(4, 40))
    t.mix((58, 58, 48), 0.8 * np.clip(n - 0.35, 0, 1))                          # puddles
    t.mix((128, 128, 118), 0.4 * np.clip(1 - np.abs(n - 0.75) * 9, 0, 1))
    t.strokes(330, 14, [(106, 88, 62), (66, 54, 40)], curve=0.2)
    t.strokes(420, 6, [(92, 104, 52)], (np.pi * 1.2, np.pi * 1.8), 0.1, where=np.clip(0.4 - n, 0, 1))
    return t.done()


def seabed(s):
    t = Tile(s, (150, 158, 130))
    y, x = np.mgrid[0:N, 0:N] * 2 * np.pi / N
    t.mul(1 + 0.06 * np.sin(8 * y + 1.6 * np.sin(2 * x) + 0.4 * t.noise(16, 60)) + 0.05 * t.noise(3, 40))
    d1, d2, _, _ = t.cells(26, 1.0)
    t.mix((206, 216, 186), 0.45 * np.clip(1 - (d2 - d1) * 0.3, 0, 1))           # light through the water
    t.mix((74, 92, 56), 0.75 * np.clip(t.noise(20, 90) - 1.0, 0, 1))            # sea grass
    return t.done()


def riverbed(s):
    t = Tile(s, (96, 88, 74))
    t.mul(1 + 0.1 * t.noise(4, 40))
    t.blobs(260, (5.0, 11.0), [(140, 134, 122), (118, 110, 98), (156, 146, 130), (104, 100, 94)], (0.6, 0.95), 0.4)
    t.blobs(720, (2.2, 5.0), [(150, 142, 128), (112, 104, 92), (132, 120, 102), (92, 90, 84), (164, 152, 134)], (0.6, 1.0), 0.4)
    return t.done()


def canopy(s):
    t = Tile(s, (32, 56, 24))
    t.mul(1 + 0.16 * t.noise(10, 80))
    leaf = [(64, 98, 38), (54, 86, 34), (76, 112, 44), (46, 78, 32), (88, 122, 50), (58, 96, 46)]
    t.blobs(420, (7.0, 14.0), leaf, (0.8, 1.0), 0.55)
    t.blobs(300, (4.0, 8.0), leaf, (0.8, 1.0), 0.55)
    t.mul(1 + 0.12 * t.noise(1.4, 6, 0.3))
    return t.done()


# ---------------------------------------------------------------------------------------------- what roads are made of
# up the tile is across the road (or up a wall), along it is along; metres: (up, along)
ROAD_TILES = [("asfalto", (4.0, 4.0)), ("hormigon", (3.0, 3.0)), ("grava", (2.6, 2.6)), ("defensa", (1.0, 4.0)), ("baranda", (0.82, 2.4)),
              ("mediana", (3.0, 3.0)), ("acera", (3.0, 3.0)), ("adoquin", (2.0, 2.0))]


def asfalto(s):
    t = Tile(s, (92, 91, 90))
    t.mul(1 + 0.05 * t.noise(1.2, 4, 0.1) + 0.06 * t.noise(18, 90))
    t.blobs(2600, (0.6, 1.3), [(116, 114, 110), (72, 71, 72), (128, 124, 118), (82, 80, 80)], (0.7, 1.0), 0.05)
    t.mix((70, 69, 70), 0.55 * np.clip(t.noise(26, 80) - 0.9, 0, 1))            # patches
    for _ in range(5):                                                           # cracks, sealed with tar
        t.strokes(1, 90, [(52, 51, 54)], curve=0.30, fade=0.02, width=2)
    t.strokes(14, 26, [(60, 58, 60)], curve=0.5, fade=0.05)
    return t.done()


def hormigon(s):
    t = Tile(s, (164, 158, 146))
    t.mul(1 + 0.05 * t.noise(1.4, 6, 0.2) + 0.06 * t.noise(16, 90))
    y = np.arange(N)
    t.mix((120, 114, 104), np.repeat((0.35 * (np.minimum(y % 128, 128 - y % 128) < 1.2))[:, None], N, 1))      # its boards' lines
    t.mix((112, 108, 98), 0.45 * np.clip(t.noise(5, 60) - 0.7, 0, 1))           # damp and lichen
    t.blobs(190, (0.6, 1.4), [(130, 124, 114), (186, 180, 168)], (0.7, 1.0), 0.1)
    return t.done()


def grava(s):
    t = Tile(s, (142, 126, 104))
    t.mul(1 + 0.10 * t.noise(4, 50))
    t.blobs(2300, (1.0, 2.6), [(168, 156, 138), (118, 106, 92), (150, 136, 114), (184, 172, 152), (104, 96, 88)], (0.6, 1.0), 0.35)
    t.strokes(520, 6, [(108, 124, 60), (128, 138, 74)], (np.pi * 1.2, np.pi * 1.8), 0.1, where=np.clip(t.noise(14, 60) - 0.2, 0, 1))
    return t.done()


def defensa(s):
    t = Tile(s, (150, 154, 156))
    y = np.linspace(0, 1, N, endpoint=False)
    wave = 0.72 + 0.34 * np.sin(2 * np.pi * (2 * y - 0.25)) * np.where((y > 0.02) & (y < 0.98), 1, 0.2)           # its two ridges
    t.mul(np.repeat(wave[:, None], N, 1) * (1 + 0.03 * t.noise(2, 20)))
    t.mix((140, 92, 58), 0.6 * np.clip(t.noise(3, 26) - 1.35, 0, 1))            # rust
    for x in (0, 1, 2, 3):
        for yy in (0.35, 0.65):
            c = int(yy * N), int((x + 0.5) * N / 4)
            t.a[c[0] - 5:c[0] + 5, c[1] - 2:c[1] + 2] = rgb(86, 88, 90)
    return t.done()


def baranda(s):
    t = Tile(s, (188, 182, 168))
    t.mul(1 + 0.04 * t.noise(1.4, 8, 0.2) + 0.05 * t.noise(16, 90))
    y, x = np.mgrid[0:N, 0:N]
    up = 1 - y / N                                                               # 0 at its foot
    px = (x % (N // 4)) / (N // 4)                                               # four openings, 0.6 m apart
    half = np.abs(px - 0.5)
    arch = (half < 0.30) & (up > 0.20) & (up < 0.62 + 0.12 * np.sqrt(np.clip(1 - (half / 0.30) ** 2, 0, 1)))
    edge = (half < 0.35) & (up > 0.16) & (up < 0.67 + 0.14 * np.sqrt(np.clip(1 - (half / 0.35) ** 2, 0, 1)))
    t.mix((214, 208, 194), 0.8 * (edge & ~arch))
    t.mix((74, 70, 64), 0.88 * arch)
    t.mix((58, 54, 50), 0.7 * (arch & (px < 0.27)))
    t.mix((146, 138, 124), 0.7 * ((up > 0.86) & (up < 0.89)))
    t.mix((112, 106, 92), 0.5 * np.clip(t.noise(4, 60) - 0.6 - 0.8 * up, 0, 1))  # damp at the foot
    return t.done()


def mediana(s):
    t = Tile(s, (96, 126, 54))
    t.mul(1 + 0.12 * t.noise(8, 60))
    t.strokes(5200, 7, [(120, 152, 64), (104, 138, 56), (138, 164, 76), (88, 118, 46)], (np.pi * 1.2, np.pi * 1.8), 0.12)
    t.blobs(60, (1.0, 1.8), [(214, 92, 96), (236, 190, 84), (240, 236, 220)], (0.8, 1.0), 0.2)
    return t.done()


def acera(s):
    t = Tile(s, (176, 170, 158))
    t.mul(1 + 0.04 * t.noise(1.4, 6, 0.2) + 0.06 * t.noise(20, 100))
    y, x = np.mgrid[0:N, 0:N]
    j = np.minimum(np.minimum(x % 128, 128 - x % 128), np.minimum(y % 128, 128 - y % 128))
    t.mix((116, 110, 100), 0.8 * (j < 1.6))
    t.strokes(8, 50, [(128, 122, 112)], curve=0.35, fade=0.05)
    t.blobs(90, (0.8, 2.4), [(120, 116, 108), (196, 190, 178)], (0.7, 1.0), 0.05)
    return t.done()


def adoquin(s):
    t = Tile(s, (62, 66, 78))
    y, x = np.mgrid[0:N, 0:N]
    row = y // 32
    k = ((x + (row % 2) * 32) % N) // 64 + 4 * row
    tone = t.r.uniform(0.82, 1.22, 64)
    blue = t.r.uniform(0, 1, 64)
    for c, (a, b) in enumerate(((88, 100), (98, 104), (124, 108))):                # blue-grey slag, as in the old town
        t.a[..., c] = (a + (b - a) * blue[k]) * tone[k]
    ex, ey = (x + (row % 2) * 32) % 64, y % 32
    e = np.minimum(np.minimum(ex, 63 - ex), np.minimum(ey, 31 - ey))
    t.mul(np.clip(0.62 + 0.10 * e, 0, 1.06) * (1 + 0.05 * t.noise(1.4, 8, 0.2)))
    t.mix((58, 56, 50), 0.9 * (e < 1.5))
    return t.done()


def make(seed=20261223):
    g = globals()
    return {name: g[name](seed + k) for k, (name, _) in enumerate(TILES)}


def make_roads(seed=20261223):
    g = globals()
    return {name: g[name](seed + 100 + k) for k, (name, _) in enumerate(ROAD_TILES)}


def write_roads(out, seed=20261223) -> dict:
    """isla_road_tiles.rgb8 and .json beside the terrain: the layers of island_road_mesh.py, in its order."""
    t = make_roads(seed)
    raw = b"".join(t[n].tobytes() for n, _ in ROAD_TILES)
    (Path(out) / "isla_road_tiles.rgb8").write_bytes(raw)
    meta = {"format": "edon-island-tiles/1", "size": N, "seed": seed, "sha256": hashlib.sha256(raw).hexdigest(),
            "source": "generated by island_tiles.py (original)", "tiles": [{"name": n, "metres": list(m)} for n, m in ROAD_TILES]}
    (Path(out) / "isla_road_tiles.json").write_text(json.dumps(meta, indent=1))
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=20261223)
    ap.add_argument("--sheet")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t = make(a.seed)
    raw = b"".join(t[n].tobytes() for n, _ in TILES)
    (out / "tiles.rgb8").write_bytes(raw)
    meta = {"format": "edon-island-tiles/1", "size": N, "seed": a.seed, "sha256": hashlib.sha256(raw).hexdigest(),
            "source": "generated by island_tiles.py (original)",
            "tiles": [{"name": n, "metres": m, "mean": [round(float(v), 1) for v in t[n].reshape(-1, 3).mean(0)]} for n, m in TILES]}
    (out / "tiles.json").write_text(json.dumps(meta, indent=1))
    t.update(write_roads(out, a.seed))
    if a.sheet:
        from PIL import Image
        c = 5
        sh = Image.new("RGB", (c * N, -(-len(t) // c) * N))
        for k, n in enumerate(t):
            sh.paste(Image.fromarray(t[n]), (k % c * N, k // c * N))
        sh.save(a.sheet)
    print(f"ISLAND_TILES {len(TILES)} tiles of {N} x {N}, sha256 {meta['sha256'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
