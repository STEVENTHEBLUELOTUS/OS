"""V9.14, island loop 4: the checker of the baked cities (map_maker/island_casas_check.py) on a street of eight houses this
test bakes itself, to the frozen format and without the generator: sound, it passes; with one thing wrong at a time, the
check that is there for it says so, and names the building."""
import hashlib
import json
import math
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
HERE = Path(__file__).resolve().parent
MAP = HERE.parent / "map_maker"
sys.path.insert(0, str(MAP))
import island_casas_check as C  # noqa: E402

TILES = ["liso", "persiana", "postigos", "puerta_alta", "rejas", "celosia", "vitrina", "cortina", "corrida", "corrediza", "puerta",
         "puerta_vidrio", "puerta_reja", "garaje", "tablas", "tablas_ventana", "tablas_puerta", "rotulos", "bandera", "azotea", "zinc", "teja", "lona", "hierro",
         "balaustres", "bloque", "moldura", "pintura", "placa", "arco", "torneado"]                      # 31: one number of the 32 is nobody's
ORIGIN = [-4392.82, 10.632, 119.45]                       # Mayaguez's, so that the fixed cameras stand in this street
PLATE = 0.02
PAINT = [[230, 90, 80], [90, 160, 200], [240, 200, 90], [120, 190, 120], [240, 240, 235], [70, 60, 50], [40, 90, 60], [150, 50, 40]]


def ears(p):
    """A simple polygon (positive area) as triangles of corner numbers."""
    p = np.asarray(p, float)
    left, out = list(range(len(p))), []
    cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(left) > 3:
        best, cut = None, None
        for k in range(len(left)):
            a, b, c = left[k - 1], left[k], left[(k + 1) % len(left)]
            s = cr(p[a], p[b], p[c])
            if s <= 1e-9:
                continue
            if any(min(cr(p[a], p[b], p[q]), cr(p[b], p[c], p[q]), cr(p[c], p[a], p[q])) > -1e-9 for q in left if q not in (a, b, c)):
                continue
            q = s / max(np.hypot(*(p[a] - p[c])), 1e-6)            # the plumpest ear
            if best is None or q > best:
                best, cut = q, k
        if cut is None:
            break
        out.append((left[cut - 1], left[cut], left[(cut + 1) % len(left)]))
        del left[cut]
    return out + ([tuple(left)] if len(left) == 3 else [])


class Bake:
    """Writes a city to the contract, face by face."""

    def __init__(self, tile="mayaguez", origin=ORIGIN, chunk=None):
        self.tile, self.origin = tile, origin
        self.chunk = chunk or {"far": 128.0, "near": 64.0, "cut": 64.0, "solid": 64.0}
        self.faces = {"far": [], "near": [], "cut": []}      # [corners, uv, layer, wall, accent, light, normal]
        self.solid = []
        self.buildings, self.doors, self.signs, self.relief = [], [], [], []
        self.raw = {}                                        # square -> what to do to its bytes before they are packed
        self.edit = lambda head, plan: None
        self.after = lambda d: None

    def face(self, part, pts, layer, uv=None, wall=0, acc=5, light=127, look=None, solid=False):
        """A flat face of 3 or 4 corners, looking along `look` (any vector on its front side)."""
        p = np.asarray(pts, float)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        n = n / np.linalg.norm(n)
        uv = np.asarray(uv if uv is not None else [[0, 1], [1, 1], [1, 0], [0, 0]][:len(p)], float)
        if n @ np.asarray(look, float) > 0:                  # clockwise seen from the front: cross . n < 0
            p, uv, n = p[::-1], uv[::-1], -n
        f = [p, uv, TILES.index(layer), wall, acc, light, -n]
        self.faces[part].append(f)
        if solid:
            self.hard(p)
        return f

    def hard(self, p):
        self.solid += [np.array([p[0], p[k], p[k + 1]]) for k in range(1, len(p) - 1)]

    def box(self, b, kind, q, y, layer="moldura", part="near", solid=False, open_to=None, listed=True, wall=0, acc=5):
        """An upright box over the plan quad q (its first side against the wall) from y[0] to y[1]; open_to: sides not drawn
        ("back": the first, "foot", "top")."""
        q = np.asarray(q, float)
        m = q.mean(0)
        lo, hi = (np.column_stack([q[:, 0], np.full(4, v), q[:, 1]]) for v in y)
        skip = {"back": 0}.get(open_to, open_to if isinstance(open_to, int) else -1)
        for k in range(4):
            j = (k + 1) % 4
            e = (q[k] + q[j]) / 2 - m
            if k != skip and np.linalg.norm(q[j] - q[k]) > 1e-6:
                self.face(part, [lo[k], lo[j], hi[j], hi[k]], layer, look=[e[0], 0, e[1]], solid=solid, wall=wall, acc=acc)
        if open_to != "top":
            self.face(part, hi, layer, look=[0, 1, 0], solid=solid, wall=wall, acc=acc)
        if open_to != "foot":
            self.face(part, lo, layer, look=[0, -1, 0], solid=solid, wall=wall, acc=acc)
        if listed:
            self.relief.append({"b": b, "kind": kind, "q": q.round(4).tolist(), "y": [float(y[0]), float(y[1])], "solid": solid})

    # ---- a house
    def house(self, poly, floors, storey, kind, roof, wall, accent, window, front, name="", door="puerta", porch=0.0, step=0.0,
              parapet=0.0, scan_h=None, skip=(), ridge=1.2, light=127, shop=None, terrace=0.0, bay=2.4, solid_bays=True):
        """`storey`: a height for all of them, or a list of one height each (that goes into the list of the plan, too)."""
        poly = [tuple(map(float, p)) for p in poly]
        each = list(storey) if isinstance(storey, (list, tuple)) else [storey] * floors
        Y = PLATE + np.concatenate([[0.0], np.cumsum(each)])
        b, h, n = len(self.buildings) + 1, float(sum(each)), len(poly)
        self.buildings.append({"b": b, "name": name, "type": kind, "floors": floors, "h": round(h, 4), "scan_h": scan_h if scan_h is not None else 5.115,
                               "roof": roof, "wall": wall, "accent": accent, "window": window, "front": front, "porch": porch,
                               "terrace": terrace, "poly": [list(p) for p in poly], **({"storeys": each} if isinstance(storey, (list, tuple)) else {})})
        top, storey = PLATE + h, each[0]
        for k in range(n):
            if k in skip:
                continue
            A, B = np.array(poly[k]), np.array(poly[(k + 1) % n])
            d = B - A
            L = float(np.hypot(*d))
            d = d / L
            out = np.array([d[1], -d[0]])
            m = max(1, int(round(L / bay)))
            at = lambda s, y, off=0.0: [A[0] + d[0] * s + out[0] * off, y, A[1] + d[1] * s + out[1] * off]
            for f in range(floors):
                y0, y1 = float(Y[f]), float(Y[f + 1])
                off = -porch if porch and k == front and f == 0 else -terrace if terrace and k == front and f == floors - 1 else 0.0
                for i in range(m):
                    s0, s1 = L * i / m, L * (i + 1) / m
                    lay = window if L > 1.6 else "liso"
                    if k == front and f == 0:
                        lay = door if i == m // 2 else (shop or lay)
                    self.face("far", [at(s0, y0 if f else 0.0, off), at(s1, y0 if f else 0.0, off), at(s1, y1, off), at(s0, y1, off)], lay,
                              uv=[[0, 1 if f else 1 + PLATE / storey], [1, 1 if f else 1 + PLATE / storey], [1, 0], [0, 0]], wall=wall, acc=accent, light=light,
                              look=[out[0], 0, out[1]])
                if off:                                       # the cheeks of a porch or a terrace, and the one's ceiling or the other's floor
                    y = y0 if f else 0.0
                    for s, way in ((0.0, 1), (L, -1)):
                        self.face("far", [at(s, y, off), at(s, y), at(s, y1), at(s, y1, off)], "liso", wall=wall, acc=accent,
                                  look=[d[0] * way, 0, d[1] * way], solid=True)
                    y, up = (y0, 1) if f else (y1, -1)
                    self.face("far", [at(0, y, off), at(L, y, off), at(L, y), at(0, y)], "liso", wall=wall, acc=accent, look=[0, up, 0], solid=True)
                self.hard([at(0, y0 if f else 0.0, off), at(L, y0 if f else 0.0, off), at(L, y1, off), at(0, y1, off)])
            if k == front:
                s = L * (m // 2 + 0.5) / m
                w, px = C.DOOR_TILES[door]
                if step:
                    q = [at(s - 0.75, 0)[::2], at(s + 0.75, 0)[::2], at(s + 0.75, 0, 0.3)[::2], at(s - 0.75, 0, 0.3)[::2]]
                    self.box(b, "step", q, [0.0, PLATE + step], "azotea", solid=True, open_to="foot")
                self.doors.append({"b": b, "name": name, "at": at(s, PLATE + step, -porch if porch else 0.0), "out": out.tolist(),
                                   "w": round(w / 256 * L / m, 4), "h": round((256 - px) / 256 * storey, 4), "kind": door, "step": step})
                if name:
                    y = PLATE + storey + 0.25 if floors > 1 else top - 0.25
                    self.signs.append({"b": b, "text": name, "at": at(L / 2, y, 0.02), "out": out.tolist(), "w": round(min(0.12 * len(name), L * 0.9), 3)})
        if terrace:                                           # the roof ends where the top storey does (front is side 0 of a rectangle)
            t = np.array(poly[3]) - np.array(poly[0])
            t = t / np.hypot(*t) * terrace
            poly = [tuple(np.array(poly[0]) + t), tuple(np.array(poly[1]) + t), poly[2], poly[3]]
        self.lid(poly, top, roof, wall, accent, parapet, ridge)
        return b

    def lid(self, poly, top, roof, wall, accent, parapet, ridge):
        n = len(poly)
        up = lambda p, y: [p[0], y, p[1]]
        if roof == "dos aguas" and n == 4:                    # a ridge over the middle of sides 1 and 3
            a, b, c, d = (np.array(p) for p in poly)
            r0, r1 = up((b + c) / 2, top + ridge), up((d + a) / 2, top + ridge)
            for q in ([up(a, top), up(b, top), r0, r1], [up(c, top), up(d, top), r1, r0]):
                self.face("far", q, "zinc", wall=wall, acc=accent, look=[0, 1, 0], solid=True)
            for p, q, r in ((b, c, r0), (d, a, r1)):
                o = np.array([(q - p)[1], -(q - p)[0]])
                self.face("far", [up(p, top), up(q, top), r], "liso", wall=wall, acc=accent, look=[o[0], 0, o[1]])
            return
        for t in ears(poly):
            self.face("far", [up(poly[i], top) for i in t], "azotea", uv=[np.array(poly[i]) / 2.4 for i in t], wall=wall, acc=accent, look=[0, 1, 0], solid=True)
        if parapet:
            e = np.roll(np.array(poly), -1, 0) - np.array(poly)
            o = np.stack([e[:, 1], -e[:, 0]], 1) / np.hypot(*e.T)[:, None]
            inn = []
            for k in range(n):
                m = o[k - 1] + o[k]
                m = m / np.linalg.norm(m)
                inn.append(np.array(poly[k]) - m * 0.15 / max(m @ o[k], 0.34))
            for k in range(n):
                a, b, x, y = np.array(poly[k]), np.array(poly[(k + 1) % n]), inn[k], inn[(k + 1) % n]
                look = np.array([o[k][0], 0, o[k][1]])
                self.face("far", [up(a, top), up(b, top), up(b, top + parapet), up(a, top + parapet)], "liso", wall=wall, acc=accent, look=look)
                self.face("far", [up(x, top), up(y, top), up(y, top + parapet), up(x, top + parapet)], "liso", wall=wall, acc=accent, look=-look)
                self.face("far", [up(a, top + parapet), up(b, top + parapet), up(y, top + parapet), up(x, top + parapet)], "moldura", wall=wall, acc=accent, look=[0, 1, 0])

    # ---- the files
    def write(self, d, scan):
        d = Path(d)
        d.mkdir(parents=True, exist_ok=True)
        sp = d / f"{self.tile}_scan.json"
        sp.write_text(json.dumps(scan))
        blob, parts = b"", {p: {} for p in ("far", "near", "cut", "solid")}
        for part, faces in self.faces.items():
            sq = {}
            for f in faces:
                m = f[0].mean(0)
                sq.setdefault(f"{math.floor(m[0] / self.chunk[part])},{math.floor(m[2] / self.chunk[part])}", []).append(f)
            for key, fs in sorted(sq.items()):
                V, U, W, I = [], [], [], []
                for p, uv, layer, wall, acc, light, n in fs:
                    r, g, z = (np.rint(127 * n) + 128).astype(int)
                    I += [len(V) + x for k in range(1, len(p) - 1) for x in (0, k, k + 1)]
                    V += p.tolist()
                    U += uv.tolist()
                    W += [[r + 256 * g + 65536 * z, layer + 32 * wall + 2048 * acc + 131072 * light]] * len(p)
                raw = [np.array(V, "<f4"), np.array(U, "<f4"), np.array(W, "<f4"), np.array(I, "<u4")]
                if (part, key) in self.raw or part in self.raw:
                    raw = self.raw.get((part, key), self.raw.get(part))(*raw)
                data = b"".join(x.tobytes() for x in raw)
                z = zlib.compress(data, 6)
                parts[part][key] = [len(blob), len(z), len(data), len(raw[0]), len(raw[3])]
                blob += z
        sq = {}
        for t in self.solid:
            m = t.mean(0)
            sq.setdefault(f"{math.floor(m[0] / self.chunk['solid'])},{math.floor(m[2] / self.chunk['solid'])}", []).append(t)
        for key, ts in sorted(sq.items()):
            data = np.array(ts, "<f4").tobytes()
            z = zlib.compress(data, 6)
            parts["solid"][key] = [len(blob), len(z), len(data), len(ts)]
            blob += z
        ground = np.zeros((20, 30, 4), np.uint8).tobytes()
        (d / f"isla_suelo_{self.tile}.rgba8").write_bytes(ground)
        (d / f"isla_casas_{self.tile}.bin").write_bytes(blob)
        (d / "isla_casas_tiles.json").write_text(json.dumps({"format": "edon-island-casas-tiles/1", "size": 256, "metres": [2.4, 2.7], "names": TILES}))
        sha = lambda b: hashlib.sha256(b).hexdigest()
        head = {"format": "edon-island-casas/1", "tile": self.tile, "origin": self.origin, "plate_y": PLATE, "scale": 2.5, "chunk": self.chunk,
                "paint": PAINT, "parts": parts, "near_m": 90.0, "doors": self.doors, "signs": self.signs,
                "ground": {"file": f"isla_suelo_{self.tile}.rgba8", "cell": 0.3, "x0": 0, "z0": 0, "nx": 30, "nz": 20, "sha256": sha(ground)},
                "counts": {"buildings": len(self.buildings)}, "inputs_sha256": {"scan": sha(sp.read_bytes())},
                "files": {f"isla_casas_{self.tile}.bin": sha(blob)}}
        plan = {"format": "edon-island-casas-plan/1", "tile": self.tile, "buildings": self.buildings, "relief": self.relief}
        self.edit(head, plan)
        (d / f"isla_casas_{self.tile}.json").write_text(json.dumps(head))
        (d / f"isla_casas_{self.tile}_plan.json").write_text(json.dumps(plan))
        self.after(d)
        return d, sp


# ---------------------------------------------------------------------------------------- the street
def quad(x0, x1, z0, z1):
    """In front of a wall that looks north: its first side on the wall at z0."""
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


X, Z = 96.0, 34.0                                         # local: the block of the Hotel Colonial
P1 = [(X, Z), (X + 7.2, Z), (X + 7.2, Z + 6), (X, Z + 6)]                       # its front looks north (-z)
P2 = [(X + 7.2, Z), (X + 12, Z), (X + 12, Z + 6), (X + 7.2, Z + 6)]             # wall to wall with the first
P3 = [(X + 14, Z), (X + 21.2, Z), (X + 21.2, Z + 7), (X + 14, Z + 7)]
P4 = [(X, Z - 10), (X + 4.8, Z - 10), (X + 4.8, Z - 12.5), (X + 9.6, Z - 12.5), (X + 9.6, Z - 5), (X, Z - 5)]    # across the street, an L


def street():
    """Four houses: a parapet, a balcony with a railing and a step; an awning; a porch; a pitched roof with eaves."""
    s = Bake()
    a = s.house(P1, 2, 2.7, "criollo", "parapeto", 0, 5, "postigos", 0, name="Hotel Colonial", step=0.12, parapet=0.6)
    y = PLATE + 2.7
    q = [(X + 0.6, Z), (X + 2.2, Z), (X + 2.2, Z - 0.8), (X + 0.6, Z - 0.8)]
    s.box(a, "balcony", q, [y - 0.15, y], "moldura")
    for u, v in ((q[1], q[2]), (q[2], q[3]), (q[3], q[0])):       # its railing: one pane a side, a hand in from the slab's edge
        c = np.mean(q, 0)
        u, v = (np.array(w) + np.sign(c - w) * [0.03, 0.03 if w[1] < Z else 0.0] for w in (u, v))
        n = np.array([(v - u)[1], -(v - u)[0]]) / np.hypot(*(v - u))
        s.face("cut", [[u[0], y, u[1]], [v[0], y, v[1]], [v[0], y + 1, v[1]], [u[0], y + 1, u[1]]], "hierro", look=[n[0], 0, n[1]], solid=True)
        s.relief.append({"b": a, "kind": "rail", "q": [u.tolist(), v.tolist(), (v - n * 0.005).tolist(), (u - n * 0.005).tolist()], "y": [y, y + 1.0], "solid": True})
    s.box(a, "cornice", [(X, Z), (X + 7.2, Z), (X + 7.2, Z - 0.2), (X, Z - 0.2)], [PLATE + 5.2, PLATE + 5.4], open_to="back")
    b = s.house(P2, 1, 3.1, "tienda", "azotea", 1, 6, "vitrina", 0, door="puerta_vidrio", scan_h=3.41)
    s.box(b, "awning", [(X + 7.4, Z), (X + 11.8, Z), (X + 11.8, Z - 0.9), (X + 7.4, Z - 0.9)], [PLATE + 2.5, PLATE + 2.6], "lona", open_to="back")
    c = s.house(P3, 2, 2.8, "portal", "cornisa", 2, 7, "persiana", 0, name="Casa Rosa", porch=1.2)
    for x in (X + 14.15, X + 16.4, X + 21.05):
        s.box(c, "post", [(x - 0.1, Z + 0.22), (x + 0.1, Z + 0.22), (x + 0.1, Z + 0.02), (x - 0.1, Z + 0.02)], [0.0, PLATE + 2.8], solid=True)
    d = s.house(P4, 1, 3.0, "bohio", "azotea", 3, 7, "tablas_ventana", 4, door="puerta", scan_h=3.41)
    s.box(d, "ac", [(X + 9.6, Z - 11), (X + 9.6, Z - 10.2), (X + 10.0, Z - 10.2), (X + 10.0, Z - 11)], [PLATE + 2.2, PLATE + 2.6], "placa", open_to="back")
    s.box(d, "tank", [(X + 1, Z - 6), (X + 2, Z - 6), (X + 2, Z - 7), (X + 1, Z - 7)], [PLATE + 3.0, PLATE + 4.0], "liso", open_to="foot")
    for i, (kind, roof, win) in enumerate((("ranch", "dos aguas", "corrida"), ("walk-up", "losa", "celosia"), ("mirador", "cuarto", "persiana"),
                                           ("taller", "teja", "rejas"))):
        x = X + 30 + 9 * i
        s.house([(x, Z), (x + 4.8, Z), (x + 4.8, Z + 5), (x, Z + 5)], 1 + i % 3, 2.8, kind, roof, i, 6, win, 0, terrace=1.5 if kind == "mirador" else 0.0,
                step=0.0)
    x = X + 30                                                 # the ranch's porch: a floor to step on, two posts and a roof
    s.doors[4].update(step=0.15, at=[s.doors[4]["at"][0], PLATE + 0.15, Z])
    s.box(5, "porch", quad(x + 0.1, x + 4.7, Z, Z - 1.6), [0.0, PLATE + 0.15], "azotea", solid=True, open_to="foot")
    for u in (x + 0.2, x + 4.4):
        s.box(5, "post", quad(u, u + 0.2, Z - 1.3, Z - 1.5), [PLATE + 0.15, PLATE + 2.4], "liso", solid=True)
    s.box(5, "porch", quad(x + 0.1, x + 4.7, Z, Z - 1.6), [PLATE + 2.4, PLATE + 2.5], "zinc", open_to="back")
    return s


def scan_of(s, heights=(9.3, 6.2, 9.3, 6.2, 6.2, 9.3, 12.4, 6.2)):
    """The scan this street would come from: placeholders for heights, as all of Mayaguez has."""
    out = []
    for b, h in zip(s.buildings, heights):
        out.append({"poly": [[x / 2.5, z / 2.5] for x, z in b["poly"]], "h": h, "name": b["name"], "type": "yes"})
        b["scan_h"] = round(h * 0.55, 4)
    road = [[(X - 30) / 2.5, (Z - 2.5) / 2.5], [(X + 40) / 2.5, (Z - 2.5) / 2.5]]
    return {"buildings": out, "roads": [{"pts": road, "kind": "residential", "name": "Calle de la Prueba"}]}


def check(tmp, s, scan=None, **k):
    scan = scan or scan_of(s)
    d, sp = s.write(tmp / "ter", scan)
    return C.run(d, s.tile, sp, d / "isla_casas_tiles.json", **k)


def wrong(rep):
    return json.dumps({k: v["bad"] for k, v in rep["checks"].items() if v["bad"]}, indent=1, ensure_ascii=False)


def test_a_sound_street_passes_every_check(tmp_path):
    rep = check(tmp_path, street())
    assert rep["passed"], wrong(rep)
    assert list(rep["checks"]) == ["format", "triangles", "plan", "neighbours", "scale", "ground", "solid", "budget", "variety", "names"]
    n = {k: v["numbers"] for k, v in rep["checks"].items()}
    assert n["plan"]["buildings"] == 8 and n["scale"]["doors"]["reached_from_the_street"] == 8 and n["names"]["readable"] == 2
    assert n["ground"]["wall_lines"]["open_porch"] > 10 and n["ground"]["wall_lines"]["set_back"] > 10      # one porch, one terrace
    assert n["neighbours"]["relief"]["listed"] == 16 and n["neighbours"]["low_over_the_street"]["steps"] > 0
    assert n["budget"]["cameras"]["50_maya_calle_hotel"]["draws"] > 3


# ---------------------------------------------------------------------------------------- one thing wrong at a time
def faces(s, part, x=None, z=None, y=None, look=None, near=0.02):
    """The faces of a part whose middle is at x, z or y (None: anywhere) and that look along `look`."""
    out = []
    for f in s.faces[part]:
        m = f[0].mean(0)
        if all(v is None or (v[0] - near <= m[a] <= v[1] + near if isinstance(v, tuple) else abs(m[a] - v) < near) for a, v in ((0, x), (1, y), (2, z))) \
                and (look is None or f[6] @ np.asarray(look, float) > 0.9):
            out.append(f)
    assert out, "no such face in the test's street"
    return out


def drop(s, part, fs):
    s.faces[part] = [f for f in s.faces[part] if not any(f is g for g in fs)]


def turn(f):
    f[0], f[1], f[6] = f[0][::-1], f[1][::-1], -f[6]


def soft(s, lo, hi):
    """No solid triangle whose middle is in the box."""
    s.solid = [t for t in s.solid if not ((t.mean(0) >= lo) & (t.mean(0) <= hi)).all()]


def edit(fn):
    def go(s):
        s.edit = fn
    return go


def raw(part, fn):
    def go(s):
        s.raw[part] = fn
    return go


def box(b, kind, q, y, **k):
    return lambda s: s.box(b, kind, q, y, **k)


def _nan(v, uv, u2, ix):
    v[5, 1] = np.nan
    return v, uv, u2, ix


def _index(v, uv, u2, ix):
    ix[7] = len(v)
    return v, uv, u2, ix


def _word(at, value):
    def fn(v, uv, u2, ix):
        u2[:4, at] = value
        return v, uv, u2, ix
    return fn


def _flip_byte(s):
    def go(d):
        p = d / "isla_casas_mayaguez.bin"
        b = bytearray(p.read_bytes())
        b[len(b) // 2] ^= 0xFF
        p.write_bytes(bytes(b))
    s.after = go


def _no_plan(s):
    s.after = lambda d: (d / "isla_casas_mayaguez_plan.json").unlink()


def _shift(head, plan):
    head["origin"] = [head["origin"][0] + 0.5] + head["origin"][1:]


def _offset(head, plan):
    e = head["parts"]["near"]
    k = next(iter(e))
    e[k][0] += 10 ** 7


def _other_scan(head, plan):
    head["inputs_sha256"] = {"scan": "0" * 64}


def _b(n, **k):
    return edit(lambda head, plan: plan["buildings"][n - 1].update(k))


def _door(n, fn):
    return edit(lambda head, plan: fn(next(d for d in head["doors"] if d["b"] == n)))


def _sign(n, fn):
    return edit(lambda head, plan: fn(head["signs"], next(d for d in head["signs"] if d["b"] == n)))


def _sliver(s):
    s.faces["near"].append([np.array([[X, 1, Z - 1], [X + 1, 1, Z - 1], [X + 2, 1, Z - 1.0]], float), np.zeros((3, 2)), 0, 0, 5, 127, np.array([0.0, 1, 0])])


def _twice(s):
    s.faces["far"].append(list(faces(s, "far", z=Z, look=[0, 0, -1])[0]))


def _wall_in(s):
    for f in faces(s, "far", z=Z + 6, x=(X, X + 7.2), look=[0, 0, 1]):
        turn(f)


def _no_normal(s):
    f = faces(s, "far", z=Z + 6, look=[0, 0, 1])[0]
    f[6] = -f[6]


def _box_in(s):
    n = len(s.faces["near"])
    s.box(5, "tank", quad(X + 32, X + 33, Z + 3, Z + 2), [PLATE + 3.45, PLATE + 4.4])
    for f in s.faces["near"][n:]:
        turn(f)


def _awning_without_underside(s):
    drop(s, "near", faces(s, "near", y=PLATE + 2.5, look=[0, -1, 0]))


def _tank_without_lid(s):
    drop(s, "near", faces(s, "near", y=PLATE + 4.0, look=[0, 1, 0]))


def _drop_building(head, plan):
    del plan["buildings"][4]


def _swap(head, plan):
    b = plan["buildings"]
    b[2], b[3] = b[3], b[2]


def _corner(s):
    s.buildings[5]["poly"][2][0] += 0.2


def _half_wall(s):
    drop(s, "far", faces(s, "far", z=Z + 6, x=(X, X + 7.2), y=(4, 5), look=[0, 0, 1]))


def _no_roof(s):
    drop(s, "far", faces(s, "far", y=PLATE + 3.1, look=[0, 1, 0]))


def _not_drawn(s):
    s.relief.append({"b": 6, "kind": "ac", "q": quad(X + 40, X + 40.5, Z, Z - 0.4), "y": [3.0, 3.5], "solid": False})


def _smaller(s):
    r = next(r for r in s.relief if r["kind"] == "awning")
    r["q"][2][1] = r["q"][3][1] = r["q"][2][1] - 0.4


def _unlisted(s):
    s.box(6, "ac", quad(X + 40, X + 40.5, Z, Z - 0.4), [3.0, 3.5], listed=False)


def _short_storey(s):
    s.house([(X + 70, Z), (X + 74.8, Z), (X + 74.8, Z + 5), (X + 70, Z + 5)], 3, 2.0, "torre", "losa", 5, 6, "rejas", 0)


def _narrow_door(s):
    s.house([(X + 70, Z), (X + 74.8, Z), (X + 74.8, Z + 5), (X + 70, Z + 5)], 1, 2.8, "torre", "losa", 5, 6, "rejas", 0, bay=1.6)


def _high_step(s):
    s.house([(X + 70, Z), (X + 74.8, Z), (X + 74.8, Z + 5), (X + 70, Z + 5)], 1, 3.4, "torre", "losa", 5, 6, "rejas", 0, step=0.5)


def _yard(s):
    """A door in a yard with a wall all round: no way out."""
    x = X + 39
    for q in (quad(x - 0.2, x, Z, Z - 2.0), quad(x + 4.8, x + 5.0, Z, Z - 2.0), quad(x - 0.2, x + 5.0, Z - 2.0, Z - 2.2)):
        s.box(6, "porch", q, [0.0, PLATE + 1.9], "liso", solid=True)


def _short_wall(s):
    for f in faces(s, "far", z=Z + 5, x=(X + 39, X + 43.8), y=(0, 2), look=[0, 0, 1]):
        f[0][f[0][:, 1] < 0.5, 1] = 0.4


def _bay_gone(s):
    drop(s, "far", faces(s, "far", z=Z + 5, x=(X + 39, X + 41.5), y=(3, 5), look=[0, 0, 1]))


def _on_the_neighbour(s):
    """A box listed for the first house that hangs on the second."""
    s.box(1, "ac", quad(X + 9, X + 9.6, Z, Z - 0.4), [PLATE + 2.75, PLATE + 3.0])


def _ghost(s):
    s.hard([[X + 3, 0, Z - 3], [X + 4, 0, Z - 3], [X + 4, 1.5, Z - 3], [X + 3, 1.5, Z - 3]])


def _way_in(s):
    soft(s, [X + 39, 0, Z + 4.99], [X + 43.8, 9, Z + 5.01])


def _porch_without_back(s):
    soft(s, [X + 14, 0, Z + 1.19], [X + 21.2, 2, Z + 1.21])


def _list_lies(solid, kind, b):
    def go(s):
        next(r for r in s.relief if r["kind"] == kind and r["b"] == b)["solid"] = solid
    return go


def _soft_balcony(s):
    """The list says the balcony is solid; it is not."""
    next(r for r in s.relief if r["kind"] == "balcony")["solid"] = True


def _no_back(part):
    """The wall behind the porch, or behind the terrace, is not drawn."""
    def go(s):
        drop(s, "far", faces(s, "far", z=Z + 1.2, look=[0, 0, -1]) if part == "porch" else faces(s, "far", z=Z + 1.5, look=[0, 0, -1]))
    return go


def _shutters(s):
    for f in faces(s, "far", x=(X, X + 7.2), z=(Z, Z + 6)):
        f[4] = 6


def _blind_front(s):
    s.buildings[5]["front"] = 2


def _against_the_neighbour(s):
    """A house with its door in the wall it shares with the one beside it."""
    s.house([(X + 61.8, Z), (X + 66.6, Z), (X + 66.6, Z + 5), (X + 61.8, Z + 5)], 1, 2.8, "torre", "losa", 5, 6, "rejas", 3, bay=5.0)


def _soft_roof(s):
    soft(s, [X + 39, 5.5, Z + 0.1], [X + 43.8, 5.7, Z + 4.9])


def _one_type(head, plan):
    for b in plan["buildings"][:5]:
        b["type"] = "criollo"


def _twins(s):
    s.house([(X + 70, Z), (X + 74.8, Z), (X + 74.8, Z + 5), (X + 70, Z + 5)], 1, 2.8, "taller", "teja", 3, 6, "rejas", 0)


def _hidden_twins(s):
    _twins(s)
    s.buildings[-1].update(type="torre", window="celosia")


def _all_signs_gone(head, plan):
    head["signs"] = []


def _wide(signs, g):
    g["w"] = 7.5


def _turned(signs, g):
    g["out"] = [-g["out"][0], -g["out"][1]]


def _elsewhere(signs, g):
    g["at"][0] += 8.0


def _hidden(s):
    """A second awning, right under the sign and far out: nobody in the street sees the name."""
    s.box(3, "canopy", quad(X + 14.2, X + 21.0, Z, Z - 3.0), [PLATE + 2.85, PLATE + 2.95], "lona", open_to="back")


def _tiny(signs, g):
    g["w"] = 0.4


def _slab(metres):
    """A wall right before the third house, as high as its sign: one reads the name only from between the two."""
    def go(s):
        s.box(3, "fin", quad(X + 13.0, X + 22.2, Z - metres, Z - metres - 0.2), [0.0, PLATE + 5.0], "liso", solid=True)
    return go


def side_of_the_porch(s, high, hole=None):
    """The porch of the third house looks out on its right, too: over the roof of a house `high` metres tall built there. With
    `hole` (z0, z1, y0, y1) that side is a wall instead, with that hole in it."""
    x = X + 21.2
    drop(s, "far", faces(s, "far", x=x, y=(0, 2.8)))
    look, top = [1, 0, 0], PLATE + 2.8
    wall = lambda z0, z1, y0, y1: s.face("far", [[x, y0, z0], [x, y0, z1], [x, y1, z1], [x, y1, z0]], "liso", wall=2, acc=7, look=look, solid=True)
    wall(Z + 1.2, Z + 7, 0.0, top)
    if hole:
        a, b, c, d = hole
        for q in ((Z, a, 0.0, top), (b, Z + 1.2, 0.0, top), (a, b, 0.0, c), (a, b, d, top)):
            if q[1] - q[0] > 1e-6 and q[3] - q[2] > 1e-6:
                wall(*q)
    s.house([(x, Z), (x + 3, Z), (x + 3, Z + 5), (x, Z + 5)], 1, high, "tienda", "azotea", 1, 6, "liso", -1, skip=(3,))


def _gap_over_the_porch(s):
    """The front of the upper floor begins 60 cm too high: over the porch one looks into the house."""
    for f in faces(s, "far", x=(X + 14, X + 21.2), y=(2.9, 5.6), z=Z, look=[0, 0, -1]):
        f[0][np.abs(f[0][:, 1] - (PLATE + 2.8)) < 1e-6, 1] += 0.6


def _side_of_the_terrace(s):
    """The third storey's side wall has a hole of 1 x 1 m where the terrace is."""
    x, y = X + 48, PLATE + 5.6
    drop(s, "far", [f for f in faces(s, "far", x=x, y=(5.7, 8.4), look=[-1, 0, 0])])
    for a, b, c, d in ((Z, Z + 0.2, y, y + 2.8), (Z + 1.2, Z + 5, y, y + 2.8), (Z + 0.2, Z + 1.2, y, y + 0.9), (Z + 0.2, Z + 1.2, y + 1.9, y + 2.8)):
        s.face("far", [[x, c, a], [x, c, b], [x, d, b], [x, d, a]], "liso", wall=2, acc=6, look=[-1, 0, 0])


def _under_the_terrace(s):
    """The front of the storey under the terrace is missing."""
    drop(s, "far", faces(s, "far", x=(X + 48, X + 52.8), y=(2.9, 5.6), z=Z, look=[0, 0, -1]))


def _half_open(s):
    """Before the porch of the third house a wall as high as its rail, drawn as a wall and not listed: it begins to open 1 m up."""
    s.face("far", [[X + 14, 0.0, Z], [X + 21.2, 0.0, Z], [X + 21.2, PLATE + 1.0, Z], [X + 14, PLATE + 1.0, Z]], "liso", wall=2, acc=7, look=[0, 0, -1], solid=True)


def _tower(s):
    """On the L's roof a wall that runs out over its notch with one end: its middle is still over the house."""
    y = PLATE + 3.0
    s.face("far", [[X + 6.9, y, Z - 10.5], [X + 4.2, y, Z - 10.5], [X + 4.2, y + 1, Z - 10.5], [X + 6.9, y + 1, Z - 10.5]], "liso", wall=3, acc=7, look=[0, 0, -1])


DEFECTS = {                                               # what is wrong: (check that must fail, what it must say, building or None, how)
    "a byte of the file changed": ("format", "SHA-256 is another", None, _flip_byte),
    "no plan file": ("format", "missing file", None, _no_plan),
    "made from another scan": ("format", "not made from this scan file", None, edit(_other_scan)),
    "another origin": ("format", "origin is not the tile's anchor", None, edit(_shift)),
    "a block past the end": ("format", "block outside the file", None, edit(_offset)),
    "not a number": ("format", "number that is not finite", None, raw("near", _nan)),
    "an index too high": ("format", "index out of range", None, raw("cut", _index)),
    "a layer nobody drew": ("format", "layer nobody drew", None, raw("near", _word(1, 31 + 131072 * 127))),
    "a paint too many": ("format", "paint that is not in the list", None, raw("near", _word(1, 23 + 32 * 40 + 131072 * 127))),
    "a short normal": ("format", "normal is not of length 1", None, raw("near", _word(0, 128 + 256 * 188 + 65536 * 128))),
    "a triangle without area": ("triangles", "no area", None, _sliver),
    "a normal that looks back": ("triangles", "normal and winding do not agree", 1, _no_normal),
    "a wall inside out": ("triangles", "wall looks into its building", 1, _wall_in),
    "the same face twice": ("triangles", "the same triangle twice", 1, _twice),
    "a plaque 4 mm off the wall": ("triangles", "flicker: far on near", 6, box(6, "sign", quad(X + 40, X + 41, Z, Z - 0.004), [3.0, 3.5])),
    "a cut pane 4 mm off the wall": ("triangles", "flicker: cut on far", 6,
                                     lambda s: s.face("cut", [[X + 40, 3, Z - 0.004], [X + 41, 3, Z - 0.004], [X + 41, 4, Z - 0.004], [X + 40, 4, Z - 0.004]], "hierro", look=[0, 0, -1])),
    "a box with its faces inside": ("triangles", "inside out", 5, _box_in),
    "an awning with no underside": ("triangles", "a face left out where the street sees it", 2, _awning_without_underside),
    "a tank with no lid": ("triangles", "a face left out where only a camera in the air sees it", 4, _tank_without_lid),
    "a building missing": ("plan", "buildings are not the scan's, once each and in order", None, edit(_drop_building)),
    "two buildings swapped": ("plan", "buildings are not the scan's, once each and in order", None, edit(_swap)),
    "a corner 20 cm off": ("plan", "corner off the scan's footprint", 6, _corner),
    "another name": ("plan", "name is another", 3, _b(3, name="Casa Azul")),
    "a wall lower than h": ("plan", "wall ends under h", 8, _b(8, h=3.4)),
    "a roof missing": ("plan", "no roof over it", 2, _no_roof),
    "scan_h of another scan": ("plan", "scan_h is not the scan's height x 0.55", 4, _b(4, scan_h=4.0)),
    "a balcony in the neighbour's wall": ("neighbours", "a piece in another building's footprint", 5,
                                          box(5, "fin", [(X + 34.8, Z + 2), (X + 34.8, Z + 1), (X + 39.6, Z + 1), (X + 39.6, Z + 2)], [3.0, 3.2])),
    "two awnings through each other": ("neighbours", "a piece through another building's piece", 2,
                                       box(1, "awning", quad(X + 6, X + 8, Z, Z - 0.6), [PLATE + 2.45, PLATE + 2.55], open_to="back")),
    "an awning at the height of a face": ("neighbours", "low over the street and not solid", 7,
                                          box(7, "awning", quad(X + 49, X + 52, Z, Z - 0.8), [1.5, 1.6], open_to="back")),
    "a piece on the list only": ("neighbours", "in `relief` but not drawn", 6, _not_drawn),
    "a piece in the mesh only": ("neighbours", "drawn but not in `relief`", 6, _unlisted),
    "a wall with one end over a notch": ("neighbours", "drawn but not in `relief`", 4, _tower),
    "a piece smaller than listed": ("neighbours", "drawn smaller than `relief` says", 2, _smaller),
    "storeys of 2 m": ("scale", "a storey lower than 2.2 m (h / floors)", 9, _short_storey),
    "fewer storeys listed than there are": ("scale", "storeys that are not the building's", 1, _b(1, storeys=[5.4])),
    "storeys that do not add up": ("scale", "storeys that are not the building's", 1, _b(1, storeys=[2.7, 2.5])),
    "a storey of 2.1 m on the list": ("scale", "storeys that are not the building's", 1, _b(1, storeys=[3.3, 2.1])),
    "storeys listed where they are not drawn": ("scale", "a storey drawn elsewhere than listed", 1, _b(1, storeys=[3.1, 2.3])),
    "storeys drawn 2 m high": ("scale", "a storey drawn lower than 2.2 m or over 6 m", 9, _short_storey),
    "a door of 0.67 m": ("scale", "a door drawn under 0.85 x 2.0 m", 9, _narrow_door),
    "a door listed wider than drawn": ("scale", "a door listed in another size than it is drawn", 5, _door(5, lambda d: d.update(w=1.4))),
    "a door listed where there is none": ("scale", "no door drawn where one is listed", 1, _door(1, lambda d: d["at"].__setitem__(0, d["at"][0] - 2.4))),
    "a door in the air": ("scale", "a door's foot is not at its step or the plate", 5, _door(5, lambda d: d["at"].__setitem__(1, 0.5))),
    "a door with a step nobody built": ("scale", "a door that does not open onto solid ground at its foot", 6, _door(6, lambda d: d.update(step=0.2, at=[d["at"][0], 0.22, d["at"][2]]))),
    "a step of half a metre": ("scale", "a step higher than the hero's 0.36 m", 9, _high_step),
    "a planter in front of a door": ("scale", "less than 0.6 m of free ground in front of a door", 6,
                                     box(6, "step", quad(X + 40, X + 43, Z - 0.4, Z - 0.8), [0.0, 0.9], solid=True)),
    "a door in a closed yard": ("scale", "no way from the street to a door", 6, _yard),
    "a door under 0.85 m on the list": ("scale", "a door under 0.85 x 2.0 m", 5, _door(5, lambda d: d.update(w=0.8))),
    "a door beside its wall": ("scale", "a door that is not on a wall of its building, or wider than it", 5, _door(5, lambda d: d["at"].__setitem__(2, Z - 0.5))),
    "a door into the neighbour": ("scale", "a door that opens into another building", 9, _against_the_neighbour),
    "a front with no door": ("scale", "no door on the wall said to be the front", 6, _blind_front),
    "a wall that ends over the plate": ("ground", "a wall that does not reach the plate", 6, _short_wall),
    "nothing behind the porch": ("ground", "no wall behind the porch", 3, _no_back("porch")),
    "nothing behind the terrace": ("ground", "no wall behind the terrace", 7, _no_back("terrace")),
    "a bay missing upstairs": ("ground", "a hole in a wall", 6, _bay_gone),
    "a hole in the side of a porch": ("ground", "a hole in a wall", 3, lambda s: side_of_the_porch(s, 2.3, (Z + 0.2, Z + 1.0, PLATE + 2.32, PLATE + 2.72))),
    "a slot in the side of a porch": ("ground", "a hole in a wall", 3, lambda s: side_of_the_porch(s, 2.3, (Z + 0.2, Z + 0.65, PLATE + 2.3, PLATE + 2.8))),
    "a slit along the side of a porch": ("ground", "a hole in a wall", 3, lambda s: side_of_the_porch(s, 2.3, (Z, Z + 1.2, PLATE + 2.3, PLATE + 2.5))),
    "a gap over a porch": ("ground", "a wall that does not reach the plate", 3, _gap_over_the_porch),
    "a hole in the side of a terrace": ("ground", "a hole in a wall", 7, _side_of_the_terrace),
    "no wall under a terrace": ("ground", "a hole in a wall", 7, _under_the_terrace),
    "a porch that opens a metre up": ("ground", "a hole in a wall", 3, _half_open),
    "a box in the air": ("ground", "floats", 6, box(6, "ac", quad(X + 40, X + 40.5, Z - 0.2, Z - 0.6), [3.0, 3.5])),
    "a box on the neighbour's wall": ("ground", "touches only another building", 1, _on_the_neighbour),
    "something solid nobody sees": ("solid", "solid where nothing is drawn", None, _ghost),
    "a bollard one walks through": ("solid", "drawn within the hero's reach but not solid", 6, box(6, "post", quad(X + 40, X + 40.2, Z - 0.5, Z - 0.7), [0.0, 1.0])),
    "a wall one walks through": ("solid", "a wall with a way through it", 6, _way_in),
    "a building one walks into": ("solid", "the street gets into a building", 6, _way_in),
    "a ray through a wall": ("solid", "a ray at a wall goes through it", 6, _way_in),
    "a porch with no wall behind": ("solid", "no solid wall behind the porch", 3, _porch_without_back),
    "a step that is not solid": ("solid", "a step that is not solid", 1, _list_lies(False, "step", 1)),
    "a balcony said to be solid": ("solid", "listed as solid but is not", 1, _soft_balcony),
    "a post said not to be solid": ("solid", "solid though the list says it is not", 5, _list_lies(False, "post", 5)),
    "a roof that is not solid": ("solid", "no solid roof: from above the inside looks like the street", 6, _soft_roof),
    "one type for most": ("variety", "one type is more than half the city", None, edit(_one_type)),
    "too few types": ("variety", "fewer than 6 types", None, edit(_one_type)),
    "twins side by side": ("variety", "too many buildings look like their neighbour", 9, _twins),
    "another colour than listed": ("variety", "the wall is painted another colour than the list says", 5, _b(5, wall=3)),
    "shutters of another colour": ("variety", "doors and shutters are painted another colour than the list says", 1, _shutters),
    "twins the list calls different": ("variety", "too many buildings are drawn like their neighbour", 9, _hidden_twins),
    "a sign missing": ("names", "a named building without its sign", 1, edit(_all_signs_gone)),
    "a sign with another name": ("names", "a sign that says something else", 3, _sign(3, lambda v, g: g.update(text="Casa Roja"))),
    "a sign wider than its wall": ("names", "a sign that is not on a wall of its building, or wider than it", 1, _sign(1, _wide)),
    "a sign that looks into the wall": ("names", "a sign that is not on a wall of its building, or wider than it", 1, _sign(1, _turned)),
    "a sign on the neighbour": ("names", "a sign that is not on a wall of its building, or wider than it", 1, _sign(1, _elsewhere)),
    "a sign with two lines of something else": ("names", "a sign whose lines are not its name", 1, _sign(1, lambda v, g: g.update(lines=["Hotel", "Colonia"]))),
    "a sign behind a canopy": ("names", "a sign nobody can read from outside", 3, _hidden),
    "a sign read only from under it": ("names", "a sign nobody can read from outside", 3, _slab(0.7)),
    "a sign for ants": ("names", "letters too small to read", 1, _sign(1, _tiny)),
}


def bigger(scan, s):
    """The scan with the houses a defect added."""
    for b in s.buildings[len(scan["buildings"]):]:
        scan["buildings"].append({"poly": [[x / 2.5, z / 2.5] for x, z in b["poly"]], "h": 9.3, "name": b["name"], "type": "yes"})
    return scan


@pytest.fixture(scope="module")
def anchors(tmp_path_factory):
    p = tmp_path_factory.mktemp("anchors") / "anchors_isla.json"
    p.write_text(json.dumps({"tiles": {"mayaguez": {"anchor": [ORIGIN[0], ORIGIN[2]], "tile_origin_y": ORIGIN[1]}}}))
    return p


@pytest.mark.parametrize("what", DEFECTS, ids=lambda x: x.replace(" ", "-"))
def test_each_defect_is_caught_by_its_check(tmp_path, anchors, what):
    name, says, b, plant = DEFECTS[what]
    s = street()
    scan = scan_of(s)
    plant(s)
    rep = check(tmp_path, s, bigger(scan, s), anchors=anchors)
    assert not rep["passed"] and name in rep["failed"], (what, rep["failed"])
    bad = rep["checks"][name]["bad"]
    assert says in bad, (what, list(bad))
    if b is not None:
        assert b in [o["b"] for o in bad[says]["first"]], (what, bad[says])


def test_the_scan_s_own_faults_are_counted_apart(tmp_path):
    """Two footprints that lie in each other in the scan: what comes of that is not the bake's."""
    s = street()
    s.house([(X + 60.8, Z + 1), (X + 65.6, Z + 1), (X + 65.6, Z + 6), (X + 60.8, Z + 6)], 1, 2.8, "torre", "losa", 5, 6, "corrida", 1)
    s.box(9, "cornice", [(X + 60.8, Z + 6), (X + 60.8, Z + 1), (X + 60.7, Z + 1), (X + 60.7, Z + 6)], [PLATE + 2.5, PLATE + 2.7], open_to="back")
    rep = check(tmp_path, s, bigger(scan_of(street()), s))
    assert rep["checks"]["plan"]["numbers"]["footprints_that_overlap_in_the_scan"] == {"8,9": pytest.approx(1.0, abs=0.01)}
    n = rep["checks"]["neighbours"]
    assert n["ok"] and n["numbers"]["from_the_scan"]["triangles_in_another_footprint"] > 0, n


def test_real_heights_are_kept_and_the_lowest_raised(tmp_path):
    """Santurce's heights are measured ones: kept, but for a shed of 1.65 m that becomes one storey."""
    s = street()
    s.tile = "santurce"
    h = [b["h"] / 0.55 for b in s.buildings]
    h[7] = 3.0
    rep = check(tmp_path / "kept", s, scan_of(s, h))
    n = rep["checks"]["plan"]
    assert n["ok"] and n["numbers"]["heights"]["kept"] == 7 and n["numbers"]["heights"]["raised_to_a_storey"] == 1, n
    h[0], h[1], h[4] = 7.0 / 0.55, 3.0, 2.4 / 0.55             # the second: 1.65 m, here 3.1: more than a storey for a shed; the fifth: a person fits
    s = street()
    s.tile = "santurce"
    bad = check(tmp_path / "lost", s, scan_of(s, h))["checks"]["plan"]["bad"]
    assert [o["b"] for o in bad["a real height was changed"]["first"]] == [1, 2, 5]


def test_a_level_of_old_san_juan_may_be_a_storey_to_stand_in(tmp_path, monkeypatch):
    """There the scan counts levels (3.1 m each): 0.5 + 2.65 m a level is right, for four at most, and never lower than the scan;
    1.7 m a level or another height is not. In another city, or past the last building so counted, metres are metres."""
    def town(tile, origin=(2126.58, 8.5, -1782.46)):
        s = Bake(tile, list(origin))
        for i, h in enumerate((5.8, 3.15, 5.8, 6.5, 11.1, 13.75, 11.1)):
            x, n = X + 6 * i, max(1, round(h / 2.8))
            s.house([(x, Z), (x + 4.8, Z), (x + 4.8, Z + 5), (x, Z + 5)], n, h / n, "criollo", "losa", i, 6, "persiana", 0)
        return s, scan_of(s, (6.2, 3.1, 6.2, 6.2, 15.5, 15.5, 31.0))
    wrong_ones = lambda rep: [o["b"] for o in rep["checks"]["plan"]["bad"]["a real height was changed"]["first"]]
    rep = check(tmp_path / "vsj", *town("vsj"))
    assert rep["checks"]["plan"]["numbers"]["heights"]["a_storey_for_each_level"] == 4 and wrong_ones(rep) == [4, 6, 7]
    monkeypatch.setattr(C, "LEVEL_COUNTS", {"vsj": 2})
    assert wrong_ones(check(tmp_path / "two", *town("vsj"))) == [3, 4, 5, 6, 7]
    assert 1 in wrong_ones(check(tmp_path / "santurce", *town("santurce", (2472.24, 5.5, -1319.74))))


def test_a_long_name_on_two_lines_is_read_by_its_longest_line(tmp_path):
    narrow = lambda **k: _sign(3, lambda v, g: g.update(w=0.30, **k))
    for name, plant, ok in (("one", narrow(), False), ("two", narrow(lines=["Casa", "Rosa"]), True)):
        s = street()
        plant(s)
        assert ("letters too small to read" not in check(tmp_path / name, s)["checks"]["names"]["bad"]) == ok, name


def test_a_neighbour_on_the_front_s_line_is_not_the_terrace_s_wall(tmp_path):
    """Its back stands before a terrace's opening, in the very line of the front: the wall set back is still looked for behind."""
    s = street()
    x = X + 30 + 9 * 2                                         # the house with the terrace
    s.house([(x + 3.4, Z - 2), (x + 4.8, Z - 2), (x + 4.8, Z), (x + 3.4, Z)], 3, 2.8, "torre", "losa", 5, 6, "rejas", 0)
    rep = check(tmp_path / "sound", s, bigger(scan_of(street()), s))["checks"]["ground"]
    assert not [w for w in rep["bad"] if "terrace" in w], rep["bad"]
    drop(s, "far", [f for f in faces(s, "far", z=Z + 1.5) if x < f[0].mean(0)[0] < x + 4.8 and f[0].mean(0)[1] > 5.6])
    bad = check(tmp_path / "gone", s, bigger(scan_of(street()), s))["checks"]["ground"]["bad"]
    assert 7 in [o["b"] for w in bad if "behind the terrace" in w for o in bad[w]["first"]], bad


def sound(tmp_path, s, name, words=""):
    """The faults a check finds that speak of `words`, in a town with houses added."""
    bad = check(tmp_path, s, bigger(scan_of(street()), s))["checks"][name]["bad"]
    return {w: v for w, v in bad.items() if words in w}


def test_a_porch_open_over_a_lower_neighbour_is_no_hole(tmp_path):
    s = street()
    side_of_the_porch(s, 2.3)
    assert not sound(tmp_path, s, "ground")


def test_a_wall_set_back_is_looked_for_only_inside_its_house(tmp_path):
    """The house gets narrower behind its front: beside that corner one looks along the terrace and out of the house."""
    s = street()
    x, y = X + 70, PLATE + 2.8
    s.house([(x, Z), (x + 4.8, Z), (x + 4.8, Z + 5), (x + 1.5, Z + 5)], 2, 2.8, "torre", "losa", 5, 6, "rejas", 0, terrace=1.5)
    drop(s, "far", faces(s, "far", x=(x, x + 4.8), z=Z + 1.5, look=[0, 0, -1]))
    s.face("far", [[x + 0.45, y, Z + 1.5], [x + 4.8, y, Z + 1.5], [x + 4.8, y + 2.8, Z + 1.5], [x + 0.45, y + 2.8, Z + 1.5]], "rejas", wall=5, acc=6, look=[0, 0, -1], solid=True)
    assert not sound(tmp_path, s, "ground", "terrace")


def test_a_brow_is_not_the_wall_behind_a_terrace(tmp_path):
    """Over the terrace's windows a brow juts out 20 cm, just where the wall is looked for: the wall is behind it."""
    s = street()
    x = X + 30 + 9 * 2
    s.box(7, "brow", quad(x + 0.05, x + 4.75, Z + 1.5, Z + 1.3), [PLATE + 8.4 - 0.5, PLATE + 8.4 - 0.4], open_to="back")
    assert not sound(tmp_path, s, "ground", "terrace")


@pytest.mark.parametrize("storeys, k", [([3.2, 2.4], dict(porch=1.2)), ([2.4, 3.2], dict(terrace=1.5))], ids=["porch", "terrace"])
def test_storeys_of_two_heights_are_measured_as_listed(tmp_path, storeys, k):
    """A porch as high as a high ground floor, a terrace as high as a high top floor: no holes, and drawn where the list says."""
    s = street()
    x = X + 70
    s.house([(x, Z), (x + 4.8, Z), (x + 4.8, Z + 6), (x, Z + 6)], 2, storeys, "torre", "losa", 5, 6, "rejas", 0, **k)
    rep = check(tmp_path, s, bigger(scan_of(street()), s))["checks"]
    assert not rep["ground"]["bad"] and not [w for w in rep["scale"]["bad"] if "listed" in w and "storey" in w], (rep["ground"]["bad"], rep["scale"]["bad"])


def test_what_stands_on_a_step_or_on_the_roof_is_no_storey(tmp_path):
    """A door drawn from its step up, and the door of a room on the roof: neither is a floor the list has to name."""
    s = street()
    for x, y in ((X + 40, PLATE + 0.3), (X + 40, PLATE + 5.6 + 0.15)):
        s.face("near", [[x, y, Z - 0.03], [x + 2.4, y, Z - 0.03], [x + 2.4, y + 2.5, Z - 0.03], [x, y + 2.5, Z - 0.03]], "puerta", wall=1, acc=6, look=[0, 0, -1])
    assert not sound(tmp_path, s, "scale", "elsewhere than listed")


def test_a_tower_over_the_house_next_door_is_seen(tmp_path):
    """Its owner is only guessed there, so its distance is not measured; but it is in another building's footprint."""
    s = street()
    y = PLATE + 5.4 + 0.7
    s.face("far", [[X + 5.2, y, Z + 3], [X + 7.7, y, Z + 3], [X + 7.7, y + 1, Z + 3], [X + 5.2, y + 1, Z + 3]], "liso", wall=3, acc=7, look=[0, 0, -1])
    assert not check(tmp_path, s)["checks"]["neighbours"]["ok"]


def test_a_sign_is_read_from_across_a_lane(tmp_path):
    s = street()
    _slab(1.3)(s)
    assert not sound(tmp_path, s, "names", "read from outside")


def test_a_strip_of_roof_on_the_line_between_two_houses_may_be_either_s(tmp_path):
    """Eight centimetres of the second house's roof along the first: its middle lies on both, so whose it is can only be guessed."""
    s = street()
    s.face("far", [[X + 7.2, PLATE + 3.15, Z + 1], [X + 7.28, PLATE + 3.15, Z + 2], [X + 7.2, PLATE + 3.15, Z + 3]], "azotea", look=[0, 1, 0])
    assert not sound(tmp_path, s, "neighbours", "not in `relief`")


@pytest.mark.parametrize("small, wide", [(65536, 0), (300, 1)], ids=["all small", "some large"])
def test_small_pieces_have_indices_of_two_bytes(tmp_path, monkeypatch, small, wide):
    monkeypatch.setattr(C, "SHORT_INDEX", small)
    rep = check(tmp_path, street())["checks"]["budget"]["numbers"]
    parts = json.loads((tmp_path / "ter/isla_casas_mayaguez.json").read_text())["parts"]
    v = [v for p in ("far", "near", "cut") for v in parts[p].values()]
    assert any(n[3] >= small for n in v) == bool(wide)
    assert rep["buffers_mb"] == pytest.approx(sum(28 * n[3] + (2 if n[3] < small else 4) * n[4] for n in v) / 1048576, abs=6e-5)


def test_the_budget_is_counted_as_drawn(tmp_path, monkeypatch):
    s = street()
    s.chunk = {"far": 2.0, "near": 2.0, "cut": 2.0, "solid": 64.0}
    rep = check(tmp_path / "many", s)["checks"]["budget"]
    assert "more than 160 draw calls (calle)" in rep["bad"] or rep["numbers"]["cameras"]["52_maya_calle_farmacia"]["draws"] > 100
    monkeypatch.setattr(C, "TRIS", {"calle": 50, "aire": 50})
    monkeypatch.setattr(C, "BUFFER_MB", 0.01)
    monkeypatch.setattr(C, "V2_MB", -4.0)
    bad = check(tmp_path / "much", street())["checks"]["budget"]["bad"]
    assert {"more than 50 triangles (calle)", "more than 24 MB of buffers", "more than 16 MB of pictures over exterior v2's"} <= set(bad)


def test_a_block_alone_and_the_command_line(tmp_path, anchors):
    """--block: only the houses in the box; exit codes 0 (all holds), 3 (something does not), 2 (asked wrongly)."""
    s = street()
    _half_wall(s)                                             # the first house has a hole
    scan = scan_of(s)
    d, sp = s.write(tmp_path / "ter", scan)
    x, z = ORIGIN[0] + X, ORIGIN[2] + Z
    go = lambda *a: subprocess.run([sys.executable, str(MAP / "island_casas_check.py"), str(d), "mayaguez", "--scan", str(sp), "--anchors", str(anchors), *a],
                                   capture_output=True, text=True, timeout=60)
    r = go("--json", str(tmp_path / "out.json"), "--ref", "v2")
    assert r.returncode == 3 and "a hole in a wall" in r.stdout, r.stdout + r.stderr
    rep = json.loads((tmp_path / "out.json").read_text())
    assert rep["failed"] == ["ground", "solid"] and rep["before_v2"]["door_w_h_m"] == [0.35, 0.55]
    r = go("--block", f"{x + 13},{z - 1},{x + 80},{z + 8}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert go("--block", "1,2,3").returncode == 2
    assert subprocess.run([sys.executable, str(MAP / "island_casas_check.py"), str(tmp_path / "nowhere"), "mayaguez", "--scan", str(sp)],
                          capture_output=True, timeout=60).returncode == 2
