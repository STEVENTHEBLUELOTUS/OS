"""V9.14, island loop 4: what Ponce, Old San Juan and Santurce asked of the baker (map_maker/island_casas.py). The small made-up
town of test_island_casas_v914.py is baked here by the rules of Ponce (a cathedral with towers, the firehouse) and of Old San
Juan (heights that are level counts, balconies of wood, two forts side by side, a fountain and a column on a plaza with
slanting sides), and the independent checker finds nothing wrong with either. The rest holds one by one what went wrong in
the real cities when they were first baked: cracks beside narrow panels, corners dropped too far from the wall that stays,
roofs of one height side by side, windows into a neighbour's wall, a terrace between two wings, names nobody could read."""
import json
import math
import random
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
HERE = Path(__file__).resolve().parent
MAP = HERE.parent / "map_maker"
sys.path[:0] = [str(MAP), str(HERE)]
import island_casas as ic  # noqa: E402
import island_casas_check as check  # noqa: E402
import island_plants as ip  # noqa: E402
import test_island_casas_v914 as pueblo  # noqa: E402

ORIGIN = {"ponce": ([-1053.77, 1380.29], 8.104), "vsj": ([2126.58, -1782.46], 8.5), "santurce": ([2472.24, -1319.74], 5.5)}
# a church whose flanks step in at two depths behind the front; two houses of which one's side wall stands in the other's
CHURCH = [(5.3, -20.6), (7.2, -20.6), (7.2, -20.0), (16.0, -20.0), (16.0, -14.9), (6.45, -14.9), (6.45, -14.6), (5.3, -14.6)]
TERRACE, BESIDE = [(5.3, -13.76), (10.3, -13.76), (10.3, -10.6), (5.3, -10.6)], [(5.4, -10.71), (9.6, -10.71), (9.6, -8.4), (5.4, -8.4)]      # in Ponce its rail, moved in, would lie in a sill's plane
FIREHOUSE = [(-4.6, -18.2), (0.6, -18.2), (0.6, -13.6), (-4.6, -13.6)]
FORTS = [(-22.0, -21.0), (-11.0, -21.0), (-11.0, -11.0), (-22.0, -11.0)], [(-11.0, -21.5), (0.4, -20.5), (0.4, -12.0), (-11.0, -12.0)]
# a school whose front looks into a lane of 70 cm; a house with a hut built against the middle of its longest wall
SCHOOL, OPPOSITE = [(22.0, -20.0), (27.0, -20.0), (27.0, -15.0), (22.0, -15.0)], [(27.7, -21.0), (31.0, -21.0), (31.0, -14.0), (27.7, -14.0)]
WALL, HUT = [(34.0, -20.0), (40.0, -20.0), (40.0, -16.0), (34.0, -16.0)], [(36.3, -16.02), (37.9, -16.02), (37.9, -14.4), (36.3, -14.4)]
SQUARE = [(7.5, 4.9), (19.0, 4.6), (19.5, 13.0), (7.9, 13.4)]          # a plaza as a polygon
MORE = {"ponce": [("Catedral de Nuestra Señora de Guadalupe", CHURCH, 9.3), ("Parque de Bombas", FIREHOUSE, 6.2)],
        "vsj": [("Catedral de San Juan Bautista", CHURCH, 12.4), ("Castillo San Cristóbal", FORTS[0], 9.3), ("Fuerte San Cristóbal", FORTS[1], 9.3)],
        "santurce": [("Escuela de la Calleja", SCHOOL, 6.2), ("", OPPOSITE, 8.0), ("", WALL, 8.0), ("", HUT, 8.4)]}
HIGH = {"ponce": (6.2, 9.3, 9.3, 12.4), "vsj": tuple(3.1 * n for n in (1, 1, 2, 2, 2, 3, 3, 4, 5, 6)), "santurce": (3.2, 4.0, 4.1, 4.2, 4.3, 4.5, 4.7, 8.0, 8.2, 8.5, 12.4)}


LANE = ("residential", [(-46.0, -31.0), (46.0, -31.0)])                # one more street, for the pairs below


def pairs():
    """Houses with a neighbour where the map should not have one, as they stood in the real cities: before the end of the front
    (San Juan 1054 and 1225), round its corner (Santurce 1729 and 574), a corner a little before and across the front line
    (San Juan 22 and 28), a side that leans into the house (351 and 353) or stands in it from behind the front on (Santurce
    300 and 296), a hut before the front's middle. Every kind of house, with and without a terrace."""
    r, out, own = random.Random(8), [], {}
    kinds = ("casa", "criollo", "comercio", "deco", "sanjuanera", "apartamentos", "madera")
    for i in range(24):
        side, x0 = (-1, 1)[i % 2], -44.5 + (i // 2) * 7.4
        w, d, g = r.uniform(2.6, 4.4), r.uniform(4.3, 5.2), 1.72 if i % 6 in (0, 1, 5) else r.uniform(1.4, 2.0)
        kind = kinds[i % 7]
        other = {0: [(w - 0.85, -0.86), (w + 0.8, -0.86), (w + 0.8, 0.0), (w - 0.85, 0.0)],
                 1: [(w - 0.18, 0.0), (w - 0.18, -0.86), (w + 1.6, -0.86), (w + 1.6, 3.0), (w, 3.0), (w, 0.0)],
                 2: [(w - 0.03, -0.04), (w + 1.9, 0.09), (w + 1.8, 2.9), (w - 0.09, 2.8)],
                 3: [(w, 0.0), (w + 1.7, 0.1), (w + 1.7, 3.8), (w - 0.62, 3.7)],
                 4: [(w - 0.06, 0.34), (w + 1.9, 0.30), (w + 1.7, 3.9), (w - 0.50, 3.8)],
                 5: [(0.36 * w, -0.86), (0.36 * w + 0.8, -0.86), (0.36 * w + 0.8, -0.005), (0.36 * w, -0.005)]}[i % 6]
        name = f"Vecina {i + 1}"
        own[name] = dict(kind=kind, terrace=i % 6 in (3, 4) or i % 5 == 0, porch=i % 4 == 1, **(dict(roof="balaustrada") if i % 6 in (1, 2, 4) else {}))
        for n, p, h in ((name, [(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)], r.choice((9.0, 9.3, 9.6, 15.0))), ("", other, r.choice((9.1, 9.8, 5.6)))):
            out.append((n, [(x0 + s, -31.0 + side * (g + v)) for s, v in p], h))
    low = (("casa", "alero", 4.0), ("casa", "dos_aguas", 4.0), ("madera", "dos_aguas", 4.1), ("deco", "curvo", 4.0), ("casa", "teja", 4.2), ("comercio", "alero", 4.0))
    for i, (kind, roof, h) in enumerate(low):
        name, x = f"Baja {i + 1}", -44.0 + 4.6 * i
        own[name] = dict(kind=kind, roof=roof)
        out.append((name, [(x, -24.6), (x + 3.2, -24.6), (x + 3.2, -21.0), (x, -21.0)], h))
    return out, own


def crowded():
    """The town's houses as a careless map has them: where two touch, they overlap by 6 cm."""
    H = pueblo.houses()
    out = []
    for p in H:
        (ax, az), (bx, bz) = p[0], p[1]
        ln = math.hypot(bx - ax, bz - az)
        tx, tz = (bx - ax) / ln * 0.06, (bz - az) / ln * 0.06
        beside = any(math.dist(u, v) < 0.75 and abs((u[0] - v[0]) * tx + (u[1] - v[1]) * tz) < 1e-6 for q in H if q is not p for u in (p[0],) for v in (q[1],))
        out.append([(p[0][0] - tx, p[0][1] - tz), p[1], p[2], (p[3][0] - tx, p[3][1] - tz)] if beside else p)
    return out


@pytest.fixture(scope="module")
def town(tmp_path_factory):
    d = tmp_path_factory.mktemp("ciudades")
    keep = dict(ic.CITY), dict(pueblo.ORIGIN)
    pueblo.ORIGIN.update(ORIGIN)
    got = {}
    try:
        for tile, ((ox, oz), _) in ORIGIN.items():
            own = dict(ic.CITY[tile], centre=(ox, oz), plazas=[tuple((x + ox, z + oz) for x, z in SQUARE)], quarters=[])
            if tile == "ponce":
                own["reach"] = (16.0, 34.0)
            elif tile == "santurce":
                own.update(kinds={0: dict(casa=30, deco=22, madera=18, criollo=15, comercio=15)}, fronts={"Escuela de la Calleja": (1, 0)}, plaza_open=0)
            else:
                own["middle"] = [("fuente", ox + 11.2, oz + 9.0), ("colon", ox + 16.2, oz + 9.0)]
            more, given = pairs() if tile == "santurce" else ([], {})
            own["special"] = {**own["special"], "Casa de la Terraza": dict(kind="casa", floors=2, terrace=True, porch=False), **given}
            ic.CITY[tile] = own
            data = pueblo.write(d / tile, tile, MORE[tile] + [("Casa de la Terraza", TERRACE, 9.3), ("", BESIDE, 9.3)] + more, HIGH[tile],
                                crowded() if tile == "santurce" else None, [LANE] if tile == "santurce" else [])
            out = d / f"{tile}_out"
            out.mkdir()
            ip.write_kinds(out)
            ic.tiles_mod.write(out)
            meta = ic.bake(data, out, tile, say=lambda *a: None)
            F = check.Check("files", None)
            c = check.load(out, tile, data / f"{tile}_scan.json", out / "isla_casas_tiles.json", data / "anchors_isla.json", F)
            check.prepare(c)
            got[tile] = SimpleNamespace(dir=out, data=data, meta=meta, city=c, plan=json.loads((out / f"isla_casas_{tile}_plan.json").read_text()),
                                        scan=json.loads((data / f"{tile}_scan.json").read_text())["buildings"])
    finally:
        for old, now in zip(keep, (ic.CITY, pueblo.ORIGIN)):
            now.clear()
            now.update(old)
    return got


@pytest.mark.parametrize("tile", ORIGIN)
def test_the_independent_checker_finds_nothing_wrong(town, tile):
    t = town[tile]
    rep = check.run(t.dir, tile, t.data / f"{tile}_scan.json", t.dir / "isla_casas_tiles.json", anchors=t.data / "anchors_isla.json")
    assert rep["passed"], {k: v["bad"] for k, v in rep["checks"].items() if v["bad"]}


def test_the_landmarks_are_what_they_are(town):
    of = {b["name"]: b for t in town.values() for b in t.plan["buildings"] if b["name"]}
    assert of["Parque de Bombas"]["roof"] == "bombas" and of["Parque de Bombas"]["type"] == "madera"
    assert of["Catedral de Nuestra Señora de Guadalupe"]["roof"] == of["Catedral de San Juan Bautista"]["roof"] == "catedral"
    assert of["Castillo San Cristóbal"]["type"] == of["Fuerte San Cristóbal"]["type"] == "fuerte"
    assert town["vsj"].meta["counts"]["monuments"] == 2 and town["vsj"].meta["counts"]["balconies"] > 5
    assert {b["type"] for b in town["vsj"].plan["buildings"]} >= {"sanjuanera", "terrera", "criollo", "fuerte", "civico"}


def test_a_level_of_old_san_juan_is_a_storey_to_stand_in(town):
    assert [ic.niveles(*v) for v in (("vsj", 1, 3.1), ("vsj", 877, 9.3), ("vsj", 878, 9.3), ("vsj", 5, 9.0), ("santurce", 5, 9.3), ("ponce", 5, 9.3))] == [1, 3, 0, 0, 0, 0]
    n = 0
    for b, raw in zip(town["vsj"].plan["buildings"], town["vsj"].scan):
        assert abs(sum(b["storeys"]) - b["h"]) < 0.01 and min(b["storeys"]) >= 2.2 and len(b["storeys"]) == b["floors"]
        levels = round(raw["h"] / 3.1)
        if b["type"] in ("fuerte", "civico", "nave") or levels > 4:
            continue
        n += 1
        assert b["floors"] == levels and abs(b["h"] - max(raw["h"] * 0.55, 0.5 + 2.65 * levels)) < 0.05, b
    assert n > 40


def test_roofs_side_by_side_are_never_at_one_height(town):
    n = 0
    for t in town.values():
        B = []
        for b in t.plan["buildings"]:
            p = np.array(ic.tidy(b["poly"]))
            f = np.linspace(0.05, 0.95, 40)[:, None, None]
            B.append((p, (p * (1 - f) + np.roll(p, -1, 0) * f).reshape(-1, 2), b["h"]))                 # its corners, places along its walls
        for i, (p, on, h) in enumerate(B):
            for q, _, g in B[:i]:
                if (p.max(0) + 0.1 > q.min(0)).all() and (p.min(0) - 0.1 < q.max(0)).all() and pueblo.to_ring(q, *on.T).min() < 0.02:
                    n += 1
                    assert abs(h - g) > 0.010, (h, g)
    assert n > 10


def test_no_window_looks_into_another_house(town):
    for t in town.values():
        c = t.city
        tile = np.array(c.tiles + ["?"] * 64)[c.layer]
        w = np.flatnonzero((c.part == check.FAR) & np.isin(tile, list(ic.WINDOW)) & (np.abs(c.front[:, 1]) < 0.1))
        assert len(w) > 200
        k, b = c.plans.inside((c.mid[w] + c.front[w] * 0.04)[:, [0, 2]], 0.0)
        bad = k[(b + 1 != c.owner[w][k]) & (c.h[b] + check.PLATE > c.mid[w][k, 1])]                      # over a lower one it looks into the open
        assert not len(bad), [(int(c.owner[w[i]]), np.round(c.mid[w[i]], 2).tolist()) for i in bad[:6]]


def test_no_rail_of_a_terrace_stands_in_the_wall_beside_it(town):
    """Where the map lets two footprints overlap, the rail moves in until it stands free; the checker forgives what the map did."""
    n = 0
    for t in town.values():
        c, high = t.city, t.city.h + check.PLATE
        for r in t.plan["relief"]:
            if r["kind"] != "rail" or r["y"][0] < 2.3 or t.plan["buildings"][r["b"] - 1]["terrace"] == 0:
                continue
            q, front = np.array(r["q"]), t.plan["buildings"][r["b"] - 1]
            side = max((q[1] - q[0], q[2] - q[1]), key=lambda v: math.hypot(*v))
            e = ic.Lado(*(front["poly"][(front["front"] + k) % len(front["poly"])] for k in (0, 1)))
            if abs(side @ np.array(e.t)) > 0.5 * math.hypot(*side):                                    # along the street its end is let into the wall
                continue
            f = np.linspace(0.02, 0.98, 25)[:, None, None]
            on = (q * (1 - f) + np.roll(q, -1, 0) * f).reshape(-1, 2) * 0.96 + q.mean(0) * 0.04
            k, b = c.plans.inside(on, 0.0)
            bad = (b + 1 != r["b"]) & (high[b] > r["y"][0] + 0.02) & (np.abs(c.plans.signed(on[k], b)[0]) > 0.012)
            n += 1
            assert not bad.any(), (r["b"], r["y"], r["q"], sorted(set((b[bad] + 1).tolist())))
    assert n > 15


def test_corners_alike_in_everything_are_kept_once(town):
    for tile, t in town.items():
        blob, n = (t.dir / f"isla_casas_{tile}.bin").read_bytes(), 0
        for part in ("far", "near", "cut"):
            for at, packed, raw, nv, ni in t.meta["parts"][part].values():
                d = zlib.decompress(blob[at:at + packed])
                assert len(d) == raw == nv * 28 + ni * 4
                row = np.concatenate([np.frombuffer(d, "<f4", nv * k, nv * 4 * at_).reshape(-1, k) for k, at_ in ((3, 0), (2, 3), (2, 5))], 1)
                assert len(np.unique(row, axis=0)) == nv
                assert np.array_equal(np.unique(np.frombuffer(d, "<u4", ni, nv * 28)), np.arange(nv))
                n += nv
        assert n > 5000


def test_a_dropped_corner_stays_within_five_centimetres_of_the_wall():
    """Of the wall that is left, not of the line it lies in: beside its end the line runs on, the wall does not."""
    hook = [(0.0, 0.0), (4.053, 0.004), (4.0, 0.025), (4.0, 3.0), (0.0, 3.0)]
    r, dropped = random.Random(3), 0
    rings = [hook]
    for _ in range(400):
        p = []
        for (ax, az), (bx, bz) in zip(((0, 0), (5, 0), (5, 4), (0, 4)), ((5, 0), (5, 4), (0, 4), (0, 0))):
            p.append((ax, az))
            for f in sorted(r.random() for _ in range(r.choice((0, 0, 1, 2)))):
                f = r.choice((f, 0.99, 1.012))
                p.append((ax + (bx - ax) * f + r.uniform(-0.05, 0.05), az + (bz - az) * f + r.uniform(-0.05, 0.05)))
        rings.append(p)
    for p in rings:
        q = ic.tidy(p)
        dropped += len(p) - len(q)
        a = np.array(p)
        assert pueblo.to_ring(np.array(q), a[:, 0], a[:, 1]).max() < 0.0461, p
    assert dropped > 100


@pytest.mark.parametrize("tile", sorted(ic.WINDOW))
def test_a_wall_has_no_crack_beside_its_windows(tile):
    c = SimpleNamespace(wall=1, acc=1, b=1)
    for k in range(560):
        L = 1.13 + 0.0107 * k
        M = ic.Malla()
        row = [[s0, s1, mid, ic.fit(tile, w), tile] for s0, s1, mid, w in ic.bays(L, 1.55)]
        if not all(t[3] for t in row):
            continue
        ic.Obra(M, None).storey(c, ic.Lado((0.0, 0.0), (L, 0.0)), 0.0, 2.8, 0.0, row, "liso")
        q = np.frombuffer(M.q["far"], np.float64).reshape(-1, 28)
        at = sorted((min(a, b), max(a, b)) for a, b in q[:, [0, 3]])
        assert abs(at[0][0]) < 1e-9 and abs(at[-1][1] - L) < 1e-9 and all(abs(a[1] - b[0]) < 1e-9 for a, b in zip(at, at[1:])), (L, at)


def test_no_band_goes_round_a_needle():
    p = [(0.0, 0.0), (6.0, 0.0), (0.4, 0.5), (0.4, 3.0), (0.0, 3.0)]
    c = SimpleNamespace(role=["calle"] * 5)
    assert ic.needles(p) == {0, 1}
    assert ic.even(c, p, [0.1] * 5)[:2] == [0.0, 0.0]
    assert ic.needles([(0, 0), (4, 0), (4, 3), (0, 3)]) == set()


def test_a_terrace_stands_over_the_street_not_between_two_wings():
    city = dict(centre_local=(0.0, 0.0), reach=(1000.0, 2000.0), special={"Dos Alas": dict(kind="casa", floors=2, terrace=True, porch=False)})
    square = [(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)]
    wings = [(0.0, 0.0), (1.5, 0.0), (1.5, 4.0), (4.5, 4.0), (4.5, 0.0), (6.0, 0.0), (6.0, 9.0), (0.0, 9.0)]
    for poly, front, wanted in ((square, 0, True), (wings, 2, False)):
        c = ic.Casa(1, dict(name="Dos Alas", h=9.3), poly)
        c.front = front
        for e in c.sides:
            e.role, e.road, e.clear = "calle", 2, 8.0
        ic.elegir(c, "ponce", city, {}, [])
        assert (c.terrace > 0) == wanted, (poly, c.terrace)


def test_a_name_hangs_where_it_can_be_read():
    house, bounds = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)], (-9.0, -9.0, 14.0, 14.0)
    for gap, seen in ((0.6, False), (1.4, True), (5.0, True)):
        P = ic.Plano([house, [(-3.0, -gap - 3.0), (7.0, -gap - 3.0), (7.0, -gap), (-3.0, -gap)]], [], bounds)
        street = next(e for e in (ic.Lado(house[k], house[(k + 1) % 4], k) for k in range(4)) if e.n[1] < -0.9)
        assert P.seen(1, street, 0.5, 3.5) == seen, gap
    assert ic.in_two("Teléfonos") == ["Teléfonos"]
    for name in ("Museo de Arte Contemporáneo de Puerto Rico", "Plaza de Mercado"):
        two = ic.in_two(name)
        assert " ".join(two) == name and len(two) == 2 and max(map(len, two)) < 0.75 * len(name)
