"""V9.6 synthetic character for the seam-aware, joint-zone decimator tests: a dense A-pose figure with a UV atlas
(every part its own atlas cell, a wrap seam on every tube, caps as separate islands) and connected five-finger
hands (palm, four fingers and a thumb in one closed surface, 8 mm gaps between the fingers), the two things big3
lost at 4,300. Built from fitrig_synth's A-pose joints, so ground-truth wrists, knees and neck are known.

character(cell_mm=4.0, rings=36, seg=48) -> (glb_bytes, info): info has the joints (glTF axes), the hand frames
(origin at the wrist, x towards the fingertips, y across the palm), the finger lines (hand-local x where each finger
starts and ends, y centre) and the atlas (cell size, gutter).
"""
import math

import numpy as np

import fitrig_synth as fs

GRID = 6                     # atlas cells per side
GUTTER = 0.12                # of a cell, empty on every side of an island
FINGERS = (                  # name, y centre (m), length (m); the palm is 0.09 x 0.09, fingers 0.016 wide
    ("index", 0.036, 0.075), ("middle", 0.012, 0.085), ("ring", -0.012, 0.080), ("pinky", -0.036, 0.062))
FINGER_W = 0.016
PALM_L, PALM_W = 0.09, 0.09
THUMB = ((0.018, 0.058), (0.045, 0.085))    # hand-local box: x from..to, y from..to (sticks out of the palm side)
THICK = 0.022


class Atlas:
    def __init__(self):
        self.n = 0

    def cell(self):
        i = self.n
        self.n += 1
        if i >= GRID * GRID:
            raise ValueError("atlas full")
        return (i % GRID) / GRID, (i // GRID) / GRID

    @staticmethod
    def place(cell, uv):
        """uv in [0,1]^2 inside the island -> atlas coordinates with the gutter."""
        s = (1 - 2 * GUTTER) / GRID
        return np.c_[cell[0] + GUTTER / GRID + uv[:, 0] * s, cell[1] + GUTTER / GRID + uv[:, 1] * s]


def tube(a, b, r, rings, seg, atlas, hem=None):
    """Closed capsule-like tube a->b: side with a duplicated seam column, two fan caps as their own islands.

    hem=(height 0..1, amplitude in rings, half-period in columns): the side is cut in two islands along a sawtooth
    ring (a sleeve or shorts hem); the part above the hem goes to its own atlas cell, so each island has a jagged,
    non-convex border, as generated atlases do."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ax = b - a
    L = np.linalg.norm(ax)
    w = ax / L
    t = np.cross(w, [0, 0, 1.0] if abs(w[2]) < 0.9 else [1.0, 0, 0])
    e1 = t / np.linalg.norm(t)
    e2 = np.cross(w, e1)
    cell = atlas.cell()
    ang = np.linspace(0, 2 * math.pi, seg + 1)
    hs = np.linspace(0, 1, rings + 1)
    P, UV, Fs = [], [], []
    for h in hs:
        for k, q in enumerate(ang):
            P.append(a + ax * h + r * (math.cos(q) * e1 + math.sin(q) * e2))
            UV.append((k / seg, 0.12 + 0.76 * h))
    for i in range(rings):
        for k in range(seg):
            p0 = i * (seg + 1) + k
            p1, p2, p3 = p0 + 1, p0 + seg + 1, p0 + seg + 2
            Fs += [(p0, p1, p3), (p0, p3, p2)]
    V = np.array(P)
    UVl = np.array(UV)
    Fs = np.array(Fs)
    UVa = Atlas.place(cell, UVl)
    if hem:
        h0, amp, per = hem
        k = np.arange(seg)
        wave = np.abs((k / per) % 2 - 1)                         # 1 -> 0 -> 1 every 2 * per columns
        row = np.round(h0 * rings + amp * (wave - 0.5)).astype(int)
        above = np.repeat([i >= row[k] for i in range(rings) for k in range(seg)], 2)
        shared = np.intersect1d(np.unique(Fs[~above]), np.unique(Fs[above]))
        remap = np.arange(len(V))
        remap[shared] = len(V) + np.arange(len(shared))
        V = np.vstack([V, V[shared]])
        UVl = np.vstack([UVl, UVl[shared]])
        Fs[above] = remap[Fs[above]]
        UVa = Atlas.place(cell, UVl)
        up = np.unique(Fs[above])
        UVa[up] = Atlas.place(atlas.cell(), UVl[up])
    out_V, out_UV, out_F = [V], [UVa], [Fs]
    base = len(V)
    for end, sign, v0 in ((a, -1, 0.0), (b, 1, 0.9)):          # caps: own islands at the bottom/top of the cell
        ring = np.array([end + r * (math.cos(q) * e1 + math.sin(q) * e2) for q in ang[:-1]])
        cv = np.vstack([end[None, :], ring])
        cu = np.array([[0.5, v0 + 0.05]] + [[0.5 + 0.45 * math.cos(q), v0 + 0.05 + 0.04 * math.sin(q)] for q in ang[:-1]])
        cf = [(0, 1 + k, 1 + (k + 1) % seg) if sign > 0 else (0, 1 + (k + 1) % seg, 1 + k) for k in range(seg)]
        out_V.append(cv)
        out_UV.append(Atlas.place(cell, cu))
        out_F.append(np.array(cf) + base)
        base += len(cv)
    return np.vstack(out_V), np.vstack(out_UV), np.vstack(out_F)


def _hand_mask(cell_m):
    """Filled cells of the hand outline on a grid (hand-local x, y)."""
    xs = np.arange(0.0, PALM_L + max(f[2] for f in FINGERS) + cell_m, cell_m)
    ys = np.arange(-0.05, THUMB[1][1] + cell_m, cell_m)
    X, Y = np.meshgrid(xs[:-1] + cell_m / 2, ys[:-1] + cell_m / 2, indexing="ij")
    m = (X <= PALM_L) & (np.abs(Y) <= PALM_W / 2)
    for _n, yc, ln in FINGERS:
        m |= (X > PALM_L - cell_m) & (X <= PALM_L + ln) & (np.abs(Y - yc) <= FINGER_W / 2)
    m |= (X >= THUMB[0][0]) & (X <= THUMB[0][1]) & (Y >= PALM_W / 2 - cell_m) & (Y <= THUMB[1][1])
    return xs, ys, m


def hand(origin, xdir, ydir, cell_m, atlas):
    """A closed 2.5D hand: top and bottom grids (one island each) and side walls (a third island)."""
    xs, ys, m = _hand_mask(cell_m)
    zdir = np.cross(xdir, ydir)
    cells = [atlas.cell() for _ in range(3)]
    V, UV, F = [], [], []

    def emit(quad3d, quaduv, ci):
        b = len(V)
        V.extend(quad3d)
        UV.extend(Atlas.place(cells[ci], np.array(quaduv)))
        F.extend([(b, b + 1, b + 2), (b, b + 2, b + 3)])
    xmax, ymin, ymax = xs[-1], ys[0], ys[-1]

    def P(x, y, z):
        return origin + x * xdir + y * ydir + z * zdir

    def U(x, y):
        return ((x - xs[0]) / (xmax - xs[0]), (y - ymin) / (ymax - ymin))
    # shared corner vertices per face side, so each side is one connected island (merged later by position anyway)
    nx, ny = m.shape
    for side, z, ci in ((1, THICK / 2, 0), (-1, -THICK / 2, 1)):
        idx = {}
        for i in range(nx):
            for j in range(ny):
                if not m[i, j]:
                    continue
                corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                if side < 0:
                    corners = corners[::-1]
                ids = []
                for (ci_, cj_) in corners:
                    if (ci_, cj_) not in idx:
                        idx[(ci_, cj_)] = len(V)
                        V.append(P(xs[ci_], ys[cj_], z))
                        UV.append(Atlas.place(cells[ci], np.array([U(xs[ci_], ys[cj_])]))[0])
                    ids.append(idx[(ci_, cj_)])
                F.extend([(ids[0], ids[1], ids[2]), (ids[0], ids[2], ids[3])])
    # walls between filled and empty cells (closed surface), UVs along the wall
    wall_u = 0.0
    per = 2 * (m.sum() ** 0.5) * cell_m * 4 + 1e-9
    for i in range(nx):
        for j in range(ny):
            if not m[i, j]:
                continue
            for di, dj, e0, e1 in ((1, 0, (i + 1, j), (i + 1, j + 1)), (-1, 0, (i, j + 1), (i, j)),
                                   (0, 1, (i + 1, j + 1), (i, j + 1)), (0, -1, (i, j), (i + 1, j))):
                ii, jj = i + di, j + dj
                if 0 <= ii < nx and 0 <= jj < ny and m[ii, jj]:
                    continue
                pa, pb = (xs[e0[0]], ys[e0[1]]), (xs[e1[0]], ys[e1[1]])
                q = [P(*pa, THICK / 2), P(*pb, THICK / 2), P(*pb, -THICK / 2), P(*pa, -THICK / 2)]
                u0, u1 = (wall_u / per) % 1.0, ((wall_u + cell_m) / per) % 1.0
                if u1 < u0:
                    u1 = 1.0
                emit(q, [(u0, 1.0), (u1, 1.0), (u1, 0.0), (u0, 0.0)], 2)
                wall_u += cell_m
    return np.array(V), np.array(UV), np.array(F)


HEM_BONES = ("upperarm_", "thigh_")     # sleeves and shorts hems (big3's white triangles: shorts hem and sleeves)


def character(cell_mm=4.0, rings=36, seg=48, hems=None):
    """hems=(height, amplitude, half-period) adds a sawtooth hem seam to the upper arms and thighs."""
    P = fs.character_pose()
    atlas = Atlas()
    parts = fs._parts(P, scale=1.08)
    Vs, UVs, Fs = [], [], []
    base = 0
    hands = {}
    for a, b, r, bone in parts:
        if bone.startswith(("hand_", "middle_01_")):
            continue                                     # replaced by the five-finger hands below
        v, uv, f = tube(a, b, r, rings, seg, atlas, hem=hems if bone.startswith(HEM_BONES) else None)
        Vs.append(v), UVs.append(uv), Fs.append(f + base)
        base += len(v)
    for s, sg in (("l", 1), ("r", -1)):
        w = P[f"hand_{s}"]
        tip = P[f"middle_04_leaf_{s}"]
        xdir = (tip - w) / np.linalg.norm(tip - w)
        ydir = np.cross([0, 0, 1.0], xdir) * sg          # across the palm, in the front plane
        ydir /= np.linalg.norm(ydir)
        origin = w - xdir * 0.01
        v, uv, f = hand(origin, xdir, ydir, cell_mm / 1000.0, atlas)
        Vs.append(v), UVs.append(uv), Fs.append(f + base)
        base += len(v)
        hands[s] = {"origin": origin.tolist(), "xdir": xdir.tolist(), "ydir": ydir.tolist()}
    V = np.vstack(Vs).astype("<f4")
    UV = np.vstack(UVs).astype("<f4")
    F = np.vstack(Fs).astype("<u4")
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "SeamFigure", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, V, 5126, "VEC3", 34962, True)
    ta = fs._acc(g, chunks, UV, 5126, "VEC2", 34962)
    ia = fs._acc(g, chunks, F.reshape(-1), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "SeamFigure", "primitives": [{"attributes": {"POSITION": pa, "TEXCOORD_0": ta},
                                                               "indices": ia}]})
    info = {"joints": {k: v.tolist() for k, v in P.items()}, "hands": hands, "triangles": int(len(F)),
            "fingers": [{"name": n, "y": y, "x0": PALM_L, "x1": PALM_L + ln} for n, y, ln in FINGERS],
            "finger_width": FINGER_W, "atlas": {"grid": GRID, "gutter": GUTTER, "cells_used": atlas.n}, "hems": list(hems) if hems else None}
    return fs._glb(g, chunks), info


def read_glb_mesh(raw):
    """(positions, uvs, triangles) of the first primitive of every mesh, merged (test helper)."""
    import json
    import struct
    n = struct.unpack("<I", raw[12:16])[0]
    g = json.loads(raw[20:20 + n])
    blob = raw[20 + n + 8:]
    dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "<u1"}
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}

    def acc(i):
        a = g["accessors"][i]
        bv = g["bufferViews"][a["bufferView"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        arr = np.frombuffer(blob, dt[a["componentType"]], a["count"] * nc[a["type"]], off)
        return arr.reshape(a["count"], nc[a["type"]]) if nc[a["type"]] > 1 else arr
    Ps, UVs, Fs, base = [], [], [], 0
    for m in g["meshes"]:
        for p in m["primitives"]:
            Pp = acc(p["attributes"]["POSITION"])
            Ps.append(Pp)
            UVs.append(acc(p["attributes"]["TEXCOORD_0"]) if "TEXCOORD_0" in p["attributes"] else np.zeros((len(Pp), 2)))
            Fs.append(acc(p["indices"]).reshape(-1, 3).astype(np.int64) + base)
            base += len(Pp)
    return np.vstack(Ps).astype(float), np.vstack(UVs).astype(float), np.vstack(Fs)


def cross_island_triangles(UV, F):
    """Triangles whose three UVs do not lie in one atlas cell (a triangle stretched across an atlas gap)."""
    cell = np.floor(np.clip(UV, 0, 1 - 1e-9) * GRID).astype(int)
    c = cell[F]
    same = (c[:, 0] == c[:, 1]).all(1) & (c[:, 0] == c[:, 2]).all(1)
    return int((~same).sum())


def hand_local(Pts, hand_info):
    o, x, y = (np.asarray(hand_info[k]) for k in ("origin", "xdir", "ydir"))
    z = np.cross(x, y)
    d = Pts - o
    return np.c_[d @ x, d @ y, d @ z]


def finger_runs(Pg, F, hand_info, x_cut, y_range=(-0.06, 0.06), gap=0.002):
    """Distinct pieces of the hand's cross-section at hand-local x = x_cut (fingers seen separately = 4)."""
    L = hand_local(Pg, hand_info)
    T = L[F]
    xs = T[:, :, 0]
    cross = (xs.min(1) < x_cut) & (xs.max(1) > x_cut) & (np.abs(T[:, :, 2]).max(1) < 0.05) & \
            (T[:, :, 1].min(1) > y_range[0]) & (T[:, :, 1].max(1) < y_range[1])
    iv = []
    for tri in T[cross]:
        ys = []
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            if (a[0] - x_cut) * (b[0] - x_cut) < 0:
                f = (x_cut - a[0]) / (b[0] - a[0])
                ys.append(a[1] + f * (b[1] - a[1]))
        if len(ys) == 2:
            iv.append((min(ys), max(ys)))
    if not iv:
        return 0
    iv.sort()
    runs, cur = 1, iv[0][1]
    for lo, hi in iv[1:]:
        if lo > cur + gap:
            runs += 1
        cur = max(cur, hi)
    return runs


def hand_triangles(Pg, F, hand_info, x_from=-0.005):
    L = hand_local(Pg, hand_info)
    c = L[F].mean(1)
    return int(((c[:, 0] > x_from) & (np.abs(c[:, 2]) < 0.05) & (np.abs(c[:, 1]) < 0.1)).sum())
