"""Synthetic rigs for the finger donor (V9.6 Lane 3): a donor with five boxed fingers per side, finger weights by
segment, and a coarse rigid-mitten target with a cuff 3 cm off the hand (moved here from the test in V9.7 so the kit
self-test can build them without pytest)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fitrig_synth as fs  # noqa: E402
from edon_fit_rig import FINGER_PARTS  # noqa: E402

SEG = (0.68, 0.707, 0.733, 0.76)                 # finger joints along x (left side): 01, 02, 03, leaf


def box(x0, x1, y0, y1, z0, z1, nx):
    """Closed box surface, nx subdivisions along x (1 along y and z)."""
    xs = np.linspace(x0, x1, nx + 1)
    V, F = [], []

    def quad(a, b, c, d):
        F.extend([(a, b, c), (a, c, d)])
    for i, x in enumerate(xs):                     # four rings around the x axis
        V += [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]
    for i in range(nx):
        for k in range(4):
            a, b = 4 * i + k, 4 * i + (k + 1) % 4
            quad(a, b, b + 4, a + 4)
    quad(0, 3, 2, 1)
    n = 4 * nx
    quad(n, n + 1, n + 2, n + 3)
    return np.array(V, float), np.array(F)


def rig(fine, shift=0.0, cuff=False):
    """(glb bytes, joint names). fine: donor (finger weights) or target (mitten)."""
    names, heads, parent = ["root"], [np.zeros(3)], [-1]

    def joint(n, h, p):
        names.append(n), heads.append(np.asarray(h, float)), parent.append(names.index(p))
    Vs, Js = [], []

    def part(V, F, jw):
        Vs.append((V, F, jw))
    V, F = box(-0.2, 0.2, 0.0, 1.75, -0.1, 0.1, 4)
    part(V, F, lambda p: {"root": 1.0})
    for side, sg in (("l", 1), ("r", -1)):
        joint(f"lowerarm_{side}", (0.35 * sg, 1.0, 0), "root")
        joint(f"hand_{side}", (0.6 * sg, 1.0, 0), f"lowerarm_{side}")
        zs = {p: (k - 2) * 0.02 for k, p in enumerate(FINGER_PARTS)}
        for p in FINGER_PARTS:
            prev = f"hand_{side}"
            for k, x in enumerate(SEG):
                n = f"{p}_{k + 1:02d}_{side}" if k < 3 else f"{p}_04_leaf_{side}"
                joint(n, (x * sg + shift, 1.0, zs[p]), prev)
                prev = n

        def mirror(V):
            V = V.copy()
            V[:, 0] *= sg
            return V
        V, F = box(0.35, 0.6, 0.99, 1.01, -0.03, 0.03, 6 if fine else 3)
        part(mirror(V), F if sg > 0 else F[:, ::-1],
             lambda p, s=side: ({f"lowerarm_{s}": 0.5, f"hand_{s}": 0.5} if abs(p[0]) > 0.59 else {f"lowerarm_{s}": 1.0}))
        V, F = box(0.6, 0.68, 0.99, 1.01, -0.05, 0.05, 8 if fine else 2)
        part(mirror(V), F if sg > 0 else F[:, ::-1], lambda p, s=side: {f"hand_{s}": 1.0})
        for p in FINGER_PARTS:
            z = zs[p]
            V, F = box(0.68, 0.76, 0.993, 1.007, z - 0.007, z + 0.007, 12 if fine else 4)

            def fw(q, s=side, p=p):
                if not fine:
                    return {f"hand_{s}": 1.0}
                k = int(np.clip(np.searchsorted(SEG, abs(q[0]) + 1e-9) - 1, 0, 2))
                return {f"{p}_{k + 1:02d}_{s}": 1.0}
            part(mirror(V), F if sg > 0 else F[:, ::-1], fw)
        if cuff and not fine:
            V, F = box(0.6, 0.68, 1.04, 1.05, -0.05, 0.05, 2)
            part(mirror(V), F if sg > 0 else F[:, ::-1], lambda p, s=side: {f"hand_{s}": 1.0})
    P, T, J, W = [], [], [], []
    base = 0
    for V, F, jw in Vs:
        for q in V:
            d = jw(q)
            js = [names.index(n) for n in d] + [0] * (4 - len(d))
            ws = list(d.values()) + [0.0] * (4 - len(d))
            J.append(js), W.append(ws)
        P.append(V), T.append(F + base)
        base += len(V)
    P = np.vstack(P).astype("<f4")
    T = np.vstack(T).astype("<u4")
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": [{"name": "Body", "mesh": 0,
         "skin": 0}], "meshes": [], "accessors": [], "bufferViews": []}
    for i, n in enumerate(names):
        t = heads[i] - (heads[parent[i]] if parent[i] >= 0 else 0)
        node = {"name": n, "translation": [float(x) for x in t]}
        kids = [1 + j for j in range(len(names)) if parent[j] == i]
        if kids:
            node["children"] = kids
        g["nodes"].append(node)
    chunks = []
    ibm = np.array([np.r_[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -h[0], -h[1], -h[2], 1] for h in heads], "<f4")
    ia = fs._acc(g, chunks, ibm, 5126, "MAT4")
    pa = fs._acc(g, chunks, P, 5126, "VEC3", 34962, True)
    ja = fs._acc(g, chunks, np.array(J, "<u1"), 5121, "VEC4", 34962)
    wa = fs._acc(g, chunks, np.array(W, "<f4"), 5126, "VEC4", 34962)
    xa = fs._acc(g, chunks, T.reshape(-1), 5125, "SCALAR", 34963)
    g["skins"] = [{"joints": list(range(1, 1 + len(names))), "inverseBindMatrices": ia, "skeleton": 1}]
    g["meshes"].append({"name": "Body", "primitives": [{"attributes": {"POSITION": pa, "JOINTS_0": ja, "WEIGHTS_0": wa},
                                                        "indices": xa}]})
    return fs._glb(g, chunks), names
