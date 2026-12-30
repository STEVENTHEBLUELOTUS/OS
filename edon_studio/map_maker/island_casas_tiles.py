#!/usr/bin/env python3
"""Original facade and roof tiles for the island's cities (V9.14): one bay of one storey each, 2.4 m x 2.7 m, drawn by
arithmetic: no photo, no other project's art.

  island_casas_tiles.py OUT_DIR [--sheet sheet.png]

isla_casas_tiles.rgba8: colour and cut-out (alpha 0: a hole in a railing), layer after layer.
isla_casas_mask.rg8:    how much of a texel takes the wall's paint (R) and the paint of shutters, doors and trim (G).
isla_casas_tiles.json:  names, size, SHA-256."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

N = 256
BAY, STOREY = 2.4, 2.7                    # metres a tile covers
SEED = 20261230
WHITE, GLASS = (232, 229, 220), (44, 60, 74)


class Lienzo:
    """A tile: rows from the storey's top (0) to its floor (N). Everything drawn past the sides comes in at the other."""

    def __init__(self, seed, base=(236, 234, 228), wall=1.0, acc=0.0, rough=0.035):
        self.r = np.random.default_rng(seed)
        self.a = np.ones((N, N, 3), np.float32) * np.array(base, np.float32)
        self.m = np.zeros((N, N, 2), np.float32)
        self.m[..., 0], self.m[..., 1] = wall, acc
        self.o = np.ones((N, N), np.float32)
        self.a *= (1 + rough * self.noise(1.2, 5) + 0.5 * rough * self.noise(16, 80))[..., None]

    def noise(self, lo, hi):
        f = np.fft.fft2(self.r.standard_normal((N, N)))
        k = np.hypot(*np.meshgrid(np.fft.fftfreq(N), np.fft.fftfreq(N), indexing="ij"))
        n = np.real(np.fft.ifft2(f * np.where(k > 0, np.exp(-(k * lo) ** 2) * (1 - np.exp(-(k * hi) ** 2)) / np.maximum(k, 1e-6) ** 0.4, 0)))
        return (n / n.std()).astype(np.float32)

    def box(self, x0, y0, x1, y1, c, kind="raw", bevel=0.0):
        s = np.s_[max(int(y0), 0):min(int(y1), N), max(int(x0), 0):min(int(x1), N)]
        self.a[s] = np.array(c, np.float32)
        self.m[s] = {"raw": (0, 0), "wall": (1, 0), "acc": (0, 1)}[kind]
        self.o[s] = 1
        if bevel:                                           # lit from above and the left
            y, x = np.mgrid[s]
            if y.size:
                k = np.ones(y.shape, np.float32)
                k[:2] += bevel
                k[:, :2] += 0.6 * bevel
                k[-2:] -= bevel
                k[:, -2:] -= 0.8 * bevel
                self.a[s] *= k[..., None]

    def mul(self, x0, y0, x1, y1, k):
        self.a[max(int(y0), 0):int(y1), max(int(x0), 0):int(x1)] *= k

    def frame(self, x0, y0, x1, y1, w, c=WHITE, kind="raw"):
        for q in ((x0, y0, x1, y0 + w), (x0, y1 - w, x1, y1), (x0, y0, x0 + w, y1), (x1 - w, y0, x1, y1)):
            self.box(*q, c, kind, 0.10)

    def glass(self, x0, y0, x1, y1, c=GLASS):
        """Dark panes with the sky in them."""
        self.box(x0, y0, x1, y1, c)
        s = np.s_[int(y0):int(y1), int(x0):int(x1)]
        y, x = np.mgrid[s]
        t = 1 - (y - y0) / max(y1 - y0, 1)
        d = (x - x0) + (y - y0) * 0.8
        glint = ((d % 90) < 16) * 0.16
        self.a[s] += (np.array((96, 122, 140), np.float32) - self.a[s]) * (0.30 * t + glint)[..., None]

    def louvres(self, x0, y0, x1, y1, step, c, kind, dark=0.52):
        """Slats: each lit at its top edge, dark under."""
        self.box(x0, y0, x1, y1, c, kind)
        s = np.s_[int(y0):int(y1), int(x0):int(x1)]
        y = np.mgrid[s][0]
        f = ((y - y0) % step) / step
        self.a[s] *= (1.06 - (1.06 - dark) * f ** 1.6)[..., None]

    def done(self):
        rgba = np.dstack([np.clip(np.rint(self.a), 0, 255), self.o * 255]).astype(np.uint8)
        return rgba, np.clip(np.rint(self.m * 255), 0, 255).astype(np.uint8)


def sill(t, x0, x1, y):
    t.box(x0 - 8, y, x1 + 8, y + 7, (226, 222, 212), bevel=0.08)
    t.mul(x0 - 8, y + 7, x1 + 8, y + 12, 0.74)
    for x in (x0 - 5, x1 + 2):                             # rain has run off the sill's ends for years
        for k in range(26):
            t.mul(x, y + 12 + k, x + 3, y + 13 + k, 0.90 + 0.1 * k / 26)


def liso(s):                                                # plaster
    return Lienzo(s)


def persiana(s):                                            # aluminium jalousies in a concrete frame, the island's window
    t = Lienzo(s)
    x0, y0, x1, y1 = 66, 50, 190, 168
    t.frame(x0 - 7, y0 - 7, x1 + 7, y1 + 7, 7)
    for a, b in ((x0, 126), (130, x1)):
        t.louvres(a, y0, b, y1, 11, (206, 210, 208), "raw", 0.45)
        t.box((a + b) // 2 - 1, y0, (a + b) // 2 + 1, y1, (150, 154, 154))
    t.box(126, y0, 130, y1, (190, 192, 190))
    sill(t, x0 - 7, x1 + 7, y1 + 7)
    return t


def postigos(s):                                            # a tall window between open wooden shutters
    t = Lienzo(s)
    t.frame(84, 40, 172, 176, 7)
    t.glass(91, 47, 165, 169)
    for x in (126,):
        t.box(x, 47, x + 4, 169, WHITE)
    for y in (84, 126):
        t.box(91, y, 165, y + 3, WHITE)
    for a, b in ((52, 82), (174, 204)):
        t.box(a, 42, b, 174, (228, 228, 228), "acc", 0.12)
        t.louvres(a + 4, 48, b - 4, 104, 7, (222, 222, 222), "acc")
        t.louvres(a + 4, 112, b - 4, 168, 7, (222, 222, 222), "acc")
    sill(t, 84, 172, 176)
    return t


def puerta_alta(s):                                         # the colonial balcony door: two louvred leaves under a fan light
    t = Lienzo(s)
    x0, x1 = 76, 180
    t.frame(x0 - 9, 26, x1 + 9, N + 9, 9)
    t.glass(x0, 35, x1, 78, (70, 92, 100))
    y, x = np.mgrid[35:78, x0:x1]
    a = np.degrees(np.arctan2(78 - y, x - 127.5))
    ray = np.abs((a % 30) - 15) > 12.8
    t.a[35:78, x0:x1][ray] = WHITE
    t.box(x0, 76, x1, 82, WHITE, bevel=0.1)
    for a, b in ((x0, 127), (129, x1)):
        t.box(a, 82, b, N, (226, 226, 226), "acc", 0.12)
        t.louvres(a + 7, 92, b - 7, 176, 8, (222, 222, 222), "acc")
        t.box(a + 7, 188, b - 7, 246, (206, 206, 206), "acc", -0.14)
    t.box(127, 82, 129, N, (40, 34, 30))
    return t


def rejas(s):                                               # a sash window behind ironwork
    t = Lienzo(s)
    t.frame(68, 48, 188, 172, 7)
    t.glass(75, 55, 181, 165)
    t.box(75, 108, 181, 112, WHITE)
    for x in range(80, 181, 14):
        t.box(x, 50, x + 3, 170, (232, 232, 230))
    for y in (62, 108, 156):
        t.box(70, y, 186, y + 3, (232, 232, 230))
    yy, xx = np.mgrid[0:N, 0:N]
    for cx in (101, 128, 155):
        ring = np.abs(np.hypot(xx - cx, yy - 86) - 10) < 1.6
        t.a[ring] = (232, 232, 230)
    sill(t, 68, 188, 172)
    return t


def celosia(s):                                             # ornamental concrete blocks
    t = Lienzo(s)
    x0, y0, k = 56, 40, 24
    t.box(x0 - 5, y0 - 5, x0 + 6 * k + 5, y0 + 8 * k + 5, (226, 222, 212), "wall", 0.08)
    yy, xx = np.mgrid[0:N, 0:N]
    u, v = (xx - x0) % k - k / 2 + 0.5, (yy - y0) % k - k / 2 + 0.5
    on = (xx >= x0) & (xx < x0 + 6 * k) & (yy >= y0) & (yy < y0 + 8 * k)
    hole = on & (np.abs(u) + np.abs(v) < 10.5) & ~((np.abs(u) < 1.6) | (np.abs(v) < 1.6))
    t.a[on & (np.maximum(np.abs(u), np.abs(v)) > 11)] *= 0.82
    t.a[hole] = (54, 52, 50)
    t.m[hole] = 0
    return t


def vitrina(s):                                             # a shop's glass over a tiled base
    t = Lienzo(s)
    t.box(0, 40, N, N, (208, 206, 200), "acc")
    t.frame(10, 48, 246, 206, 6, (206, 208, 206))
    t.glass(16, 54, 240, 200, (58, 76, 84))
    t.box(126, 54, 130, 200, (206, 208, 206))
    r = t.r
    for k in range(9):                                      # things on a shelf behind it
        x = 22 + k * 24 + int(r.integers(-3, 4))
        h = int(r.integers(14, 46))
        c = np.array(((178, 74, 58), (214, 168, 76), (74, 128, 124), (198, 194, 182), (120, 86, 120))[int(r.integers(5))]) * 0.72
        if not 112 < x < 130:
            t.box(x, 196 - h, x + int(r.integers(9, 17)), 196, c)
    t.box(16, 196, 240, 200, (92, 84, 74))
    for x in range(0, N, 32):
        t.box(x, 208, x + 1, N, (150, 148, 144), "acc")
    t.box(0, 230, N, 231, (150, 148, 144), "acc")
    return t


def cortina(s):                                             # a shop's roll-up steel shutter, down
    t = Lienzo(s)
    t.box(8, 40, 248, N, (120, 122, 122))
    t.louvres(16, 54, 240, N - 4, 9, (190, 194, 194), "acc", 0.70)
    t.box(8, 38, 248, 56, (196, 198, 196), "acc", 0.12)
    t.box(118, 238, 138, 246, (60, 60, 60))
    y, x = np.mgrid[0:N, 0:N]
    rust = np.clip(t.noise(6, 40) - 1.5, 0, 1) * (y > 170) * (np.abs(x - 128) < 110)
    t.a += (np.array((126, 82, 54), np.float32) - t.a) * (0.7 * rust)[..., None]
    return t


def corrida(s):                                             # a ribbon window, side to side, under a concrete brow
    t = Lienzo(s)
    t.box(0, 58, N, 66, (224, 220, 210), bevel=0.08)
    t.mul(0, 66, N, 74, 0.8)
    t.glass(0, 74, N, 160, (52, 76, 88))
    for x in range(0, N, 64):
        t.box(x, 74, x + 4, 160, (196, 200, 198))
    t.box(0, 112, N, 115, (196, 200, 198))
    t.box(0, 160, N, 168, (224, 220, 210), bevel=0.08)
    t.mul(0, 168, N, 174, 0.8)
    return t


def corrediza(s):                                           # sliding glass onto an apartment's balcony
    t = Lienzo(s)
    t.frame(36, 38, 220, N + 6, 6, (206, 208, 206))
    t.glass(42, 44, 214, N, (56, 72, 82))
    t.box(126, 44, 131, N, (206, 208, 206))
    y, x = np.mgrid[44:N, 134:212]                          # a curtain
    t.a[44:N, 134:212] = np.array((206, 198, 180), np.float32) * (0.74 + 0.10 * np.sin(x * 0.75))[..., None]
    return t


def puerta(s):                                              # a panelled front door, a light over it
    t = Lienzo(s)
    x0, x1 = 74, 182
    t.frame(x0 - 10, 38, x1 + 10, N + 10, 10)
    t.glass(x0, 48, x1, 68, (74, 94, 100))
    t.box(x0, 68, x1, 73, WHITE)
    t.box(x0, 73, x1, N, (226, 226, 226), "acc", 0.1)
    for a, b in ((x0 + 9, 122), (134, x1 - 9)):
        for u, v in ((82, 128), (138, 184), (194, 244)):
            t.box(a, u, b, v, (200, 200, 200), "acc", -0.18)
            t.box(a + 6, u + 6, b - 6, v - 6, (228, 228, 228), "acc", 0.14)
    t.box(127, 73, 129, N, (60, 52, 46), "raw")
    t.box(118, 166, 124, 176, (196, 160, 84))
    return t


def puerta_vidrio(s):                                       # a shop's door between two narrow panes
    t = Lienzo(s)
    t.box(0, 40, N, N, (208, 206, 200), "acc")
    t.frame(66, 44, 190, N + 6, 7, (206, 208, 206))
    t.glass(73, 51, 183, N, (52, 70, 78))
    t.box(126, 51, 130, N, (206, 208, 206))
    t.box(73, 206, 183, 212, (206, 208, 206))
    t.box(114, 146, 122, 178, (222, 222, 216))
    t.box(134, 146, 142, 178, (222, 222, 216))
    t.box(82, 92, 112, 108, (224, 218, 198))               # ABIERTO, too small to read
    t.box(86, 98, 108, 102, (170, 58, 48))
    for x0, x1 in ((8, 60), (196, 248)):
        t.frame(x0, 48, x1, 206, 5, (206, 208, 206))
        t.glass(x0 + 5, 53, x1 - 5, 201, (58, 76, 84))
    return t


def puerta_reja(s):                                         # a house's iron gate over a dark doorway
    t = Lienzo(s)
    x0, x1 = 76, 180
    t.frame(x0 - 7, 44, x1 + 7, N + 7, 7)
    t.box(x0, 51, x1, N, (64, 56, 50))
    t.box(x0 + 16, 66, x1 - 16, N, (170, 170, 170), "acc", 0.1)
    for x in range(x0 + 3, x1, 13):
        t.box(x, 51, x + 3, N, (234, 234, 232))
    for y in (60, 130, 196, 244):
        t.box(x0, y, x1, y + 4, (234, 234, 232))
    yy, xx = np.mgrid[0:N, 0:N]
    for cy in (95, 163):
        d = np.abs(np.abs(xx - 128) / 1.0 + np.abs(yy - cy) * 1.0 - 24) < 2.4
        t.a[d] = (234, 234, 232)
        t.m[d] = 0
    return t


def tablas(s):                                              # painted clapboard
    t = Lienzo(s, rough=0.03)
    y, x = np.mgrid[0:N, 0:N]
    f = (y % 16) / 16.0
    t.a *= (1.04 - 0.05 * f - 0.36 * (f > 0.88))[..., None]
    for k in range(16):
        e = int(t.r.integers(0, N))
        t.mul(e, k * 16, e + 1, k * 16 + 14, 0.7)
    worn = np.clip(t.noise(3, 14) - 2.0, 0, 1)
    t.a += (np.array((150, 136, 118), np.float32) - t.a) * (0.6 * worn)[..., None]
    return t


def tablas_ventana(s):                                      # clapboard, a window with solid board shutters
    t = tablas(s)
    t.frame(82, 50, 174, 172, 7)
    t.glass(89, 57, 167, 165)
    t.box(89, 109, 167, 113, WHITE)
    t.box(126, 57, 130, 165, WHITE)
    for a, b in ((50, 81), (175, 206)):
        t.box(a, 52, b, 170, (224, 224, 224), "acc", 0.12)
        for x in range(a + 7, b - 3, 8):
            t.box(x, 54, x + 1, 168, (150, 150, 150), "acc")
        for y in (70, 146):
            t.box(a + 2, y, b - 2, y + 8, (236, 236, 236), "acc", 0.12)
    sill(t, 82, 174, 172)
    return t


def azotea(s):                                              # a flat roof: sealed white once, grey at the puddles since
    t = Lienzo(s, (188, 184, 174), 0, 0, 0.05)
    n = t.noise(18, 90)
    t.a *= (1 - 0.13 * np.clip(n, 0, 2))[..., None]
    t.a += (np.array((112, 110, 100), np.float32) - t.a) * (0.5 * np.clip(t.noise(9, 40) - 1.1, 0, 1))[..., None]
    for x in (0, 128):
        t.mul(x, 0, x + 2, N, 0.86)
    return t


def zinc(s):                                                # corrugated sheets, down the slope, lapped
    t = Lienzo(s, (206, 208, 208), 0, 1, 0.02)
    y, x = np.mgrid[0:N, 0:N]
    t.a *= (0.86 + 0.20 * np.sin(x * 2 * np.pi / 16))[..., None]
    t.mul(0, 126, N, 129, 0.66)
    t.mul(0, 252, N, N, 0.66)
    for x0 in range(0, N, 64):
        t.mul(x0, 0, x0 + 2, N, 0.75)
    rust = np.clip(0.8 * t.noise(4, 26) + 0.5 * t.noise(20, 90) - 1.0, 0, 1)
    t.a += (np.array((142, 84, 52), np.float32) - t.a) * (0.75 * rust)[..., None]
    t.m[..., 1] *= 1 - 0.8 * rust
    return t


def teja(s):                                                # clay barrel tiles
    t = Lienzo(s, (186, 98, 66), 0, 0, 0.05)
    y, x = np.mgrid[0:N, 0:N]
    row = y // 32
    col = ((x + 0) // 16)
    tone = t.r.uniform(0.78, 1.16, (8, 16))
    f, g = (x % 16) / 16.0, (y % 32) / 32.0
    t.a *= (tone[row % 8, col % 16] * (0.62 + 0.48 * np.sin(np.pi * f)) * (1.04 - 0.42 * (g > 0.9)))[..., None]
    return t


def lona(s):                                                # an awning's stripes
    t = Lienzo(s, (236, 232, 222), 0, 0, 0.03)
    for x in range(0, N, 64):
        t.box(x, 0, x + 32, N, (228, 228, 228), "acc")
    t.a *= (1 + 0.03 * t.noise(2, 6))[..., None]
    return t


def _cut(t, on):
    t.o[:] = on
    t.m[~on] = 0
    return t


def hierro(s):                                              # a wrought-iron rail: 1 tile = 2.4 m x 1 m
    t = Lienzo(s, (44, 44, 46), 0, 0, 0.05)
    y, x = np.mgrid[0:N, 0:N]
    on = (y < 14) | ((y > 226) & (y < 238)) | (x % 32 < 6)
    for cx in range(16, N, 64):
        for cy in (70, 176):
            on |= np.abs(np.hypot((x - cx - 3), (y - cy) * 0.5) - 12) < 3.4
    on |= (y > 116) & (y < 124)
    return _cut(t, on)


def balaustres(s):                                          # turned concrete balusters
    t = Lienzo(s, (230, 226, 216), 0, 0, 0.03)
    y, x = np.mgrid[0:N, 0:N]
    u = np.abs(x % 32 - 15.5)
    v = np.clip((y - 34) / 180.0, 0, 1)
    w = 5.5 + 5.5 * np.exp(-((v - 0.66) / 0.17) ** 2) + 3.0 * (v < 0.07) + 3.0 * (v > 0.93)
    t.a *= (1.05 - 0.45 * np.clip((x % 32 - 15.5) / 12, 0, 1))[..., None]
    return _cut(t, (y < 34) | (y > 214) | (u < w))


def bloque(s):                                              # a rail of pierced blocks
    t = Lienzo(s, (230, 226, 216), 1, 0, 0.03)
    y, x = np.mgrid[0:N, 0:N]
    u, v = np.abs(x % 64 - 31.5), np.abs((y - 24) % 104 - 52)
    return _cut(t, (y < 24) | (y > 232) | ~((u / 24 + v / 40) < 1) | (u < 4) | (v < 7))


def moldura(s):                                             # cornices, sills, slabs, posts: painted trim
    return Lienzo(s, (238, 235, 226), 0, 0, 0.025)


def pintura(s):                                             # anything in the accent colour
    return Lienzo(s, (226, 226, 226), 0, 1, 0.03)


def placa(s):                                               # a solar heater's collector
    t = Lienzo(s, (34, 42, 62), 0, 0, 0.04)
    t.frame(0, 0, N, N, 10, (186, 188, 188))
    for x in range(26, N - 10, 26):
        t.box(x, 10, x + 3, N - 10, (62, 74, 98))
    return t


def garaje(s):                                              # the car port's folding gate
    t = Lienzo(s)
    t.box(14, 42, 242, N, (58, 54, 50))
    for x in range(18, 240, 12):
        t.box(x, 46, x + 4, N, (230, 230, 230), "acc")
    for y in (46, 140, 244):
        t.box(14, y, 242, y + 6, (230, 230, 230), "acc")
    return t


LAYERS = [liso, persiana, postigos, puerta_alta, rejas, celosia, vitrina, cortina, corrida, corrediza, puerta, puerta_vidrio,
          puerta_reja, garaje, tablas, tablas_ventana, azotea, zinc, teja, lona, hierro, balaustres, bloque, moldura, pintura, placa]
NAMES = [f.__name__ for f in LAYERS]
CUT = ("hierro", "balaustres", "bloque")


def make(seed=SEED):
    return [f(seed + k).done() for k, f in enumerate(LAYERS)]


def write(out) -> dict:
    out = Path(out)
    t = make()
    rgba, mask = b"".join(a.tobytes() for a, _ in t), b"".join(m.tobytes() for _, m in t)
    (out / "isla_casas_tiles.rgba8").write_bytes(rgba)
    (out / "isla_casas_mask.rg8").write_bytes(mask)
    meta = {"format": "edon-island-casas-tiles/1", "size": N, "metres": [BAY, STOREY], "names": NAMES, "seed": SEED,
            "source": "generated by island_casas_tiles.py (original)", "sha256": hashlib.sha256(rgba + mask).hexdigest()}
    (out / "isla_casas_tiles.json").write_text(json.dumps(meta, indent=1))
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--sheet")
    a = ap.parse_args(argv)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    meta = write(a.out)
    if a.sheet:
        from PIL import Image
        t = make()
        im = Image.new("RGB", (9 * 200, 3 * 200), (150, 170, 190))
        for k, (c, m) in enumerate(t):
            f, g = m[..., :1] / 255.0, m[..., 1:] / 255.0
            p = c[..., :3] * (1 - f - g + f * np.array((0.94, 0.80, 0.55)) + g * np.array((0.20, 0.46, 0.42)))
            q = Image.fromarray(np.dstack([p, c[..., 3]]).astype(np.uint8), "RGBA").resize((196, 196))
            im.paste(q, (k % 9 * 200, k // 9 * 200), q)
        im.save(a.sheet)
    print(f"CASAS_TILES {len(NAMES)} layers of {N} x {N}, sha256 {meta['sha256'][:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
