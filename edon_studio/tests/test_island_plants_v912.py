"""V9.12, island loop 2: the plants (map_maker/island_plants.py) and the ground's tiles (island_tiles.py)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "map_maker"))
import island_plants as P  # noqa: E402
import island_terrain as T  # noqa: E402
import island_tiles as TI  # noqa: E402


@pytest.fixture(scope="module")
def made():
    return P.make()


def test_a_cells_number_places_its_plant_inside_the_cell():
    j, i = np.mgrid[0:200, 0:300]
    h = P.mix(i, j)
    assert h.min() >= 0 and h.max() < 2 ** 32 and len(np.unique(h)) > 59900
    assert P.mix(0, 0) == 0 and P.mix(3, 7) == P.mix(np.array([3]), np.array([7]))[0]
    x, z, turn, size = P.stand(i, j, 100.0, -50.0, 4.0)
    assert ((x - 100) / 4 - i >= 0.149).all() and ((x - 100) / 4 - i <= 0.851).all()
    assert ((z + 50) / 4 - j >= 0.149).all() and ((z + 50) / 4 - j <= 0.851).all()
    assert size.min() >= 0.78 and size.max() <= 1.2801 and abs(turn.mean() - np.pi) < 0.05


def test_nothing_grows_on_a_city_a_road_the_water_or_a_cliff():
    nz, nx = 200, 260
    h = np.full((nz, nx), 20.0, np.float32)
    h[:, 200:] = 20 + 6.0 * np.arange(60)                           # a cliff: 56 degrees
    h[:60] = 0.0                                                    # the sea
    s = np.full((nz, nx), T.FOREST, np.uint8)
    s[:60] = T.SEABED
    keep = np.zeros((nz, nx), np.uint8)
    keep[100:140, 50:90] = 1
    m = P.plant_map(h, s, np.zeros((nz, nx), np.float32), keep)
    assert (m > 0).mean() > 0.1
    assert not m[:60].any() and not m[98:142, 50:90].any() and not m[100:140, 48:92].any() and not m[:, 201:].any()
    assert (P.plant_map(h, s, np.zeros((nz, nx), np.float32), keep) == m).all()
    lake = {"lakes": [{"level": 21.0, "rects": [[10, 150, 40, 180]]}]}
    assert not P.plant_map(h, s, np.zeros((nz, nx), np.float32), keep, lake)[150:180, 10:40].any()


def test_every_kind_is_a_small_whole_model(made):
    _, kinds = made
    names = [k["name"] for k in kinds]
    assert len(set(names)) == len(names) == 21
    for k in kinds:
        v, t = k["v"], k["tri"]
        assert 0 < len(t) <= 240, k["name"]
        assert t.min() >= 0 and t.max() < len(v)
        assert np.allclose(np.linalg.norm(v[:, 3:6], axis=1), 1, atol=1e-3)
        assert v[:, 6:8].min() >= 0 and v[:, 6:8].max() <= 1
        assert v[:, 1].min() < 0.35, (k["name"], "does not reach the ground")
        assert (k["trunk"] > 0) == (k["layer"] == 0 or k["name"] in ("cactus", "platano", "piedra", "pena")), k["name"]


def test_leaves_keep_their_share_of_the_picture_at_every_mip(made):
    chain, _ = made
    full = chain[0]
    n = P.CELL
    for lev in range(1, 5):
        s = n >> lev
        for j in range(P.ROWS):
            for i in range(P.COLS):
                a = (full[j * n:(j + 1) * n, i * n:(i + 1) * n, 3] >= 0.5).mean()
                b = (chain[lev][j * s:(j + 1) * s, i * s:(i + 1) * s, 3] >= 0.5).mean()
                if 0.05 < a < 0.95 and s >= 8:
                    assert abs(a - b) < 0.09, (lev, j, i, a, b)


def test_the_files_say_what_they_hold(tmp_path):
    m = P.write_kinds(tmp_path)
    blob = (tmp_path / "isla_plants.bin").read_bytes()
    last = m["kinds"][-1]
    assert last["at"] + last["vertices"] * 40 + last["triangles"] * 12 == len(blob)
    levels = sum((m["atlas"]["width"] >> k) * (m["atlas"]["height"] >> k) * 4 for k in range(m["atlas"]["levels"]))
    assert (tmp_path / "isla_plants.rgba8").stat().st_size >= levels
    assert json.loads((tmp_path / "isla_plants.json").read_text())["sha256"] == m["sha256"]


# ------------------------------------------------------------------ the ground's tiles
def test_tiles_have_no_seam_and_come_out_the_same_every_time():
    a = TI.make()
    b = TI.make()
    assert [n for n, _ in TI.TILES][:12] == T.SURFACES
    for n, _ in TI.TILES:
        t = a[n].astype(int)
        assert (a[n] == b[n]).all() and t.shape == (256, 256, 3)
        for ax in (0, 1):
            lines = np.abs(np.diff(t, axis=ax)).mean(axis=(1 - ax, 2))
            seam = np.abs(np.take(t, 0, ax) - np.take(t, -1, ax)).mean()
            assert seam < 1.25 * lines.max() + 1.0, (n, ax, seam, lines.max())       # no more than between two of its rows
