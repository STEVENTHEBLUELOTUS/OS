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

    def lay(self, d, c, kind="raw"):
        """Colour c where d < 0 (d: pixels from its edge), the edge itself blended."""
        k = np.clip(0.5 - np.asarray(d, np.float32), 0, 1)[..., None]
        self.a += (np.array(c, np.float32) - self.a) * k
        self.m += (np.array({"raw": (0, 0), "wall": (1, 0), "acc": (0, 1)}[kind], np.float32) - self.m) * k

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


def postigos(s):                                            # the old houses' window: two leaves of movable louvres that fill it, coloured lights over them
    t = Lienzo(s)
    x0, y0, x1, y1 = 78, 40, 178, 176
    t.frame(x0, y0, x1, y1, 7)
    t.box(x0 + 7, y0 + 7, x1 - 7, y0 + 26, WHITE)
    for k, c in enumerate(((190, 92, 66), (206, 166, 70), (62, 120, 128), (190, 92, 66))):
        t.box(x0 + 9 + k * 21, y0 + 9, x0 + 28 + k * 21, y0 + 24, c, bevel=0.16)
    for a, b in ((x0 + 7, 127), (129, x1 - 7)):
        t.box(a, y0 + 28, b, y1 - 7, (226, 226, 226), "acc", 0.12)
        t.louvres(a + 5, y0 + 34, b - 5, 114, 7, (222, 222, 222), "acc")
        t.louvres(a + 5, 122, b - 5, y1 - 13, 7, (222, 222, 222), "acc")
    t.box(127, y0 + 28, 129, y1 - 7, (40, 34, 30))
    sill(t, x0, x1, y1)
    return t


def fan(t, cx, cy, tall, every, w, clip):
    """A fan light's bars: rays from (cx, cy) every so many degrees, w pixels half-thick, inside clip."""
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    r, a = np.hypot(x - cx, tall * (cy - y)), np.degrees(np.arctan2(tall * (cy - y), x - cx))
    off = np.abs((a + every / 2) % every - every / 2)
    d = np.minimum(r * np.radians(off) - w, r - 9)
    t.lay(np.maximum(d, clip(x, y)), WHITE)


def puerta_alta(s):                                         # the colonial balcony door: two louvred leaves under a fan light
    t = Lienzo(s)
    x0, x1 = 76, 180
    t.frame(x0 - 9, 20, x1 + 9, N + 9, 9)
    t.glass(x0, 29, x1, 56, (70, 92, 100))
    fan(t, 127.5, 56, 1.7, 30, 1.5, lambda x, y: np.maximum(np.maximum(29 - y, y - 56), np.maximum(x0 - x, x - x1)))
    t.box(x0, 54, x1, 60, WHITE, bevel=0.1)
    for a, b in ((x0, 127), (129, x1)):
        t.box(a, 60, b, N, (226, 226, 226), "acc", 0.12)
        t.louvres(a + 7, 70, b - 7, 166, 8, (222, 222, 222), "acc")
        t.box(a + 7, 178, b - 7, 246, (206, 206, 206), "acc", -0.14)
    t.box(127, 60, 129, N, (40, 34, 30))
    return t


def rejas(s):                                               # jalousies behind ironwork
    t = Lienzo(s)
    t.frame(68, 48, 188, 172, 7)
    for a, b in ((75, 126), (130, 181)):
        t.louvres(a, 55, b, 165, 11, (176, 182, 182), "raw", 0.40)
    t.box(126, 55, 130, 165, (160, 164, 162))
    for x in range(80, 181, 14):
        t.mul(x + 3, 55, x + 5, 165, 0.6)
        t.box(x, 50, x + 3, 170, (236, 236, 233))
    for y in (62, 108, 156):
        t.mul(75, y + 3, 181, y + 5, 0.6)
        t.box(70, y, 186, y + 3, (236, 236, 233))
    yy, xx = np.mgrid[0:N, 0:N]
    for cx in (101, 128, 155):
        t.lay(np.abs(np.hypot(xx - cx, yy - 86) - 10) - 1.6, (236, 236, 233))
    sill(t, 68, 188, 172)
    return t


def celosia(s):                                             # ornamental concrete blocks
    t = Lienzo(s)
    x0, y0, k = 56, 40, 24
    t.box(x0 - 5, y0 - 5, x0 + 6 * k + 5, y0 + 8 * k + 5, (226, 222, 212), "wall", 0.08)
    yy, xx = np.mgrid[0:N, 0:N]
    u, v = (xx - x0) % k - k / 2 + 0.5, (yy - y0) % k - k / 2 + 0.5
    on = (xx >= x0) & (xx < x0 + 6 * k) & (yy >= y0) & (yy < y0 + 8 * k)
    t.a[on & (np.maximum(np.abs(u), np.abs(v)) > 11)] *= 0.82
    t.lay(np.where(on, np.maximum((np.abs(u) + np.abs(v) - 10.5) * 0.707, 1.6 - np.minimum(np.abs(u), np.abs(v))), 9), (54, 52, 50))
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
    t.frame(x0 - 10, 28, x1 + 10, N + 10, 10)
    t.glass(x0, 38, x1, 56, (74, 94, 100))
    t.box(x0, 56, x1, 61, WHITE)
    t.box(x0, 61, x1, N, (226, 226, 226), "acc", 0.1)
    for a, b in ((x0 + 9, 122), (134, x1 - 9)):
        for u, v in ((70, 122), (132, 182), (192, 244)):
            t.box(a, u, b, v, (200, 200, 200), "acc", -0.18)
            t.box(a + 6, u + 6, b - 6, v - 6, (228, 228, 228), "acc", 0.14)
    t.box(127, 61, 129, N, (60, 52, 46), "raw")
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
        t.lay((np.abs(np.abs(xx - 128) + np.abs(yy - cy) - 24) - 2.4) * 0.707, (234, 234, 232))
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


def tablas_ventana(s):                                      # clapboard, a window of two board leaves, no glass
    t = tablas(s)
    x0, y0, x1, y1 = 78, 50, 178, 172
    t.frame(x0, y0, x1, y1, 8)
    for a, b in ((x0 + 8, 127), (129, x1 - 8)):
        t.box(a, y0 + 8, b, y1 - 8, (226, 226, 226), "acc", 0.12)
        t.louvres(a + 5, y0 + 15, b - 5, 98, 8, (222, 222, 222), "acc", 0.60)
        for x in range(a + 9, b - 3, 9):
            t.box(x, 104, x + 1, y1 - 10, (146, 146, 146), "acc")
        for y in (112, y1 - 24):
            t.box(a + 2, y, b - 2, y + 8, (240, 240, 240), "acc", 0.12)
    t.box(127, y0 + 8, 129, y1 - 8, (44, 38, 34))
    sill(t, x0, x1, y1)
    return t


def tablas_puerta(s):                                       # clapboard, a door of boards with a small light over it
    t = tablas(s)
    x0, x1 = 78, 178
    t.frame(x0 - 8, 30, x1 + 8, N + 8, 8)
    t.glass(x0, 38, x1, 56, (74, 94, 100))
    t.box(x0, 56, x1, 61, WHITE)
    t.box(x0, 61, x1, N, (224, 224, 224), "acc", 0.1)
    for x in range(x0 + 12, x1 - 4, 13):
        t.box(x, 63, x + 1, N, (150, 150, 150), "acc")
    for y in (82, 150, 220):
        t.box(x0 + 3, y, x1 - 3, y + 9, (238, 238, 238), "acc", 0.14)
    t.box(x1 - 16, 160, x1 - 10, 170, (90, 84, 78))
    return t


# 5 x 7 letters, drawn for this file; a dash over a letter is an acute accent
LETRAS = {"A": "0E 11 11 1F 11 11 11", "B": "1E 11 11 1E 11 11 1E", "C": "0E 11 10 10 10 11 0E", "D": "1E 11 11 11 11 11 1E", "E": "1F 10 10 1E 10 10 1F",
          "F": "1F 10 10 1E 10 10 10", "I": "0E 04 04 04 04 04 0E", "L": "10 10 10 10 10 10 1F", "M": "11 1B 15 15 11 11 11", "N": "11 19 15 13 11 11 11",
          "O": "0E 11 11 11 11 11 0E", "P": "1E 11 11 1E 10 10 10", "R": "1E 11 11 1E 14 12 11", "S": "0F 10 10 0E 01 01 1E", "T": "1F 04 04 04 04 04 04"}
ROTULOS = ("COLMADO", "FARMACIA", "BARBERI'A", "PANADERI'A", "CAFETI'N", "FERRETERI'A", "LIBRERI'A", "FLORISTERI'A")


def rotulos(s):                                             # trade words painted on a board, one a row: nobody's name
    t = Lienzo(s, (226, 226, 226), 0, 1, 0.03)
    for k, word in enumerate(ROTULOS):
        letters = [c for c in word if c != "'"]
        x = (N - len(letters) * 18 + 3) // 2
        y = k * 32 + 7
        t.box(3, k * 32 + 2, N - 3, k * 32 + 3, (244, 240, 226))
        t.box(3, k * 32 + 29, N - 3, k * 32 + 30, (244, 240, 226))
        for c in word:
            if c == "'":
                t.box(x - 10, y - 3, x - 5, y, (244, 240, 226))
                continue
            for r, bits in enumerate(LETRAS[c].split()):
                for b in range(5):
                    if int(bits, 16) >> (4 - b) & 1:
                        t.box(x + b * 3, y + r * 3, x + b * 3 + 3, y + r * 3 + 3, (244, 240, 226))
            x += 18
    return t


def bandera(s):                                             # the flag, painted on a plastered wall and weathered
    t = Lienzo(s)
    x0, y0, x1, y1 = 44, 78, 212, 188
    for k in range(5):
        t.box(x0, y0 + k * 22, x1, y0 + (k + 1) * 22, (196, 52, 54) if k % 2 == 0 else (232, 230, 224))
    y, x = np.mgrid[0:N, 0:N]
    t.lay(np.maximum(((x - x0) / 95.0 + np.abs(y - (y0 + y1) / 2 + 0.5) / 55.0 - 1) * 47, np.maximum(x0 - x, np.maximum(y0 - y, y - y1 + 1))), (52, 98, 172))
    a = np.arctan2(x - (x0 + 32), (y0 + y1) / 2 - y)
    r = np.hypot(x - (x0 + 32), y - (y0 + y1) / 2)
    k = np.abs((a / (2 * np.pi / 5) + 0.5) % 1 - 0.5) * 2 * np.pi / 5              # angle from the nearest point of the star
    t.lay(r * np.cos(2 * np.pi / 5 - k) - 21 * np.cos(2 * np.pi / 5), (240, 238, 232))      # inside the line from that point to the next but one
    worn = np.clip(t.noise(2, 10) - 1.7, 0, 1) * (x >= x0) * (x < x1) * (y >= y0) * (y < y1)
    t.a += (np.array((214, 208, 196), np.float32) - t.a) * (0.7 * worn)[..., None]
    return t


def azotea(s):                                              # a flat roof: sealed white once, grey where rain has stood
    t = Lienzo(s, (228, 226, 220), 1, 0, 0.03)
    t.a *= (1 - 0.035 * np.clip(t.noise(30, 120), -1, 2))[..., None]
    t.a += (np.array((158, 154, 144), np.float32) - t.a) * (0.22 * np.clip(t.noise(18, 70) - 1.4, 0, 1))[..., None]
    for x in (0, 128):
        t.mul(x, 0, x + 2, N, 0.90)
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


def _cut(t, d):
    """Cut out: solid where d < 0 (pixels from the edge); the edge is half there, so a railing's outline is smooth."""
    t.o[:] = np.clip(0.5 - d, 0, 1)
    return t


def hierro(s):                                              # a wrought-iron rail: 1 tile = 2.4 m x 1 m
    t = Lienzo(s, (44, 44, 46), 0, 0, 0.05)
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    d = np.minimum(np.minimum(y - 14, np.abs(y - 232) - 6), np.minimum(np.abs((x + 13) % 32 - 16) - 3, np.abs(y - 120) - 4))
    for cx in range(16, N, 64):
        for cy in (70, 176):
            d = np.minimum(d, np.abs(np.hypot((x - cx - 3), (y - cy) * 0.5) - 12) - 3.4)
    return _cut(t, d)


def balaustres(s):                                          # turned concrete balusters
    t = Lienzo(s, (230, 226, 216), 0, 0, 0.03)
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    u = np.abs(x % 32 - 15.5)
    v = np.clip((y - 34) / 180.0, 0, 1)
    w = 5.5 + 5.5 * np.exp(-((v - 0.66) / 0.17) ** 2) + 3.0 * (v < 0.07) + 3.0 * (v > 0.93)
    t.a *= (1.05 - 0.45 * np.clip((x % 32 - 15.5) / 12, 0, 1))[..., None]
    return _cut(t, np.minimum(np.minimum(y - 34, 214 - y), u - w))


def bloque(s):                                              # a rail of pierced blocks
    t = Lienzo(s, (230, 226, 216), 1, 0, 0.03)
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    u, v = np.abs(x % 64 - 31.5), np.abs((y - 24) % 104 - 52)
    hole = np.maximum((u / 24 + v / 40 - 1) * 20, np.maximum(4 - u, 7 - v))
    return _cut(t, np.minimum(np.minimum(y - 24, 232 - y), -hole))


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


def arco(s):                                                # a door under an arch: louvred leaves, a fan light, a band round it
    t = Lienzo(s)
    y, x = np.mgrid[0:N, 0:N]
    cx, sy = 127.5, 64                                      # the arch springs 2.02 m over the floor

    for w, h, c, k in ((60, 48, WHITE, 1.0), (58, 46, WHITE, 0.94), (50, 38, (58, 78, 88), 1.0)):      # half-width, crown over the spring
        d = np.where(y >= sy, np.abs(x - cx) - w, (np.hypot((x - cx) / w, (sy - y) / h) - 1) * (w + h) / 2)
        t.lay(d, np.array(c, np.float32) * k)
    fan(t, cx, sy, 1.32, 36, 1.5, lambda x, y: np.maximum((np.hypot((x - cx) / 50, (sy - y) / 38) - 1) * 42, y - sy))
    t.box(cx - 8, 10, cx + 9, 26, WHITE, bevel=0.14)        # keystone
    for sg in (-1, 1):                                      # imposts
        t.box(cx + sg * 56 - 9, sy - 3, cx + sg * 56 + 10, sy + 6, WHITE, bevel=0.14)
    x0, x1 = 78, 178
    t.box(x0, sy, x1, sy + 6, WHITE, bevel=0.1)
    for a, b in ((x0, 127), (129, x1)):
        t.box(a, sy + 6, b, N, (226, 226, 226), "acc", 0.12)
        t.louvres(a + 7, sy + 15, b - 7, 168, 8, (222, 222, 222), "acc")
        t.box(a + 7, 180, b - 7, 247, (206, 206, 206), "acc", -0.14)
    t.box(127, sy + 6, 129, N, (40, 34, 30))
    return t


def torneado(s):                                            # turned wooden balusters, painted: the balconies of Viejo San Juan
    t = Lienzo(s, (228, 228, 228), 0, 1, 0.03)
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    k = 256 / 14
    u = np.abs(x % k - k / 2 + 0.5)
    v = np.clip((y - 26) / 200.0, 0, 1)
    w = 2.2 + 2.6 * np.exp(-((v - 0.22) / 0.06) ** 2) + 2.6 * np.exp(-((v - 0.78) / 0.06) ** 2) + 1.5 * np.exp(-((v - 0.5) / 0.05) ** 2) + 2.4 * ((v < 0.05) | (v > 0.95))
    t.a *= (1.04 - 0.35 * np.clip((x % k - k / 2 + 0.5) / 5, 0, 1))[..., None]
    t.mul(0, 22, N, 26, 0.7)
    return _cut(t, np.minimum(np.minimum(y - 26, np.abs(y - 235) - 9), np.maximum(u - w, y - 240)))


def losa(s):                                                # a porch's floor of patterned cement tiles, 30 cm each
    t = Lienzo(s, (222, 214, 196), 0, 0, 0.03)
    y, x = np.mgrid[0:N, 0:N]
    u, v = x % 32 - 15.5, y % 32 - 15.5
    r = np.hypot(np.abs(u) - 16, np.abs(v) - 16)            # quarter rounds in the corners, a star between them
    t.lay(np.minimum(np.maximum(np.minimum(np.abs(u), np.abs(v)) - 1.6, np.maximum(np.abs(u), np.abs(v)) - 12), r - 4), (120, 84, 70))
    t.lay(np.minimum(np.abs(r - 11) - 2.6, (np.abs(u) + np.abs(v) - 6) * 0.707), (226, 226, 226), "acc")
    t.a[(x % 32 == 0) | (y % 32 == 0)] *= 0.80
    t.a *= (1 + 0.05 * t.noise(12, 60))[..., None]
    return t


LAYERS = [liso, persiana, postigos, puerta_alta, rejas, celosia, vitrina, cortina, corrida, corrediza, puerta, puerta_vidrio,
          puerta_reja, garaje, tablas, tablas_ventana, tablas_puerta, rotulos, bandera, azotea, zinc, teja, lona, hierro, balaustres,
          bloque, moldura, pintura, placa, arco, torneado, losa]
NAMES = [f.__name__ for f in LAYERS]
CUT = ("hierro", "balaustres", "bloque", "torneado")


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
        im = Image.new("RGB", (9 * 200, 4 * 200), (150, 170, 190))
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
