#!/usr/bin/env python3
"""The island's four cities rebuilt at a person's scale (V9.14, island loop 4).

  island_casas.py bake PROJECT_DATA TERRAIN_DIR [--tiles mayaguez,ponce,...] [--naip DIR] [--only b,b,...]
  island_casas.py rim PROJECT_DATA TERRAIN_DIR [--tiles ...]          the bare ground round the city: grass, thicket, trees

Sigma's scan of each city gives every building's footprint (OpenStreetMap, ODbL), its name and a height; exterior v2 drew
one of ten facade pictures on all of them, with storeys of 1.5 m and doors of 0.55 m beside a hero of 1.80 m. Here each
footprint gets a building of a kind that stands in Puerto Rico's towns, from what the data says about it: where it is, what
road its front is on, whether it touches its neighbours, how big it is, what its roof looks like in the USGS photo.
Everything is made of plain quads in the 32 original tiles of island_casas_tiles.py, baked to squares of 128 m (walls and
roofs) and 64 m (relief, railings, solids); the ground of the city (streets, pavements, yards, plaza) goes to one picture that
a shader paints, the shadows of the island's sun and the open sky to another. Nothing that sticks out is built where something else stands: each
piece asks a 10 cm plan of the city first and is written into it.

The file format is in docs/evidence/island_l4/CRITERIA.md. Python default: nothing here changes exterior v2."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
import zlib
from array import array
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import island_casas_tiles as tiles_mod  # noqa: E402
from island_casas_tiles import BAY, NAMES, ROTULOS, STOREY  # noqa: E402

VERSION = "9.14"
S = 2.5                                   # local metres a scan unit (Sigma's TILE_SCALE)
TALL = 0.22 * S                           # local metres a metre of the scan's heights
PLATE = 0.02                              # the plate's top (scan_tile_node.gd PLATE_Y)
PX = 0.1                                  # metres a cell of the plan
SIDE = {"far": 128.0, "near": 64.0, "cut": 64.0, "solid": 64.0}
GRID = 2048.0                      # the solids' corners stand on 1/2048 m (on_grid)
NEAR_M = 90.0
LOW = 2.2                          # metres: what the scan gives less than this is raised to a storey
GROUND_M = 0.3                            # metres a cell of the ground picture
L = {n: k for k, n in enumerate(NAMES)}
SUN = np.array((-0.412, 0.743, 0.527))    # to the sun: isla.gd turns its light by (-48, -38, 0) degrees
PLACEHOLDER = {"mayaguez": (6.2, 9.3, 12.4), "ponce": (6.2, 9.3, 12.4)}     # heights the scan gives where it has none

PAINT = {
    "blanco": (240, 238, 230), "hueso": (236, 226, 204), "crema": (244, 228, 182), "amarillo": (244, 208, 110), "mostaza": (224, 170, 72),
    "melon": (246, 178, 128), "coral": (232, 132, 110), "terracota": (196, 98, 72), "rosa": (240, 172, 176), "rosa_vieja": (214, 138, 146),
    "lila": (190, 168, 208), "cielo": (152, 196, 222), "azul": (92, 150, 196), "turquesa": (110, 196, 186), "agua": (168, 220, 208),
    "menta": (174, 214, 168), "verde": (126, 178, 128), "oliva": (186, 190, 132), "gris_claro": (204, 204, 198), "gris": (168, 170, 168),
    "arena": (214, 194, 158), "beige": (228, 204, 186), "celeste": (196, 220, 232), "limon": (240, 232, 150), "ocre": (206, 152, 84),
    "teja_pared": (178, 74, 60),
    "p_blanco": (246, 244, 238), "p_botella": (36, 84, 66), "p_marino": (34, 62, 112), "p_anil": (42, 104, 168), "p_rojo": (170, 44, 40),
    "p_vino": (112, 34, 46), "p_marron": (104, 66, 42), "p_caoba": (78, 44, 32), "p_turquesa": (24, 122, 124), "p_amarillo": (238, 190, 64),
    "p_naranja": (222, 116, 44), "p_grafito": (70, 74, 78), "p_verde": (60, 132, 80), "p_violeta": (104, 76, 140), "p_crema": (232, 220, 190),
    "p_negro": (40, 40, 42), "p_aluminio": (188, 192, 192), "z_natural": (178, 182, 182), "z_rojo": (152, 64, 48), "z_verde": (70, 120, 96),
    "z_azul": (78, 118, 154), "t_azul": (48, 92, 150), "t_negro": (48, 48, 50), "t_blanco": (226, 228, 226), "r_blanco": (236, 236, 230),
    "r_gris": (150, 150, 146), "r_oscuro": (112, 112, 110), "r_rojo": (172, 104, 84), "teja": (255, 255, 255),
}
P = {n: k for k, n in enumerate(PAINT)}

# what each kind of building may wear: walls, accents, windows (street, elsewhere), doors, roofs with their weights
KINDS = {
    "criollo": dict(walls="blanco blanco crema crema hueso amarillo amarillo melon melon rosa rosa cielo cielo menta menta agua limon turquesa coral mostaza lila terracota azul verde",
                    trims="p_blanco p_botella p_marino p_caoba p_vino p_turquesa p_marron", street=("puerta_alta", "postigos", "puerta_alta", "arco"),
                    side=("postigos",), door=("puerta_alta",),
                    roof=dict(cornisa=5, balaustrada=2.4, parapeto=2, escalonado=1, teja=0.3), rail=("hierro", "hierro", "balaustres")),
    "madera": dict(walls="turquesa amarillo rosa menta blanco cielo verde celeste melon limon agua hueso", trims="p_blanco p_botella p_marino p_rojo p_turquesa p_marron p_verde",
                   street=("tablas_ventana",), side=("tablas_ventana",), door=("tablas_puerta",), roof=dict(dos_aguas=5, cuatro_aguas=3), rail=("hierro", "balaustres")),
    "casa": dict(walls="blanco hueso crema beige arena gris_claro celeste menta melon rosa limon agua amarillo", trims="p_blanco p_marron p_aluminio p_marino p_verde p_grafito p_vino p_anil",
                 street=("persiana", "rejas", "persiana"), side=("persiana", "celosia"), door=("puerta_reja", "puerta"),
                 roof=dict(alero=5, parapeto=3, dos_aguas=0.8, balaustrada=0.8, teja=0.35), rail=("bloque", "balaustres", "hierro")),
    "comercio": dict(walls="blanco crema gris_claro melon celeste hueso amarillo arena menta beige coral", trims="p_rojo p_anil p_verde p_grafito p_naranja p_marino p_turquesa p_vino p_amarillo",
                     street=("corrida", "persiana", "postigos", "persiana"), side=("persiana",), door=("puerta_vidrio",), roof=dict(parapeto=4, escalonado=3, cornisa=2, alero=1.5), rail=("hierro", "bloque")),
    "deco": dict(walls="crema agua rosa celeste melon blanco menta amarillo", trims="p_turquesa p_vino p_anil p_naranja p_blanco p_verde",
                 street=("corrida", "persiana"), side=("persiana",), door=("puerta_vidrio", "puerta"), roof=dict(escalonado=4, curvo=3), rail=("hierro",)),
    "apartamentos": dict(walls="blanco hueso beige arena gris_claro crema celeste melon", trims="p_aluminio p_grafito p_marron p_blanco p_anil",
                         street=("corrediza",), side=("persiana",), door=("puerta_vidrio", "puerta_reja"), roof=dict(parapeto=4, alero=2), rail=("hierro", "bloque", "bloque")),
    "torre": dict(walls="blanco gris_claro hueso arena", trims="p_grafito p_aluminio p_anil", street=("corrediza", "corrida"), side=("corrida", "persiana"), door=("puerta_vidrio",),
                  roof=dict(parapeto=1), rail=("hierro", "bloque")),
    "civico": dict(walls="hueso crema blanco amarillo", trims="p_caoba p_botella p_blanco p_marron", street=("arco", "puerta_alta"), side=("postigos",), door=("arco",),
                   roof=dict(cornisa=2, balaustrada=3), rail=("balaustres",)),
    "nave": dict(walls="gris_claro hueso celeste crema blanco", trims="p_anil p_verde p_rojo p_grafito", street=("celosia",), side=("celosia",), door=("puerta_reja",),
                 roof=dict(parapeto=3, dos_aguas=2), rail=("hierro",)),
}
PALE = ("p_blanco", "p_crema", "p_aluminio", "p_amarillo")
SAME = {"cielo": "p_anil", "azul": "p_anil", "turquesa": "p_turquesa", "agua": "p_turquesa", "verde": "p_verde", "menta": "p_verde", "teja_pared": "p_rojo"}
WINDOW = {                                # where a tile's opening is, in the tile: left, top, right, bottom, of 256
    "persiana": (59, 43, 197, 175), "postigos": (78, 40, 178, 176), "rejas": (68, 48, 188, 172), "celosia": (51, 35, 205, 237), "tablas_ventana": (78, 50, 178, 172),
    "corrida": (0, 58, 256, 168), "corrediza": (36, 38, 220, 256), "puerta_alta": (67, 20, 189, 256), "puerta": (64, 28, 192, 256), "tablas_puerta": (70, 30, 186, 256),
    "puerta_reja": (69, 44, 187, 256), "puerta_vidrio": (66, 44, 190, 256), "vitrina": (10, 48, 246, 206), "cortina": (8, 38, 248, 256), "garaje": (14, 42, 242, 256),
    "arco": (62, 10, 194, 256), "bandera": (44, 78, 212, 188),
}
WHOLE = ("corrida",)                                        # runs on from bay to bay
LEAF = {"puerta_alta": (76, 29, 180), "puerta": (74, 38, 182), "tablas_puerta": (78, 38, 178), "puerta_vidrio": (73, 51, 183), "puerta_reja": (76, 51, 180), "arco": (78, 64, 178)}   # inside a door's frame
CLEAR = {**{k: v[1] for k, v in LEAF.items()}, "cortina": 56, "garaje": 42, "corrediza": 44}      # how high up the tile one walks through
# the parts of a tile that stand out of the wall: rectangle in the tile, metres out, what it is, faces to draw (level with the
# street / over it)
SALE = {
    "persiana": [((51, 175, 205, 182), 0.05, "sill", "VT", "VT"), ((59, 43, 197, 50), 0.04, "frame", "SB", "SB")],
    "postigos": [((70, 176, 186, 183), 0.05, "sill", "VT", "VT"), ((78, 40, 178, 47), 0.045, "frame", "SB", "SB")],
    "rejas": [((60, 172, 196, 179), 0.05, "sill", "VT", "VT"), ((68, 48, 188, 55), 0.045, "frame", "SB", "SB")],
    "celosia": [((51, 35, 205, 237), 0.035, "frame", "FTLR", "FTBLR")],
    "tablas_ventana": [((70, 172, 186, 179), 0.05, "sill", "VT", "VT"), ((78, 50, 178, 58), 0.045, "frame", "SB", "SB")],
    "corrediza": [((36, 38, 220, 44), 0.04, "frame", "SB", "SB")],
    "puerta_alta": [((67, 29, 76, 256), 0.045, "frame", "FLR", "FBLR"), ((180, 29, 189, 256), 0.045, "frame", "FLR", "FBLR"), ((67, 20, 189, 29), 0.045, "frame", "SB", "SB")],
    "puerta": [((64, 38, 74, 256), 0.045, "frame", "FLR", "FBLR"), ((182, 38, 192, 256), 0.045, "frame", "FLR", "FBLR"), ((64, 28, 192, 38), 0.045, "frame", "SB", "SB")],
    "tablas_puerta": [((70, 38, 78, 256), 0.045, "frame", "FLR", "FBLR"), ((178, 38, 186, 256), 0.045, "frame", "FLR", "FBLR"), ((70, 30, 186, 38), 0.045, "frame", "SB", "SB")],
    "puerta_vidrio": [((66, 51, 73, 256), 0.04, "frame", "FLR", "FBLR"), ((183, 51, 190, 256), 0.04, "frame", "FLR", "FBLR"), ((66, 44, 190, 51), 0.04, "frame", "SB", "SB")],
    "puerta_reja": [((69, 51, 76, 256), 0.04, "frame", "FLR", "FBLR"), ((180, 51, 187, 256), 0.04, "frame", "FLR", "FBLR"), ((69, 44, 187, 51), 0.04, "frame", "SB", "SB")],
    "arco": [((68, 67, 78, 256), 0.045, "frame", "FTLR", "FTBLR"), ((178, 67, 188, 256), 0.045, "frame", "FTLR", "FTBLR"), ((119, 10, 136, 26), 0.05, "frame", "SB", "SB")],
    "vitrina": [((10, 200, 246, 208), 0.05, "sill", "VT", "VT"), ((10, 48, 246, 54), 0.04, "frame", "SB", "SB")],
    "cortina": [((8, 38, 248, 56), 0.12, "frame", "FTBLR", "FTBLR")],
}
CIVIC = ("catedral", "teatro", "iglesia", "church", "logia", "museo", "museum", "alcald", "casino", "capilla", "convento", "castillo", "templo", "parque de bombas",
         "bellas artes", "instituto", "escuela", "school", "tribunal", "departamento", "hacienda", "usps", "real aud", "palacio", "centro cultural", "ayuntamiento", "liga de arte",
         "sala sinf", "archivo", "biblioteca", "cathedral")
SHED = ("mercado", "estacionamiento", "terminal", "cervecera", "tire", "recreaci", "muelle", "coopeem")
FLATS = ("condominio", "apts", "apart", "brisas", "ciudadela", "torre", "tower", "pisos")
SKIP_ROADS = ("footway", "steps", "path", "cycleway", "track")
CLASS = {"service": 1, "residential": 2, "living_street": 2, "unclassified": 2, "pedestrian": 3, "tertiary": 4, "tertiary_link": 4, "secondary": 5, "secondary_link": 5,
         "primary": 5, "primary_link": 5, "trunk": 6, "trunk_link": 6, "motorway": 6, "motorway_link": 6}
WORTH = (0.0, 0.35, 0.8, 0.95, 0.9, 1.0, 0.25)         # how much a building wants its front on a street of each class
WIDTH = {"motorway": 1.6, "trunk": 1.4, "primary": 1.2, "secondary": 1.0, "tertiary": 0.85, "residential": 0.65, "service": 0.45, "footway": 0.3, "path": 0.25,
         "steps": 0.3, "pedestrian": 0.6, "living_street": 0.6, "unclassified": 0.6}          # scan units (Sigma's own table)

# What the scan cannot know, by city: where the old centre is (world x, z, and how far it reaches), its plazas (world
# rectangles), which way a named building really faces, and what is documented of it (sources and what is only judgement:
# docs/evidence/island_l4/FACHADAS.md).
CITY = {
    "mayaguez": dict(
        centre=(-4314.0, 144.0), reach=(58.0, 125.0), plazas=[(-4325.4, 139.8, -4306.8, 147.4)], plaza_open=1,
        fronts={"Catedral Nuestra Señora de la Candelaria": (-1, 0), "Teatro Yagüez": (0.06, -1), "Logia Adelphia": (0, -1), "Hotel Colonial": (1, 0), "Casita Rosa": (0, 1),
                "Farmacia La Candelaria": (0, -1), "Edificio La Palma": (0.98, 0.19), "Edificio Cesaní": (-0.46, 0.89), "USPS Miguel Ángel García Méndez": (0.61, -0.79),
                "Plaza de Mercado de Mayagüez": (-1, 0), "Centro Cultural Baudilio Vega": (0.06, -1)},
        special={"Catedral Nuestra Señora de la Candelaria": dict(kind="civico", storeys=[5.6], roof="catedral", wall="crema", acc="p_caoba", window="arco"),
                 "Teatro Yagüez": dict(kind="civico", storeys=[3.5, 3.3], roof="cupula", wall="amarillo", acc="p_caoba"),
                 "Logia Adelphia": dict(kind="civico", storeys=[3.4, 3.1], roof="escalonado", wall="hueso", acc="p_marino"),
                 "Hotel Colonial": dict(kind="criollo", storeys=[3.3, 3.1], roof="cornisa", wall="melon", acc="p_botella", window="puerta_alta", rail="hierro"),
                 "Casita Rosa": dict(kind="criollo", storeys=[3.2], roof="cornisa", wall="rosa", acc="p_blanco", rail="hierro"),
                 "Farmacia La Candelaria": dict(kind="comercio", storeys=[3.2, 2.7], roof="parapeto", wall="menta", acc="p_verde"),
                 "Western Ballet Theater of PR": dict(kind="deco", storeys=[3.3, 3.0], roof="escalonado", wall="celeste", acc="p_vino"),
                 "Yatai": dict(kind="comercio", storeys=[3.2], roof="alero", wall="coral", acc="p_rojo"),
                 "Bartopia Gastrobar": dict(kind="comercio", storeys=[3.2, 2.8], roof="balaustrada", wall="mostaza", acc="p_grafito", terrace=True),
                 "Atelier Dally Núñez Fashion Designer": dict(kind="comercio", storeys=[3.2], roof="curvo", wall="lila", acc="p_violeta"),
                 "Edificio La Palma": dict(kind="criollo", storeys=[3.4, 3.0], roof="balaustrada"),
                 "USPS Miguel Ángel García Méndez": dict(kind="civico", storeys=[3.5, 3.0], roof="cornisa"),
                 "Centro Cultural Baudilio Vega": dict(kind="civico", storeys=[3.4, 3.1], roof="parapeto", wall="blanco", acc="p_grafito", window="arco"),
                 "Friends Cafe": dict(kind="nave", storeys=[3.2], roof="kiosco", wall="blanco", acc="p_verde")}),
    "ponce": dict(centre=None, reach=(70.0, 150.0), plazas=[], fronts={}, special={}),
    "vsj": dict(centre=None, reach=(400.0, 500.0), plazas=[], fronts={}, special={}),
    "santurce": dict(centre=None, reach=(0.0, 1.0), plazas=[], fronts={}, special={}),
}


# ------------------------------------------------------------------------------------------------ plane geometry
def area(p) -> float:
    return sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p))) / 2


def tidy(poly, tol=0.04) -> list:
    """The footprint walked with a positive area, without corners that turn by nothing (within tol of the line past them)."""
    p = [(float(a), float(b)) for a, b in poly]
    p = [q for i, q in enumerate(p) if math.dist(q, p[i - 1]) > 1e-4]
    if area(p) < 0:
        p.reverse()
    while len(p) > 3:
        best = None
        for i in range(len(p)):
            a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
            w = math.dist(a, c)
            d = abs((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / w if w > 1e-6 else math.dist(a, b)
            if d < tol and (best is None or d < best[0]):
                best = (d, i)
        if best is None:
            break
        p.pop(best[1])
    return p


def triangulate(p) -> list:
    """Ear clipping of a simple polygon with a positive area: index triples, or [] when it is not simple."""
    idx = list(range(len(p)))
    out = []

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    guard = 0
    while len(idx) > 3 and guard < 4000:
        guard += 1
        best = None
        for k in range(len(idx)):
            i, j, m = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = p[i], p[j], p[m]
            t = cross(a, b, c)
            if t <= 1e-9:
                continue
            if any(cross(a, b, p[q]) >= -1e-12 and cross(b, c, p[q]) >= -1e-12 and cross(c, a, p[q]) >= -1e-12
                   for q in idx if q not in (i, j, m)):
                continue
            q = t / max(math.dist(a, b), math.dist(b, c), math.dist(c, a)) ** 2       # the least sharp ear first
            if best is None or q > best[0]:
                best = (q, k)
        if best is None:
            return []
        k = best[1]
        out.append((idx[k - 1], idx[k], idx[(k + 1) % len(idx)]))
        idx.pop(k)
    if len(idx) == 3 and cross(p[idx[0]], p[idx[1]], p[idx[2]]) > 1e-9:
        out.append(tuple(idx))
    return out


def offset(p, by) -> list | None:
    """The polygon with each side moved out by its own amount (in: negative); None when it no longer holds together."""
    n = len(p)
    lines = []
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        w = math.dist(a, b)
        if w < 1e-6:
            return None
        nx, nz = (b[1] - a[1]) / w, -(b[0] - a[0]) / w
        lines.append((nx, nz, nx * a[0] + nz * a[1] + by[i]))
    out = []
    for i in range(n):
        (a, b, c), (d, e, f) = lines[i - 1], lines[i]
        det = a * e - b * d
        if abs(det) < 0.12:                                     # nearly one line
            m = (by[i - 1] + by[i]) / 2
            q = (p[i][0] + (a + d) / 2 * m, p[i][1] + (b + e) / 2 * m)
        else:
            q = ((c * e - b * f) / det, (a * f - c * d) / det)
        if math.dist(q, p[i]) > 3.2 * max(max(abs(v) for v in by), 1e-3):
            return None
        out.append(q)
    for i in range(n):                                          # every side still runs its own way
        a, b, c, d = p[i], p[(i + 1) % n], out[i], out[(i + 1) % n]
        if (b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1]) <= 1e-6:
            return None
    return out


class Lado:
    """One side of a footprint: from a along t, n points out of the building."""
    __slots__ = ("a", "b", "t", "n", "L", "k", "role", "clear", "gap", "road", "near")

    def __init__(self, a, b, k=0):
        self.a, self.b, self.k = a, b, k
        self.L = math.dist(a, b)
        self.t = ((b[0] - a[0]) / self.L, (b[1] - a[1]) / self.L)
        self.n = (self.t[1], -self.t[0])
        self.role, self.clear, self.gap = "side", 4.0, 4.0

    def at(self, s, y, d=0.0):
        return (self.a[0] + self.t[0] * s + self.n[0] * d, y, self.a[1] + self.t[1] * s + self.n[1] * d)

    def xz(self, s, d=0.0):
        return (self.a[0] + self.t[0] * s + self.n[0] * d, self.a[1] + self.t[1] * s + self.n[1] * d)

    def moved(self, d, s0=0.0, s1=None):
        """The same side d further out, from s0 to s1."""
        return Lado(self.xz(s0, d), self.xz(self.L if s1 is None else s1, d), self.k)


# ------------------------------------------------------------------------------------------------ the city's plan
class Plano:
    """A plan of the city in 10 cm cells: whose footprint, what sticks out, where one can walk, which street."""

    def __init__(self, polys, roads, bounds):
        from PIL import Image, ImageDraw
        from scipy import ndimage
        self.ndimage = ndimage
        self.x0, self.z0 = bounds[0], bounds[1]
        w, h = int(math.ceil((bounds[2] - bounds[0]) / PX)), int(math.ceil((bounds[3] - bounds[1]) / PX))
        self.w, self.h = w, h

        def q(p):
            return [((x - self.x0) / PX - 0.5, (z - self.z0) / PX - 0.5) for x, z in p]
        im = Image.new("I", (w, h), 0)
        g = ImageDraw.Draw(im)
        for k, p in enumerate(polys, 1):
            g.polygon(q(p), fill=k, outline=k)
        self.id = np.asarray(im).astype(np.int32)
        self.occ = np.zeros((h, w), np.int32)
        self.polys = [np.array(p) for p in polys]
        self.lo, self.hi = np.array([p.min(0) for p in self.polys]), np.array([p.max(0) for p in self.polys])
        street = Image.new("L", (w, h), 0)
        for kind, pts in sorted(roads, key=lambda r: CLASS.get(r[0], 2)):          # the bigger road over the smaller
            if kind in SKIP_ROADS:
                continue
            r = WIDTH.get(kind, 0.55) * S / 2
            d = ImageDraw.Draw(street)
            pp = q(pts)
            c = CLASS.get(kind, 2)
            if len(pp) > 1:
                d.line(pp, fill=c, width=max(1, int(round(2 * r / PX))))
            for x, z in pp[1:-1]:
                d.ellipse((x - r / PX, z - r / PX, x + r / PX, z + r / PX), fill=c)
        self.street = np.asarray(street).copy()
        self.roads = [(k, p) for k, p in roads if k not in SKIP_ROADS and len(p) > 1]
        self.to_house = ndimage.distance_transform_edt(self.id == 0).astype(np.float32) * PX
        lab, n = ndimage.label(self.to_house > 0.25)                 # the hero's 0.215 m and a little
        big = np.bincount(lab.ravel())
        big[0] = 0
        self.walk = lab == int(big.argmax())                    # where a person can be, joined to the streets

    def cell(self, x, z):
        i = np.clip(((np.asarray(x) - self.x0) / PX).astype(np.int64), 0, self.w - 1)
        j = np.clip(((np.asarray(z) - self.z0) / PX).astype(np.int64), 0, self.h - 1)
        return j, i

    def look(self, a, t, n, length, own, far=8.0):
        """In front of every wall, at five places along it: metres to the next building, metres to a street nobody stands
        before (99: none), and that street's class."""
        f = np.array((0.08, 0.29, 0.50, 0.71, 0.92))
        d = np.arange(0.12, far, 0.08)
        m = len(d)
        gap, to, cls = np.full((len(a), 5), far), np.full((len(a), 5), 99.0), np.zeros((len(a), 5), np.int32)
        for lo in range(0, len(a), 1500):
            k = slice(lo, lo + 1500)
            s = length[k, None] * f
            x = a[k, 0, None, None] + t[k, 0, None, None] * s[..., None] + n[k, 0, None, None] * d
            z = a[k, 1, None, None] + t[k, 1, None, None] * s[..., None] + n[k, 1, None, None] * d
            q = self.cell(x, z)
            who = self.id[q]
            wall = (who != 0) & ~((who == own[k, None, None]) & (d < 0.32))
            fw = np.where(wall.any(-1), wall.argmax(-1), m)
            st = self.street[q]
            fs = np.where((st > 0).any(-1), (st > 0).argmax(-1), m + 1)
            seen = fs < fw
            gap[k] = np.where(fw < m, d[np.minimum(fw, m - 1)], far)
            to[k] = np.where(seen, d[np.minimum(fs, m - 1)], 99.0)
            cls[k] = np.where(seen, np.take_along_axis(st, np.minimum(fs, m - 1)[..., None], -1)[..., 0], 0)
        return gap, to, cls

    def _grid(self, e, s0, s1, d0, d1):
        s = np.arange(s0, s1 + 0.049, 0.07)
        d = np.arange(d0, d1 + 0.049, 0.07)
        ss, dd = np.meshgrid(s, d)
        return self.cell(e.a[0] + e.t[0] * ss + e.n[0] * dd, e.a[1] + e.t[1] * ss + e.n[1] * dd)

    def free(self, b, e, s0, s1, depth, beyond=0.12) -> bool:
        """Nothing stands, and nothing of another's sticks out, from the wall to depth + beyond."""
        j, i = self._grid(e, s0 - 0.05, s1 + 0.05, 0.16, depth + beyond)
        k = self.id[j, i]
        near = np.arange(k.shape[0])[:, None] * 0.07 + 0.16 < 0.24
        o = self.occ[j, i]
        return bool(np.all((k == 0) | ((k == b) & near)) and np.all((o == 0) | (o == b)))

    def clear(self, b, e, beyond=0.0) -> bool:
        """No other building, and nothing of one, under this line and `beyond` metres past it."""
        s = np.arange(0.0, e.L + 0.049, 0.05)
        x = np.concatenate([e.a[0] + e.t[0] * s + e.n[0] * d for d in (0.0, beyond)])
        z = np.concatenate([e.a[1] + e.t[1] * s + e.n[1] * d for d in (0.0, beyond)])
        q = self.cell(x, z)
        return bool(np.isin(self.id[q], (0, b)).all() and np.isin(self.occ[q], (0, b)).all()) and not self.other(b, np.stack([x, z], 1))

    def open(self, b, e, s0, s1, depth) -> bool:
        """No other building stands before the wall from s0 to s1, to `depth` metres."""
        return not self.other(b, np.array([e.xz(s, d) for s in np.linspace(s0, s1, 11) for d in np.linspace(0.03, depth, 9)]))

    def other(self, b, q) -> bool:
        """Is any of these places in another building's footprint? By the footprints themselves, not by the plan's cells."""
        lo, hi = q.min(0), q.max(0)
        for k in np.flatnonzero((self.lo < hi).all(1) & (self.hi > lo).all(1)):
            if k + 1 == b:
                continue
            u = self.polys[k]
            w = np.roll(u, -1, 0)
            z = q[:, 1:]
            cross = ((u[:, 1] > z) != (w[:, 1] > z)) & (q[:, :1] < (w[:, 0] - u[:, 0]) * (z - u[:, 1]) / np.where(w[:, 1] == u[:, 1], 1.0, w[:, 1] - u[:, 1]) + u[:, 0])
            if (cross.sum(1) % 2).any():
                return True
        return False

    def take(self, b, e, s0, s1, depth):
        self.occ[self._grid(e, s0, s1, 0.0, depth)] = b

    def inside(self, b, pts, margin=0.0) -> bool:
        """Every one of these places is in building b's footprint."""
        x, z = np.asarray(pts, float).T
        return bool(np.all(self.id[self.cell(x, z)] == b))

    def to_street(self, x0, z0, nx, nz, cell, far=4.2) -> np.ndarray:
        """Metres from the middle of each cell of a grid to the nearest street's edge (in the street: less than 0), exactly."""
        out = np.full((nz, nx), far, np.float32)
        for kind, pts in self.roads:
            r = WIDTH.get(kind, 0.55) * S / 2
            for (ax, az), (bx, bz) in zip(pts, pts[1:]):
                w = r + far
                i0, i1 = max(int((min(ax, bx) - w - x0) / cell), 0), min(int((max(ax, bx) + w - x0) / cell) + 2, nx)
                j0, j1 = max(int((min(az, bz) - w - z0) / cell), 0), min(int((max(az, bz) + w - z0) / cell) + 2, nz)
                if i1 <= i0 or j1 <= j0:
                    continue
                X, Z = x0 + (np.arange(i0, i1) + 0.5) * cell - ax, (z0 + (np.arange(j0, j1) + 0.5) * cell - az)[:, None]
                dx, dz = bx - ax, bz - az
                t = np.clip((X * dx + Z * dz) / max(dx * dx + dz * dz, 1e-9), 0, 1)
                np.minimum(out[j0:j1, i0:i1], np.hypot(X - t * dx, Z - t * dz) - r, out=out[j0:j1, i0:i1])
        return out

    def reach(self, e, s) -> bool:
        """A person can stand before the wall at s, and get there from the streets."""
        x, z = zip(*(e.xz(s, d) for d in (0.45, 0.62)))
        return bool(np.all(self.walk[self.cell(x, z)]))


# ------------------------------------------------------------------------------------------------ the mesh
class Malla:
    """Quads and triangles as rows of numbers, and a list of every piece that sticks out."""

    def __init__(self):
        self.q = {p: array("d") for p in ("far", "near", "cut")}          # 4 corners xyz, 4 uv, normal, layer, wall, accent, light at 0 1 and at 2 3
        self.t = {p: array("d") for p in ("far", "near", "cut")}          # 3 corners, 3 uv, normal, layer, wall, accent, light
        self.solid = array("d")                                           # triangles and the side they face
        self.relief = []
        self.street = []                                                  # lamps and the like, no building's

    def quad(self, part, p, uv, n, layer, wall=0, acc=0, solid=False, dim=1.0, foot=None, draw=True):
        if draw:
            q = self.q[part]
            for c in p:
                q.extend(c)
            for c in uv:
                q.extend(c)
            q.extend(n)
            q.extend((L[layer], wall, acc, dim, dim if foot is None else foot))
        if solid:
            for k in ((0, 1, 2), (0, 2, 3)):
                for i in k:
                    self.solid.extend(p[i])
                self.solid.extend(n)

    def tri(self, part, p, uv, n, layer, wall=0, acc=0, solid=False, dim=1.0):
        q = self.t[part]
        for c in p:
            q.extend(c)
        for c in uv:
            q.extend(c)
        q.extend(n)
        q.extend((L[layer], wall, acc, dim))
        if solid:
            for c in p:
                self.solid.extend(c)
            self.solid.extend(n)

    def note(self, b, kind, q, y0, y1, solid):
        self.relief.append({"b": b, "kind": kind, "q": [[round(x, 3), round(z, 3)] for x, z in q], "y": [round(y0, 3), round(y1, 3)], "solid": bool(solid)})

    def box(self, b, kind, e, s0, s1, y0, y1, d0, d1, layer, wall=0, acc=0, faces="FTBLR", solid=False, part="near", scale=1.0):
        """A box on side e: along s0..s1, up y0..y1, out d0..d1. Faces: Front, Top, Bottom, Left (s0), Right (s1), bacK."""
        a = e.at
        u, v = 1.0 / (BAY * scale), 1.0 / (STOREY * scale)
        n = (e.n[0], 0.0, e.n[1])
        t = (e.t[0], 0.0, e.t[1])
        if "F" in faces:
            self.quad(part, (a(s0, y1, d1), a(s1, y1, d1), a(s1, y0, d1), a(s0, y0, d1)), ((-s0 * u, -y1 * v), (-s1 * u, -y1 * v), (-s1 * u, -y0 * v), (-s0 * u, -y0 * v)),
                      n, layer, wall, acc, solid)
        if "K" in faces:
            self.quad(part, (a(s0, y1, d0), a(s1, y1, d0), a(s1, y0, d0), a(s0, y0, d0)), ((s0 * u, -y1 * v), (s1 * u, -y1 * v), (s1 * u, -y0 * v), (s0 * u, -y0 * v)),
                      (-n[0], 0.0, -n[2]), layer, wall, acc, solid)
        if "T" in faces:
            self.quad(part, (a(s0, y1, d0), a(s1, y1, d0), a(s1, y1, d1), a(s0, y1, d1)), ((s0 * u, d0 * v), (s1 * u, d0 * v), (s1 * u, d1 * v), (s0 * u, d1 * v)),
                      (0.0, 1.0, 0.0), layer, wall, acc, solid)
        if "B" in faces:
            self.quad(part, (a(s0, y0, d0), a(s1, y0, d0), a(s1, y0, d1), a(s0, y0, d1)), ((s0 * u, d0 * v), (s1 * u, d0 * v), (s1 * u, d1 * v), (s0 * u, d1 * v)),
                      (0.0, -1.0, 0.0), layer, wall, acc, solid, 0.62)
        for f, s, sg in (("L", s0, -1.0), ("R", s1, 1.0)):
            if f in faces:
                self.quad(part, (a(s, y1, d0), a(s, y1, d1), a(s, y0, d1), a(s, y0, d0)), ((d0 * u, -y1 * v), (d1 * u, -y1 * v), (d1 * u, -y0 * v), (d0 * u, -y0 * v)),
                          (t[0] * sg, 0.0, t[2] * sg), layer, wall, acc, solid)
        if kind:
            self.note(b, kind, (e.xz(s0, d0), e.xz(s1, d0), e.xz(s1, d1), e.xz(s0, d1)), y0, y1, solid)


def pack_normal(n) -> np.ndarray:
    k = np.rint(np.asarray(n) * 127.0) + 128.0
    return k[..., 0] + 256.0 * k[..., 1] + 65536.0 * k[..., 2]


# ------------------------------------------------------------------------------------------------ choosing
class Casa:
    """One building: what the scan says of it, what was chosen for it, what was built."""

    def __init__(self, b, raw, poly):
        self.b, self.name, self.poly = b, (raw.get("name") or "").strip(), poly
        self.area, self.scan_h = area(poly), float(raw["h"]) * TALL
        self.sides = [Lado(poly[k], poly[(k + 1) % len(poly)], k) for k in range(len(poly))]
        self.x, self.z = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
        self.front, self.kind, self.floors, self.storeys, self.roof = -1, "casa", 1, [2.9], "parapeto"
        self.wall = self.acc = self.roof_paint = 0
        self.porch = self.terrace = self.step = 0.0
        self.window = self.door = self.balcony = self.rail = ""
        self.pitch, self.doors, self.signs = 1.3, [], []

    @property
    def h(self):
        return sum(self.storeys)

    def quad(self):
        """Width and depth when the footprint is close to a rectangle, else None."""
        p = self.poly
        if len(p) != 4:
            return None
        for k in range(4):
            a, b = self.sides[k - 1], self.sides[k]
            if abs(a.t[0] * b.t[0] + a.t[1] * b.t[1]) > 0.30:
                return None
        return (self.sides[0].L + self.sides[2].L) / 2, (self.sides[1].L + self.sides[3].L) / 2


def _pick(rng, table: dict):
    k = rng.random() * sum(table.values())
    for name, w in table.items():
        k -= w
        if k < 0:
            return name
    return next(iter(table))


def frentes(casas, plano, city):
    """What every wall looks onto (street, yard, a gap nobody sees, a neighbour's wall), and which one is the front."""
    w = [(c, e) for c in casas for e in c.sides]
    a = np.array([e.a for _, e in w])
    t, n, ln = np.array([e.t for _, e in w]), np.array([e.n for _, e in w]), np.array([e.L for _, e in w])
    gap, to, cls = plano.look(a, t, n, ln, np.array([c.b for c, _ in w], np.int32))
    for k, (c, e) in enumerate(w):
        g, seen = np.sort(gap[k]), to[k] < 7.5
        e.gap, e.clear = float(g[0]), float(g[2])
        e.road = int(np.bincount(cls[k][seen]).argmax()) if seen.any() else 0
        e.near = float(np.median(to[k][seen])) if seen.any() else 99.0
        e.role = "party" if g[2] < 0.22 else "calle" if seen.sum() >= 2 and g[2] >= 0.85 and e.L >= 0.9 else "patio" if g[2] >= 1.0 else "ciega"
    for c in casas:
        best = (0.0, -1)
        look = city["fronts"].get(c.name)
        for e in c.sides:
            if e.L < 1.12 or e.role not in ("calle", "patio") or not plano.reach(e, e.L / 2):
                continue
            q = WORTH[e.road] * (1 - e.near / 14) if e.role == "calle" else 0.06
            q *= 0.35 + 0.65 * min(e.L, 4.5) / 4.5
            if look:
                q = 5 + e.L if e.n[0] * look[0] + e.n[1] * look[1] > 0.9 else q * 0.01
            if q > best[0]:
                best = (q, e.k)
        c.front = best[1]


def elegir(c, tile, city, photo, beside):
    """Kind, storeys, roof, paint of one building, from its place, its size, its street, its photo and its neighbours."""
    rng = c.rng = random.Random(f"{tile}/{c.b}/914")
    name = c.name.lower()
    f = c.sides[c.front] if c.front >= 0 else None
    r = math.dist((c.x, c.z), city["centre_local"])
    quad = c.quad()
    A = c.area
    given = city["special"].get(c.name, {})
    fixed = tile not in PLACEHOLDER and not (tile == "vsj" and c.b >= 878) or not any(abs(c.scan_h - h * TALL) < 1e-3 for h in (6.2, 9.3, 12.4))
    c.fixed = fixed
    # the kind
    core, near = city["reach"]
    w = dict(criollo=34, comercio=34, deco=12, casa=10, apartamentos=9, madera=2) if r < core else \
        dict(casa=33, criollo=21, madera=15, comercio=15, apartamentos=9, deco=5, nave=1) if r < near else \
        dict(casa=45, madera=33, criollo=7, comercio=8, apartamentos=6, nave=2)
    w = {**w, **city.get("kinds", {})} if r < core else w
    if A > 90:
        w.update(casa=0, madera=0, nave=30, criollo=w.get("criollo", 0) * 0.4, apartamentos=30)
    elif A > 30:
        w.update(madera=0, casa=w.get("casa", 0) * 0.5, apartamentos=w.get("apartamentos", 0) * 3, nave=6)
    elif A < 5.5:
        w.update(apartamentos=0, comercio=w.get("comercio", 0) * 0.6, deco=w.get("deco", 0) * 0.5)
    if quad is None or max(quad) > 9:
        w["madera"] = 0
    if quad and max(quad) / max(min(quad), 0.1) > 3.6 and A > 35:
        w = dict(apartamentos=1)                                # long bars: the public housing of the fifties
    if f is None or f.role != "calle":
        w.update(comercio=0, deco=0)
    elif f.road >= 3 and f.road != 6:
        w.update(comercio=w.get("comercio", 0) * 1.8, madera=w.get("madera", 0) * 0.5)
    if fixed and c.scan_h > 7.6:
        w = dict(torre=1) if c.scan_h > 11 else dict(apartamentos=5, comercio=2, deco=2, criollo=2)
    if photo.get("red") and quad and "madera" in w:
        w["madera"] *= 2
    kind = given.get("kind") or ("civico" if any(k in name for k in CIVIC) else "nave" if any(k in name for k in SHED) else
                                 ("torre" if c.scan_h > 9 else "apartamentos") if any(k in name for k in FLATS) else
                                 "torre" if fixed and c.scan_h > 11 else _pick(rng, dict(comercio=5, criollo=3, deco=1.2)) if name and "casa" not in name and f is not None else _pick(rng, w))
    if A < 1.6 or f is None and kind in ("comercio", "deco", "criollo", "civico"):
        kind = "casa"
    c.kind = kind
    K = KINDS[kind]
    # storeys: the scan's where it knows, else what such a building has
    if fixed:
        H = c.scan_h if c.scan_h >= LOW else 2.75
        n = max(2 if H >= 4.5 else 1, min(int(round(H / 2.75)), int(H / 2.45)))
        if kind in ("civico", "nave"):
            n = max(1, min(n, int(round(H / 3.4))))
        g = min(max(H / n, 2.55), H - LOW * (n - 1))            # low storeys: the ground floor the highest, a porch and a balcony need it
        c.storeys = [g] + [(H - g) / (n - 1)] * (n - 1) if n > 1 else [H]
    else:
        big = A > 6.5
        n = given.get("floors") or _pick(rng, {
            "casa": {1: 62 if big else 80, 2: 38 if big else 20}, "madera": {1: 88, 2: 12}, "criollo": {1: 30 if big else 55, 2: 58 if big else 45, 3: 12 if A > 14 else 0},
            "comercio": {1: 38, 2: 46, 3: 16 if A > 12 else 0}, "deco": {1: 15, 2: 62, 3: 23 if A > 12 else 0}, "apartamentos": {2: 0 if A > 16 else 1, 3: 65 if A > 16 else 0, 4: 35 if A > 24 else 0},
            "torre": {6: 1}, "civico": {2: 1}, "nave": {1: 1}}[kind])
        g = {"criollo": 3.2, "comercio": 3.05, "deco": 3.05, "civico": 3.4, "nave": 4.1, "madera": 2.72}.get(kind, 2.85) + rng.uniform(-0.05, 0.22)
        if c.name:
            g = max(g, 3.1)
        u = {"criollo": 2.95, "civico": 3.2, "deco": 2.8}.get(kind, 2.62) + rng.uniform(-0.04, 0.16)
        c.storeys = given.get("storeys") or [round(g, 2)] + [round(u, 2)] * (n - 1)
    c.floors = len(c.storeys)
    # the roof
    roofs = dict(K["roof"])
    if quad is None or not 1.5 < min(quad) < 7.5 or c.floors > 3:
        roofs = {k: v for k, v in roofs.items() if k not in ("dos_aguas", "cuatro_aguas", "teja")} or dict(alero=1)
    elif photo.get("red"):
        roofs = {k: v * (6 if k in ("dos_aguas", "cuatro_aguas", "teja") else 1) for k, v in roofs.items()}
    if f is None:
        roofs = {k: v for k, v in roofs.items() if k in ("parapeto", "dos_aguas", "cuatro_aguas")} or dict(parapeto=1)
    if len(c.poly) > 14:
        roofs = dict(parapeto=1)
    c.roof = given.get("roof") or _pick(rng, roofs)
    sheet = "z_rojo" if photo.get("red") else "z_azul" if photo.get("blue") else rng.choice(("z_natural", "z_natural", "z_rojo", "z_verde", "z_azul", "z_natural"))
    c.roof_paint = P[sheet] if c.roof in ("dos_aguas", "cuatro_aguas") else P["r_rojo" if photo.get("red") else "r_blanco" if photo.get("bright", 0.5) > 0.62 else "r_gris" if photo.get("bright", 0.5) > 0.42 else "r_oscuro"]
    # paint: not what the houses beside it wear
    taken = {q.wall for q in beside[:4]}
    walls = K["walls"].split()
    for _ in range(9):
        wall = rng.choice(walls)
        if P[wall] not in taken:
            break
    trims = [t for t in K["trims"].split() if t != SAME.get(wall)]
    c.wall, c.acc = P[given.get("wall", wall)], P[given.get("acc", rng.choice(trims))]
    c.window, c.side, c.door = rng.choice(K["street"]), rng.choice(K["side"]), rng.choice(K["door"])
    if given.get("window"):
        c.window = given["window"]
    c.rail = given.get("rail") or rng.choice(K["rail"])
    c.pitch = {"comercio": 1.75, "nave": 2.3, "torre": 1.6, "civico": 1.75, "apartamentos": 1.55}.get(kind, 1.28) + rng.uniform(0, 0.35)
    c.step = 0.0 if kind in ("comercio", "nave") and rng.random() < 0.6 else rng.choice((0.08, 0.10, 0.12, 0.14))
    if c.storeys[0] - c.step < LOW:                             # a low ground floor: its door without a step
        c.step = c.storeys[0] - LOW if c.storeys[0] - LOW >= 0.08 else 0.0
    if c.door == "arco" and c.storeys[0] - c.step < 2.62:
        c.door = "puerta_alta"
    for q in beside[:1]:                                        # never the same house twice in a row
        while (q.kind, q.wall, q.acc, q.window, q.roof) == (c.kind, c.wall, c.acc, c.window, c.roof):
            c.wall, c.acc = P[rng.choice(walls)], P[rng.choice(trims)]
    # what stands back: a porch under the roof, a terrace over the street
    if f is not None and f.L >= 1.9:
        a, b = c.sides[c.front - 1], c.sides[(c.front + 1) % len(c.poly)]
        square = abs(a.t[0] * f.t[0] + a.t[1] * f.t[1]) < 0.35 and abs(b.t[0] * f.t[0] + b.t[1] * f.t[1]) < 0.35
        deep = min(a.L, b.L) if square else 0.0
        chance = {"madera": 0.85, "casa": 0.5, "criollo": 0.12}.get(kind, 0.0) if f.L < 6.5 else 0.0
        if given.get("porch", rng.random() < chance) and deep > 2.5 and c.storeys[0] - c.step >= 2.30:
            c.porch = round(min(1.05, 0.34 * deep, 0.85 + 0.2 * rng.random()), 2)
        elif c.floors >= 2 and deep > 3.3 and given.get("terrace", rng.random() < {"casa": 0.45, "comercio": 0.25, "deco": 0.25, "apartamentos": 0.2, "criollo": 0.15}.get(kind, 0)):
            c.terrace = round(min(1.7, 0.36 * deep), 2)


# ------------------------------------------------------------------------------------------------ building
def bays(L, pitch, end=0.10, least=1.12):
    """A wall's bays [start, end, middle], of about `pitch` metres; none when it is too short for an opening."""
    if L < least:
        return []
    n = max(1, int((L - 2 * end) / pitch + 0.45))
    w = (L - 2 * end) / n
    return [[end + k * w if k else 0.0, end + (k + 1) * w if k < n - 1 else L, end + (k + 0.5) * w, w] for k in range(n)]


def fit(tile, w):
    """How far a tile is squeezed along the wall to stand in a bay of w metres; 0: it does not fit."""
    if tile in WHOLE:
        return 1.0
    x0, _, x1, _ = WINDOW[tile]
    q = (w - 0.12) / ((x1 - x0) / 256 * BAY)
    if tile in LEAF:                                            # never a door of less than 86 cm
        return 0.0 if q < 0.86 / ((LEAF[tile][2] - LEAF[tile][0]) / 256 * BAY) else min(q, 1.0)
    if tile in ("vitrina", "cortina"):
        return 0.0 if q < 0.40 else min(q, 1.12)
    if tile == "garaje":
        return 0.0 if q < 0.82 else min(q, 1.05)
    return 0.0 if q < 0.5 else min(q, 1.0)


def _cut(g, f):
    """The part of a convex polygon where f is not under 0."""
    out = []
    for u, w in zip(g, g[1:] + g[:1]):
        a, b = f(u), f(w)
        if a >= -1e-9:
            out.append(u)
        if (a > 1e-9 and b < -1e-9) or (a < -1e-9 and b > 1e-9):
            t = a / (a - b)
            out.append((u[0] + (w[0] - u[0]) * t, u[1] + (w[1] - u[1]) * t))
    return [v for i, v in enumerate(out) if math.dist(v, out[i - 1]) > 1e-3] if len(out) > 2 else []


def even(c, p, by) -> list:
    """Two sides in nearly one line carry one band, not one that runs out along the longer."""
    by = list(by)
    n = len(p)
    for _ in range(2):
        for k in range(n):
            m = (k + 1) % n
            e, g = Lado(p[k], p[m]), Lado(p[m], p[(m + 1) % n])
            if abs(e.n[0] * g.n[1] - e.n[1] * g.n[0]) < 0.12 and e.t[0] * g.t[0] + e.t[1] * g.t[1] > 0 and by[k] != by[m] and not {c.role[k], c.role[m]} & {"party", "ciega"}:
                by[k] = by[m] = max(by[k], by[m])
    return by


def stretch(H, row=()) -> float:
    """How far a storey of H metres pulls its tiles up: at most 1.13, and under 1 only as far as an opening of its row would
    reach into what is over it (the slab of a balcony, a cornice, the next floor); a door keeps its two metres."""
    if H >= STOREY:
        return min(H / STOREY, 1.13)
    row = [t[4] for t in row or () if t[4]]
    top = max(((1 - r[0][1] / 256) * STOREY for t in row for r in SALE.get(t, ())), default=0.0)
    door = max((2.005 / ((1 - CLEAR[t] / 256) * STOREY) for t in row if t in CLEAR), default=0.0)
    return min(1.0, max((H - 0.14) / top, door), (H - 0.02) / top) if top else 1.0


def lintel(c, Y, row=()) -> float:
    """The height over the ground floor's doors."""
    base = Y[0] + c.step
    return base + 2.36 * stretch(Y[1] - base, row)


def edges(row) -> list:
    """Where along a wall the parts of its windows have their sides."""
    out = []
    for s0, s1, mid, q, tile in row or ():
        for (x0, _, x1, _), *_ in SALE.get(tile, ()):
            out += [mid + (0.5 - x1 / 256) * BAY * q, mid + (0.5 - x0 / 256) * BAY * q, s0, s1]
    return out


def heights(row, base, top) -> list:
    """How high the parts of a storey's windows have their upper and lower faces."""
    kv = stretch(top - base, row)
    return [base + (1 - y / 256) * STOREY * kv for t in row or () for r in SALE.get(t[4], ()) for y in (r[0][1], r[0][3])]


def apart(s, marks, way=1.0, faces=(0.0,)):
    """s, moved on until none of its faces lies in the plane of another (two in one plane flicker)."""
    for _ in range(16):
        if all(abs(s + f - v) > 0.015 for v in marks for f in faces):
            break
        s += 0.01 * way
    return s


class Obra:
    """The building site: mesh, plan and paint, and every part a building can have."""

    def __init__(self, malla, plano):
        self.M, self.P = malla, plano
        self.high = []                                          # polygons with the height of what stands on them

    # ---- walls
    def storey(self, c, e, y0, y1, base, row, plain, shades=()):
        """One storey of a wall: a quad a bay, each with its tile; what stays between them is plain wall."""
        H = y1 - base
        kv = stretch(H, row)
        top = y1 if H <= STOREY * 1.13 + 1e-6 else base + STOREY * kv
        n = (e.n[0], 0.0, e.n[1])

        def v(y):
            return 1.0 - (y - base) / (STOREY * kv)

        def shade(s0, s1):
            return min([d for a, b, d in shades if s0 < b - 0.05 and s1 > a + 0.05], default=1.0)

        def panel(s0, s1, mid, q, layer, a=y0, b=top):
            if s1 - s0 < 0.012:
                return
            u = [0.5 - (s - mid) / (BAY * q) for s in (s0, s1)]
            self.M.quad("far", (e.at(s0, b), e.at(s1, b), e.at(s1, a), e.at(s0, a)), ((u[0], v(b)), (u[1], v(b)), (u[1], v(a)), (u[0], v(a))),
                        n, layer, c.wall, c.acc, dim=shade(s0, s1), foot=1.0)
        run = None
        for s0, s1, mid, q, tile in row:
            if tile is None:
                run = [run[0] if run else s0, s1]
                continue
            if tile in WHOLE:
                lo, hi = s0, s1
            else:
                x0, _, x1, _ = WINDOW[tile]
                reach = (0.5 + min(x0, 256 - x1) / 256 - 0.012) * BAY * q
                lo, hi = max(s0, mid - reach), min(s1, mid + reach)
            if run or lo > s0:
                panel(run[0] if run else s0, lo, 0.0, 1.0, plain)
            panel(lo, hi, mid if tile not in WHOLE else 0.0, q, tile)
            run = [hi, s1] if hi < s1 else None
        if run:
            panel(run[0], run[1], 0.0, 1.0, plain)
        if top < y1 - 1e-6:                                     # over a tall storey's openings: plain wall
            self.M.quad("far", (e.at(0, y1), e.at(e.L, y1), e.at(e.L, top), e.at(0, top)), ((0, -y1 / STOREY), (-e.L / BAY, -y1 / STOREY), (-e.L / BAY, -top / STOREY), (0, -top / STOREY)),
                        n, plain, c.wall, c.acc)
        return kv

    def plain(self, c, e, y0, y1, layer, dim=1.0, solid=False, part="far"):
        self.M.quad(part, (e.at(0, y1), e.at(e.L, y1), e.at(e.L, y0), e.at(0, y0)), ((0, -y1 / STOREY), (-e.L / BAY, -y1 / STOREY), (-e.L / BAY, -y0 / STOREY), (0, -y0 / STOREY)),
                    (e.n[0], 0.0, e.n[1]), layer, c.wall, c.acc, solid, dim)

    def relieve(self, c, e, bay, base, kv, low):
        """The parts of a bay's tile that stand out of the wall, each with the picture it had."""
        s0, s1, mid, q, tile = bay
        for (x0, y0, x1, y1), d, kind, f_low, f_high in SALE.get(tile, ()):
            a, b = mid + (0.5 - x1 / 256) * BAY * q, mid + (0.5 - x0 / 256) * BAY * q
            yb, yt = base + (1 - y1 / 256) * STOREY * kv, base + (1 - y0 / 256) * STOREY * kv
            if a < 0.01 or b > e.L - 0.01:
                continue
            if tile not in WHOLE:                               # a narrow bay's sill would lie on its neighbour's
                a, b = max(a, s0 + 0.004), min(b, s1 - 0.004)
            faces = f_low if low else f_high
            u0, u1, v0, v1 = 0.5 - (a - mid) / (BAY * q), 0.5 - (b - mid) / (BAY * q), y0 / 256, y1 / 256
            at, n, t = e.at, (e.n[0], 0.0, e.n[1]), (e.t[0], 0.0, e.t[1])
            m = self.M
            if "S" in faces:                                    # a hood: from the wall down to d metres out
                w = math.hypot(d, yt - yb)
                m.quad("near", (at(a, yt, 0), at(b, yt, 0), at(b, yb, d), at(a, yb, d)), ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), (n[0] * (yt - yb) / w, d / w, n[2] * (yt - yb) / w), tile, c.wall, c.acc)
                for g, sg in ((a, -1.0), (b, 1.0)):
                    m.tri("near", (at(g, yt, 0), at(g, yb, d), at(g, yb, 0)), ((u0 if g == a else u1, v0), (u0 if g == a else u1, v1), (u0 if g == a else u1, v1)), (t[0] * sg, 0.0, t[2] * sg), tile, c.wall, c.acc, dim=0.86)
            elif "V" in faces:                                  # a sill: from d metres out back to the wall below
                w = math.hypot(d, yt - yb)
                m.quad("near", (at(a, yt, d), at(b, yt, d), at(b, yb, 0), at(a, yb, 0)), ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), (n[0] * (yt - yb) / w, -d / w, n[2] * (yt - yb) / w), tile, c.wall, c.acc)
                for g, sg in ((a, -1.0), (b, 1.0)):
                    m.tri("near", (at(g, yt, 0), at(g, yt, d), at(g, yb, 0)), ((u0 if g == a else u1, v0), (u0 if g == a else u1, v0), (u0 if g == a else u1, v1)), (t[0] * sg, 0.0, t[2] * sg), tile, c.wall, c.acc, dim=0.86)
            else:
                m.quad("near", (at(a, yt, d), at(b, yt, d), at(b, yb, d), at(a, yb, d)), ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), n, tile, c.wall, c.acc)
            um, vm = (x0 + 1.5) / 256, (y0 + 1.5) / 256
            if "T" in faces:
                m.quad("near", (at(a, yt, 0), at(b, yt, 0), at(b, yt, d), at(a, yt, d)), ((u0, vm), (u1, vm), (u1, vm), (u0, vm)), (0.0, 1.0, 0.0), tile, c.wall, c.acc)
            if "B" in faces:
                vb = (y1 - 1.5) / 256
                m.quad("near", (at(a, yb, 0), at(b, yb, 0), at(b, yb, d), at(a, yb, d)), ((u0, vb), (u1, vb), (u1, vb), (u0, vb)), (0.0, -1.0, 0.0), tile, c.wall, c.acc, dim=0.62)
            for f, s, sg, uu in (("L", a, -1.0, (x1 - 1.5) / 256), ("R", b, 1.0, um)):
                if f in faces and "S" not in faces and "V" not in faces:
                    m.quad("near", (at(s, yt, 0), at(s, yt, d), at(s, yb, d), at(s, yb, 0)), ((uu, v0), (uu, v0), (uu, v1), (uu, v1)), (t[0] * sg, 0.0, t[2] * sg), tile, c.wall, c.acc, dim=0.86)
            m.note(c.b, kind, (e.xz(a, 0), e.xz(b, 0), e.xz(b, d), e.xz(a, d)), yb, yt, False)

    # ---- rings round a footprint: cornices, bands, parapets, slabs that stand out
    def ring(self, c, p, by, y0, y1, kind, layer, part="near", faces="FTB", acc=None, out=None, ends=True):
        """A band round polygon p, side k standing out by[k]: mitred where two meet, closed where one ends."""
        out = out or offset(p, by)
        if out is None:
            return False
        n = len(p)
        M, acc = self.M, c.acc if acc is None else acc
        for k in range(n):
            if by[k] <= 0.004:
                continue
            m = (k + 1) % n
            a, b, q, r = p[k], p[m], out[k], out[m]
            e = Lado(q, r)
            L0 = e.L
            if "F" in faces:
                M.quad(part, (e.at(0, y1), e.at(L0, y1), e.at(L0, y0), e.at(0, y0)), ((0, -y1 / STOREY), (-L0 / BAY, -y1 / STOREY), (-L0 / BAY, -y0 / STOREY), (0, -y0 / STOREY)),
                       (e.n[0], 0.0, e.n[1]), layer, c.wall, acc)
            if "S" in faces:                                    # sloping from the wall above to its edge below
                w = math.hypot(by[k], y1 - y0)
                M.quad(part, ((a[0], y1, a[1]), (b[0], y1, b[1]), (r[0], y0, r[1]), (q[0], y0, q[1])), ((0, -y1 / STOREY), (-L0 / BAY, -y1 / STOREY), (-L0 / BAY, -y0 / STOREY), (0, -y0 / STOREY)),
                       (e.n[0] * (y1 - y0) / w, by[k] / w, e.n[1] * (y1 - y0) / w), layer, c.wall, acc)
            if "V" in faces:                                    # sloping from its edge above back to the wall below: under a cornice
                w = math.hypot(by[k], y1 - y0)
                M.quad(part, ((q[0], y1, q[1]), (r[0], y1, r[1]), (b[0], y0, b[1]), (a[0], y0, a[1])), ((0, -y1 / STOREY), (-L0 / BAY, -y1 / STOREY), (-L0 / BAY, -y0 / STOREY), (0, -y0 / STOREY)),
                       (e.n[0] * (y1 - y0) / w, -by[k] / w, e.n[1] * (y1 - y0) / w), layer, c.wall, acc)
            uv = tuple((x / BAY, z / STOREY) for x, z in (a, b, r, q))
            if "T" in faces:
                M.quad(part, ((a[0], y1, a[1]), (b[0], y1, b[1]), (r[0], y1, r[1]), (q[0], y1, q[1])), uv, (0.0, 1.0, 0.0), layer, c.wall, acc)
            if "B" in faces:
                M.quad(part, ((a[0], y0, a[1]), (b[0], y0, b[1]), (r[0], y0, r[1]), (q[0], y0, q[1])), uv, (0.0, -1.0, 0.0), layer, c.wall, acc, dim=0.62)
            for u, w, end, o, sg in ((a, q, by[k - 1], (k - 1) % n, 1.0), (b, r, by[m], m, -1.0)):
                g = Lado(p[o], p[(o + 1) % n])
                out_ = (e.n[0] * g.t[0] + e.n[1] * g.t[1]) * sg > 0          # an outer corner; in a notch the wall beside it closes it
                if end <= 0.004 and ends and out_:              # it stops here: close it
                    g = Lado(u, w)
                    s = 1.0 if (g.n[0] * e.t[0] + g.n[1] * e.t[1]) * (1 if u is b else -1) > 0 else -1.0
                    if "S" in faces or "V" in faces:
                        yy = y0 if "S" in faces else y1
                        M.tri(part, (g.at(0, y1), g.at(g.L, yy), g.at(0, y0)), ((0, -y1 / STOREY), (-g.L / BAY, -yy / STOREY), (0, -y0 / STOREY)), (g.n[0] * s, 0.0, g.n[1] * s), layer, c.wall, acc, dim=0.86)
                    else:
                        M.quad(part, (g.at(0, y1), g.at(g.L, y1), g.at(g.L, y0), g.at(0, y0)), ((0, -y1 / STOREY), (-g.L / BAY, -y1 / STOREY), (-g.L / BAY, -y0 / STOREY), (0, -y0 / STOREY)),
                               (g.n[0] * s, 0.0, g.n[1] * s), layer, c.wall, acc, dim=0.86)
            M.note(c.b, kind, (a, b, r, q), y0, y1, False)
        return True

    def sheet(self, p, y, layer, paint, acc=0, solid=False, part="far", up=1.0, dim=1.0):
        """A flat polygon at height y."""
        for i, j, k in triangulate(p):
            q = [(p[m][0], y, p[m][1]) for m in (i, j, k)]
            self.M.tri(part, q, [(x / BAY, z / STOREY) for x, _, z in q], (0.0, up, 0.0), layer, paint, acc, solid, dim)

    # ---- the roofs
    def overhang(self, c, p, want, beyond, least, less):
        """How far the roof stands out over each side of p: what is wanted, less where a neighbour or a piece of one is in the
        way, at the corners too. Returns that and the outline."""
        n, by = len(p), []
        for k in range(n):
            e, w = Lado(p[k], p[(k + 1) % n], k), want[k]
            while w > least and not self.P.free(c.b, e, -0.05, e.L + 0.05, w, beyond):
                w -= less
            by.append(round(w, 3) if w > least else 0.0)
        for _ in range(24):
            q = offset(p, by)
            if q is None:
                return [0.0] * n, list(p)
            bad = [k for k in range(n) if by[k] and not self.P.clear(c.b, Lado(q[k], q[(k + 1) % n]), 0.06)]
            if not bad:
                break
            for k in bad:
                by[k] = round(by[k] - less, 3) if by[k] - less > least else 0.0
        for k in range(n):
            if by[k]:
                e = Lado(p[k], p[(k + 1) % n])
                self.P.take(c.b, e, -by[k - 1], e.L + by[(k + 1) % n], by[k])
        return by, q

    def roof(self, c, p, y, role):
        """The roof over polygon p, whose walls end at y; role: what each side looks onto."""
        M, rng, n = self.M, c.rng, len(p)
        form = c.roof
        streets = [k for k in range(n) if role[k] == "calle"]
        self.high.append((p, y))
        if form in ("dos_aguas", "cuatro_aguas", "teja") and len(p) == 4:
            if self.pitched(c, p, y, role):
                return
            form = c.roof = "parapeto"
        if form == "alero":
            by, out = self.overhang(c, p, [0.34 if r in ("calle", "patio") else 0.0 for r in role], 0.2, 0.1, 0.08)
            y1 = y + 0.15
            self.sheet(p, y1, "azotea", c.roof_paint, solid=True)
            for k in range(n):
                m = (k + 1) % n
                if not by[k]:
                    for u, w in ((out[k], p[k]), (p[k], p[m]), (p[m], out[m])):
                        if math.dist(u, w) > 0.004:
                            e = Lado(u, w)
                            M.quad("far", (e.at(0, y1), e.at(e.L, y1), e.at(e.L, y), e.at(0, y)), ((0, 0), (-e.L / BAY, 0), (-e.L / BAY, 0.06), (0, 0.06)), (e.n[0], 0.0, e.n[1]), "moldura", c.wall, c.acc)
                    continue
                e = Lado(out[k], out[m])
                if by[k]:                                       # the slab over the eave
                    M.quad("far", tuple((x, y1, z) for x, z in (p[k], p[m], out[m], out[k])), tuple((x / BAY, z / STOREY) for x, z in (p[k], p[m], out[m], out[k])),
                           (0.0, 1.0, 0.0), "azotea", c.roof_paint)
                M.quad("far", (e.at(0, y1), e.at(e.L, y1), e.at(e.L, y), e.at(0, y)), ((0, 0), (-e.L / BAY, 0), (-e.L / BAY, 0.06), (0, 0.06)), (e.n[0], 0.0, e.n[1]), "moldura", c.wall, c.acc)
            self.ring(c, p, by, y, y1, "eave", "moldura", faces="B", out=out, ends=False)
            self.top = y1
            return
        low = {"parapeto": 0.55, "cornisa": 0.42, "escalonado": 0.36, "curvo": 0.36, "balaustrada": 0.42, "teja": 0.4}.get(form, 0.5) + rng.uniform(0, 0.16)
        th = 0.12
        inn = offset(p, [-th] * n) or offset(p, [-0.05] * n)
        self.sheet(p, y, "azotea", c.roof_paint, solid=True)
        self.top = y
        if inn is None:
            return
        tops = [low] * n
        rail = form == "balaustrada" and bool(streets)
        for k in range(n):
            if rail and role[k] == "calle":
                tops[k] = 0.16
        for k in range(n):
            m = (k + 1) % n
            e, g = Lado(p[k], p[m]), Lado(inn[k], inn[m])
            y1 = y + tops[k]
            layer = "tablas" if c.kind == "madera" else "liso"
            self.plain(c, Lado(p[k], p[m]), y, y1, layer)
            M.quad("far", (g.at(0, y1), g.at(g.L, y1), g.at(g.L, y), g.at(0, y)), ((0, -y1 / STOREY), (-g.L / BAY, -y1 / STOREY), (-g.L / BAY, -y / STOREY), (0, -y / STOREY)),
                   (-g.n[0], 0.0, -g.n[1]), "liso", c.wall, c.acc, dim=0.92)
            M.quad("far", tuple((x, y1, z) for x, z in (p[k], p[m], inn[m], inn[k])), tuple((x / BAY, z / STOREY) for x, z in (p[k], p[m], inn[m], inn[k])),
                   (0.0, 1.0, 0.0), "moldura", c.wall, c.acc)
            if rail and role[k] == "calle":
                posts = max(1, int(round(e.L / 1.7)))
                for i in range(1 if role[k - 1] == "calle" else 0, posts + 1):       # one post a corner
                    s = min(max(e.L * i / posts, 0.115), e.L - 0.115)
                    M.box(c.b, "post", e, s - 0.08, s + 0.08, y1, y1 + 0.66, -0.15, 0.03, "moldura", 0, 0, "FKTBLR", part="far")
                self.rail(c, e, 0.08, e.L - 0.08, y1, 0.60, -0.055, "balaustres")
        for k in range(n):
            lo, hi = sorted((tops[k - 1], tops[k]))
            if hi - lo > 0.01:
                g, e = Lado(p[k], inn[k]), Lado(p[k], p[(k + 1) % n]) if tops[k] == hi else Lado(p[k], p[k - 1])
                sg = -1.0 if g.n[0] * e.t[0] + g.n[1] * e.t[1] > 0 else 1.0
                M.quad("far", (g.at(0, y + hi), g.at(g.L, y + hi), g.at(g.L, y + lo), g.at(0, y + lo)), ((0, -(y + hi) / STOREY), (-g.L / BAY, -(y + hi) / STOREY), (-g.L / BAY, -(y + lo) / STOREY), (0, -(y + lo) / STOREY)),
                       (g.n[0] * sg, 0.0, g.n[1] * sg), "liso", c.wall, c.acc, dim=0.92)
        for k in streets:
            e = Lado(p[k], p[(k + 1) % n])
            y1 = y + tops[k]
            if form == "escalonado" and e.L > 1.6 and (k == c.front or c.kind == "deco"):
                for w, h0, h1 in ((0.56, 0.0, 0.34), (0.26, 0.34, 0.60)):                     # two steps, the narrow one on the wide one
                    M.box(c.b, "pediment", e, e.L * (0.5 - w / 2), e.L * (0.5 + w / 2), y1 + h0, y1 + h1, -th, 0.0, "liso", c.wall, c.acc, "FKTLR", part="far")
            if form == "curvo" and k == c.front and e.L > 1.6:
                self.curve(c, e, y1, th, 1.29 - tops[k])

    def curve(self, c, e, y, th, most):
        """The curved top of a front, `most` metres high at the most."""
        M, N = self.M, 8
        rise = min(most, 0.95, 0.26 * e.L)
        pts = [(e.L * (0.12 + 0.76 * i / N), y + rise * math.sin(math.pi * i / N) ** 0.8) for i in range(N + 1)]
        n = (e.n[0], 0.0, e.n[1])
        for (s0, a), (s1, b) in zip(pts, pts[1:]):
            for d, sg in ((0.0, 1.0), (-th, -1.0)):
                M.quad("far", (e.at(s0, a, d), e.at(s1, b, d), e.at(s1, y, d), e.at(s0, y, d)), ((-s0 / BAY, -a / STOREY), (-s1 / BAY, -b / STOREY), (-s1 / BAY, -y / STOREY), (-s0 / BAY, -y / STOREY)),
                       (n[0] * sg, 0.0, n[2] * sg), "liso", c.wall, c.acc)
            w = math.hypot(s1 - s0, b - a)
            up = ((a - b) / w, (s1 - s0) / w)
            M.quad("far", (e.at(s0, a, -th), e.at(s1, b, -th), e.at(s1, b, 0), e.at(s0, a, 0)), ((s0 / BAY, 0), (s1 / BAY, 0), (s1 / BAY, th / STOREY), (s0 / BAY, th / STOREY)),
                   (e.t[0] * up[0], up[1], e.t[1] * up[0]), "moldura", c.wall, c.acc)
        M.note(c.b, "pediment", (e.xz(pts[0][0], -th), e.xz(pts[-1][0], -th), e.xz(pts[-1][0], 0), e.xz(pts[0][0], 0)), y, y + rise, False)

    def pitched(self, c, p, y, role):
        """Two or four slopes of sheet metal or clay tiles over a four-sided plan: planes of one pitch, each rising from its own
        wall, that meet where they meet; a sheet with an edge, closed under the eaves and up the gables."""
        M, near = self.M, 0.03
        S = [Lado(p[k], p[(k + 1) % 4], k) for k in range(4)]
        if any(S[k].n[0] * S[(k + 1) % 4].t[0] + S[k].n[1] * S[(k + 1) % 4].t[1] > -0.2 for k in range(4)):
            return False                                        # a notch, or a corner that is hardly one
        A, B = (S[0].L + S[2].L) / 2, (S[1].L + S[3].L) / 2
        o = 1 if A < B else 0                                   # sides o and o+2 are the long ones: the eaves
        slope = 0.40 if c.roof != "teja" else 0.46
        by, q = self.overhang(c, p, [0.30 if r in ("calle", "patio") else 0.16 for r in role], 0.08, 0.05, 0.06)
        hip = c.roof != "dos_aguas"
        used = (0, 1, 2, 3) if hip else (o, o + 2)              # the walls the water runs to
        layer, acc = "teja" if c.roof == "teja" else "zinc", c.roof_paint
        ye, thick, steep = y + near, 0.045, math.hypot(1.0, slope)

        def deep(k, v):                                         # metres in from side k's line
            return (S[k].a[0] - v[0]) * S[k].n[0] + (S[k].a[1] - v[1]) * S[k].n[1]

        def high(v):
            return ye + slope * min(deep(k, v) for k in used)

        def turns(u, w):                                        # where along u..w the water starts to run another way
            a, b = [deep(k, u) for k in used], [deep(k, w) for k in used]
            got = set()
            for i in range(len(used)):
                for j in range(i):
                    d0, d1 = a[i] - a[j], b[i] - b[j]
                    if d0 * d1 < 0:
                        t = d0 / (d0 - d1)
                        v = [x + (z - x) * t for x, z in zip(a, b)]
                        if v[i] <= min(v) + 1e-6 and 0.002 < t < 0.998:
                            got.add(round(t, 5))
            return got
        self.top = y
        over = [list(p)] + [[p[k], q[k], q[(k + 1) % 4], p[(k + 1) % 4]] for k in range(4) if by[k]]       # the house, then what stands out of each side
        for i, whole in enumerate(over):                        # the slopes
            for k in used:
                g = whole
                for j in used:
                    if j != k and g:
                        g = _cut(g, lambda v: deep(j, v) - deep(k, v))
                if len(g) < 3:
                    continue
                e = S[k]
                n = (e.n[0] * slope / steep, 1.0 / steep, e.n[1] * slope / steep)
                v3 = [(x, ye + slope * deep(k, (x, z)), z) for x, z in g]
                uv = [(((x - e.a[0]) * e.t[0] + (z - e.a[1]) * e.t[1]) / BAY, -(deep(k, (x, z)) + by[k]) * steep / STOREY) for x, z in g]
                self.top = max(self.top, max(v[1] for v in v3))
                for a in range(1, len(g) - 1, 2):
                    f = (0, a, a + 1, a + 2) if a + 2 < len(g) else (0, a, a + 1)
                    (M.quad if len(f) == 4 else M.tri)("far", [v3[b] for b in f], [uv[b] for b in f], n, layer, 0, acc, solid=i == 0)

        def under(*v):                                          # a face that looks down, whichever way it leans; a bent one as two
            v = [np.array(x) for x in v]
            nn = np.cross(v[2] - v[0], v[3] - v[1])
            w = np.linalg.norm(nn)
            if w < 1e-6:
                return
            if abs(float((v[1] - v[0]) @ nn)) / w < 0.004:
                M.quad("far", v, ((0, 0), (1, 0), (1, 0.1), (0, 0.1)), tuple(-nn / w if nn[1] > 0 else nn / w), "moldura", 0, 0, dim=0.6)
                return
            for f in ((0, 1, 2), (0, 2, 3)):
                nn = np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])
                w = np.linalg.norm(nn)
                if w > 1e-6:
                    M.tri("far", [v[i] for i in f], ((0, 0), (1, 0), (1, 0.1)), tuple(-nn / w if nn[1] > 0 else nn / w), "moldura", 0, 0, dim=0.6)

        def edge(u, y0, y1, w, z0, z1, n):                      # an upright strip, y1 down to y0 at u and z1 down to z0 at w
            d = math.dist(u, w) / BAY
            M.quad("far", ((u[0], y1, u[1]), (w[0], z1, w[1]), (w[0], z0, w[1]), (u[0], y0, u[1])), ((0, 0), (-d, 0), (-d, 0.02), (0, 0.02)), (n[0], 0.0, n[1]), "moldura", 0, 0)
        m = "tablas" if c.kind == "madera" else "liso"
        for k in range(4):                                      # the gables, the undersides and the sheet's edge
            e, b, r, s = S[k], p[(k + 1) % 4], q[(k + 1) % 4], q[k]
            a, eave = p[k], hip or k in used
            T = sorted({0.0, 1.0} | turns(a, b) | (turns(s, r) if by[k] else set()))
            W = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in T]
            Q = [(s[0] + (r[0] - s[0]) * t, s[1] + (r[1] - s[1]) * t) for t in T]
            for i in range(len(T) - 1):
                w0, w1, q0, q1 = W[i], W[i + 1], Q[i], Q[i + 1]
                if not (eave and by[k]):                        # its wall goes on up to the sheet
                    s0, s1 = T[i] * e.L, T[i + 1] * e.L
                    M.quad("far", ((w0[0], high(w0), w0[1]), (w1[0], high(w1), w1[1]), (w1[0], y, w1[1]), (w0[0], y, w0[1])),
                           ((-s0 / BAY, -high(w0) / STOREY), (-s1 / BAY, -high(w1) / STOREY), (-s1 / BAY, -y / STOREY), (-s0 / BAY, -y / STOREY)), (e.n[0], 0.0, e.n[1]), m, c.wall, c.acc)
                if by[k]:
                    under((w0[0], high(w0) - near, w0[1]), (w1[0], high(w1) - near, w1[1]), (q1[0], high(q1) - thick, q1[1]), (q0[0], high(q0) - thick, q0[1]))
                    edge(q0, high(q0) - thick, high(q0), q1, high(q1) - thick, high(q1), e.n)
            if by[k]:
                M.note(c.b, "eave", (a, b, r, s), min(min(high(v) for v in Q) - thick, min(high(v) for v in W) - near), max(high(v) for v in W + Q), False)
            else:                                               # flush with its wall: the ends of the eaves beside it
                for w, v in ((a, s), (b, r)):
                    if math.dist(w, v) > 0.01:
                        edge(w, high(w) - near, high(w), v, high(v) - thick, high(v), e.n)
        return True

    # ---- what a front carries
    def rail(self, c, e, s0, s1, y, h, d, layer, solid=False):
        """A railing along a side: one two-sided picture of iron, balusters or blocks."""
        n = (e.n[0], 0.0, e.n[1])
        self.M.quad("cut", (e.at(s0, y + h, d), e.at(s1, y + h, d), e.at(s1, y, d), e.at(s0, y, d)), ((-s0 / BAY, 0.004), (-s1 / BAY, 0.004), (-s1 / BAY, 0.996), (-s0 / BAY, 0.996)), n, layer, c.wall, c.acc, solid)
        self.M.note(c.b, "rail", (e.xz(s0, d - 0.01), e.xz(s1, d - 0.01), e.xz(s1, d + 0.01), e.xz(s0, d + 0.01)), y, y + h, solid)

    def balcony(self, c, e, s0, s1, y, d, roofed=False, marks=(), levels=()):
        """A slab with a railing, brackets under it, and sometimes a little roof; marks: where the windows' frames have sides."""
        M = self.M
        s0, s1 = apart(s0, marks), apart(s1, marks, -1.0)
        foot = apart(y - 0.30, levels)
        M.box(c.b, "balcony", e, s0, s1, y - 0.12, y, 0.0, d, "moldura", 0, 0, "FTBLR")
        for i in range(max(2, int(round((s1 - s0) / 1.1)) + 1)) if c.kind in ("criollo", "civico", "madera") else ():
            k = max(2, int(round((s1 - s0) / 1.1)) + 1)
            s = apart(s0 + 0.1 + (s1 - s0 - 0.2) * i / (k - 1), marks, 1.0 if i < k / 2 else -1.0, (-0.05, 0.05))
            M.box(c.b, "balcony", e, s - 0.05, s + 0.05, foot, y - 0.12, 0.0, d * 0.55, "moldura", 0, 0, "FBLR")
        h = 0.95
        self.rail(c, e, s0 + 0.03, s1 - 0.03, y, h, d - 0.035, c.rail)
        for s in (apart(s0 + 0.03, marks), apart(s1 - 0.03, marks, -1.0)):
            g = Lado(e.xz(s, 0.0), e.xz(s, d - 0.035))
            self.rail(c, g, 0.0, g.L, y, h, 0.0, c.rail)
        self.P.take(c.b, e, s0, s1, d)
        if roofed:                                              # its own little roof on posts
            for s in (s0 + 0.06, s1 - 0.06):
                M.box(c.b, "post", e, s - 0.045, s + 0.045, y, y + 2.36, d - 0.11, d - 0.02, "moldura", 0, 0, "FKLR")
            self.lean(c, e, s0 - 0.015, s1 + 0.015, y + 2.72, y + 2.36, d + 0.10, "teja" if c.kind == "criollo" else "zinc", "canopy")

    def lean(self, c, e, s0, s1, y1, y0, d, layer, kind, valance=0.0):
        """A sloping sheet from the wall at y1 down to y0, d metres out: an awning, a little roof."""
        M = self.M
        w = math.hypot(d, y1 - y0)
        n = (e.n[0] * (y1 - y0) / w, d / w, e.n[1] * (y1 - y0) / w)
        q = (e.at(s0, y1), e.at(s1, y1), e.at(s1, y0, d), e.at(s0, y0, d))
        uv = ((-s0 / BAY, 0), (-s1 / BAY, 0), (-s1 / BAY, w / STOREY), (-s0 / BAY, w / STOREY))
        acc = c.acc if layer != "zinc" else P["z_natural"]
        M.quad("near", q, uv, n, layer, 0, acc)
        M.quad("near", tuple((x - 0.02 * n[0], y - 0.02 * n[1], z - 0.02 * n[2]) for x, y, z in q), uv, (-n[0], -n[1], -n[2]), layer, 0, acc, dim=0.55)
        if not valance:
            M.quad("near", (q[3], q[2], tuple(v - 0.02 * m for v, m in zip(q[2], n)), tuple(v - 0.02 * m for v, m in zip(q[3], n))), ((0, 0), (1, 0), (1, 0.02), (0, 0.02)), (e.n[0], 0.0, e.n[1]), layer, 0, acc)
        else:
            M.box(c.b, "", e, s0, s1, y0 - valance, y0, d - 0.02, d, layer, 0, acc, "FKBLR")
        for s, sg in ((s0, -1.0), (s1, 1.0)):
            for g in (1.0, -1.0):
                M.tri("near", (e.at(s, y1), e.at(s, y0, d), e.at(s, y0)), ((0, 0), (d / BAY, (y1 - y0) / STOREY), (0, (y1 - y0) / STOREY)), (e.t[0] * sg * g, 0.0, e.t[1] * sg * g), layer, 0, acc, dim=1.0 if g > 0 else 0.6)
        M.note(c.b, kind, (e.xz(s0, 0), e.xz(s1, 0), e.xz(s1, d), e.xz(s0, d)), y0 - valance, y1, False)
        self.P.take(c.b, e, s0, s1, d)

    def cylinder(self, c, x, z, y0, y1, r, paint, kind="tank", sides=8):
        M = self.M
        pts = [(x + r * math.cos(k * 2 * math.pi / sides), z + r * math.sin(k * 2 * math.pi / sides)) for k in range(sides)]
        for k in range(sides):
            a, b = pts[k], pts[(k + 1) % sides]
            m = ((a[0] + b[0]) / 2 - x, (a[1] + b[1]) / 2 - z)
            g = math.hypot(*m)
            M.quad("near", ((a[0], y1, a[1]), (b[0], y1, b[1]), (b[0], y0, b[1]), (a[0], y0, a[1])), ((k / sides, 0), ((k + 1) / sides, 0), ((k + 1) / sides, 0.4), (k / sides, 0.4)),
                   (m[0] / g, 0.0, m[1] / g), "pintura", 0, paint)
        for k in range(1, sides - 1, 2):
            q = [pts[0], pts[k], pts[k + 1], pts[k + 2]]
            M.quad("near", [(a, y1, b) for a, b in q], [(a / BAY, b / STOREY) for a, b in q], (0.0, 1.0, 0.0), "pintura", 0, paint)
        M.note(c.b, kind, ((x - r, z - r), (x + r, z - r), (x + r, z + r), (x - r, z + r)), y0, y1, False)

    def on_roof(self, c, p, y):
        """What people put on a flat roof: the stair's room, a water tank, a solar heater, a compressor."""
        rng, M = c.rng, self.M
        f = c.sides[c.front] if c.front >= 0 else max(c.sides, key=lambda e: e.L)
        xs, zs = [q[0] for q in p], [q[1] for q in p]
        used = []

        def place(w, d, margin=0.3):
            for _ in range(14):
                x, z = rng.uniform(min(xs), max(xs)), rng.uniform(min(zs), max(zs))
                e = Lado((x - f.t[0] * w / 2 + f.n[0] * d / 2, z - f.t[1] * w / 2 + f.n[1] * d / 2), (x + f.t[0] * w / 2 + f.n[0] * d / 2, z + f.t[1] * w / 2 + f.n[1] * d / 2))
                m = margin
                ring = [e.xz(s, -t) for s in np.linspace(-m, w + m, 6) for t in np.linspace(-m, d + m, 6)]
                poly = np.array(p)
                if not all(_in(poly, *q) for q in ring) or any(math.dist((x, z), (a, b)) < r + max(w, d) * 0.75 for a, b, r in used):
                    continue
                used.append((x, z, max(w, d) * 0.75))
                return e
            return None
        if c.floors >= 2 and c.area > 9 and rng.random() < 0.5:
            w, d, h = rng.uniform(1.25, 1.6), rng.uniform(1.5, 2.1), rng.uniform(2.1, 2.3)
            e = place(w, d)
            if e:
                M.box(c.b, "room", e, 0, w, y, y + h, -d, 0, "liso", c.wall, c.acc, "KTLR", part="far")
                M.quad("far", (e.at(0, y + h), e.at(w, y + h), e.at(w, y), e.at(0, y)), ((0.5 + w / 2 / BAY, 1 - h / STOREY), (0.5 - w / 2 / BAY, 1 - h / STOREY), (0.5 - w / 2 / BAY, 1.0), (0.5 + w / 2 / BAY, 1.0)),
                       (e.n[0], 0.0, e.n[1]), "puerta", c.wall, c.acc)
                self.high.append(([e.a, e.b, e.xz(w, -d), e.xz(0, -d)], y + h))
        if c.area > 4 and rng.random() < 0.45:
            e = place(0.9, 0.9, 0.2)
            if e:
                x, z = e.xz(0.45, -0.45)
                M.box(c.b, "tank", e, 0.02, 0.88, y, y + 0.28, -0.88, -0.02, "moldura", 0, 0, "FKTLR")
                self.cylinder(c, x, z, y + 0.28, y + 0.28 + rng.uniform(0.85, 1.15), 0.42, P[rng.choice(("t_azul", "t_negro", "t_blanco"))])
        if c.area > 6 and rng.random() < 0.28:
            e = place(1.9, 1.34, 0.2)
            if e:                                               # collector and tank, tilted to the street's side
                s = Lado(e.xz(0, 0), e.xz(1.9, 0))
                w = math.hypot(0.95, 0.42)
                n = (s.n[0] * 0.42 / w, 0.95 / w, s.n[1] * 0.42 / w)
                M.quad("near", (s.at(0, y + 0.55, -0.95), s.at(1.9, y + 0.55, -0.95), s.at(1.9, y + 0.13, 0), s.at(0, y + 0.13, 0)), ((0, 0), (1.9 / 1.2, 0), (1.9 / 1.2, 1), (0, 1)), n, "placa")
                M.quad("near", (s.at(0, y + 0.13, 0), s.at(1.9, y + 0.13, 0), s.at(1.9, y, 0), s.at(0, y, 0)), ((0, 0), (0.8, 0), (0.8, 0.05), (0, 0.05)), (s.n[0], 0.0, s.n[1]), "moldura")
                for u, sg in ((0.0, -1.0), (1.9, 1.0)):
                    M.quad("near", (s.at(u, y + 0.55, -0.95), s.at(u, y + 0.13, 0), s.at(u, y, 0), s.at(u, y, -0.95)), ((0, 0), (0.4, 0.15), (0.4, 0.2), (0, 0.2)), (s.t[0] * sg, 0.0, s.t[1] * sg), "moldura")
                M.box(c.b, "", s, 0.0, 1.9, y, y + 0.78, -1.32, -0.95, "moldura", 0, 0, "FKTLR")
                M.note(c.b, "heater", (s.xz(0, -1.32), s.xz(1.9, -1.32), s.xz(1.9, 0), s.xz(0, 0)), y, y + 0.78, False)
        for _ in range(1 if c.area < 14 else 2):
            if c.kind in ("comercio", "apartamentos", "deco", "torre", "criollo") and rng.random() < 0.4:
                e = place(0.75, 0.55, 0.15)
                if e:
                    M.box(c.b, "ac", e, 0, 0.75, y, y + 0.62, -0.55, 0, "moldura", 0, 0, "FKTLR")


def _in(poly, x, z) -> bool:
    a, b = poly, np.roll(poly, -1, 0)
    c = (a[:, 1] > z) != (b[:, 1] > z)
    with np.errstate(divide="ignore", invalid="ignore"):
        k = x < (b[:, 0] - a[:, 0]) * (z - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0]
    return bool((c & k).sum() % 2)


def levantar(c, O):
    """Builds one house: walls, roof, and what its front carries. O: the building site."""
    M, P, rng = O.M, O.P, c.rng
    p, n, F = c.poly, len(c.poly), c.front
    state = rng.getstate()
    Y = [PLATE]
    for f in c.storeys:
        Y.append(Y[-1] + f)
    N, H = c.floors, Y[-1]
    plans = [p] * N
    for what, level in (("porch", 0), ("terrace", N - 1)):
        by = getattr(c, what)
        if by:
            q = offset(p, [-by if k == F else 0.0 for k in range(n)])
            if q is None:
                setattr(c, what, 0.0)
            else:
                plans[level] = q
    c.role = role = [e.role for e in c.sides]
    plain = "tablas" if c.kind == "madera" else "liso"
    step = 0.0 if c.porch else c.step
    lift = [max(step, c.step)] + [0.0] * (N - 1)                # the ground floor lies a step over the street
    E = [[Lado(q[k], q[(k + 1) % n], k) for k in range(n)] for q in plans]
    shades, rows, relief = {}, {}, []
    f = E[0][F] if F >= 0 else None
    if c.porch:
        shades[0, F] = [(-1.0, 99.0, 0.60)]
    shop = c.kind in ("comercio", "deco") or c.kind == "criollo" and f is not None and f.L > 2.6 and c.sides[F].road >= 3 and rng.random() < 0.35
    tall = N > 1 or c.storeys[0] >= 2.95
    end = 0.30 if c.kind in ("civico", "criollo", "deco") and f is not None and f.L > 2.9 else 0.10

    # ---- which tile every bay gets
    for j in range(N):
        for k in range(n):
            e, r = E[j][k], role[k]
            if r in ("ciega", "party") or e.L < 1.12:
                rows[j, k] = None
                continue
            own = k == F
            B = bays(e.L, c.pitch * (1.0 if r == "calle" else 1.45), end if r == "calle" else 0.16)
            row = []
            door = -1
            if own and j == 0:                                  # the bay with the door: one a person can walk up to
                def way(s):
                    return P.open(c.b, c.sides[k], s - 0.45, s + 0.45, 0.62) and all(P.reach(c.sides[k], min(max(s + o, 0.0), c.sides[k].L)) for o in (-0.42, 0.0, 0.42))
                near = [way(q[2]) for q in B]
                ok = [i for i, q in enumerate(B) if near[i] and fit(c.door, q[3])]
                if not ok and way(c.sides[k].L / 2):
                    B, near = bays(e.L, 99.0, end), [True]
                    ok = [0] if fit(c.door, B[0][3]) else []
                door = (ok[len(ok) // 2] if c.kind in ("civico", "madera", "deco") or len(ok) == 1 else rng.choice(ok)) if ok else -1
            wide = max(range(len(B)), key=lambda i: B[i][3]) if B else -1
            garage = own and j == 0 and c.kind in ("casa", "apartamentos") and not c.porch and len(B) >= 2 and rng.random() < 0.45
            for i, (s0, s1, mid, w) in enumerate(B):
                if i == door:
                    t = c.door
                elif j == 0 and shop and r == "calle" and (own or i in (0, len(B) - 1)):
                    t = "puerta_alta" if c.kind == "criollo" else "cortina" if rng.random() < 0.3 else "vitrina"
                elif c.kind == "nave":
                    t = "cortina" if own and j == 0 and i % 2 == 0 else c.side if i % 2 else None
                elif own and j == 0 and garage and abs(i - door) == 1 and w > 1.9:
                    t, garage = "garaje", False
                elif r == "calle":
                    t = c.window if own or rng.random() < 0.8 else None
                    if own and j == 0 and c.kind == "casa" and rng.random() < 0.25:
                        t = "celosia"
                    if own and j == 0 and c.kind == "criollo" and rng.random() < 0.35:
                        t = "puerta_alta"
                    if t == "puerta_alta" and j == 0 and not own:
                        t = c.side
                    if t == "corrediza" and (j == 0 or not own):
                        t = "persiana"
                else:
                    t = c.side if rng.random() < 0.62 else None
                if t == "arco" and Y[j + 1] - Y[j] - lift[j] < 2.62:      # no room for an arch over two metres of door
                    t = "puerta_alta"
                if own and j == 0 and t in LEAF and not near[i]:
                    t = c.side
                if t is None and r != "ciega" and j == 0 and w > 1.8 and c.kind in ("comercio", "criollo", "casa", "apartamentos") and rng.random() < 0.05:
                    t = "bandera"
                q = fit(t, w) if t else 0.0
                row.append([s0, s1, mid, q or 1.0, t if q else None])
            rows[j, k] = row
    if (c.porch or c.terrace) and not any(t[4] == c.door for t in rows.get((0, F)) or ()):
        c.porch = c.terrace = 0.0                               # nobody gets to its door: a plain house, then
        rng.setstate(state)
        return levantar(c, O)
    # ---- balconies, awnings, canopies: found a place first, for they shade the wall under them
    c.balcony = ""
    hang = []
    if f is not None:
        for j in range(1, N):
            e = E[j][F]
            row = rows.get((j, F))
            if not row or (c.terrace and j == N - 1) or j == 1 and Y[1] - 0.30 < PLATE + LOW:      # the hero goes under it upright
                continue
            want = {"criollo": 0.85, "civico": 0.0, "casa": 0.5, "comercio": 0.35, "apartamentos": 0.95, "torre": 0.9, "deco": 0.15, "madera": 0.7}.get(c.kind, 0.0)
            if c.name == "Hotel Colonial":
                want = 1.0
            if j == 1:
                c.has_balcony = rng.random() < want
                c.run = rng.random() < (0.7 if c.kind == "criollo" else 0.5)
                c.deep = rng.choice((0.62, 0.72, 0.82))
            if not c.has_balcony or c.name and j == 1 and Y[1] - 0.32 - lintel(c, Y, rows.get((0, F))) < 0.28:       # its name goes there
                continue
            tile = "puerta_alta" if c.kind in ("criollo", "madera", "comercio") else "corrediza"
            fits = [i for i, q in enumerate(row) if fit(tile, q[1] - q[0] if 0 < i < len(row) - 1 else min(q[1] - q[0], 2 * min(q[2] - q[0], q[1] - q[2]) + 0.05))]
            if not fits:
                continue
            groups = [(fits[0], fits[-1])] if c.run else [(i, i) for i in (fits if len(fits) < 4 else fits[::2])]
            for i0, i1 in groups:
                rand = 0.22 if c.kind == "deco" else 0.06           # beside the fins
                s0, s1 = max(row[i0][0], rand) + 0.02, min(row[i1][1], e.L - rand) - 0.02
                if i0 == i1:
                    w = min(s1 - s0, 1.9)
                    s0, s1 = max(s0, row[i0][2] - w / 2), min(s1, row[i0][2] + w / 2)
                d = c.deep
                while d >= 0.42 and not P.free(c.b, e, s0, s1, d, 0.35):
                    d -= 0.1
                if d < 0.42 or s1 - s0 < 1.0:
                    continue
                P.take(c.b, e, s0, s1, d)
                hang.append((e, s0, s1, Y[j], d, j == N - 1 and c.kind in ("criollo", "madera") and rng.random() < 0.3 and c.roof not in ("dos_aguas", "cuatro_aguas", "teja", "alero") and c.storeys[j] > 2.85))
                c.balcony = "corrido" if c.run else "suelto"
                shades.setdefault((j - 1, F), []).append((s0, s1, 0.66))
                for i in range(i0, i1 + 1):
                    w = row[i][1] - row[i][0]
                    if i in fits and (c.kind in ("criollo", "apartamentos", "torre") or i == (i0 + i1) // 2):
                        q = fit(tile, min(w, 2 * min(row[i][2] - row[i][0], row[i][1] - row[i][2]) + 0.05))
                        if q:
                            row[i][3], row[i][4] = q, tile
        if (shop and c.kind != "criollo" or c.kind == "apartamentos" and rng.random() < 0.5) and tall and rows.get((0, F)):
            for k in [F] + [k for k in range(n) if k != F and role[k] == "calle" and c.kind == "comercio" and c.sides[k].L > 2]:
                e = E[0][k]
                lip = Y[1] - 0.16 if not any(h[0].k == k and h[3] == Y[1] for h in hang) else Y[1] - 0.34
                kind = _pick(rng, dict(awning=5, canopy=3 if c.kind != "deco" else 7, none=1.5))
                d = 0.9
                while d >= 0.5 and not P.free(c.b, e, 0.05, e.L - 0.05, d, 0.3):
                    d -= 0.1
                if kind == "none" or d < 0.5 or lip < PLATE + 2.42 or c.name:
                    continue
                P.take(c.b, e, 0.05, e.L - 0.05, d)
                hang.append((e, 0.05, e.L - 0.05, lip, d, kind))
                shades.setdefault((0, k), []).append((0.0, e.L, 0.62))
    # ---- the walls
    top_roof = H
    for k in range(n):
        j = 0
        while j < N:
            e = E[j][k]
            y0, y1 = (0.0 if j == 0 else Y[j]), Y[j + 1]
            row = rows[j, k]
            same = j + 1
            if row is None or all(t[4] is None for t in row):   # blind: one quad over all storeys that stand on one line
                while same < N and E[same][k].a == e.a and E[same][k].b == e.b and (rows[same, k] is None or all(t[4] is None for t in rows[same, k])):
                    same += 1
                O.plain(c, e, y0, Y[same], plain, 0.62 if role[k] in ("ciega", "party") else 1.0)
            else:
                base = Y[j] + lift[j]
                kv = O.storey(c, e, y0, y1, base, row, plain, shades.get((j, k), ()))
                if role[k] == "calle" or k == F:
                    for t in row:
                        if t[4]:
                            O.relieve(c, e, t, base, kv, j == 0)
                            if t[4] in LEAF and j == 0 and k == F:
                                x0, yy, x1 = LEAF[t[4]]
                                w, h = (x1 - x0) / 256 * BAY * t[3], (1 - yy / 256) * STOREY * kv
                                x, z = e.xz(t[2])
                                if t[4] == c.door or shop:
                                    c.doors.append(dict(b=c.b, name=c.name, at=[round(x, 3), round(base, 3), round(z, 3)], out=[round(e.n[0], 4), round(e.n[1], 4)],
                                                        w=round(w, 3), h=round(h, 3), kind=t[4], step=round(lift[0], 3), s=t[2], main=t[4] == c.door))
            j = same
        # what the hero meets: one quad a wall and line, up to the roof
        j = 0
        while j < N:
            e, same = E[j][k], j + 1
            while same < N and E[same][k].a == e.a and E[same][k].b == e.b:
                same += 1
            M.quad("far", (e.at(0, Y[same]), e.at(e.L, Y[same]), e.at(e.L, 0.0 if j == 0 else Y[j]), e.at(0, 0.0 if j == 0 else Y[j])), (), (e.n[0], 0.0, e.n[1]), plain, solid=True, draw=False)
            j = same
    c.doors.sort(key=lambda d: not d["main"])
    # ---- what stands back
    if c.porch:
        porche(c, O, E, Y, lift[0], plain)
    if c.terrace:
        a, b = p[F], p[(F + 1) % n]
        qa, qb = plans[-1][F], plans[-1][(F + 1) % n]
        y = Y[N - 1]
        M.quad("far", tuple((x, y, z) for x, z in (a, b, qb, qa)), tuple((x / BAY, z / STOREY) for x, z in (a, b, qb, qa)), (0.0, 1.0, 0.0), "azotea", c.roof_paint, solid=True)
        for u, v in ((a, b), (b, qb), (qa, a)):
            g = Lado(u, v)
            if u is a and c.rail != "bloque":
                O.rail(c, g, 0.0, g.L, y, 0.95, -0.03, c.rail)
            else:
                M.box(c.b, "rail", g, 0.0, g.L, y, y + 0.92, -0.10, 0.0, "liso", c.wall, c.acc, "FKTB" if u is a else "FKTBLR", part="far")
    # ---- the roof
    O.top = H
    q = p if c.porch and N == 1 else plans[-1]                  # over the porch too
    if c.roof == "catedral":
        catedral(c, O, H)
    else:
        if c.roof in ("cupula", "kiosco"):
            c.roof, keep = ("balaustrada", "cupula") if c.roof == "cupula" else ("alero", "kiosco")
        else:
            keep = ""
        O.roof(c, q, H, role)
        if keep == "cupula":
            cupula(c, O, q, H)
        elif c.roof in ("parapeto", "cornisa", "escalonado", "curvo", "balaustrada", "alero"):
            O.on_roof(c, q, O.top)
    # ---- on the front
    if f is not None:
        frente(c, O, E, Y, rows, hang, step, shop)
    elif c.name:                                                # no front anyone gets to: its name where most room is before it
        board(c, O, E, Y, hang, False, (), max(range(n), key=lambda k: min(c.sides[k].clear, 3.0) * min(c.sides[k].L, 3.0)))


def porche(c, O, E, Y, step, plain):
    """The porch: the ground floor's front stands back under the house, posts and a rail on the street's line."""
    M, F, n = O.M, c.front, len(c.poly)
    a, b = c.poly[F], c.poly[(F + 1) % n]
    e, w = Lado(a, b, F), E[0][F]
    top = PLATE + step
    qa, qb = w.a, w.b
    # floor: a slab a step high, its riser on the street's line
    M.quad("far", tuple((x, top, z) for x, z in (a, b, qb, qa)), tuple((x / BAY, z / STOREY) for x, z in (a, b, qb, qa)), (0.0, 1.0, 0.0), "losa" if c.kind in ("criollo", "casa") and c.rng.random() < 0.7 else "moldura", 0, c.acc, solid=True, dim=0.80)
    for u, v in ((a, b), (b, qb), (qa, a)):
        g = Lado(u, v)
        M.quad("far", (g.at(0, top), g.at(g.L, top), g.at(g.L, 0.0), g.at(0, 0.0)), ((0, 0), (-g.L / BAY, 0), (-g.L / BAY, 0.06), (0, 0.06)), (g.n[0], 0.0, g.n[1]), "moldura", solid=True)
    y1 = Y[1]
    beam = min(max(0.30, y1 - top - (3.05 if c.kind == "criollo" else 2.80)), y1 - top - 2.2)
    M.quad("far", tuple((x, y1 - 0.03, z) for x, z in (a, b, qb, qa)), tuple((x / BAY, z / STOREY) for x, z in (a, b, qb, qa)), (0.0, -1.0, 0.0), "moldura", dim=0.55)
    box = [a, b, qb, qa]
    inn = offset(box, [-0.12, -0.12, 0.0, -0.12]) or box
    for i in (0, 1, 3):
        u, v, iu, iv = box[i], box[(i + 1) % 4], inn[i], inn[(i + 1) % 4]
        g, h = Lado(u, v), Lado(iu, iv)
        for g_, sg in ((g, 1.0), (h, -1.0)):
            M.quad("far", (g_.at(0, y1), g_.at(g_.L, y1), g_.at(g_.L, y1 - beam), g_.at(0, y1 - beam)), ((0, -y1 / STOREY), (-g_.L / BAY, -y1 / STOREY), (-g_.L / BAY, -(y1 - beam) / STOREY), (0, -(y1 - beam) / STOREY)),
                   (g.n[0] * sg, 0.0, g.n[1] * sg), "moldura" if c.kind == "madera" else plain, c.wall, c.acc)
        M.quad("far", tuple((x, y1 - beam, z) for x, z in (iu, iv, v, u)), ((0, 0), (1, 0), (1, 0.05), (0, 0.05)), (0.0, -1.0, 0.0), "moldura", dim=0.6)
    # posts, and a gap before the door
    door = c.doors[0]["s"] if c.doors else e.L / 2
    door = min(max(door, 0.75), e.L - 0.75)
    r = 0.055 if c.kind == "madera" else 0.09
    at = [r + 0.02, e.L - r - 0.02]
    for s in (door - 0.62, door + 0.62):
        if min(abs(s - q) for q in at) > 0.55:
            at.append(s)
    at.sort()
    for lo, hi in zip(at, at[1:]):
        if hi - lo > 2.6:
            at.append((lo + hi) / 2)
    at.sort()
    for s in at:
        M.box(c.b, "post", e, s - r, s + r, top, y1 - beam, -2 * r - 0.01, -0.01, "moldura", 0, 0, "FKLR", solid=True, part="far")
    layer = c.rail
    for lo, hi in zip(at, at[1:]):
        if lo < door < hi:
            continue
        O.rail(c, e, lo + r, hi - r, top, 0.80, -r - 0.01, layer, solid=True)
    for u, v in ((b, qb), (qa, a)):
        g = Lado(u, v)
        if g.L > 0.5:
            O.rail(c, g, 2 * r + 0.01 if u is b else 0.0, g.L - (0.0 if u is b else 2 * r + 0.01), top, 0.80, -0.05, layer, solid=True)


def frente(c, O, E, Y, rows, hang, step, shop):
    """What a front carries: cornice, bands, pilasters, base, balconies, awnings, brows, name, step, pipe."""
    M, P, rng = O.M, O.P, c.rng
    F, n, N, H = c.front, len(c.poly), c.floors, Y[-1]
    f = E[0][F]
    line = Lado(c.poly[F], c.poly[(F + 1) % n], F)              # the footprint's own line
    streets = [k for k in range(n) if c.role[k] == "calle"]
    flat = c.roof in ("parapeto", "cornisa", "escalonado", "curvo", "balaustrada")
    for h in hang:
        e, s0, s1, y, d, kind = h
        if kind in ("awning", "canopy"):
            here = edges(rows.get((0, e.k)))
            s0, s1 = apart(s0, here), apart(s1, here, -1.0)
        if kind == "awning":
            O.lean(c, e, s0, s1, y, y - min(0.42, y - PLATE - 2.30), d, "lona", "awning", valance=0.15)
        elif kind == "canopy":
            M.box(c.b, "canopy", e, s0, s1, apart(y - 0.16, heights(rows.get((0, e.k)), Y[0] + c.step, Y[1])), y, 0.0, d, "moldura", 0, 0, "FTBLR")
            M.box(c.b, "", e, s0, s1, y - 0.12, y - 0.04, d, d + 0.015, "pintura", 0, c.acc, "FTBLR")
        else:
            j = Y.index(y)
            O.balcony(c, e, s0, s1, y, d, kind, edges(rows.get((j, F))) + edges(rows.get((j - 1, F))),
                      heights(rows.get((j - 1, F)), Y[j - 1] + (c.step if j == 1 else 0.0), Y[j]))
    top = E[N - 1] if not c.porch or N > 1 else [Lado(c.poly[k], c.poly[(k + 1) % n], k) for k in range(n)]
    q = [e.a for e in top]
    if flat and c.kind != "nave" and c.roof != "parapeto" or c.kind in ("civico", "criollo") and flat:
        out = 0.20 if c.kind in ("civico", "criollo") else 0.10
        by, _ = O.overhang(c, q, [out if k in streets else 0.0 for k in range(n)], 0.1, 0.05, 0.04 if out > 0.1 else 0.02)
        by = even(c, q, by)
        if any(by):
            O.ring(c, q, by, H - 0.10, H + 0.06, "cornice", "moldura")
            if c.kind in ("civico", "criollo"):
                O.ring(c, q, [max(b * 0.5, 0.075) if b else 0.0 for b in by], H - 0.22, H - 0.10, "cornice", "moldura", faces="V")
    if N > 1 and c.kind in ("criollo", "civico", "deco", "comercio") and not c.porch:       # the line between the storeys
        for j in range(1, N):
            q = [e.a for e in E[j - 1]]
            band = even(c, q, [0.07 if k in streets else 0.0 for k in range(n)])
            for _ in range(n):                                  # none of it in a neighbour's wall, at the corners either
                o = offset(q, band)
                bad = [k for k in range(n) if o and band[k] and O.P.other(c.b, np.array([Lado(o[k], o[(k + 1) % n]).xz(v) for v in np.linspace(0, Lado(o[k], o[(k + 1) % n]).L, 24)]))]
                if not bad:
                    break
                for k in bad:
                    band[k] = 0.0
            up = 0.0 if c.terrace and j == N - 1 else 0.03      # before a terrace it ends at the floor
            O.ring(c, q, band, Y[j] - 0.12 + up, Y[j] + up, "cornice", "moldura" if c.kind != "deco" else "pintura", faces="SB")
    if c.kind in ("civico", "criollo") and f.L > 2.9 and not c.porch or c.kind == "deco" and f.L > 2.9:
        for s0, s1 in ((0.03, 0.23), (f.L - 0.23, f.L - 0.03)):
            if c.kind == "deco":
                M.box(c.b, "fin", f, s0 + 0.04, s1 - 0.04, PLATE + 0.45, Y[N - 1] if c.terrace else H, 0.0, 0.05, "pintura", 0, c.acc, "FTBLR")
            else:
                M.box(c.b, "pilaster", f, s0, s1, 0.0, Y[1] - 0.10 if N > 1 else H - 0.2, 0.0, 0.045, "moldura", 0, 0, "FTLR")
        if c.kind == "civico" and len(rows.get((0, F)) or ()) > 2:
            row = rows[0, F]
            for a, b in zip(row, row[1:]):
                M.box(c.b, "pilaster", f, a[1] - 0.10, a[1] + 0.10, 0.0, Y[1] - 0.10 if N > 1 else H - 0.2, 0.0, 0.045, "moldura", 0, 0, "FTLR")
    if c.kind == "deco":                                        # brows over the upper windows
        for j in range(1 if N > 1 else 0, N):
            e = top[F] if j == N - 1 else E[j][F]
            y = Y[j] + (1 - 52 / 256) * STOREY + (0.0 if j else c.step)
            if y + 0.08 < Y[j + 1] - 0.12 and not any(h[0] is E[j][F] for h in hang):
                M.box(c.b, "brow", e, 0.26, e.L - 0.26, y, y + 0.08, 0.0, 0.22 if j else 0.075, "moldura", 0, 0, "FTBLR")
    # the base, in the colour of the doors
    if c.kind in ("casa", "criollo", "comercio", "apartamentos") and rng.random() < 0.55 and rows.get((0, F)):
        s = 0.0
        for t in rows[0, F] + [[f.L, f.L, f.L, 1.0, "puerta"]]:
            tall = t[4] in LEAF or t[4] in ("vitrina", "cortina", "garaje", "celosia")
            if not tall:
                continue
            x0, _, x1, _ = WINDOW[t[4]]
            a, b = t[2] - (x1 / 256 - 0.5) * BAY * t[3], t[2] + (0.5 - x0 / 256) * BAY * t[3]
            a = min(a, f.L)
            if a - s > 0.15:
                M.box(c.b, "frame", f, s, a, 0.0 if not c.porch else PLATE + c.step, PLATE + 0.46, 0.0, 0.025, "pintura", 0, c.acc, "FTLR")
            s = b
    # its name, or its trade
    board(c, O, E, Y, hang, shop, rows.get((0, F)))
    # the step at the door
    if c.doors and step > 0.05:
        d = c.doors[0]
        s, w = d["s"], d["w"] / 2 + 0.20
        s0, s1 = max(s - w, 0.0), min(s + w, f.L)
        cut, deep = next(((u, v) for v in (0.30, 0.24, 0.18, 0.14) for u in (0.0, 0.18) if P.free(c.b, f, s0 + u + 0.05, s1 - u - 0.05, v, 0.0)), (0.18, 0.14))
        s0, s1 = s0 + cut, s1 - cut
        M.box(c.b, "step", f, s0, s1, 0.0, PLATE + step, 0.0, deep, "moldura", 0, 0, "FTLR", solid=True)
        P.take(c.b, f, s0, s1, deep)
    # rain pipe, meter, compressor
    if c.kind in ("casa", "comercio", "apartamentos", "nave", "criollo") and rng.random() < 0.35 and f.L > 1.6 and not c.porch and not c.terrace:
        s = [0.05, f.L - 0.11]
        s = s if rng.random() < 0.5 else s[::-1]
        across = [(h[1], h[2]) for h in hang if h[0].k == F]
        for j in range(N):
            for s0, s1, mid, q, tile in rows.get((j, F)) or ():
                across += [(max(mid + (0.5 - r[0][2] / 256) * BAY * q, s0), min(mid + (0.5 - r[0][0] / 256) * BAY * q, s1)) for r in SALE.get(tile, ())]
        s = next((v for v in s if not any(a < v + 0.11 and b > v - 0.05 for a, b in across)), None)
        if s is not None:
            M.box(c.b, "pipe", f, s, s + 0.06, 0.0, H - 0.24, 0.0, 0.045, "moldura", 0, 0, "FTLR")
    if c.kind in ("casa", "comercio", "apartamentos", "torre"):
        for j in range(1, N):
            for t in rows.get((j, F)) or ():
                if t[4] in ("persiana", "corrida") and rng.random() < 0.22 and Y[j] + 0.20 > PLATE + 2.2:
                    e = E[j][F]
                    s0, s1 = t[2] - 0.30, t[2] + 0.30
                    if s0 > 0.05 and s1 < e.L - 0.05 and P.free(c.b, e, s0, s1, 0.30, 0.2) and not any(h[0] is e and s0 < h[2] and s1 > h[1] for h in hang):
                        M.box(c.b, "ac", e, s0, s1, Y[j] + 0.24, Y[j] + 0.64, 0.0, 0.28, "moldura", 0, 0, "FTBLR")
                        P.take(c.b, e, s0, s1, 0.28)


def board(c, O, E, Y, hang, shop, rows0=(), F=None):
    """The name on the wall (every building the map names), or the trade of a shop the map does not name."""
    M, rng, F, N = O.M, c.rng, c.front if F is None else F, c.floors
    e = E[0][F] if not c.porch else Lado(c.poly[F], c.poly[(F + 1) % len(c.poly)], F)
    low = lintel(c, Y, rows0)
    over = [h for h in hang if h[0].k == F and h[3] <= Y[1] + 1e-6 and h[5] not in ("awning", "canopy")]
    high = Y[1] - (0.32 if over else 0.12)
    if c.name:
        n = len(c.name)
        w = min(e.L - (0.24 if e.L > 1.2 else 0.02), 0.115 * n + 0.34)
        hh = min(0.40, max(0.24, (w - 0.2) / n * 2.1))
        if high - low > 0.26:
            hh = min(hh, high - low - 0.02)
        y = (low + high) / 2 if high - low > hh + 0.01 else Y[1] - 0.12 - hh / 2 if not over else Y[1] + 1.25
        if c.kind == "civico" and N == 1:
            y = low + 0.45
        y = apart(y, heights(rows0, Y[0] + c.step, Y[1]), 1.0, (-hh / 2, hh / 2))
        w = 2 * apart(w / 2, [abs(v - e.L / 2) for v in edges(rows0)], -1.0)
        M.box(c.b, "sign", e, e.L / 2 - w / 2, e.L / 2 + w / 2, y - hh / 2, y + hh / 2, 0.0, 0.09, "pintura", 0, c.acc, "FTBLR")
        x, z = e.xz(e.L / 2, 0.105)
        pale = [k for k in PALE if P[k] == c.acc]
        c.signs.append(dict(b=c.b, text=c.name, at=[round(x, 3), round(y, 3), round(z, 3)], out=[round(e.n[0], 4), round(e.n[1], 4)], w=round(w - (0.14 if w > 1.0 else 0.03), 3), h=round(hh - 0.08, 3), ink="dark" if pale else "pale"))
    elif shop and c.kind in ("comercio", "deco") and rng.random() < 0.62 and high - low > 0.20 and not any(h[0].k == F and h[5] in ("awning", "canopy") and h[3] < high for h in hang):
        k = rng.randrange(len(ROTULOS))
        px = len(ROTULOS[k].replace("'", "")) * 18 + 22
        scale = min(1.25, (high - low - 0.02) / (30 / 256 * STOREY), (e.L - 0.2) / (px / 256 * BAY))
        w, hh = px / 256 * BAY * scale, 30 / 256 * STOREY * scale
        y, s = apart((low + high) / 2, heights(rows0, Y[0] + c.step, Y[1]), 1.0, (-hh / 2, hh / 2)), e.L / 2
        M.box(c.b, "sign", e, s - w / 2, s + w / 2, y - hh / 2, y + hh / 2, 0.0, 0.08, "pintura", 0, c.acc, "TBLR")
        u = px / 512
        M.quad("near", (e.at(s - w / 2, y + hh / 2, 0.08), e.at(s + w / 2, y + hh / 2, 0.08), e.at(s + w / 2, y - hh / 2, 0.08), e.at(s - w / 2, y - hh / 2, 0.08)),
               ((0.5 + u, (k * 32 + 1) / 256), (0.5 - u, (k * 32 + 1) / 256), (0.5 - u, (k * 32 + 31) / 256), (0.5 + u, (k * 32 + 31) / 256)), (e.n[0], 0.0, e.n[1]), "rotulos", 0, c.acc)


def catedral(c, O, H):
    """The nave's gable roof, a pediment and two towers on the front (towers: a visitor's account; their form is judgement)."""
    M, F, p, n = O.M, c.front, c.poly, len(c.poly)
    e = c.sides[F]
    O.sheet(p, H, "azotea", c.roof_paint, solid=True)
    O.high.append((p, H))
    inn = offset(p, [-0.12] * n)
    if inn:
        for k in range(n):
            m = (k + 1) % n
            g = Lado(inn[k], inn[m])
            O.plain(c, Lado(p[k], p[m]), H, H + 0.5, "liso")
            M.quad("far", (g.at(0, H + 0.5), g.at(g.L, H + 0.5), g.at(g.L, H), g.at(0, H)), ((0, 0), (1, 0), (1, 0.2), (0, 0.2)), (-g.n[0], 0.0, -g.n[1]), "liso", c.wall, c.acc, dim=0.92)
            M.quad("far", tuple((x, H + 0.5, z) for x, z in (p[k], p[m], inn[m], inn[k])), tuple((x / BAY, z / STOREY) for x, z in (p[k], p[m], inn[m], inn[k])), (0.0, 1.0, 0.0), "moldura")
    W, t = e.L, 1.55
    top = H + 0.5
    # the nave: two slopes of clay tiles behind the pediment
    depth = max(-((q[0] - e.a[0]) * e.n[0] + (q[1] - e.a[1]) * e.n[1]) for q in p) - 0.5
    y0, rise = H + 0.02, 1.25
    s0, s1, m = t + 0.05, W - t - 0.05, W / 2
    a, d0 = e.at, -0.30
    for u0, u1, sg in ((s0, m, -1.0), (s1, m, 1.0)):
        w = math.hypot(u1 - u0, rise)
        nn = (e.t[0] * sg * rise / w, abs(u1 - u0) / w, e.t[1] * sg * rise / w)
        M.quad("far", (a(u0, y0 + 0.35, d0), a(u1, y0 + 0.35 + rise, d0), a(u1, y0 + 0.35 + rise, -depth), a(u0, y0 + 0.35, -depth)),
               ((0, w / STOREY), (0, 0), (depth / BAY, 0), (depth / BAY, w / STOREY)), nn, "azotea", P["r_blanco"], solid=True)
        M.quad("far", (a(u0, y0 + 0.35, d0), a(u0, y0 + 0.35, -depth), a(u0, H, -depth), a(u0, H, d0)), ((0, 0), (3, 0), (3, 0.14), (0, 0.14)), (e.t[0] * sg, 0.0, e.t[1] * sg), "liso", c.wall, c.acc)
    for d, sg in ((-depth, -1.0),):
        M.tri("far", (a(s0, y0 + 0.35, d), a(s1, y0 + 0.35, d), a(m, y0 + 0.35 + rise, d)), ((0, 0), (1, 0), (0.5, 0.5)), (e.n[0] * sg, 0.0, e.n[1] * sg), "liso", c.wall, c.acc)
    # the pediment between the towers
    for d, sg in ((0.0, 1.0), (-0.30, -1.0)):
        M.tri("far", (a(s0, top, d), a(s1, top, d), a(m, top + 1.45, d)), ((-s0 / BAY, 0), (-s1 / BAY, 0), (-m / BAY, -1.45 / STOREY)), (e.n[0] * sg, 0.0, e.n[1] * sg), "liso", c.wall, c.acc)
    for u0, sg in ((s0, -1.0), (s1, 1.0)):
        w = math.hypot(m - s0, 1.45)
        nn = (e.t[0] * sg * 1.45 / w, (m - s0) / w, e.t[1] * sg * 1.45 / w)
        M.quad("far", (a(u0, top, -0.30), a(m, top + 1.45, -0.30), a(m, top + 1.45, 0.06), a(u0, top, 0.06)), ((0, 0), (1, 0), (1, 0.14), (0, 0.14)), nn, "moldura")
        drop = 0.07 * w / (m - s0)
        M.quad("far", (a(u0, top, 0.06), a(m, top + 1.45, 0.06), a(m, top + 1.45 - drop, 0.06), a(u0, top - drop, 0.06)), ((0, 0), (1, 0), (1, 0.03), (0, 0.03)), (e.n[0], 0.0, e.n[1]), "moldura")
        M.quad("far", (a(u0, top - drop, 0.0), a(m, top + 1.45 - drop, 0.0), a(m, top + 1.45 - drop, 0.06), a(u0, top - drop, 0.06)), ((0, 0), (1, 0), (1, 0.03), (0, 0.03)), tuple(-v for v in nn), "moldura", dim=0.62)
        M.quad("far", (a(u0, top, 0.0), a(u0, top, 0.06), a(u0, top - drop, 0.06), a(u0, top - drop, 0.0)), ((0, 0), (0.03, 0), (0.03, 0.03), (0, 0.03)), (e.t[0] * sg, 0.0, e.t[1] * sg), "moldura")
    M.note(c.b, "pediment", (e.xz(s0, -0.30), e.xz(s1, -0.30), e.xz(s1, 0.06), e.xz(s0, 0.06)), top - drop, top + 1.45, False)
    # the towers: a belfry storey, a cornice, an eight-sided cap
    for u in (0.0, W - t):
        y1 = top + 2.5
        g = [Lado(e.xz(u, 0.0), e.xz(u + t, 0.0)), Lado(e.xz(u + t, 0.0), e.xz(u + t, -t)), Lado(e.xz(u + t, -t), e.xz(u, -t)), Lado(e.xz(u, -t), e.xz(u, 0.0))]
        for s in g:
            O.storey(c, s, H + 0.001 if s is not g[0] else top, y1, y1 - 2.62, [[0.0, s.L, s.L / 2, 0.86, "arco"]], "liso")
        sq = [s.a for s in g]
        O.ring(c, sq, [0.12] * 4, y1 - 0.10, y1 + 0.08, "cornice", "moldura", part="far")
        O.sheet(sq, y1 + 0.08, "moldura", 0)
        x, z = e.xz(u + t / 2, -t / 2)
        R, k8 = 0.66, 8
        ring = [(x + R * math.cos(k * math.pi / 4 + 0.39), z + R * math.sin(k * math.pi / 4 + 0.39)) for k in range(k8)]
        prev = [(r, y1 + 0.08) for r in ring]
        for lift_, shrink in ((0.45, 0.97), (0.85, 0.72), (1.10, 0.30), (1.45, 0.05)):
            cur = [((x + (r[0] - x) * shrink, z + (r[1] - z) * shrink), y1 + 0.08 + lift_) for r in ring]
            for k in range(k8):
                (a0, h0), (a1, _), (b1, h1), (b0, _) = prev[k], prev[(k + 1) % k8], cur[(k + 1) % k8], cur[k]
                v = np.cross(np.array((a1[0] - a0[0], 0, a1[1] - a0[1])), np.array((b0[0] - a0[0], h1 - h0, b0[1] - a0[1])))
                v /= np.linalg.norm(v)
                v = v if v[0] * (a0[0] - x) + v[2] * (a0[1] - z) > 0 else -v
                M.quad("far", ((b0[0], h1, b0[1]), (b1[0], h1, b1[1]), (a1[0], h0, a1[1]), (a0[0], h0, a0[1])), ((k / 8, 0), ((k + 1) / 8, 0), ((k + 1) / 8, 0.2), (k / 8, 0.2)), tuple(v), "moldura" if shrink < 0.9 else "liso", c.wall, c.acc)
            prev = cur
        O.high.append((sq, y1))
    O.top = H


def cupula(c, O, p, y):
    """A dome on the roof, behind the front (the Yagüez has one: written sources; its size is judgement)."""
    M = O.M
    x, z = sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)
    e = c.sides[c.front]
    dist = (e.a[0] - x) * e.n[0] + (e.a[1] - z) * e.n[1]
    x, z = x + e.n[0] * dist * 0.35, z + e.n[1] * dist * 0.35
    R, k8 = min(1.7, 0.34 * e.L), 12
    prev, py = [(x + R * math.cos(k * 2 * math.pi / k8), z + R * math.sin(k * 2 * math.pi / k8)) for k in range(k8)], y
    for i, (h, r) in enumerate([(0.7, 1.0)] + [(0.7 + 0.92 * R * math.sin(a), math.cos(a)) for a in (0.35, 0.7, 1.05, 1.38)] + [(0.7 + 0.94 * R, 0.02)]):
        cur = [(x + R * r * math.cos(k * 2 * math.pi / k8), z + R * r * math.sin(k * 2 * math.pi / k8)) for k in range(k8)]
        for k in range(k8):
            a0, a1, b1, b0 = prev[k], prev[(k + 1) % k8], cur[(k + 1) % k8], cur[k]
            v = np.cross(np.array((a1[0] - a0[0], 0, a1[1] - a0[1])), np.array((b0[0] - a0[0], y + h - py, b0[1] - a0[1])))
            v /= max(np.linalg.norm(v), 1e-9)
            v = v if v[0] * (a0[0] - x) + v[2] * (a0[1] - z) > 0 else -v
            M.quad("far", ((b0[0], y + h, b0[1]), (b1[0], y + h, b1[1]), (a1[0], py, a1[1]), (a0[0], py, a0[1])), ((k / 12, 0), ((k + 1) / 12, 0), ((k + 1) / 12, 0.25), (k / 12, 0.25)), tuple(v),
                   "liso" if i == 0 else "moldura", c.wall, c.acc)
        prev, py = cur, y + h


# ------------------------------------------------------------------------------------------------ what grows, what stands outside
GROW = (                                  # the island's own plants (island_plants.py) by the room there is: least and largest size, how often
    (("mango", 0.30, 0.50, 3.0), ("flamboyan", 0.28, 0.44, 2.2), ("palma", 0.36, 0.55, 1.8), ("arbol", 0.28, 0.42, 1.2), ("palma_real", 0.42, 0.56, 1.4)),
    (("arbolito", 0.42, 0.75, 2.0), ("platano", 0.75, 1.10, 2.0), ("palma", 0.28, 0.36, 1.0)),
    (("amapola", 0.60, 1.00, 3.0), ("arbusto", 0.60, 1.00, 1.6), ("helecho", 0.70, 1.00, 1.0)))
MOST = (150, 110, 170)                    # Sigma's tile had 240 trees and 160 lamps a city, of 2 m and 1.5 m
LAMPS = 170


class Fuera:
    """The open ground in the ground picture's cells: metres to walls, streets, what sticks out, the plate's rim, doors."""

    def __init__(self, P_, plate, city, casas):
        from scipy import ndimage
        from scipy.spatial import cKDTree
        self.x0, self.z0, x1, z1 = plate["box"]
        self.nx, self.nz = int(math.ceil((x1 - self.x0) / GROUND_M)), int(math.ceil((z1 - self.z0) / GROUND_M))
        self.X, self.Z = np.meshgrid(self.x0 + (np.arange(self.nx) + 0.5) * GROUND_M, self.z0 + (np.arange(self.nz) + 0.5) * GROUND_M)
        self.q = P_.cell(self.X, self.Z)
        self.street = P_.to_street(self.x0, self.z0, self.nx, self.nz, GROUND_M)
        self.house = P_.to_house[self.q]
        self.out = ndimage.distance_transform_edt(P_.occ == 0).astype(np.float32)[self.q] * PX
        self.rim = (ndimage.distance_transform_edt(plate["inside"](self.X, self.Z)) * GROUND_M).astype(np.float32)
        self.plaza = np.full(self.X.shape, -9.0, np.float32)          # metres inside a plaza
        for a, b, c, d in city["plazas_local"]:
            self.plaza = np.maximum(self.plaza, np.minimum(np.minimum(self.X - a, c - self.X), np.minimum(self.Z - b, d - self.Z)))
        doors = [(d["at"][0] + d["out"][0] * 0.6, d["at"][2] + d["out"][1] * 0.6) for c in casas for d in c.doors] or [(1e6, 1e6)]
        self.door = cKDTree(np.array(doors)).query(np.stack([self.X.ravel(), self.Z.ravel()], 1), distance_upper_bound=3.0)[0].reshape(self.X.shape)
        self.door = np.minimum(self.door, 3.0).astype(np.float32)
        self.room = np.minimum(np.minimum(self.house + 0.30, self.out + 0.25), self.rim + 0.6)      # how wide a crown has room

    def at(self, x, z):
        return int(np.clip((z - self.z0) / GROUND_M, 0, self.nz - 1)), int(np.clip((x - self.x0) / GROUND_M, 0, self.nx - 1))

    def taken(self, x, z, r, share=0.8):
        """Something r metres wide stands here now: the next crowns keep off most of it."""
        w = int((r + 4.0) / GROUND_M)
        j, i = self.at(x, z)
        k = np.s_[max(j - w, 0):j + w + 1, max(i - w, 0):i + w + 1]
        np.minimum(self.room[k], np.hypot(self.X[k] - x, self.Z[k] - z) - share * r, out=self.room[k])


def verde(F, city, photo, radius, tile) -> list:
    """The city's trees and bushes, [kind, x, z, turn, size]: round the plaza, and in the yards the photo shows green, as large as
    there is room for; clear of walls, streets, doors and whatever sticks out."""
    rng = np.random.default_rng(zlib.crc32(tile.encode()) + 914)
    got = []

    def plant(kind, x, z, size):
        got.append([kind, round(float(x), 2), round(float(z), 2), round(float(rng.random() * 2 * math.pi), 2), round(float(size), 3)])
        F.taken(x, z, radius[kind] * size)
    for a, b, c, d in city["plazas_local"]:
        n = max(2, int((c - a - 2.4) / 3.6) + 1)
        look = city.get("plaza_open", 0)                          # towards which end the view stays open: 1 the east, -1 the west
        for k, x in enumerate(np.linspace(a + 1.3, c - 1.3, n)):
            for z in (b + 1.2, d - 1.2):
                q = F.at(x, z)
                kind, size = ("palma_real", 0.50) if k in (0, n - 1) or look * (x - (a + c) / 2) > -1.0 and look else ("flamboyan", 0.30) if (k + (z > (b + d) / 2)) % 2 else ("arbol", 0.33)
                if F.room[q] > 1.3 and F.house[q] > 1.2 and F.street[q] > 0.4 and F.door[q] > 1.2:
                    plant(kind, x, z, min(size, float(F.room[q]) / radius[kind]))
    green = photo["green"](F.X, F.Z)
    for group, most, least in zip(GROW, MOST, (0.20, 0.12, 0.10)):
        small = min(lo * radius[k] for k, lo, _, _ in group)
        ok = (F.room >= small) & (F.house >= 0.5) & (F.street >= 0.5) & (F.out >= 0.4) & (F.rim >= 0.8) & (F.door >= 1.1) & (F.plaza < -0.3) & (green > least)
        j, i = np.nonzero(ok)
        first = np.argsort(-rng.random(len(j)) ** (1 / (green[j, i] ** 2 + 0.01)))
        n = 0
        for k in first[:12000]:
            q = j[k], i[k]
            room = float(F.room[q])
            fits = [g for g in group if g[1] * radius[g[0]] <= room]
            if not fits:
                continue
            w = np.array([g[3] for g in fits])
            kind, lo, hi, _ = fits[int(np.searchsorted(np.cumsum(w), rng.random() * w.sum()))]
            plant(kind, F.X[q], F.Z[q], max(lo, min(hi, room / radius[kind]) * (0.85 + 0.15 * rng.random())))
            n += 1
            if n >= most:
                break
    return got


def torno(M, x, z, y, profile, layer, wall=0, acc=0, sides=8, part="far", turn=0.0):
    """A turned piece: (height, radius) from the foot up."""
    for (h0, r0), (h1, r1) in zip(profile, profile[1:]):
        for k in range(sides):
            a, b = turn + k * 2 * math.pi / sides, turn + (k + 1) * 2 * math.pi / sides
            u, v = (math.cos(a), math.sin(a)), (math.cos(b), math.sin(b))
            m, f = (math.cos((a + b) / 2), math.sin((a + b) / 2)), math.hypot(h1 - h0, r1 - r0)
            n = (m[0] * (h1 - h0) / f, (r0 - r1) / f, m[1] * (h1 - h0) / f)
            M.quad(part, tuple((x + r * e[0], y + h, z + r * e[1]) for h, r, e in ((h1, r1, u), (h1, r1, v), (h0, r0, v), (h0, r0, u))),
                   ((k / sides, -h1 / STOREY), ((k + 1) / sides, -h1 / STOREY), ((k + 1) / sides, -h0 / STOREY), (k / sides, -h0 / STOREY)), n, layer, wall, acc)


def _square(x, z, w, n=(0.0, 1.0)):
    """The front side of a square post w wide with its middle at (x, z), facing n."""
    t = (-n[1], n[0])
    return Lado((x + n[0] * w / 2 - t[0] * w / 2, z + n[1] * w / 2 - t[1] * w / 2), (x + n[0] * w / 2 + t[0] * w / 2, z + n[1] * w / 2 + t[1] * w / 2))


def faroles(M, F, P_, city, tile) -> int:
    """Street lamps at the kerb, by turns on either side: lanterns in the old centre, tall ones over the street elsewhere."""
    rng = random.Random(f"{tile}/faroles")
    cx, cz = city["centre_local"]
    got = []

    def lamp(x, z, n):
        q = F.at(x, z)
        if not (0.12 <= F.street[q] <= 0.75 and F.house[q] >= 0.6 and F.out[q] >= 0.3 and F.rim[q] >= 0.7 and F.door[q] >= 0.95 and F.room[q] >= 0.35):
            return False
        if any(math.hypot(x - a, z - b) < 8.5 for a, b in got):
            return False
        old = math.hypot(x - cx, z - cz) < city["reach"][1]
        w = 0.085
        e = _square(x, z, w, n)
        tall = 2.75 if old else 4.4
        M.box(0, None, _square(x, z, 0.20 if old else 0.16, n), 0.0, 0.20 if old else 0.16, 0.0, 0.42 if old else 0.12, -(0.20 if old else 0.16), 0.0, "liso", P["p_botella"] if old else P["gris"], 0, "FKTLR", solid=True)
        M.box(0, None, e, 0.0, w, 0.0, tall, -w, 0.0, "liso", P["p_botella"] if old else P["p_aluminio"], 0, "FKLR" if old else "FKTLR", solid=True)
        if old:
            torno(M, x, z, tall, ((0.0, 0.03), (0.0, 0.07), (0.03, 0.10), (0.36, 0.15)), "liso", P["p_crema"], 0, 6, "near")
            torno(M, x, z, tall + 0.36, ((0.0, 0.13), (0.0, 0.19), (0.13, 0.08), (0.24, 0.01)), "liso", P["p_botella"], 0, 6, "near")
        else:
            M.box(0, None, e, 0.02, w - 0.02, tall - 0.10, tall - 0.045, 0.0, 0.95, "liso", P["p_aluminio"], 0, "TBLR")
            M.box(0, None, e, -0.04, w + 0.04, tall - 0.13, tall - 0.02, 0.62, 1.02, "liso", P["p_crema"], 0, "FKTBLR")
        got.append((x, z))
        M.street.append({"kind": "lamp", "q": [[round(v, 3) for v in e.xz(*c)] for c in ((0, -w), (w, -w), (w, 0), (0, 0))], "y": [0.0, tall], "solid": True})
        F.taken(x, z, 0.3)
        return True
    for a, b, c, d in city["plazas_local"]:                      # round the plaza first
        for x in np.linspace(a + 3.1, c - 3.1, 4):
            for z, n in ((b + 0.55, (0.0, -1.0)), (d - 0.55, (0.0, 1.0))):
                q = F.at(x, z)
                if F.house[q] > 0.6 and F.room[q] > 0.3 and F.street[q] > 0.12:
                    street, F.street[q] = F.street[q], 0.3
                    lamp(x, z, n)
                    F.street[q] = street
    for kind, pts in sorted(P_.roads, key=lambda r: -CLASS.get(r[0], 2)):
        if CLASS.get(kind, 2) < 2:
            continue
        off = WIDTH.get(kind, 0.55) * S / 2 + 0.22
        go, side = 4.0 + 4.0 * rng.random(), rng.choice((-1, 1))
        for (ax, az), (bx, bz) in zip(pts, pts[1:]):
            ln = math.dist((ax, az), (bx, bz))
            while go < ln and len(got) < LAMPS:
                tx, tz = (bx - ax) / ln, (bz - az) / ln
                for sd in (side, -side):
                    if lamp(ax + tx * go - tz * sd * off, az + tz * go + tx * sd * off, (tz * sd, -tx * sd)):
                        side = -sd
                        break
                go += 12.0 if got else 3.0
            go -= ln
    return len(got)


def monumento(M, F, city) -> int:
    """In the middle of a plaza: steps, a pedestal and a standing figure on a globe (Mayaguez's has Columbus there since the 1890s;
    from general knowledge, no source page was read, and the shape is a plain one, no portrait)."""
    n = 0
    for a, b, c, d in city["plazas_local"]:
        x, z = (a + c) / 2, (b + d) / 2
        q = F.at(x, z)
        if F.house[q] < 2.6 or F.room[q] < 1.6:
            continue
        y = 0.0
        for w, h in ((2.7, PLATE + 0.16), (2.2, 0.16), (1.7, 0.16)):
            M.box(0, None, _square(x, z, w), 0.0, w, y, y + h, -w, 0.0, "moldura", 0, 0, "FKTLR", solid=True, part="far")
            y += h
        for w, h, face in ((1.05, 0.22, "FKTLR"), (0.86, 1.30, "FKLR"), (1.02, 0.14, "FKTBLR"), (0.60, 1.05, "FKLR"), (0.74, 0.12, "FKTBLR")):
            M.box(0, None, _square(x, z, w), 0.0, w, y, y + h, -w, 0.0, "moldura", 0, 0, face, solid=True, part="far")
            y += h
        bronze = P["p_botella"]
        torno(M, x, z, y, ((0.0, 0.10), (0.09, 0.23), (0.27, 0.29), (0.45, 0.23), (0.54, 0.10)), "liso", bronze, 0, 10)
        torno(M, x, z, y + 0.50, ((0.0, 0.08), (0.0, 0.19), (0.45, 0.17), (0.80, 0.14), (1.10, 0.21), (1.24, 0.17), (1.30, 0.06), (1.36, 0.07), (1.46, 0.10), (1.56, 0.08), (1.60, 0.01)), "liso", bronze, 0, 8)
        M.street.append({"kind": "monument", "q": [[round(x + u * 1.35, 3), round(z + v * 1.35, 3)] for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], "y": [0.0, round(y, 2)], "solid": True})
        M.street.append({"kind": "monument", "q": [[round(x + u * 0.29, 3), round(z + v * 0.29, 3)] for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], "y": [round(y, 2), round(y + 2.1, 2)], "solid": False})
        F.taken(x, z, 1.9, 1.0)
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ light
class Luz:
    """The sun's shadows and the open sky, from the heights of the roofs in 20 cm cells. The sun of the island stands still, so
    a place is in the shade when it lies under the height its shadow volume has there: one number a cell, for the ground,
    the walls and the roofs alike."""
    CELL, OUT = 0.2, 0.4

    def __init__(self, high, plano, sun=SUN):
        from PIL import Image, ImageDraw
        self.x0, self.z0 = plano.x0, plano.z0
        self.w, self.h = 2 * int(math.ceil(plano.w * PX / self.OUT)), 2 * int(math.ceil(plano.h * PX / self.OUT))
        im = Image.new("F", (self.w, self.h), 0.0)
        g = ImageDraw.Draw(im)
        for p, y in sorted(high, key=lambda q: q[1]):
            g.polygon([((x - self.x0) / self.CELL - 0.5, (z - self.z0) / self.CELL - 0.5) for x, z in p], fill=float(y), outline=float(y))
        self.y = np.asarray(im).astype(np.float32)
        self.sun = sun / np.linalg.norm(sun)

    def at(self, x, z):
        i = np.clip(((x - self.x0) / self.CELL).astype(np.int32), 0, self.w - 1)
        j = np.clip(((z - self.z0) / self.CELL).astype(np.int32), 0, self.h - 1)
        return self.y[j, i]

    def shadow(self) -> np.ndarray:
        """Up to which height the sun does not reach, by cell (under 0: it reaches the ground)."""
        sx, sy, sz = self.sun
        flat = math.hypot(sx, sz)
        dx, dz, up = sx / flat, sz / flat, sy / flat
        t = self.CELL / max(abs(dx), abs(dz))
        out = np.full((self.h, self.w), -1.0, np.float32)
        for k in range(1, int(self.y.max() / (up * t)) + 2):
            i, j = int(round(dx * t * k / self.CELL)), int(round(dz * t * k / self.CELL))
            to = np.s_[max(-j, 0):self.h - max(j, 0), max(-i, 0):self.w - max(i, 0)]
            of = np.s_[max(j, 0):self.h - max(-j, 0), max(i, 0):self.w - max(-i, 0)]
            np.maximum(out[to], self.y[of] - up * t * k, out=out[to])
        # its edge without the stairs of the cells; open ground and roofs apart
        from scipy.ndimage import gaussian_filter
        for on in (self.y < 0.5, self.y >= 0.5):
            w = gaussian_filter(on.astype(np.float32), 1.6)
            out = np.where(on, gaussian_filter(np.where(on, out, 0.0).astype(np.float32), 1.6) / np.maximum(w, 1e-3), out)
        return out

    def half(self, a) -> np.ndarray:
        """Four cells to one; where some of them are open ground only those count, so a roof does not leak onto its walls."""
        a, open_ = a.reshape(self.h // 2, 2, self.w // 2, 2), (self.y < 0.5).reshape(self.h // 2, 2, self.w // 2, 2)
        n = open_.sum((1, 3))
        return np.where(n > 0, (a * open_).sum((1, 3)) / np.maximum(n, 1), a.mean((1, 3)))

    def sky(self, x, y, z) -> np.ndarray:
        """0..1: how much of the open sky's light a level place at (x, y, z) gets (y under a roof: that roof's top)."""
        y = np.maximum(y, self.at(x, z) + 0.05).astype(np.float32)
        out = np.zeros(len(x), np.float32)
        for k in range(8):
            a = (k + 0.5) * math.pi / 4
            dx, dz = math.cos(a), math.sin(a)
            tan = np.zeros(len(x), np.float32)
            for d in (0.5, 1.0, 1.8, 3.0, 5.0, 8.0, 13.0):
                np.maximum(tan, (self.at(x + dx * d, z + dz * d) - y) / d, out=tan)
            out += 1 / (1 + tan * tan) / 8                       # the cosine-weighted sky over that elevation
        return out


# ------------------------------------------------------------------------------------------------ the files
def pack(M, origin_out: Path, tile: str) -> dict:
    """The parts cut to squares, deflated one after the other: the .bin and its index."""
    blob, parts, at = [], {}, 0
    count = {}
    for part in ("far", "near", "cut"):
        side = SIDE[part]
        Q, T = np.frombuffer(M.q[part], np.float64).reshape(-1, 28), np.frombuffer(M.t[part], np.float64).reshape(-1, 22)
        qp, tp = Q[:, :12].reshape(-1, 4, 3), T[:, :9].reshape(-1, 3, 3)
        quv, tuv = Q[:, 12:20].reshape(-1, 4, 2), T[:, 9:15].reshape(-1, 3, 2)
        qn, tn = Q[:, 20:23], T[:, 15:18]
        qmat, tmat = Q[:, 23:26], T[:, 18:21]
        qdim = np.stack([Q[:, 26], Q[:, 26], Q[:, 27], Q[:, 27]], 1)
        tdim = np.repeat(T[:, 21:22], 3, 1)
        p = np.concatenate([qp.reshape(-1, 3), tp.reshape(-1, 3)])
        nn = np.concatenate([np.repeat(qn, 4, 0), np.repeat(tn, 3, 0)])
        light = np.concatenate([qdim.ravel(), tdim.ravel()])
        uv = np.concatenate([quv.reshape(-1, 2), tuv.reshape(-1, 2)])
        mat = np.concatenate([np.repeat(qmat, 4, 0), np.repeat(tmat, 3, 0)])
        uv2 = np.stack([pack_normal(nn), mat[:, 0] + 32 * mat[:, 1] + 2048 * mat[:, 2] + 131072 * np.rint(np.clip(light, 0, 1) * 127)], 1)
        nq, nt = len(Q), len(T)
        base = np.arange(nq)[:, None] * 4
        tris = np.concatenate([np.stack([base + (0, 1, 2), base + (0, 2, 3)], 1).reshape(-1, 3), nq * 4 + np.arange(nt * 3).reshape(-1, 3)]).astype(np.int64)
        face = np.concatenate([np.repeat(qn, 2, 0), tn])
        a, b, c = p[tris[:, 0]], p[tris[:, 1]], p[tris[:, 2]]
        cr = np.cross(b - a, c - a)
        flip = (cr * face).sum(1) > 0
        tris[flip] = tris[flip][:, [0, 2, 1]]
        keep = np.linalg.norm(cr, axis=1) > 2e-5
        owner = np.concatenate([np.repeat(np.arange(nq), 2), nq + np.arange(nt)])
        where = np.concatenate([qp.mean(1), tp.mean(1)])[:, [0, 2]]
        sq = np.floor(where / side).astype(int)
        parts[part] = {}
        count[part] = [int(len(p)), int(keep.sum())]
        for i, j in sorted(set(map(tuple, sq))):
            mine = (sq[:, 0] == i) & (sq[:, 1] == j)
            t = tris[mine[owner] & keep]
            used, idx = np.unique(t, return_inverse=True)
            raw = p[used].astype("<f4").tobytes() + uv[used].astype("<f4").tobytes() + uv2[used].astype("<f4").tobytes() + idx.reshape(-1).astype("<u4").tobytes()
            z = zlib.compress(raw, 6)
            parts[part][f"{i},{j}"] = [at, len(z), len(raw), int(len(used)), int(idx.size)]
            blob.append(z)
            at += len(z)
    tri = np.frombuffer(M.solid, np.float64).reshape(-1, 12)
    v, n = tri[:, :9].reshape(-1, 3, 3).copy(), tri[:, 9:]
    cr = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    flip = (cr * n).sum(1) > 0
    v[flip] = v[flip][:, [0, 2, 1]]
    v = on_grid(v[np.linalg.norm(cr, axis=1) > 2e-5])
    v = v[np.linalg.norm(np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]), axis=1) > 2e-5]
    sq = np.floor(v.mean(1)[:, [0, 2]] / SIDE["solid"]).astype(int)
    parts["solid"], count["solid"] = {}, [int(len(v) * 3), int(len(v))]
    for i, j in sorted(set(map(tuple, sq))):
        raw = v[(sq[:, 0] == i) & (sq[:, 1] == j)].astype("<f4").tobytes()
        z = zlib.compress(raw, 6)
        parts["solid"][f"{i},{j}"] = [at, len(z), len(raw), len(raw) // 36]
        blob.append(z)
        at += len(z)
    data = b"".join(blob)
    (origin_out / f"isla_casas_{tile}.bin").write_bytes(data)
    return dict(parts=parts, count=count, sha=hashlib.sha256(data).hexdigest(), bytes=len(data))


def on_grid(v):
    """The solids' corners to the nearest 1/2048 m, the step in which a coordinate is kept 4,096 to 8,192 m from the world's
    middle (Mayaguez). Between two steps a corner is rounded when Godot adds the city's place to it: the edge it meets the
    capsule with is then not quite the edge it looks up the contact on, it takes the edge's far end for the contact and moves
    the hero there. Measured with corners as they came: 25 times on the way to Mayaguez's 1,954 doors, by up to 0.70 m in one
    tick, and 7 doors were missed for it."""
    return np.round(np.asarray(v, np.float64) * GRID) / GRID


def suelo(luz, F, plano, photo, plants, kinds, out: Path, tile: str) -> dict:
    """The city's ground in one picture: R metres to the asphalt's edge (128 at the edge, a step a centimetre, more is outside),
    G how green, B the open sky over it, A 0..127 metres to the plate's rim (127: 4 m or more), up to 255 a plaza. And the light
    in another, for walls, roofs and ground, as half floats: up to which height the sun does not reach (metres over the plate,
    under 0: it reaches the ground), and the open sky 3 m up, 0..1. Trees shade the ground, not the walls."""
    X, Z, nx, nz = F.X, F.Z, F.nx, F.nz
    R = np.clip(128 + F.street * 100, 0, 255)
    G = photo["green"](X, Z) * 255
    B = luz.sky(X.ravel(), np.zeros(X.size, np.float32), Z.ravel()).reshape(nz, nx)
    B *= np.where(plano.occ[F.q] > 0, 0.62, 1.0)                  # under a balcony, an awning, an eave
    A = np.where(F.plaza > -0.3, 127 + 128 * np.clip(F.plaza / 0.6 + 0.5, 0, 1), np.clip(F.rim / 4.0, 0, 1) * 127)
    lw, lh = luz.w // 2, luz.h // 2
    lx, lz = np.meshgrid(luz.x0 + (np.arange(lw) + 0.5) * luz.OUT, luz.z0 + (np.arange(lh) + 0.5) * luz.OUT)
    up = luz.sky(lx.ravel(), np.full(lx.size, 3.0, np.float32), lz.ravel()).reshape(lh, lw)
    dark = luz.half(luz.shadow())
    for kind, x, z, _, size in plants:
        r, h = kinds[kind]["radius"] * size, kinds[kind]["height"] * size
        w = int(1.3 * r / GROUND_M) + 1
        j, i = F.at(x, z)
        k = np.s_[max(j - w, 0):j + w + 1, max(i - w, 0):i + w + 1]
        B[k] *= 1 - 0.45 * np.clip(1.25 - np.hypot(X[k] - x, Z[k] - z) / r, 0, 1)
        if kinds[kind]["trunk"] <= 0:
            continue
        x, z = x - luz.sun[0] / luz.sun[1] * h * 0.62, z - luz.sun[2] / luz.sun[1] * h * 0.62      # where the crown's shadow falls
        w = int(1.3 * r / luz.OUT) + 1
        j, i = int((z - luz.z0) / luz.OUT), int((x - luz.x0) / luz.OUT)
        k = np.s_[max(j - w, 0):max(j + w + 1, 0), max(i - w, 0):max(i + w + 1, 0)]
        np.maximum(dark[k], -1.0 + 1.5 * np.clip((1.2 - np.hypot(lx[k] - x, lz[k] - z) / r) / 0.5, 0, 1), out=dark[k])

    def put(name, raw):
        (out / name).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()
    name, light = f"isla_suelo_{tile}.rgba8", f"isla_luz_{tile}.rgh"
    sha = put(light, np.dstack([dark, up]).astype("<f2").tobytes())
    return dict(file=name, cell=GROUND_M, x0=round(F.x0, 3), z0=round(F.z0, 3), nx=nx, nz=nz, sha256=put(name, np.clip(np.rint(np.dstack([R, G, B * 255, A])), 0, 255).astype(np.uint8).tobytes()),
                light=dict(file=light, cell=luz.OUT, x0=round(luz.x0, 3), z0=round(luz.z0, 3), nx=lw, nz=lh, sha256=sha))


def leer_placa(a: dict) -> dict:
    """The plate (plate_trim.py's grid in the anchors): its box in local metres and a test for being on it."""
    from scipy.ndimage import map_coordinates
    p = a["plate"]
    f = np.array(p["f"], np.float32).reshape(p["nz"], p["nx"])
    cx, cz = p["ground"][0] / p["n"][0], p["ground"][1] / p["n"][1]
    gx, gz = -p["ground"][0] / 2 - p["m"][0] * cx, -p["ground"][1] / 2 - p["m"][1] * cz
    on = np.argwhere(f >= 0)
    lo, hi = on.min(0) - 1, on.max(0) + 1

    def inside(X, Z):
        return map_coordinates(f, [(Z / S - gz) / cz, (X / S - gx) / cx], order=1, mode="constant", cval=-2.0) >= 0
    return dict(box=((gx + lo[1] * cx) * S, (gz + lo[0] * cz) * S, (gx + hi[1] * cx) * S, (gz + hi[0] * cz) * S), inside=inside)


def leer_foto(path: Path | None, ground) -> dict:
    """What the USGS photo tells: how green the ground is, and each roof's colour. Without the photo: nothing known."""
    from scipy.ndimage import gaussian_filter, map_coordinates
    if path is None or not path.exists():
        return dict(green=lambda X, Z: np.full(X.shape, 0.3, np.float32), roof=lambda c: {}, sha=None)
    from PIL import Image
    im = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    h, w = im.shape[:2]
    gw, gh = ground[0] * S, ground[1] * S
    g = np.clip((2 * im[..., 1] - im[..., 0] - im[..., 2] - 4) / 26, 0, 1) * np.clip((190 - im.mean(-1)) / 60, 0, 1)
    g = gaussian_filter(g, 1.2)

    def green(X, Z):
        v = map_coordinates(g, [(Z / gh + 0.5) * h - 0.5, (X / gw + 0.5) * w - 0.5], order=1, mode="nearest")
        out = np.maximum(np.maximum(np.abs(X) - gw / 2, np.abs(Z) - gh / 2), 0)              # past the photo: grass
        return v + (0.8 - v) * np.clip(out / 6, 0, 1)

    def roof(c):
        xs, zs = np.array(c.poly).T
        k = np.stack(np.meshgrid(np.linspace(0.2, 0.8, 5), np.linspace(0.2, 0.8, 5)), -1).reshape(-1, 2)
        X, Z = xs.min() + k[:, 0] * (xs.max() - xs.min()), zs.min() + k[:, 1] * (zs.max() - zs.min())
        on = np.array([_in(np.array(c.poly), x, z) for x, z in zip(X, Z)])
        if not on.any() or abs(c.x) > gw / 2 or abs(c.z) > gh / 2:
            return {}
        j, i = np.clip(((Z[on] / gh + 0.5) * h).astype(int), 0, h - 1), np.clip(((X[on] / gw + 0.5) * w).astype(int), 0, w - 1)
        r, gg, b = np.median(im[j, i], 0)
        return dict(red=bool(r > 1.13 * b and r > 1.10 * gg), blue=bool(b > 1.12 * r and b > gg), bright=float((r + gg + b) / 765))
    return dict(green=green, roof=roof, sha=hashlib.sha256(path.read_bytes()).hexdigest())


def bake(data: Path, out: Path, tile: str, naip: Path | None = None, only=None, say=print) -> dict:
    """One city: reads the scan and the anchors, writes isla_casas_<tile>.json/.bin, its plan and its ground."""
    t0 = time.time()
    scan_file, anchors_file = data / f"{tile}_scan.json", data / "anchors_isla.json"
    scan, a = json.loads(scan_file.read_text()), json.loads(anchors_file.read_text())["tiles"][tile]
    ox, oz = a["anchor"]
    city = dict(CITY[tile])
    c0 = city["centre"] or (ox, oz)
    city["centre_local"] = (c0[0] - ox, c0[1] - oz)
    city["plazas_local"] = [(x0 - ox, z0 - oz, x1 - ox, z1 - oz) for x0, z0, x1, z1 in city["plazas"]]
    polys = [tidy([(x * S, z * S) for x, z in b["poly"]]) for b in scan["buildings"]]
    plate = leer_placa(a)
    roads = [(r["kind"], [(x * S, z * S) for x, z in r["pts"]]) for r in scan["roads"]]
    P_ = Plano(polys, roads, (plate["box"][0] - 2, plate["box"][1] - 2, plate["box"][2] + 2, plate["box"][3] + 2))
    casas = [Casa(k, b, p) for k, (b, p) in enumerate(zip(scan["buildings"], polys), 1)]
    frentes(casas, P_, city)
    photo_file = (naip or data.parent / "textures") / f"naip_{tile}.png"
    photo = leer_foto(photo_file, a["ground_scan_units"])
    say(f"  {tile}: {len(casas)} buildings, plan in {time.time() - t0:.1f} s")
    from scipy.spatial import cKDTree
    xy = np.array([(c.x, c.z) for c in casas])
    _, near = cKDTree(xy).query(xy, k=min(9, len(xy)))
    done = set()
    for c in casas:
        elegir(c, tile, city, photo["roof"](c), [casas[j] for j in near[c.b - 1][1:] if j in done])
        done.add(c.b - 1)
    M = Malla()
    O = Obra(M, P_)
    for c in casas:
        if only is None or c.b in only:
            levantar(c, O)
    say(f"  {tile}: built in {time.time() - t0:.1f} s: " + ", ".join(f"{k} {len(M.q[k]) // 28} quads {len(M.t[k]) // 22} triangles" for k in M.q))
    outside = Fuera(P_, plate, city, casas)
    plants_file = out / "isla_plants.json"
    kinds = {k["name"]: k for k in json.loads(plants_file.read_text())["kinds"]} if plants_file.exists() else {}
    monuments = monumento(M, outside, city)
    plants = verde(outside, city, photo, {k: v["radius"] for k, v in kinds.items()}, tile) if kinds and only is None else []
    lamps = faroles(M, outside, P_, city, tile) if only is None else 0
    luz = Luz(O.high, P_)
    packed = pack(M, out, tile)
    ground = suelo(luz, outside, P_, photo, plants, kinds, out, tile)
    from collections import Counter
    here = [c for c in casas if only is None or c.b in only]
    same = sum((c.kind, c.wall, c.acc, c.window, c.roof) == (d.kind, d.wall, d.acc, d.window, d.roof) for c, d in ((c, casas[near[c.b - 1][1]]) for c in here))
    counts = dict(buildings=len(here), kinds=dict(Counter(c.kind for c in here).most_common()), roofs=dict(Counter(c.roof for c in here).most_common()),
                  doors=sum(bool(c.doors) for c in here), signs=sum(len(c.signs) for c in here), porches=sum(c.porch > 0 for c in here), terraces=sum(c.terrace > 0 for c in here),
                  balconies=sum(bool(c.balcony) for c in here), plants=dict(Counter(q[0] for q in plants).most_common()), lamps=lamps, monuments=monuments, look_alikes=same, vertices_triangles=packed["count"],
                  storeys=dict(sorted(Counter(c.floors for c in here).items())), raised_to_a_storey=sum(c.fixed and c.h > c.scan_h + 0.01 for c in here),
                  height_rule="placeholders 6.2 / 9.3 / 12.4 take their storeys from the kind of building" + ("; only buildings 878 and after here" if tile == "vsj" else "") if tile in ("mayaguez", "ponce", "vsj") else "every height is the scan's")
    meta = {"format": "edon-island-casas/1", "tile": tile, "version": VERSION, "origin": [ox, a["tile_origin_y"], oz], "plate_y": PLATE, "scale": S, "chunk": SIDE,
            "paint": [list(v) for v in PAINT.values()], "paint_names": list(PAINT), "parts": packed["parts"], "near_m": NEAR_M,
            "doors": [{k: v for k, v in c.doors[0].items() if k not in ("s", "main")} for c in here if c.doors], "signs": [s for c in here for s in c.signs], "plants": plants,
            "ground": ground, "counts": counts,
            "inputs_sha256": {scan_file.name: hashlib.sha256(scan_file.read_bytes()).hexdigest(), anchors_file.name: hashlib.sha256(anchors_file.read_bytes()).hexdigest(), photo_file.name: photo["sha"]},
            "files": {f"isla_casas_{tile}.bin": packed["sha"], ground["file"]: ground["sha256"], ground["light"]["file"]: ground["light"]["sha256"]},
            "credits": ["Footprints, names, streets: (c) OpenStreetMap contributors, ODbL", "Ground cover and roof colours read from USGS NAIP imagery (public domain)", "Facades: original (island_casas_tiles.py)"]}
    plan = {"format": "edon-island-casas-plan/1", "tile": tile,
            "buildings": [{"b": c.b, "name": c.name, "type": c.kind, "floors": c.floors, "h": round(c.h, 3), "scan_h": round(c.scan_h, 4), "roof": c.roof, "wall": c.wall, "accent": c.acc, "window": c.window,
                           "front": c.front if c.doors else -1, "porch": c.porch, "terrace": c.terrace, "poly": [[round(x, 3), round(z, 3)] for x, z in c.poly]} for c in here],
            "relief": M.relief, "street": M.street}
    text = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
    (out / f"isla_casas_{tile}_plan.json").write_text(text)
    meta["files"][f"isla_casas_{tile}_plan.json"] = hashlib.sha256(text.encode()).hexdigest()
    (out / f"isla_casas_{tile}.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
    say(f"  {tile}: done in {time.time() - t0:.1f} s, {packed['bytes'] / 1e6:.1f} MB; {json.dumps(counts, ensure_ascii=False)}")
    return meta


def orilla(data: Path, ter: Path, tiles) -> dict:
    """The bare pad round a city's plate, and the built-up ground next to it, turned to grass, earth and thicket with the
    island's plants on it: only surface.u8, isla_plants.u8 and isla_shade.u8 change, there; heights, roads and every other
    plant stay. A second run finds nothing left to do."""
    import island_plants as IP
    import island_terrain as T
    from scipy import ndimage
    meta = json.loads((ter / "terrain.json").read_text())
    shape, cell, x0, z0 = (meta["nz"], meta["nx"]), meta["cell"], meta["x0"], meta["z0"]
    anchors = json.loads((data / "anchors_isla.json").read_text())["tiles"]
    surface, keep, plants, dry = (np.fromfile(ter / f, np.uint8).reshape(shape) for f in ("surface.u8", "keep.u8", "isla_plants.u8", "dry.u8"))
    h = np.fromfile(ter / "height.f32", "<f4").reshape(shape)
    side = ter / "roadside.u8"
    road = (np.fromfile(side, np.uint8).reshape(shape).astype(np.float32) - 128) / 16 if side.is_file() else np.full(shape, 8.0, np.float32)
    kinds = json.loads((ter / "isla_plants.json").read_text())["kinds"]
    radius = np.array([k["radius"] for k in kinds])
    report = {}
    for tile in tiles:
        a = anchors[tile]
        ox, oz = a["anchor"]
        plate = leer_placa(a)
        b = plate["box"]
        far = 44.0
        i0, i1 = int((b[0] + ox - far - x0) / cell), int((b[2] + ox + far - x0) / cell) + 2
        j0, j1 = int((b[1] + oz - far - z0) / cell), int((b[3] + oz + far - z0) / cell) + 2
        i0, j0, i1, j1 = max(i0, 1), max(j0, 1), min(i1, shape[1] - 1), min(j1, shape[0] - 1)
        w = np.s_[j0:j1, i0:i1]
        m, sub = 1.0, 0.5                                        # the plate in 1 m cells, from half a metre before the first point
        gx = np.arange(int((i1 - i0) * cell)) * m + x0 + i0 * cell - ox - sub
        gz = np.arange(int((j1 - j0) * cell)) * m + z0 + j0 * cell - oz - sub
        off = ndimage.distance_transform_edt(~plate["inside"](*np.meshgrid(gx + sub, gz + sub))).astype(np.float32) * m

        def d_plate(x, z):                                      # metres from a place of the world to the plate
            return ndimage.map_coordinates(off, [z - z0 - j0 * cell, x - x0 - i0 * cell], order=1, mode="nearest")
        jj, ii = np.mgrid[j0:j1, i0:i1]
        D = d_plate(x0 + ii * cell, z0 + jj * cell)
        seed = zlib.crc32(tile.encode())
        rng = np.random.default_rng(seed)
        big, mid = T.noise(D.shape, 6.0, seed + 1), T.noise(D.shape, 1.6, seed + 2)
        R, U = rng.random(D.shape), rng.random((3,) + D.shape)
        pad = keep[w] > 0
        near = ndimage.distance_transform_edt(~pad) * cell
        turn = (surface[w] == T.URBAN) & (D > 2.9) & (pad | (near < 22 + 14 * mid))
        is_dry = dry[w] / 255.0 > 0.5
        thick = big + 0.35 * mid > 0.75
        new = np.where(thick, np.where(is_dry, T.SCRUB, T.FOREST), np.where(mid + 0.4 * big < -1.5, T.DIRT, np.where(is_dry, T.DRYGRASS, T.GRASS)))
        surface[w] = np.where(turn, new, surface[w]).astype(np.uint8)
        # what grows there: a tree where a cell's number is the largest of its neighbours', bushes and tall grass between
        peak = np.where(thick, ndimage.maximum_filter(R, 3) == R, ndimage.maximum_filter(R, 5) == R)
        trees = [("flamboyan", 1.2), ("mango", 1.4), ("arbol", 1.3), ("palma_real", 0.9), ("yagrumo", 0.3)] if not is_dry.mean() > 0.5 else [("flamboyan", 1.4), ("mango", 1.0), ("arbol_seco", 1.0), ("palma_real", 0.5)]
        low = [("arbusto", 1.6), ("amapola", 1.0), ("yerba_alta", 2.2), ("platano", 0.7), ("arbolito", 0.8)]

        def choose(table, u):
            c = np.cumsum([v for _, v in table])
            return np.array([IP.K[n] for n, _ in table])[np.minimum(np.searchsorted(c, u * c[-1]), len(table) - 1)]
        kind = np.where(peak, choose(trees, U[0]), choose(low, U[1]))
        wants = turn & (peak | (U[2] < np.where(thick, 0.42, 0.16))) & (plants[w] == 0)
        j, i = np.nonzero(wants)
        k = kind[j, i]
        x, z, _, size = IP.stand(i + i0, j + j0, x0, z0, cell)
        r = radius[k] * size
        tree = np.array([q[2] == 0 for q in IP.KINDS])[k]
        verge = ndimage.map_coordinates(road, [(z - z0) / cell, (x - x0) / cell], order=1, mode="nearest")
        y = h[j + j0, i + i0]
        good = (d_plate(x, z) > np.where(tree, 0.62 * r + 1.0, 0.8 * r + 0.8)) & (verge >= np.where(tree, IP.VERGE[0], IP.VERGE[1])) & (y > meta["sea_y"] + 0.6)
        good &= surface[j + j0, i + i0] != T.SAND
        plants[j[good] + j0, i[good] + i0] = k[good] + 1
        report[tile] = {"cells_turned": int(turn.sum()), "of_them_pad": int((turn & pad).sum()), "trees": int((good & tree).sum()), "bushes": int((good & ~tree).sum()),
                        "surface": {T.SURFACES[q] if hasattr(T, "SURFACES") else str(q): int(v) for q, v in enumerate(np.bincount(new[turn], minlength=12)) if v}}
    if any(r["cells_turned"] for r in report.values()):
        surface.tofile(ter / "surface.u8")
        plants.tofile(ter / "isla_plants.u8")
        IP.shade_map(plants, list(radius), cell).tofile(ter / "isla_shade.u8")
        meta["files"]["surface.u8"] = hashlib.sha256(surface.tobytes()).hexdigest()
        meta.setdefault("city_rims", {}).update({t: dict(r, version=VERSION) for t, r in report.items() if r["cells_turned"]})
        (ter / "terrain.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bake")
    b.add_argument("data", type=Path, help="the project's data folder (scans and anchors_isla.json)")
    b.add_argument("out", type=Path, help="the terrain folder the island is refreshed from")
    b.add_argument("--tiles", default="mayaguez")
    b.add_argument("--naip", type=Path, default=None, help="folder of naip_<tile>.png (default: textures beside the data)")
    b.add_argument("--only", default="", help="building numbers, for a look at a few of them")
    r = sub.add_parser("rim", help="the bare ground round the cities: grass, thicket, trees")
    r.add_argument("data", type=Path)
    r.add_argument("out", type=Path, help="the terrain folder, changed in place")
    r.add_argument("--tiles", default="mayaguez")
    a = ap.parse_args(argv)
    if a.cmd == "rim":
        print("ISLAND_CASAS_RIM", json.dumps(orilla(a.data, a.out, a.tiles.split(","))))
        return 0
    tiles_mod.write(a.out)
    for tile in a.tiles.split(","):
        bake(a.data, a.out, tile, a.naip, {int(x) for x in a.only.split(",")} if a.only else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
