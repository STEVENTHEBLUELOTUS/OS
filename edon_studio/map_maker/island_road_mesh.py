"""The island's roads as meshes (V9.13, island loop 3): pavement with its markings' coordinates, gravel, crossings with
rounded corners, bridges with parapets and piers, medians and guard rails, out of the network island_roads.py laid.

write(net, field, road, out) puts beside the terrain files:
  isla_roads.bin / isla_roads.json     the meshes, in squares of CHUNK metres, each one zlib block (roads.gd loads them)
  isla_roadnet.bin / isla_roadnet.json the network itself: stations of every road, its kind, route number and name, and what
                                       meets at every junction (the map, the signs, the driver that tests the roads)
  isla_road.u8                         metres past the nearest pavement's edge on the terrain's grid, (m + 8) / 16 * 255: roads
                                       too far off to be meshes are painted on the ground from it

Orientation: x east, y up, z south; a strip's left line comes first as the road runs, which makes its upper side the front
in Godot (clockwise). numpy and scipy only."""
from __future__ import annotations

import json
import math
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import island_roads as R  # noqa: E402

CHUNK = 128.0
LAYERS = ["asfalto", "hormigon", "grava", "defensa", "baranda", "mediana"]
ASFALTO, HORMIGON, GRAVA, DEFENSA, BARANDA, MEDIANA = range(6)
STOP_A, STOP_B, PASS, NOLINES = 4, 8, 16, 32          # beside the kind (0..3) in a vertex's second tag byte
SOLID, RAIL = 0, 1                                      # rails are bodies of their own: a person may climb one
NEAR, DECK = 0, 2                                       # added to those: a bridge's parts are drawn from much farther off
SHOULDER_DROP, SKIRT_DROP = 0.05, 1.35                  # the gravel's outer edge under the pavement; its foot under that
PARAPET, PARAPET_W = 0.82, 0.32
SLAB = 0.6
FALL = 2.0                                              # ground this far under the road beside it asks for a rail
MEDIAN_W, MEDIAN_H = 0.8, 0.18


# ---------------------------------------------------------------------------------------------- triangles
class Soup:
    """Triangles as they come: positions, normals, uv (metres across, metres along), tags (layer, kind and flags, metres
    to the road's two ends x 4) and what each belongs to."""

    def __init__(self):
        self.P, self.N, self.U, self.T, self.G = [], [], [], [], []

    def tris(self, p, n, uv, tag, group):
        if len(p):
            self.P.append(np.asarray(p, np.float32))
            self.N.append(np.asarray(n, np.float32))
            self.U.append(np.asarray(uv, np.float32))
            self.T.append(np.asarray(tag, np.uint8))
            self.G.append(np.broadcast_to(np.asarray(group, np.uint8), (len(p),)).copy())

    def strip(self, U, V, u, v, s, layer, kind=0, s0=0.0, s1=None, group=SOLID):
        """The surface between a left line U and a right line V (n x 3); u, v: metres across at each; s: metres along.
        kind and group may be given for every stretch."""
        U, V = np.asarray(U, float), np.asarray(V, float)
        n = len(U)
        if n < 2:
            return
        a, t = V - U, np.gradient(0.5 * (U + V), axis=0)
        nn = np.cross(a, t)
        l = np.linalg.norm(nn, axis=1)
        if (l < 1e-6).any():
            good = np.flatnonzero(l >= 1e-6)
            if not len(good):
                return
            nn = nn[good[np.abs(good[:, None] - np.arange(n)).argmin(0)]]
            l = np.linalg.norm(nn, axis=1)
        nn /= l[:, None]
        s = np.asarray(s, float)
        u, v = np.broadcast_to(u, n), np.broadcast_to(v, n)
        q = np.arange(n - 1)
        rows = [(U, u, q), (U, u, q + 1), (V, v, q + 1), (U, u, q), (V, v, q + 1), (V, v, q)]
        P = np.stack([A[i] for A, _, i in rows], 1).reshape(-1, 3, 3)
        N = np.stack([nn[i] for _, _, i in rows], 1).reshape(-1, 3, 3)
        W = np.stack([np.stack([w[i], s[i]], 1) for _, w, i in rows], 1).reshape(-1, 3, 2)
        end = s[-1] if s1 is None else s1
        T = np.zeros((*W.shape[:2], 4), np.uint8)
        T[..., 0] = layer
        T[..., 1] = np.repeat(np.broadcast_to(kind, n - 1), 2)[:, None]
        T[..., 2] = np.rint(np.clip(W[..., 1] - s0, 0, 63.75) * 4)
        T[..., 3] = np.rint(np.clip(end - W[..., 1], 0, 63.75) * 4)
        g = np.repeat(np.broadcast_to(group, n - 1), 2)
        face = np.cross(P[:, 2] - P[:, 0], P[:, 1] - P[:, 0])
        ok = (np.linalg.norm(face, axis=1) > 1e-5) & ((face * N.sum(1)).sum(1) > 0)    # not where an inner line folds back
        self.tris(P[ok], N[ok], W[ok], T[ok], g[ok])

    def flat(self, P, tri, layer, kind=NOLINES, group=SOLID, up=True, uv=None):
        """A level or plane polygon's triangles (indices into P), its front up, or down."""
        P = np.asarray(P, float)
        t = np.asarray(tri, int).reshape(-1, 3)
        if not len(t):
            return
        t = t if up else t[:, ::-1]
        q = P[t]
        n = np.cross(q[:, 2] - q[:, 0], q[:, 1] - q[:, 0])
        ok = np.linalg.norm(n, axis=1) > 1e-5
        q, n, t = q[ok], n[ok], t[ok]
        if not len(t):
            return
        n /= np.linalg.norm(n, axis=1)[:, None]
        w = P[:, [0, 2]] if uv is None else np.asarray(uv, float)
        T = np.zeros((len(t), 3, 4), np.uint8)
        T[..., 0], T[..., 1] = layer, kind
        self.tris(q, np.repeat(n[:, None], 3, 1), w[t], T, group)

    def quad(self, a, b, c, d, layer, group=SOLID, uv=None):
        """One plane face, its corners clockwise as seen from its front."""
        P = np.array([a, b, c, d], float)
        w = np.hypot(*(P[1] - P[0])[[0, 2]]) + abs(P[1, 1] - P[0, 1]), np.linalg.norm(P[2] - P[1])
        uv = np.array([[0, 0], [w[0], 0], [w[0], w[1]], [0, w[1]]]) if uv is None else uv
        self.flat(P, [[0, 1, 2], [0, 2, 3]], layer, group=group, uv=uv)

    def box(self, c, r, t, w, l, y0, y1, layer=HORMIGON, group=SOLID, under=False):
        """An upright box round c [x, z]: w wide along r, l long along t, from y0 to y1; four sides, and its underside."""
        c, r, t = np.asarray(c, float), np.asarray(r, float) * w / 2, np.asarray(t, float) * l / 2
        k = [c - r - t, c + r - t, c + r + t, c - r + t]
        area = sum(k[i][0] * k[(i + 1) % 4][1] - k[(i + 1) % 4][0] * k[i][1] for i in range(4))
        k = k if area > 0 else k[::-1]                      # clockwise from above
        for i in range(4):
            a, b = k[i], k[(i + 1) % 4]
            self.quad([b[0], y0, b[1]], [b[0], y1, b[1]], [a[0], y1, a[1]], [a[0], y0, a[1]], layer, group)
        if under:
            self.flat([[q[0], y0, q[1]] for q in k], [[0, 1, 2], [0, 2, 3]], layer, group=group, up=False)

    def all(self):
        if not self.P:
            z = np.zeros
            return z((0, 3, 3), np.float32), z((0, 3, 3), np.float32), z((0, 3, 2), np.float32), z((0, 3, 4), np.uint8), z(0, np.uint8)
        return tuple(np.concatenate(q) for q in (self.P, self.N, self.U, self.T, self.G))


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def ears(p):
    """A simple polygon [x, z], clockwise from above, cut into triangles (ear clipping); None if it crosses itself."""
    p = np.asarray(p, float)
    ix = list(range(len(p)))
    out = []
    while len(ix) > 3:
        best = None
        for k in range(len(ix)):
            a, b, c = ix[k - 1], ix[k], ix[(k + 1) % len(ix)]
            area = _cross(p[b] - p[a], p[c] - p[a])
            if area < -1e-9:
                continue
            q = p[[i for i in ix if i not in (a, b, c)]]
            inside = (_cross(p[b] - p[a], q - p[a]) > 1e-9) & (_cross(p[c] - p[b], q - p[b]) > 1e-9) & (_cross(p[a] - p[c], q - p[c]) > 1e-9)
            if inside.any():
                continue
            shape = area / max(np.hypot(*(p[c] - p[a])) ** 2, 1e-9)              # the fattest ear first: no slivers
            if best is None or shape > best[0]:
                best = (shape, k, area)
        if best is None:
            return None
        _, k, area = best
        if area > 1e-7:
            out.append((ix[k - 1], ix[k], ix[(k + 1) % len(ix)]))
        ix.pop(k)
    if _cross(p[ix[1]] - p[ix[0]], p[ix[2]] - p[ix[0]]) > 1e-7:
        out.append(tuple(ix))
    return out


def simple(p):
    """Whether a closed polygon runs clockwise and nowhere through itself."""
    p = np.asarray(p, float)
    n = len(p)
    q = np.roll(p, -1, 0)
    if _cross(p, q).sum() <= 0:
        return False
    i, j = np.triu_indices(n, 2)
    ok = ~((i == 0) & (j == n - 1))
    i, j = i[ok], j[ok]
    a, b, c, d = p[i], q[i], p[j], q[j]
    s = lambda u, v, w: _cross(v - u, w - u)
    return not ((s(a, b, c) * s(a, b, d) < -1e-9) & (s(c, d, a) * s(c, d, b) < -1e-9)).any()


# ---------------------------------------------------------------------------------------------- a road's own stations
def _curve(p, sub=4):
    """The line through its points without corners (Catmull and Rom's), `sub` steps a stretch; the heights straight."""
    q = np.concatenate([2 * p[:1] - p[1:2], p, 2 * p[-1:] - p[-2:-1]])
    t = np.arange(sub) / sub
    a, b, c, d = (q[k:len(q) - 3 + k, None, :2] for k in range(4))
    t = t[None, :, None]
    xz = 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
    y = p[:-1, None, 2] + (p[1:, None, 2] - p[:-1, None, 2]) * t[..., 0]
    out = np.concatenate([np.concatenate([xz, y[..., None]], 2).reshape(-1, 3), p[-1:]])
    return out


def _few(p, keep, tol=0.045, most=16.0, side=None):
    """Which points of the line are needed: those in keep, and enough others to stay within tol (heights count double).
    side: how far off its middle its edges run at each point [x, z]: they stay within tol too."""
    q = p * [1, 1, 2.0]
    if side is not None:
        q = np.column_stack([q, p[:, :2] + side, p[:, :2] - side])
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
    on = np.zeros(len(p), bool)
    on[list(keep)] = on[0] = on[-1] = True
    k = np.flatnonzero(on)
    todo = list(zip(k[:-1], k[1:]))
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        u = q[b] - q[a]
        l = max(float(u @ u), 1e-12)
        w = q[a + 1:b] - q[a]
        d = np.linalg.norm(w - np.clip(w @ u / l, 0, 1)[:, None] * u, axis=1)
        m = int(d.argmax())
        if d[m] <= tol and s[b] - s[a] <= most:
            continue
        m = a + 1 + m if d[m] > tol else (a + b) // 2
        on[m] = True
        todo += [(a, m), (m, b)]
    return np.flatnonzero(on)


def _runs(on):
    d = np.diff(np.concatenate([[0], np.asarray(on).astype(int), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def _tidy_runs(on, s, gap, short):
    """Runs of a mask joined over holes shorter than gap metres; runs shorter than `short` dropped."""
    on = np.asarray(on).copy()
    for a, b in _runs(~on):
        if a > 0 and b < len(on) and s[b] - s[a - 1] < gap:
            on[a:b] = True
    for a, b in _runs(on):
        if s[b - 1] - s[a] < short:
            on[a:b] = False
    return on


class Line:
    """One road ready to be drawn: its stations between the two crossings it runs between."""

    def __init__(self, e, field):
        p = np.asarray(e["p"], float)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
        self.kind, self.hw = e["kind"], R.WIDTH[e["kind"]] / 2
        ia, ib = int(np.abs(s - e["mouth"][0]).argmin()), int(np.abs(s - (s[-1] - e["mouth"][1])).argmin())
        self.ia, self.ib = ia, max(ib, ia)
        sub = 4
        P = _curve(p, sub) if len(p) > 2 else R._even(p, 1.0)
        if len(p) <= 2:                                     # one stretch: straight
            P = np.concatenate([p[:1], p[-1:]])
            deck = np.array([bool(e["deck"].any())] * 2)
            keep = {0, 1}
            self.a, self.b = 0, 1
        else:
            deck = np.zeros(len(P), bool)
            for a, b in _runs(e["deck"]):
                deck[a * sub:(b - 1) * sub + 1] = True
            self.a, self.b = ia * sub, self.ib * sub
            keep = {self.a, self.b}
            for a, b in _runs(deck):
                keep |= {a, b - 1}
        t = np.gradient(P[:, :2], axis=0)
        t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
        r = np.stack([-t[:, 1], t[:, 0]], 1)
        S = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P[:, :2], axis=0).T))])
        rail, drop = {}, {}
        for side in (-1, 1):
            q = P[:, :2] + side * r * (self.hw + 5.0)
            fall = P[:, 2] - np.nan_to_num(field.height(q[:, 0], q[:, 1]), nan=3.0)
            m = _tidy_runs((fall > FALL) & ~deck, S, 14.0, 9.0) & ~deck
            m[:self.a] = m[self.b + 1:] = False
            rail[side] = m
            for a, b in _runs(m):
                keep |= {a, b - 1}
            q = P[:, :2] + side * r * (self.hw + R.SHOULDER + R.SKIRT)
            g = np.nan_to_num(field.height(q[:, 0], q[:, 1]), nan=3.0)
            drop[side] = np.clip(P[:, 2] - SHOULDER_DROP - g + 0.35, SKIRT_DROP, 6.0)
        k = _few(P, {q for q in keep if 0 <= q < len(P)}, 0.07, side=r * self.hw)
        self.a, self.b = int(np.searchsorted(k, self.a)), int(np.searchsorted(k, self.b))
        self.P, self.r, self.t, self.S, self.deck = P[k], r[k], t[k], S[k], deck[k]
        self.rail = {q: v[k] for q, v in rail.items()}
        self.drop = {q: v[k] for q, v in drop.items()}
        self.bend = np.minimum(R._radius(P[:, :2], 8 if len(P) > 24 else 2), 1e4)[k]

    def at(self, o, dy=0.0, i=slice(None)):
        """The line `o` metres right of the middle, dy above the road."""
        o = np.broadcast_to(o, len(self.P))[i]
        return np.column_stack([self.P[i, 0] + o * self.r[i, 0], self.P[i, 2] + np.broadcast_to(dy, len(self.P))[i],
                                self.P[i, 1] + o * self.r[i, 1]])


# ---------------------------------------------------------------------------------------------- what stands on the ground
def _side(m: Soup, E, out, side, s, drop, group=SOLID):
    """The gravel past a pavement's edge E (n x 3), `out` the way off the road, side 1 right or -1 left of the way it runs."""
    o = np.column_stack([out[:, 0], np.zeros(len(out)), out[:, 1]])
    S = E + o * R.SHOULDER - [0, SHOULDER_DROP, 0]
    F = E + o * (R.SHOULDER + R.SKIRT) - np.column_stack([np.zeros(len(E)), SHOULDER_DROP + drop, np.zeros(len(E))])
    w = R.SHOULDER + np.hypot(R.SKIRT, drop)
    if side > 0:
        m.strip(E, S, 0.0, R.SHOULDER, s, GRAVA, group=group)
        m.strip(S, F, R.SHOULDER, w, s, GRAVA, group=group)
    else:
        m.strip(S, E, R.SHOULDER, 0.0, s, GRAVA, group=group)
        m.strip(F, S, w, R.SHOULDER, s, GRAVA, group=group)


def _end(m: Soup, E, out, along, drop, ground, group=SOLID):
    """The open end of a road's bank where a bridge begins: a face across it, down into the ground. E: the pavement's left
    and right edge there; out: 1 to face the way the road runs, -1 back."""
    l, r = np.asarray(E[0], float), np.asarray(E[1], float)
    u = (r - l) / max(np.linalg.norm(r - l), 1e-9)
    low = min(l[1] - SHOULDER_DROP - max(drop), ground - 0.5)
    q = [l - u * (R.SHOULDER + R.SKIRT) - [0, SHOULDER_DROP + drop[0], 0], l - u * R.SHOULDER - [0, SHOULDER_DROP, 0], l, r,
         r + u * R.SHOULDER - [0, SHOULDER_DROP, 0], r + u * (R.SHOULDER + R.SKIRT) - [0, SHOULDER_DROP + drop[1], 0]]
    q += [np.array([q[5][0], low, q[5][2]]), np.array([q[0][0], low, q[0][2]])]
    P = np.array(q)
    w = (P - l) @ u
    tri = [(0, 1, 7), (1, 2, 7), (2, 3, 7), (3, 6, 7), (3, 4, 6), (4, 5, 6)]     # clockwise seen from ahead of the road's way? see flat
    front = np.array(along) * out
    nn = np.cross(P[6] - P[2], P[3] - P[2])
    if nn @ [front[0], 0, front[1]] < 0:
        tri = [t[::-1] for t in tri]
    m.flat(P, tri, HORMIGON, group=group, uv=np.column_stack([w, P[:, 1]]))


def _rail(m: Soup, E, out, along, s, group):
    """A guard rail on the gravel beside a pavement's edge E, both its sides, and a post every 4 metres."""
    o = np.column_stack([out[:, 0], np.zeros(len(out)), out[:, 1]])
    B = E + o * 0.85
    lo, hi = B + [0, 0.42, 0], B + [0, 0.74, 0]
    right = R._sides(B[:, [0, 2, 1]], 1.0)                  # the strips' front must look at the road, and away from it
    toward = (right * out).sum(1).mean() > 0
    a, b = (lo, hi) if toward else (hi, lo)
    u, v = (0.0, 1.0) if toward else (1.0, 0.0)
    m.strip(a, b, u, v, s, DEFENSA, group=group)
    back = o * 0.07
    m.strip(b + back, a + back, v, u, s, DEFENSA, group=group)
    n = max(int((s[-1] - s[0]) / 4.0), 1)
    for q in np.linspace(s[0] + 0.3, s[-1] - 0.3, n + 1):
        c = np.array([np.interp(q, s, B[:, k]) for k in range(3)])
        w = np.array([np.interp(q, s, out[:, k]) for k in range(2)])
        w /= max(np.hypot(*w), 1e-9)
        c2 = c[[0, 2]] + w * 0.13
        m.box(c2, [-w[1], w[0]], w, 0.12, 0.12, c[1] - 0.5, c[1] + 0.7, DEFENSA, group)


# ---------------------------------------------------------------------------------------------- what stands over it
def _deck_side(m: Soup, E, out, side, s, depth, group=DECK):
    """A bridge's parapet and the slab's edge past a pavement's edge E."""
    o = np.column_stack([out[:, 0], np.zeros(len(out)), out[:, 1]])
    up = np.array([0, PARAPET, 0])
    A, B = E + up, E + o * PARAPET_W + up
    C = E + o * PARAPET_W - [0, depth, 0]
    if side > 0:
        m.strip(E, A, 0.0, PARAPET, s, BARANDA, group=group)
        m.strip(A, B, 0.0, PARAPET_W, s, HORMIGON, group=group)
        m.strip(B, C, PARAPET, -depth, s, BARANDA, group=group)
    else:
        m.strip(A, E, PARAPET, 0.0, s, BARANDA, group=group)
        m.strip(B, A, PARAPET_W, 0.0, s, HORMIGON, group=group)
        m.strip(C, B, -depth, PARAPET, s, BARANDA, group=group)


def _parapet_end(m: Soup, E, out, along, group=DECK):
    """The end of a parapet, seen from the road that comes to the bridge (along: the way it looks)."""
    o = np.array([out[0], 0, out[1]]) * PARAPET_W
    P = np.array([E, E + o, E + o + [0, PARAPET, 0], E + [0, PARAPET, 0]], float)
    tri = [(0, 1, 2), (0, 2, 3)]
    n = np.cross(P[2] - P[0], P[1] - P[0])
    if n @ [along[0], 0, along[1]] < 0:
        tri = [t[::-1] for t in tri]
    m.flat(P, tri, HORMIGON, group=group, uv=np.array([[0, 0], [PARAPET_W, 0], [PARAPET_W, PARAPET], [0, PARAPET]]))


def _piers(m: Soup, ln: Line, a, b, field, depth):
    """Piers under a bridge from station a to b, about 18 m apart, down into the ground."""
    s0, s1 = ln.S[a], ln.S[b]
    n = int((s1 - s0) // 18.0)
    k = 0
    for q in (s0 + (np.arange(n) + 0.5) * (s1 - s0) / n if n else []):
        x, z, y = (np.interp(q, ln.S, ln.P[:, c]) for c in range(3))
        r = np.array([np.interp(q, ln.S, ln.r[:, c]) for c in range(2)])
        r /= max(np.hypot(*r), 1e-9)
        t = np.array([r[1], -r[0]])
        g = float(np.nan_to_num(field.height(x, z), nan=0.0))
        top = y - depth
        if top - g < 1.6:
            continue
        cap = min(0.7, 0.4 * (top - g))
        m.box([x, z], r, t, 2 * ln.hw * 0.86, 1.1, top - cap, top + 0.02, group=DECK, under=True)
        for o in ((-0.5 * ln.hw, 0.5 * ln.hw) if ln.hw > 5 else (0.0,)):
            c = np.array([x, z]) + r * o
            gg = float(np.nan_to_num(field.height(c[0], c[1]), nan=0.0))
            m.box(c, r, t, 1.0, 0.9, min(gg, g) - 0.8, top - cap + 0.02, group=DECK)
        k += 1
    return k


# ---------------------------------------------------------------------------------------------- one road
def road(m: Soup, e, ln: Line, field, stops=(False, False)):
    a, b = ln.a, ln.b
    if b <= a:
        return
    hw, kind = ln.hw, ln.kind
    i = slice(a, b + 1)
    s, deck = ln.S[i], ln.deck[i]
    over = deck[:-1] & deck[1:]
    flag = np.full(b - a, kind + STOP_A * stops[0] + STOP_B * stops[1], int)
    if kind in (R.PRIMARIA, R.TERCIARIA):                   # overtaking where it runs straight for a while
        wide = _tidy_runs(np.minimum(ln.bend[i][:-1], ln.bend[i][1:]) > 130.0, s, 0.0, 45.0)
        flag = flag + PASS * wide
    group = np.where(over, DECK, NEAR)
    if kind == R.AUTOPISTA and s[-1] - s[0] > 24:           # two carriageways and the strip between them
        w, h = MEDIAN_W, MEDIAN_H
        m.strip(ln.at(-hw, 0, i), ln.at(-w, 0, i), -hw, -w, s, ASFALTO, flag, s[0], s[-1], group)
        m.strip(ln.at(w, 0, i), ln.at(hw, 0, i), w, hw, s, ASFALTO, flag, s[0], s[-1], group)
        m.strip(ln.at(-w, 0, i), ln.at(-w, h, i), 0, h, s, HORMIGON, group=group)
        m.strip(ln.at(-w, h, i), ln.at(w, h, i), 0, 2 * w, s, MEDIANA, group=group)
        m.strip(ln.at(w, h, i), ln.at(w, 0, i), h, 0, s, HORMIGON, group=group)
        for q, d in ((a, -1), (b, 1)):
            P = np.array([ln.at(o, y)[q] for o, y in ((-w, 0), (-w, h), (w, h), (w, 0))])
            tri = [(0, 1, 2), (0, 2, 3)]
            n = np.cross(P[2] - P[0], P[1] - P[0])
            if n @ [ln.t[q, 0] * d, 0, ln.t[q, 1] * d] < 0:
                tri = [t[::-1] for t in tri]
            m.flat(P, tri, HORMIGON, uv=np.array([[0, 0], [0, h], [2 * w, h], [2 * w, 0]]))
    else:
        m.strip(ln.at(-hw, 0, i), ln.at(hw, 0, i), -hw, hw, s, ASFALTO, flag, s[0], s[-1], group)
    for q0, q1 in _runs(~over):                             # on the ground: gravel both sides, a rail where it falls away
        j = slice(a + q0, a + q1 + 1)
        for side in (-1, 1):
            _side(m, ln.at(side * hw, 0, j), side * ln.r[j], side, ln.S[j], ln.drop[side][j])
            for r0, r1 in _runs(ln.rail[side][j]):
                if r1 - r0 > 1:
                    k = slice(j.start + r0, j.start + r1)
                    _rail(m, ln.at(side * hw, 0, k), side * ln.r[k], ln.t[k], ln.S[k], RAIL)
    for q0, q1 in _runs(over):                              # over it
        k0, k1 = a + q0, a + q1
        j = slice(k0, k1 + 1)
        g = field.height(ln.P[j, 0], ln.P[j, 1])
        tall = float(np.nanmax(ln.P[j, 2] - g))
        depth = SLAB if tall < 4.5 else 1.0
        for side in (-1, 1):
            _deck_side(m, ln.at(side * hw, 0, j), side * ln.r[j], side, ln.S[j], depth)
        m.strip(ln.at(hw + PARAPET_W, -depth, j), ln.at(-hw - PARAPET_W, -depth, j), 0, 2 * hw, ln.S[j], HORMIGON, group=DECK)
        for q, d in ((k0, 1), (k1, -1)):
            if (q == a and d > 0) or (q == b and d < 0):    # the crossing goes on from here
                continue
            _end(m, [ln.at(-hw)[q], ln.at(hw)[q]], d, ln.t[q], [ln.drop[-1][q], ln.drop[1][q]],
                 float(np.nan_to_num(field.height(ln.P[q, 0], ln.P[q, 1]), nan=0.0)))
            for side in (-1, 1):
                _parapet_end(m, ln.at(side * hw)[q], side * ln.r[q], -d * ln.t[q])
        _piers(m, ln, k0, k1, field, depth)


# ---------------------------------------------------------------------------------------------- where roads meet
def _corner(P, dP, Q, dQ, n=7):
    """The kerb from P, going dP, to Q, arriving along dQ: an arc's cubic."""
    turn = math.acos(float(np.clip(dP @ dQ, -1, 1)))
    c = np.hypot(*(Q - P))
    k = c / 3 if turn < 0.05 else c * (4 / 3) * math.tan(turn / 4) / (2 * math.sin(turn / 2))
    k = min(k, 0.7 * c)
    if turn < 0.05 and abs(_cross(dP, Q - P)) < 0.05 * max(c, 1e-9):
        n = 2
    t = np.linspace(0, 1, n)[:, None]
    A, B = P + dP * k, Q - dQ * k
    return (1 - t) ** 3 * P + 3 * (1 - t) ** 2 * t * A + 3 * (1 - t) * t ** 2 * B + t ** 3 * Q


def _round_out(kerb, edges, tol=0.04):
    """The kerb moved out to the roads' own edges wherever one lies further out: on the outside of a bend the arc between
    two roads' corners would cut the lane that goes round it. edges: lines of points inside the crossing."""
    c = kerb[-1] - kerb[0]
    l = float(np.hypot(*c))
    if l < 1.0:
        return kerb
    c = c / l
    o = np.array([c[1], -c[0]])                             # off the asphalt: left of the way round
    rows = []
    for e in [kerb, *edges]:
        w = np.asarray(e, float) - kerb[0]
        u, h = w @ c, w @ o
        if u[0] > u[-1]:
            u, h = u[::-1], h[::-1]
        on = np.concatenate([[True], u[1:] > np.maximum.accumulate(u)[:-1] + 1e-6])
        rows.append((u[on], h[on]))
    if len(rows[0][0]) < len(kerb):                         # it turns back on itself: a sharp inner corner, nothing to do
        return kerb
    if len(rows) > 2 and rows[1][0][-1] < rows[2][0][0]:    # from the end of one road's edge to the start of the next's
        rows.append(tuple(np.array([rows[1][k][-1], rows[2][k][0]]) for k in (0, 1)))
    at = np.unique(np.round(np.clip(np.concatenate([u for u, _ in rows] + [np.linspace(0, l, 25)]), 0, l), 4))
    h = np.max([np.interp(at, u, h, left=-np.inf, right=-np.inf) for u, h in rows], axis=0)
    base = np.interp(at, *rows[0])
    h = np.where(np.isfinite(h), np.maximum(h, base), base)
    h[0] = h[-1] = 0.0
    if (h - base).max() < tol:
        return kerb
    q = np.column_stack([at, h, np.zeros(len(at))])
    k = _few(q, {0, len(q) - 1}, 0.02)
    return kerb[0] + at[k, None] * c + h[k, None] * o


def crossing(m: Soup, arms, y, field, rep):
    """A junction's level ground of asphalt between the ends of its roads. arms: (corner left, corner right, the way out
    [x, z], on a bridge there, the road's left and right edge inside the crossing) for each, clockwise."""
    line, sides = [], []
    n = len(arms)
    for k in range(n):
        L, Rr, d = arms[k][:3]
        L2, _, d2 = arms[(k + 1) % n][:3]
        if n == 1:                                          # the road ends: round off
            r = np.hypot(*(Rr - L)) / 2
            c = 0.5 * (L + Rr)
            a0 = math.atan2(*(Rr - c)[::-1])
            t = a0 + np.linspace(0, math.pi, 11)
            kerb = c + r * np.stack([np.cos(t), np.sin(t)], 1)
        else:
            kerb = _round_out(_corner(Rr, -d, L2, d2), [e for e in (arms[k][5], arms[(k + 1) % n][4]) if len(e) > 1])
        line.append(L[None])
        line.append(kerb[:-1])
        sides.append((kerb, arms[k][3] or arms[(k + 1) % n][3]))
    poly = np.concatenate(line)
    keep = np.hypot(*(poly - np.roll(poly, 1, 0)).T) > 1e-3
    poly = poly[keep]
    tri = ears(poly) if simple(poly) else None
    if tri is None:                                         # its corners overlap: the hull of them all
        rep["hulls"].append([round(float(v), 1) for v in poly.mean(0)])
        from scipy.spatial import ConvexHull
        h = ConvexHull(poly).vertices
        q = poly[h]
        poly = q if _cross(q, np.roll(q, -1, 0)).sum() > 0 else q[::-1]
        tri = [(0, k, k + 1) for k in range(1, len(poly) - 1)]
    over = any(a[3] for a in arms)
    group = DECK if over else NEAR
    P = np.column_stack([poly[:, 0], np.full(len(poly), y), poly[:, 1]])
    m.flat(P, tri, ASFALTO, group=group)
    g = float(np.nan_to_num(np.min(field.height(poly[:, 0], poly[:, 1])), nan=0.0))
    depth = SLAB if y - g < 4.5 else 1.0
    if over:
        m.flat(P - [0, depth, 0], tri, HORMIGON, group=DECK, up=False)
        c = poly.mean(0)
        if y - depth - float(field.height(c[0], c[1])) > 1.6:
            m.box(c, [1, 0], [0, 1], 1.6, 1.6, float(field.height(c[0], c[1])) - 0.8, y - depth + 0.02, group=DECK)
    for kerb, bridge in sides:
        t = np.gradient(kerb, axis=0)
        t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
        out = np.stack([t[:, 1], -t[:, 0]], 1)              # left of the way round: off the asphalt
        E = np.column_stack([kerb[:, 0], np.full(len(kerb), y), kerb[:, 1]])
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(kerb, axis=0).T))])
        if bridge:
            _deck_side(m, E, out, -1, s, depth)
            continue
        q = kerb + out * (R.SHOULDER + R.SKIRT)
        drop = np.clip(y - SHOULDER_DROP - np.nan_to_num(field.height(q[:, 0], q[:, 1]), nan=3.0) + 0.35, SKIRT_DROP, 6.0)
        _side(m, E, out, -1, s, drop)
        q = kerb + out * 5.0
        if s[-1] > 5 and float(np.nanmedian(y - field.height(q[:, 0], q[:, 1]))) > FALL:
            _rail(m, E, out, t, s, RAIL)


def _arms(net, lines):
    """For every junction its roads' ends: (corner left, corner right, way out, bridge, left edge, right edge inside the
    crossing, middle of the road there, road, which end of it, height), clockwise from above."""
    at = {}
    for k, e in enumerate(net.edges):
        ln = lines[k]
        for side, n in ((0, e["a"]), (1, e["b"])):
            i = ln.a if side == 0 else ln.b
            d = ln.t[i] * (1 if side == 0 else -1)          # away from the junction
            r = ln.r[i] * (1 if side == 0 else -1)
            c = ln.P[i, :2]
            j = slice(0, i + 1) if side == 0 else slice(i, len(ln.P))
            q = ln.r[j] * ln.hw * (1 if side == 0 else -1)
            at.setdefault(n, []).append((c - r * ln.hw, c + r * ln.hw, d, bool(ln.deck[i]), ln.P[j, :2] - q, ln.P[j, :2] + q,
                                         c, k, side, ln.P[i, 2]))
    for n, v in at.items():
        o = net.nodes[n]
        if len(v) > 1:
            mid = np.mean([a[6] for a in v], axis=0)
            o = 0.5 * (o + mid) if len(v) > 2 else o
            v.sort(key=lambda a: math.atan2(a[6][1] - o[1], a[6][0] - o[0]))
    return at


def mesh(net, field, log=lambda *a: None):
    """All of it: (the soup of triangles, a report)."""
    m = Soup()
    rep = {"hulls": [], "stations": 0}
    lines = [Line(e, field) for e in net.edges]
    at = _arms(net, lines)
    lead = {}                                               # who stops: the lesser roads, and past two of the first kind
    for n, v in at.items():
        best = min(net.edges[a[7]]["kind"] for a in v)
        main = [a for a in v if net.edges[a[7]]["kind"] == best]
        if len(main) > 2:                                   # all but the two that run straightest into each other
            main = min(((a, b) for i, a in enumerate(main) for b in main[i + 1:]), key=lambda q: float(q[0][2] @ q[1][2]))
        first = {(a[7], a[8]) for a in main}
        for a in v:
            lead[(a[7], a[8])] = len(v) > 2 and (a[7], a[8]) not in first
    for k, e in enumerate(net.edges):
        rep["stations"] += len(lines[k].P)
        road(m, e, lines[k], field, (lead.get((k, 0), False), lead.get((k, 1), False)))
    for n, v in at.items():
        crossing(m, [a[:6] for a in v], float(v[0][9]), field, rep)
    log("road meshes", sum(len(p) for p in m.P), "triangles,", len(at), "junctions,", len(rep["hulls"]), "of them as hulls")
    return m, rep


# ---------------------------------------------------------------------------------------------- files
def pack(N, T):
    """A vertex's normal and tags as two whole numbers below 2^24, which floats hold exactly: x, y, z as n x 127 + 128 in
    eight bits each; layer in three bits, kind and flags in six, half metres to the road's ends in seven each. They travel
    as UV2: Godot 4.4.1's Compatibility renderer hands a shader only the first byte of a four-byte custom array."""
    n = np.rint(np.clip(N, -1, 1) * 127).astype(np.int64) + 128
    t = T.astype(np.int64)
    return np.stack([n[..., 0] + (n[..., 1] << 8) + (n[..., 2] << 16),
                     t[..., 0] + (t[..., 1] << 3) + ((t[..., 2] >> 1) << 9) + ((t[..., 3] >> 1) << 16)], -1).astype("<f4")


def unpack(w):
    """pack()'s normals and tags back."""
    a, b = (np.asarray(w)[..., k].astype(np.int64) for k in (0, 1))
    return (np.stack([a & 255, a >> 8 & 255, a >> 16], -1) - 128) / 127.0, np.stack([b & 7, b >> 3 & 63, (b >> 9 & 127) << 1, b >> 16 << 1], -1)


def _weld(P, N, U, T):
    """Triangles as one list of vertices without doubles, and indices."""
    v = np.zeros(P.shape[0] * 3, [("p", "<f4", 3), ("u", "<f4", 2), ("w", "<f4", 2)])
    v["p"], v["u"], v["w"] = P.reshape(-1, 3), U.reshape(-1, 2), pack(N, T).reshape(-1, 2)
    raw = v.view(f"V{v.dtype.itemsize}")
    _, first, ix = np.unique(raw, return_index=True, return_inverse=True)
    order = np.argsort(first)                               # as they came: neighbours stay neighbours
    rank = np.empty(len(order), int)
    rank[order] = np.arange(len(order))
    return v[first[order]], rank[ix.ravel()].astype("<i4")


def write(net, field, road, out, log=lambda *a: None):
    out = Path(out)
    m, rep = mesh(net, field, log)
    P, N, U, T, G = m.all()
    c = P.mean(1)[:, [0, 2]]
    key = np.floor(c / CHUNK).astype(int)
    index, blob, at = {}, [], 0
    order = np.lexsort((G, key[:, 0], key[:, 1]))
    P, N, U, T, G, key = (q[order] for q in (P, N, U, T, G, key))
    cut = np.flatnonzero((np.diff(key, axis=0) != 0).any(1)) + 1
    for a, b in zip(np.concatenate([[0], cut]), np.concatenate([cut, [len(P)]])):
        if b <= a:
            continue
        here = {}
        for name, base in (("near", NEAR), ("deck", DECK)):
            s = np.flatnonzero((G[a:b] >= base) & (G[a:b] < base + 2)) + a      # solid ones first, then the rails
            if not len(s):
                continue
            v, ix = _weld(P[s], N[s], U[s], T[s])
            raw = v["p"].tobytes() + v["u"].tobytes() + v["w"].tobytes() + ix.tobytes()
            z = zlib.compress(raw, 7)
            here[name] = [at, len(z), len(raw), len(v), len(ix), int(3 * (G[s] == base).sum())]
            blob.append(z)
            at += len(z)
        index["%d,%d" % tuple(key[a])] = here
    (out / "isla_roads.bin").write_bytes(b"".join(blob))
    (out / "isla_roads.json").write_text(json.dumps({
        "format": "edon-island-roads/1", "chunk": CHUNK, "layers": LAYERS, "kinds": R.KINDS, "width": R.WIDTH,
        "vertex": ["position 3f", "uv 2f", "uv2 2f: normal and tags, see island_road_mesh.pack"], "credit": R.CREDIT, "chunks": index}, separators=(",", ":")))
    np.rint(np.clip((road + 8.0) / 16.0, 0, 1) * 255).astype(np.uint8).tofile(out / "isla_road.u8")
    # the network, for the map, the signs and whoever drives
    pts, edges, k = [], [], 0
    for e in net.edges:
        q = np.asarray(e["p"], "<f4")[:, [0, 2, 1]]
        pts.append(q)
        edges.append([int(e["a"]), int(e["b"]), int(e["kind"]), k, len(q), e.get("ref", ""), e.get("name", ""), int(bool(e.get("ring"))),
                      round(float(e["mouth"][0]), 2), round(float(e["mouth"][1]), 2),
                      [[int(a), int(b) - 1] for a, b in _runs(e.get("deck", np.zeros(len(q), bool)))]])
        k += len(q)
    np.concatenate(pts).astype("<f4").tofile(out / "isla_roadnet.bin")
    (out / "isla_roadnet.json").write_text(json.dumps({
        "format": "edon-island-roadnet/1", "stations": k, "edge": ["a", "b", "kind", "first station", "stations", "ref", "name", "ring", "mouth a", "mouth b", "bridges"], "kinds": R.KINDS, "width": R.WIDTH, "credit": R.CREDIT,
        "nodes": np.round(net.nodes, 2).tolist(), "edges": edges}, ensure_ascii=False, separators=(",", ":")))
    rep.update(triangles=int(len(P)), chunks=len(index), bytes=at, junctions=len(np.unique([n for e in net.edges for n in (e["a"], e["b"])])))
    log("roads written:", rep["triangles"], "triangles in", rep["chunks"], "squares,", at, "bytes")
    return rep
