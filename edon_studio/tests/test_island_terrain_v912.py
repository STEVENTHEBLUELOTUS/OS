"""V9.12, island loop 2: the terrain builder (map_maker/island_terrain.py) on small synthetic grids: what is land, sea
and lake, water that only falls, ground a hero can climb, level pads and towns without a seam, the files' bounds."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "map_maker"))
import island_terrain as T  # noqa: E402

CELL = 4.0


def isle(nz=129, nx=193, top=300.0, seed=3):
    """An island with a mountain in a sea: real elevations and WorldCover classes."""
    z, x = np.mgrid[0:nz, 0:nx]
    r = np.hypot((x - nx / 2) / (nx * 0.36), (z - nz / 2) / (nz * 0.36))
    H = (top * np.clip(1 - r, 0, None) ** 1.2).astype(np.float32)
    H = np.where(r < 1, H + 4 + 6 * np.abs(T.noise((nz, nx), 6.0, seed)), 0).astype(np.float32)
    cover = np.where(r < 1, 10, 80).astype(np.uint8)
    return H, cover


# ------------------------------------------------------------------ land, sea, lakes
def test_heights_are_read_on_the_triangles_godot_cuts():
    f = T.HeightField([[0, 0], [0, 8]], 0, 0, 4.0)                 # only the far corner is up
    assert f.height(1, 1) == 0 and f.height(2, 2) == 0              # the near triangle does not know about it
    assert f.height(3, 3) == pytest.approx(4.0) and f.height(4, 4) == 8
    assert np.isnan(f.height(-0.1, 1)) and np.isnan(f.height(1, 4.1))


def test_open_water_worldcover_calls_land_is_the_sea_and_so_is_a_false_ridge_in_it():
    H, cover = isle()
    cover[5:9, 20:60] = 30                                          # "grass" where the elevation is 0
    H[118:122, 30:50] = 5.0                                         # 3DEP's false ridge in open water
    land, sea, lakes = T.split_water(cover, H)
    assert not land[5:9, 20:60].any() and sea[5:9, 20:60].all()
    assert sea[118:122, 30:50].all() and not lakes[118:122, 30:50].any()
    assert land[64, 96] and not sea[64, 96]


def test_a_lake_in_the_hills_is_level_with_its_bed_under_and_its_rim_over_the_water():
    H, cover = isle()
    cover[60:72, 90:104] = 80
    H[60:72, 90:104] = H[60:72, 90:104].mean()
    land, sea, lakes = T.split_water(cover, H)
    assert lakes[60:72, 90:104].all() and not sea[60:72, 90:104].any()
    y = T.raise_land(H, land | (lakes > 0), CELL)
    got, ids = T.set_lakes(y, lakes, CELL)
    assert len(got) == 1
    lv = got[0]["level"]
    inside = ids == 1
    from scipy import ndimage as ndi
    ring = ndi.binary_dilation(inside) & ~inside
    assert (y[inside] < lv).all() and (y[ring] >= lv + 0.299).all()
    out = T.lake_surfaces(got, ids, np.zeros(y.shape, bool))
    drawn = np.zeros((y.shape[0] - 1, y.shape[1] - 1), int)
    for i0, j0, i1, j1 in out[0]["rects"]:
        drawn[j0:j1, i0:i1] += 1
    want = inside[:-1, :-1] | inside[1:, :-1] | inside[:-1, 1:] | inside[1:, 1:]
    assert (drawn == want).all()                                    # every cell with a corner on the bed, once


def test_a_reservoir_on_a_steep_mountainside_stays_a_lake():
    """15 real ones, Caonillas, La Plata and Dos Bocas among them, had been taken for rivers: raising the land tilted them."""
    H, cover = isle(257, 257, 420.0)
    cover[60:76, 100:120] = 80
    H[60:76, 100:120] = H[60:76, 100:120].mean()
    land, sea, lakes = T.split_water(cover, H)
    m = lakes > 0
    assert np.ptp(T.raise_land(H, land | m, CELL)[m]) > 3            # tilted ...
    y = T.raise_land(H, land | m, CELL, lakes=lakes)
    assert np.ptp(y[m]) < 0.05                                       # ... and now level
    res = T.compose(H, cover, cell=CELL, x0=0, z0=0)
    assert len(res["lakes"]) == 1 and res["lakes"][0]["cells"] == 320
    far = np.hypot(np.arange(257)[:, None] - 68, np.arange(257)[None] - 110) * CELL > 180
    assert np.allclose(y[far], T.raise_land(H, land | m, CELL)[far])  # the land's own shape past the lake's shores


def test_a_steep_strip_of_water_is_a_river_not_a_lake():
    H, cover = isle(257, 257, 420.0)
    cover[127:129, 60:110] = 80
    assert T.compose(H, cover, cell=CELL, x0=0, z0=0)["lakes"] == []


def test_a_lake_a_city_covers_is_gone():
    ids = np.zeros((40, 40), np.int16)
    ids[10:20, 10:20] = 1
    pads = np.zeros((40, 40), bool)
    pads[8:18, 8:22] = True
    assert T.lake_surfaces([{"level": 5.0, "cells": 100}], ids, pads) == [] and not ids.any()


def test_rectangles_cover_a_mask_exactly_once():
    r = np.random.default_rng(1)
    for _ in range(20):
        m = r.random((23, 31)) < r.uniform(0.2, 0.9)
        n = np.zeros(m.shape, int)
        for i0, j0, i1, j1 in T.rects(m):
            n[j0:j1, i0:i1] += 1
        assert (n == m).all()


# ------------------------------------------------------------------ rivers
def test_a_river_reaches_the_sea_always_falling_between_banks_over_its_water():
    H, cover = isle(257, 257, 500.0)
    z, x = np.mgrid[0:257, 0:257]
    H = np.where(H > 0, np.maximum(H - 40 * np.exp(-((z - 128) / 9.0) ** 2) * (x > 128), 3), 0).astype(np.float32)
    res = T.compose(H, cover, cell=CELL, x0=0, z0=0, min_km2=2.0)
    assert res["rivers"]
    f = T.HeightField(res["h"], 0, 0, CELL)
    for r in res["rivers"]:
        assert (np.diff(r["y"]) <= 1e-6).all()
        on = r["y"] > T.SEA_Y + 0.5                                  # up from its mouth
        bed = f.height(r["x"][on], r["z"][on])
        assert (bed < r["y"][on] - 0.25).all()                       # water over the bed all along
        assert (r["y"][on] - bed < 0.7 + 0.07 * r["w"][on] + 0.6).all()     # nor hanging in the air where the beach begins
    main = max(res["rivers"], key=lambda r: r["km2"])
    assert min(main["y"]) < T.SEA_Y + 0.5


# ------------------------------------------------------------------ level ground
def test_a_town_is_levelled_without_a_step_where_its_window_ends():
    z, x = np.mgrid[0:161, 0:161]
    y = (20 + 0.12 * CELL * x + 3 * np.sin(z / 6.0)).astype(np.float32)
    was = y.copy()
    land = np.ones(y.shape, bool)
    t = T.towns_level(y, [{"name": "a", "pos": [320.0, 320.0]}], land, np.full(y.shape, 500.0), CELL, 0.0, 0.0)
    assert t[0]["levelled"]
    d = np.hypot(x - 80, z - 80) * CELL
    assert np.ptp(y[d <= T.TOWN_R]) < 0.01
    k = int(np.ceil((T.TOWN_R + 120.0) / CELL))
    edge = np.zeros(y.shape, bool)
    edge[80 - k:80 + k + 1, 80 - k:80 + k + 1] = True
    edge[80 - k + 1:80 + k, 80 - k + 1:80 + k] = False
    assert np.abs(y - was)[edge].max() < 1e-4                        # the window's rim is the land's own


def test_ease_cuts_what_is_too_steep_and_fills_nothing():
    r = np.random.default_rng(5)
    y = (5 + 30 * r.random((60, 80)) + 20 * (np.arange(80) > 40)).astype(np.float32)
    y[20:30, 20:30] = 5.0                                            # a pad, or water: the lowest there is
    e, _ = T.ease(y, CELL, 42.0)
    assert T.HeightField(e, 0, 0, CELL).slope().max() > 46.0         # neighbour by neighbour is not enough
    f, _ = T.ease_faces(e, CELL)
    assert (f <= y + 1e-6).all() and (f[20:30, 20:30] == 5.0).all()
    assert T.HeightField(f, 0, 0, CELL).slope().max() < 45.05


def anchors(tile="ponce", x=300.0, z=250.0, half=60.0, cell=4.0):
    """One square city: its give-way grid holds, at its cells' centres, the metres to the plate (what plate_trim writes)."""
    g = np.arange(-160, 161, cell)
    zz, xx = np.meshgrid(g, g, indexing="ij")
    d = np.hypot(np.maximum(np.abs(xx) - half, 0), np.maximum(np.abs(zz) - half, 0))
    return {"tiles": {tile: {"plate": {"give_way": {"origin": [x - 160 - cell / 2, z - 160 - cell / 2], "cell": cell, "nx": len(g),
                                                    "nz": len(g), "values": d.ravel().tolist()}}}}}


def test_a_citys_pad_is_level_just_under_its_plate_and_banks_into_the_land():
    z, x = np.mgrid[0:129, 0:161]
    y = (10 + 0.10 * CELL * x).astype(np.float32)
    was = y.copy()
    shapes = T.city_shapes(anchors())
    cities, pads, near = T.city_pads(y, shapes, np.ones(y.shape, bool), CELL, 0.0, 0.0)
    top = cities["ponce"]["top"]
    d = np.hypot(np.maximum(np.abs(x * CELL - 300) - 60, 0), np.maximum(np.abs(z * CELL - 250) - 60, 0))
    on = d <= T.PAD_MARGIN - 1
    assert np.allclose(y[on], top - T.PAD_UNDER, atol=1e-3) and pads[on].all()
    assert (y[d > 190] == was[d > 190]).all()
    jj, ii = np.nonzero(near <= 0)                          # and it lies under the city, not half a give-way cell beside it
    assert abs(CELL * ii.mean() - 300) < 0.6 and abs(CELL * jj.mean() - 250) < 0.6


def test_a_citys_outline_is_read_from_the_plate_godot_builds():
    n, cell, ground = 41, 4.0, 160.0                        # scan units; drawn at 2.5 m each round the anchor
    g = np.arange(n) * cell - 0.5 * ground
    zz, xx = np.meshgrid(g, g, indexing="ij")
    f = 30.0 - np.maximum(np.abs(xx - 10.0), np.abs(zz + 6.0))
    a = {"tile_scale": 0.25, "anchor": [500.0, -200.0],
         "plate": {"f": f.ravel().tolist(), "nx": n, "nz": n, "m": [0, 0], "cell": [cell, cell], "ground": [ground, ground]}}
    s = T.CityShape(a)
    assert abs(float(s([500 + 25.0], [-200 - 15.0])[0, 0]) + 75.0) < 1.6       # its middle: 30 units of 2.5 m inside
    for x, z in ((500 + 100.0, -215.0), (500 - 50.0, -215.0), (525.0, -200 + 60.0), (525.0, -200 - 90.0)):
        assert abs(float(s([x], [z])[0, 0])) < 1.6                              # its four edges


# ------------------------------------------------------------------ waves, bounds, files
def test_waves_reach_an_open_coast_and_not_a_lagoon():
    h = np.full((301, 401), 10.0, np.float32)
    h[200:] = 0.0                                                    # the open sea, to the south
    h[60:120, 100:200] = 0.0                                         # a lagoon ...
    h[120:200, 148:152] = 0.0                                        # ... and its 16 m channel
    w = T.waves(h, T.SEA_Y, CELL)
    assert w.shape == (76, 101)
    assert w[50, 80] == 255 and w[60, 50] == 255                     # the shore and off it
    assert w[90 // 4, 150 // 4] == 0 and w[150 // 4, 150 // 4] == 0
    assert not T.waves(np.full((81, 81), 9.0, np.float32), T.SEA_Y, CELL).any()


def test_patch_bounds_are_each_patchs_lowest_and_highest_point():
    h = np.random.default_rng(2).random((65, 97)).astype(np.float32)
    b = T.patch_bounds(h, 16)
    assert b.shape == (4, 6, 2)
    for j in range(4):
        for i in range(6):
            p = h[j * 16:j * 16 + 17, i * 16:i * 16 + 17]
            assert b[j, i, 0] == p.min() and b[j, i, 1] == p.max()


def test_the_whole_ground_can_be_climbed_and_its_files_read_back(tmp_path):
    H, cover = isle()
    res = T.compose(H, cover, cell=CELL, x0=-384.0, z0=-256.0)
    f = T.HeightField(res["h"], -384.0, -256.0, CELL)
    assert f.slope().max() < 46.0
    got = T.reach(f, (0.0, 0.0))
    assert got["walkable"] == 1.0 and got["on_foot"] > 0.97
    m = T.save({**res, "tint": None}, tmp_path, {"x0": -384.0, "z0": -256.0, "cell": CELL})
    assert set(m["files"]) == {"height.f32", "surface.u8", "normal.rg8", "bounds.f32", "dry.u8", "waves.u8", "water.json"}
    g = T.HeightField.load(tmp_path)
    assert (g.h == res["h"]).all() and (g.surface == res["surface"]).all()
    assert (tmp_path / "waves.u8").stat().st_size == m["waves"][0] * m["waves"][1]
    s = res["surface"]
    assert (s[res["d"] < -4] == T.SEABED).all() and (s[res["h"] > T.SEA_Y + 3] != T.SEABED).all()


def test_specks_of_another_cover_are_calmed_and_water_is_left():
    c = np.full((40, 40), 10, np.uint8)
    c[20, 20] = 30
    c[5:7, 5:7] = 50
    c[30:, :] = 80
    out = T.calm_cover(c, c == 80)
    assert out[20, 20] == 10 and (out[5:7, 5:7] == 10).all() and (out[30:] == 80).all()
