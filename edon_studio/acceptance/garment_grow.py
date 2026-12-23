"""Garment Grow (V9.10.3 Round 2): garments grown from a rigged body's own surface by skin-weight regions, for
Garment Studio to fit. Every garment it writes is SYNTHETIC (made by rule from the body; no capture, no scan, no
neural network) and is labelled so in its report.

  python3 -I acceptance/garment_grow.py grow BODY_RIG.glb OUT_DIR [--set el_roble] [--only tee,pants] [--json R.json]
          [--wrap N]
  python3 -I acceptance/garment_grow.py specs [--set el_roble]

Every body vertex gets a signed distance-like field (metres, >= 0 inside): along the bone of its dominant joint for
the garment's regions (a joint-name glob and a range of t, 0 at the joint and 1 at the next joint of the chain), or by
height for the trunk band (the band's joints between two heights), cut by the garment's height planes (relative to a
joint's height, in fractions of the body height). Faces whose corners straddle the zero level are clipped there (Round
2: the hem is the cut itself, not the nearest ring of a coarse body), isolated outside vertices are closed first,
islands under 2% of the garment dropped (faces joined across non-manifold edges too: the hero's arms meet its torso on
edges used by 3-7 faces), small holes of the body capped, the hems smoothed along the body, and every vertex moved out
along the body's normal by the garment's offset. Optionally wrapped (V9.10.4, `--wrap N` passes; default 0, offset only):
smoothed and projected back out to the offset from the body's closest point, so on a single-surface body the cloth
bridges the body's folds instead of folding with them (tests/test_garment_grow_v9104.py). On the playtest hero, whose
body has inner surfaces, the closest point is often an inner one, and wrap 12 raised the ipctk rest crossings on 5 of 7
El Roble garments (docs/evidence/v9104_round2). Grown instead from the hero's hull (acceptance/body_hull.py: one closed
shell, weights from the hero) with `--wrap 12` and fitted on the hero, 5 of 7 had 0 crossings and 0 self-crossings at
rest (V9.10.5, docs/evidence/v9105_round3); in motion they still cross: the hero's own skin crosses itself in every
sampled frame. Cylinder UVs in the body's height frame, cut at the front; the
texture is a small PNG (PS2 look, NEAREST samplers) in the garment's colour, with an optional print ("EL ROBLE")
centred on the upper back, a chest number and a front zip.
Exit codes: 0 written, 2 usage, 3 a garment came out empty or unreadable input.
"""
from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_anim as ea  # noqa: E402
from edon_gltf_fix import write_glb  # noqa: E402

VERSION = "9.10.4"
SOURCE_TYPE = "synthetic"
CHAIN = {"pelvis": "spine_01", "spine_01": "spine_02", "spine_02": "spine_03", "spine_03": "neck_01",
         "neck_01": "Head"}
for _s in ("l", "r"):
    CHAIN.update({f"clavicle_{_s}": f"upperarm_{_s}", f"upperarm_{_s}": f"lowerarm_{_s}",
                  f"lowerarm_{_s}": f"hand_{_s}", f"thigh_{_s}": f"calf_{_s}", f"calf_{_s}": f"foot_{_s}",
                  f"foot_{_s}": f"ball_{_s}", f"ball_{_s}": f"ball_leaf_{_s}"})
ANY = [-9.0, 9.0]
TORSO = {"pelvis": ANY, "spine_0*": ANY, "clavicle_*": ANY}
LEGS = {"pelvis": ANY, "thigh_*": ANY}

# Colours (linear-ish sRGB 0..1) and the El Roble set: original pieces in the spirit of ORION's two lineups
# (reference only: nothing is traced from the concept images).
COLOURS = {"orange": (0.93, 0.42, 0.13), "grey": (0.55, 0.56, 0.58), "white": (0.90, 0.90, 0.88),
           "denim": (0.27, 0.40, 0.58), "khaki": (0.70, 0.62, 0.45), "black": (0.08, 0.08, 0.09)}
# Tops end at a collar: a cylinder around the neck joint's vertical line (radius in fractions of the body height)
# below the neck joint's height minus a drop, and a flat top 2% of the height under the neck joint (the hero's
# trapezius rises to the neck base: a higher top made a turtleneck up to the jaw and a flap beside the head). Sleeve ranges are fractions of the upper arm from its joint: the hero's upper-arm
# skin starts about 0.4 down the bone (its shoulder joint sits inside the torso), so a mid-upper-arm hem is t 0.75.
COLLAR = {"joint": "neck_01", "radius": 0.05, "drop": 0.045}
TOP_BAND = {"joints": ["pelvis", "spine_0*", "clavicle_*", "thigh_*"], "above": ["pelvis", -0.035],
            "below": ["neck_01", -0.02]}
SETS = {
    "el_roble": {
        "tee": {"band": TOP_BAND, "regions": {"upperarm_*": [-9.0, 0.75]}, "collar": COLLAR,
                "cut": {"above": ["pelvis", -0.035], "below": ["neck_01", -0.02]},
                "offset_frac": 0.010, "colour": "orange", "print": "EL ROBLE", "chest": "0347"},
        "tank": {"band": {**TOP_BAND, "joints": ["pelvis", "spine_0*", "thigh_*"]},
                 "regions": {"clavicle_*": [-9.0, 0.45]}, "collar": {**COLLAR, "radius": 0.055, "drop": 0.06},
                 "cut": {"above": ["pelvis", -0.035], "below": ["neck_01", -0.02]},
                 "offset_frac": 0.009, "colour": "white"},
        "shirt_long": {"band": TOP_BAND, "regions": {"upperarm_*": ANY, "lowerarm_*": ANY, "hand_*": [-9.0, 0.12]},
                       "collar": COLLAR, "cut": {"above": ["pelvis", -0.035], "below": ["neck_01", -0.02]},
                       "offset_frac": 0.011, "colour": "denim"},
        "pants": {"band": {"joints": ["pelvis", "spine_01", "thigh_*"], "below": ["pelvis", 0.07]},
                  "regions": {"thigh_*": ANY, "calf_*": [-9.0, 0.97]}, "cut": {"below": ["pelvis", 0.07]},
                  "offset_frac": 0.007, "colour": "orange"},
        "shorts": {"band": {"joints": ["pelvis", "spine_01"], "below": ["pelvis", 0.07]},
                   "regions": {"thigh_*": [-9.0, 0.55]}, "cut": {"below": ["pelvis", 0.07]},
                   "offset_frac": 0.007, "colour": "grey"},
        "jumpsuit": {"band": {**TOP_BAND, "above": None}, "regions": {"upperarm_*": [-9.0, 0.75],
                                                                     "calf_*": [-9.0, 0.97]},
                     "collar": COLLAR, "cut": {"below": ["neck_01", -0.02]}, "offset_frac": 0.011,
                     "colour": "orange", "print": "EL ROBLE", "chest": "0347", "zip": True},
        "shoes": {"regions": {"foot_*": ANY, "ball_*": ANY, "calf_*": [0.93, 9.0]}, "offset_frac": 0.006,
                  "colour": "white"},
    }
}
# The looks of the lineups, as sets of the pieces above (colour per piece)
LOOKS = {
    "intake_orange": [("tee", "orange"), ("pants", "orange"), ("shoes", "white")],
    "jumpsuit_orange": [("jumpsuit", "orange"), ("shoes", "white")],
    "grey_tee": [("tee", "grey"), ("pants", "khaki"), ("shoes", "white")],
    "tank_shorts": [("tank", "white"), ("shorts", "grey"), ("shoes", "black")],   # needs a bare-leg body
    "tank_orange_pants": [("tank", "white"), ("pants", "orange"), ("shoes", "white")],
    "denim_elder": [("shirt_long", "denim"), ("pants", "denim"), ("shoes", "black")],
}


class GrowError(Exception):
    pass


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def joint_axes(rig: ea.Rig):
    """Head position (bind) of every joint and the axis to the next joint of its chain (None for a leaf)."""
    head = rig.bind[:, :3, 3]
    names = rig.joint_names
    axis = []
    for k, n in enumerate(names):
        nxt = CHAIN.get(n)
        if nxt in names:
            axis.append(head[names.index(nxt)] - head[k])
        else:
            p = rig.joint_parent[k]
            axis.append(head[k] - head[p] if p >= 0 else None)
    return head, axis


NEG = -0.02   # metres: the field outside every region and band (a finite step keeps a cut across a region border
#               near that border)


def field(rig: ea.Rig, spec: dict) -> np.ndarray:
    """Per body vertex, metres, >= 0 inside the garment: max(regions, band), then min with the height cuts."""
    head, axis = joint_axes(rig)
    names = rig.joint_names
    dom = rig.J[np.arange(len(rig.J)), rig.W.argmax(1)]
    H = rig.height
    y = rig.P[:, 1]
    f = np.full(len(rig.P), NEG)
    for k, n in enumerate(names):
        rng = None
        for glob, r in spec["regions"].items():
            if fnmatch.fnmatchcase(n, glob):
                rng = r
        if rng is None:
            continue
        sel = dom == k
        if not sel.any():
            continue
        a = axis[k]
        if a is None or float(a @ a) < 1e-12:
            fk = np.full(int(sel.sum()), 0.02 if rng[0] <= 0.0 <= rng[1] else NEG)
        else:
            L = float(np.sqrt(a @ a))
            t = (rig.P[sel] - head[k]) @ a / (L * L)
            fk = np.minimum(t - rng[0], rng[1] - t) * L
        f[sel] = np.maximum(f[sel], fk)

    def _y(c):
        if c is None:
            return None
        if c[0] not in names:
            raise GrowError(f"cut joint {c[0]!r} not in the rig")
        return head[names.index(c[0]), 1] + c[1] * H

    band = spec.get("band")
    if band:
        # the trunk between two heights, whatever its dominant joint among the band's (a hem cuts across the hips
        # in one line instead of zig-zagging between pelvis- and thigh-weighted vertices)
        bj = np.array([any(fnmatch.fnmatchcase(n, g) for g in band["joints"]) for n in names], bool)
        fb = np.full(len(y), 1.0)
        lo, hi = _y(band.get("above")), _y(band.get("below"))
        if lo is not None:
            fb = np.minimum(fb, y - lo)
        if hi is not None:
            fb = np.minimum(fb, hi - y)
        fb[~bj[dom]] = NEG
        f = np.maximum(f, fb)
    for side, c in spec.get("cut", {}).items():
        yc = _y(c)
        if yc is not None:
            f = np.minimum(f, (y - yc) if side == "above" else (yc - y))
    col = spec.get("collar")
    if col:
        if col["joint"] not in names:
            raise GrowError(f"collar joint {col['joint']!r} not in the rig")
        nj = head[names.index(col["joint"])]
        dxz = np.hypot(rig.P[:, 0] - nj[0], rig.P[:, 2] - nj[2])
        f = np.minimum(f, np.maximum(dxz - col["radius"] * H, (nj[1] - col["drop"] * H) - y))
    return f


def membership(rig: ea.Rig, spec: dict) -> np.ndarray:
    """Per body vertex: inside the garment (field >= 0)."""
    return field(rig, spec) >= 0.0


def _edge_pairs(Fw):
    """Pairs of faces sharing an edge (over welded vertices), non-manifold edges included (all pairs of the faces on
    the edge): the hero's arms meet its torso on edges used by 3-7 faces, which a manifold-only graph cuts apart."""
    e = np.sort(np.stack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]], 1), 2).reshape(-1, 2)
    key = e[:, 0].astype(np.int64) * (int(Fw.max()) + 1) + e[:, 1]
    order = np.argsort(key, kind="stable")
    s = key[order]
    cut = np.flatnonzero(np.diff(s)) + 1
    pairs = []
    for grp in np.split(order, cut):
        if len(grp) < 2:
            continue
        fs = np.unique(grp // 3)
        for i in range(len(fs)):
            for j in range(i + 1, len(fs)):
                pairs.append((fs[i], fs[j]))
    return np.array(pairs, np.int64).reshape(-1, 2)


def close_field(Fw, f, iters=2, frac=0.75):
    """Vertex-level closing: an outside vertex with at least frac of its ring inside takes its inside neighbours'
    mean (fills one- and two-vertex holes; a straight hem has about half its ring inside and stays)."""
    f = f.copy()
    e = np.vstack([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    a, b = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
    closed = 0
    for _ in range(iters):
        inside = f >= 0
        deg = np.bincount(a, minlength=len(f))
        nin = np.bincount(a, weights=inside[b], minlength=len(f))
        sin = np.bincount(a, weights=np.where(inside[b], f[b], 0.0), minlength=len(f))
        flip = ~inside & (deg > 0) & (nin >= frac * np.maximum(deg, 1))
        f[flip] = sin[flip] / np.maximum(nin[flip], 1)
        closed += int(flip.sum())
    return f, closed


def _components(n_faces, pairs):
    parent = np.arange(n_faces)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for u, v in pairs:
        ru, rv = find(u), find(v)
        if ru != rv:
            parent[ru] = rv
    return np.array([find(i) for i in range(n_faces)])


def select_faces(Fw, f, min_island_frac=0.02, min_shell_frac=0.04):
    """Faces with any corner inside (whole or to be clipped), only from the body's big shells (at least
    min_shell_frac of its faces: dreadlocks, a pendant or an eye never become cloth), lone faces and islands under
    min_island_frac of the garment dropped (islands over shared edges, non-manifold ones included)."""
    fsel = (f[Fw] >= 0).any(1)
    pairs = _edge_pairs(Fw)
    shell = _components(len(Fw), pairs)
    _, sinv, ssz = np.unique(shell, return_inverse=True, return_counts=True)
    small_shell = ssz[sinv] < min_shell_frac * len(Fw)
    shell_drop = int((fsel & small_shell).sum())
    fsel &= ~small_shell
    both = fsel[pairs[:, 0]] & fsel[pairs[:, 1]] if len(pairs) else np.zeros(0, bool)
    p = pairs[both]
    cnt = np.bincount(p.ravel(), minlength=len(Fw)) if len(p) else np.zeros(len(Fw), int)
    lone = fsel & (cnt == 0)
    fsel &= ~lone
    # islands (union-find over the selected pairs)
    p = p[fsel[p[:, 0]] & fsel[p[:, 1]]] if len(p) else p
    roots = _components(len(Fw), p)
    sel_idx = np.flatnonzero(fsel)
    uniq, inv, sizes = np.unique(roots[sel_idx], return_inverse=True, return_counts=True)
    small = sizes < max(1, min_island_frac * len(sel_idx))
    drop = np.zeros(len(Fw), bool)
    drop[sel_idx[small[inv]]] = True
    fsel &= ~drop
    return fsel, {"small_shell_faces_dropped": shell_drop, "lone_faces_dropped": int(lone.sum()),
                  "islands": int(len(uniq)),
                  "islands_dropped": int(small.sum()), "island_faces_dropped": int(drop.sum())}


def clip_faces(Fw, f, fsel):
    """The selected faces cut at f = 0: whole faces stay, straddling ones become their inside polygon (fan
    triangulated); cut points are shared by the faces on their edge (keyed by the edge's two welded vertices).
    Returns faces over welded vertices plus new points (edge, s) appended after the welded ones."""
    out, new, key = [], [], {}
    nv = len(f)

    def cut(a, b):
        k = (a, b) if a < b else (b, a)
        if k not in key:
            s = f[k[0]] / (f[k[0]] - f[k[1]])
            key[k] = nv + len(new)
            new.append((k[0], k[1], float(s)))
        return key[k]
    clipped = 0
    for tri in Fw[fsel]:
        ins = f[tri] >= 0
        if ins.all():
            out.append(tri)
            continue
        poly = []
        for i in range(3):
            a, b = int(tri[i]), int(tri[(i + 1) % 3])
            if f[a] >= 0:
                poly.append(a)
            if (f[a] >= 0) != (f[b] >= 0):
                poly.append(cut(a, b))
        for i in range(1, len(poly) - 1):
            out.append([poly[0], poly[i], poly[i + 1]])
        clipped += 1
    return np.array(out, np.int64).reshape(-1, 3), new, clipped


def _boundary_cycles(F):
    """Boundary loops of a (compact) face list as ordered vertex cycles (open chains kept as they come)."""
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    k = np.sort(e, 1)
    u, cnt = np.unique(k, axis=0, return_counts=True)
    b = u[cnt == 1]
    adj = {}
    for x, y in b:
        adj.setdefault(int(x), []).append(int(y))
        adj.setdefault(int(y), []).append(int(x))
    seen, loops = set(), []
    for s in adj:
        if s in seen:
            continue
        loop, prev, cur = [s], None, s
        seen.add(s)
        while True:
            nxt = [v for v in adj[cur] if v != prev and v not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            loop.append(cur)
            seen.add(cur)
        loops.append(loop)
    return loops, adj


def cap_holes(G, P, Nb, max_len=10):
    """Fan-cap every boundary cycle of at most max_len vertices; the cap's winding follows its neighbours."""
    loops, adj = _boundary_cycles(G)
    half = set()
    for f in G:
        half.update(((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))))
    newP, newN, newF, capped = [P], [Nb], [G], 0
    nv = len(P)
    for lp in loops:
        if not 3 <= len(lp) <= max_len or any(len(adj[v]) != 2 for v in lp) or lp[0] not in adj[lp[-1]]:
            continue
        c = P[lp].mean(0)
        n = Nb[lp].sum(0)
        n /= max(np.linalg.norm(n), 1e-12)
        newP.append(c[None])
        newN.append(n[None])
        fs = []
        for i in range(len(lp)):
            a, b = lp[i], lp[(i + 1) % len(lp)]
            fs.append([b, a, nv] if (a, b) in half else [a, b, nv])
        newF.append(np.array(fs, np.int64))
        nv += 1
        capped += 1
    return np.vstack(newF), np.vstack(newP), np.vstack(newN), capped

WRAP_ITERS = 0       # V9.10.4: smoothing + projection passes after the offset; default 0 (offset only) because on the
                     # playtest hero wrap 12 raised the ipctk rest crossings on 5 of 7 garments (its body has inner
                     # surfaces: thigh tubes inside the pelvis, arms inside the torso); `--wrap 12` for a clean body
WRAP_LAMBDA = 0.5
WRAP_SETTLE = 8       # projection-only passes at the end, until no vertex is under the offset


def wrap(P, G, body_P, body_F, body_N, gap, iters=WRAP_ITERS, lam=WRAP_LAMBDA, hem_adj=None):
    """The cloth smoothed and kept `gap` outside the body (V9.10.4). Each pass moves every vertex `lam` of the way to
    the mean of its neighbours (a hem vertex: of its two hem neighbours, so the hem keeps its line), then out along
    the body's normal at its closest body point (every shell of the body, the pendant too) until it is `gap` outside.
    Offsetting each vertex along its own body normal alone folded the cloth where the body is concave (the jeans'
    waistband, the armpits) and left the pendant through the tee: the ipctk check found 110 body-cloth crossings and
    69 cloth self-crossings on the g8 tee at rest. Returns (P, stats)."""
    import edon_garment as eg
    P = np.asarray(P, float).copy()
    E = ea.edges_of(G)
    deg = np.bincount(E.ravel(), minlength=len(P)).astype(float)
    hv, ha, hb = [], [], []
    for v, nb in (hem_adj or {}).items():
        if len(nb) == 2:
            hv.append(v)
            ha.append(nb[0])
            hb.append(nb[1])
    hv, ha, hb = (np.array(x, np.int64) for x in (hv, ha, hb))
    P0 = P.copy()

    def project(P):
        tri, bary, _ = eg.closest_points(P, body_P, body_F)
        c = np.einsum("vk,vkd->vd", bary, body_P[body_F[tri]])
        n = np.einsum("vk,vkd->vd", bary, body_N[body_F[tri]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        sd = ((P - c) * n).sum(1)
        low = sd < gap * (1 - 1e-6)
        P[low] += (gap - sd[low])[:, None] * n[low]
        return P, int(low.sum())
    pushed = 0
    for _ in range(iters):
        S = np.zeros_like(P)
        np.add.at(S, E[:, 0], P[E[:, 1]])
        np.add.at(S, E[:, 1], P[E[:, 0]])
        M = S / np.maximum(deg, 1.0)[:, None]
        if len(hv):
            M[hv] = 0.5 * (P[ha] + P[hb])
        P = P + lam * (M - P)
        P, pushed = project(P)
    # a push along one wall's normal can end nearer the other wall of a fold: settle by projection alone
    settle = 0
    while iters and pushed and settle < WRAP_SETTLE:
        P, pushed = project(P)
        settle += 1
    moved = np.linalg.norm(P - P0, axis=1)
    return P, {"wrap_iters": int(iters), "wrap_lambda": lam, "wrap_settle_passes": settle,
               "wrap_pushed_last_pass": pushed,
               "wrap_moved_max_m": round(float(moved.max()), 4) if len(moved) else 0.0,
               "wrap_moved_median_m": round(float(np.median(moved)), 4) if len(moved) else 0.0}


def grow(rig: ea.Rig, spec: dict, name: str, smooth_iters=2, min_piece_frac=0.07, wrap_iters=WRAP_ITERS):
    inv, n = ea.weld(rig.P)
    rep = np.zeros(n, np.int64)
    rep[inv[::-1]] = np.arange(len(inv))[::-1]
    Pw = rig.P[rep]
    Fw = inv[rig.F]
    good = (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 2] != Fw[:, 0])
    Fw = Fw[good]
    f0 = field(rig, spec)[rep]
    f, closed = close_field(Fw, f0)
    fsel, info = select_faces(Fw, f)
    if not fsel.any():
        raise GrowError(f"{name}: no face selected")
    # normals of the body (area-weighted over the whole body, so a hem sees both sides)
    fn = np.cross(Pw[Fw[:, 1]] - Pw[Fw[:, 0]], Pw[Fw[:, 2]] - Pw[Fw[:, 0]])
    acc = np.zeros((n, 3))
    for c in range(3):
        np.add.at(acc, Fw[:, c], fn)
    Nw = acc / np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-12)
    Fc, new, clipped = clip_faces(Fw, f, fsel)
    if new:
        ia, ib, s = (np.array([x[k] for x in new]) for k in range(3))
        Pn = Pw[ia] + s[:, None] * (Pw[ib] - Pw[ia])
        Nn = Nw[ia] + s[:, None] * (Nw[ib] - Nw[ia])
        Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-12)
        Pall, Nall = np.vstack([Pw, Pn]), np.vstack([Nw, Nn])
    else:
        Pall, Nall = Pw, Nw
    # drop slivers the cut leaves at a corner (area under 1e-10 m^2)
    ar = np.linalg.norm(np.cross(Pall[Fc[:, 1]] - Pall[Fc[:, 0]], Pall[Fc[:, 2]] - Pall[Fc[:, 0]]), axis=1)
    slivers = int((ar < 1e-10).sum())
    Fc = Fc[ar >= 1e-10]
    # pieces after the cut: two faces that shared an edge wholly outside the cut no longer touch, so the islands are
    # counted again on the clipped mesh; a piece under min_piece_frac of the garment goes (the hero's torso shell
    # holds inner chest faces and a flap at the back of the neck that the cut leaves loose)
    comp = _components(len(Fc), _edge_pairs(Fc)) if len(Fc) else np.zeros(0, int)
    cu, cinv, csz = np.unique(comp, return_inverse=True, return_counts=True)
    keep_piece = csz[cinv] >= min_piece_frac * len(Fc)
    info.update({"pieces_after_cut": int(len(cu)), "pieces_dropped": int((csz < min_piece_frac * len(Fc)).sum()),
                 "piece_faces_dropped": int((~keep_piece).sum())})
    Fc = Fc[keep_piece]
    used = np.unique(Fc)
    remap = -np.ones(len(Pall), np.int64)
    remap[used] = np.arange(len(used))
    G = remap[Fc]
    P = Pall[used].copy()
    Nb = Nall[used].copy()
    vkeep = f0 >= 0
    info.update({"vertices_closed": closed, "faces_clipped": clipped, "cut_points": len(new),
                 "slivers_dropped": slivers})
    # small holes in the body under the cloth (open edges of the body itself, a hair root, a seam) are capped with
    # a fan, so the garment's only open edges are its hems
    G, P, Nb, capped = cap_holes(G, P, Nb)
    # hems: smooth each boundary loop along the body (normal component removed)
    loops, adj = _boundary_cycles(G)
    for _ in range(smooth_iters):
        Q = P.copy()
        for v, nbrs in adj.items():
            if len(nbrs) != 2:
                continue
            d = 0.5 * (P[nbrs[0]] + P[nbrs[1]]) - P[v]
            d -= (d @ Nb[v]) * Nb[v]
            Q[v] = P[v] + 0.5 * d
        P = Q
    H = rig.height
    gap = spec["offset_frac"] * H
    P = P + Nb * gap
    wrap_stats = {"wrap_iters": 0}
    if wrap_iters:
        P, wrap_stats = wrap(P, G, Pw, Fw, Nw, gap, iters=wrap_iters, hem_adj=adj)
    hem_sizes = sorted((len(lp) for lp in loops), reverse=True)
    stats = {"name": name, "source_type": SOURCE_TYPE, "generator": f"garment_grow {VERSION}",
             "body_vertices_in_region": int(vkeep.sum()), "faces": int(len(G)), "vertices": int(len(P)),
             "offset_m": round(spec["offset_frac"] * H, 4), "hem_loops": len(loops), "hem_sizes": hem_sizes[:12],
             "holes_capped": capped, **wrap_stats,
             **info}
    return P, G, stats


def cylinder_uvs(P, F, H, y0=0.0):
    """u around the vertical axis (0.5 at the back, the cut at the front), v down the body; faces across the cut
    get their own copies of the vertices on the far side (u + 1, the texture repeats)."""
    cx, cz = float(np.median(P[:, 0])), float(np.median(P[:, 2]))
    u = np.arctan2(-(P[:, 0] - cx), -(P[:, 2] - cz)) / (2 * np.pi) + 0.5
    v = 1.0 - (P[:, 1] - y0) / max(H, 1e-9)
    uf = u[F]
    wrap = (uf.max(1) - uf.min(1)) > 0.5
    P2, U2, F2 = list(P), list(np.c_[u, v]), F.copy()
    orig = list(range(len(P)))
    dup = {}
    for fi in np.where(wrap)[0]:
        for c in range(3):
            vi = int(F[fi, c])
            if u[vi] < 0.5:
                if vi not in dup:
                    dup[vi] = len(P2)
                    P2.append(P[vi])
                    orig.append(vi)
                    U2.append(np.array([u[vi] + 1.0, v[vi]]))
                F2[fi, c] = dup[vi]
    cylinder_uvs.last_orig = np.array(orig, np.int64)   # the welded vertex behind each output vertex
    return np.array(P2), np.array(U2), F2, int(wrap.sum())


def texture_png(colour, print_text=None, size=(128, 256), print_v=0.25, chest=None, chest_v=0.27, zip_v=None):
    """A small PNG in the garment colour (128 x 256: u around the body, v down its height, about square texels on a
    torso); the print centred at the back (u 0.5) at print_v; a chest number on the wearer's left chest (u 0.09,
    the front is u 0 = 1 and u grows toward the wearer's left, so text reads left to right from the front); a zip
    down the front (u 0 = 1) between zip_v = (top, bottom)."""
    from PIL import Image, ImageDraw, ImageFont
    rgb = tuple(int(round(c * 255)) for c in COLOURS[colour])
    im = Image.new("RGB", size, rgb)
    if print_text:
        dr = ImageDraw.Draw(im)
        try:
            font = ImageFont.load_default(size=11)
        except TypeError:
            font = ImageFont.load_default()
        bb = dr.textbbox((0, 0), print_text, font=font)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        ink = (20, 20, 22) if sum(rgb) > 300 else (235, 235, 230)
        dr.text((size[0] * 0.5 - w / 2 - bb[0], size[1] * print_v - h / 2 - bb[1]), print_text, fill=ink, font=font)
    if chest or zip_v:
        dr = ImageDraw.Draw(im)
        ink = (20, 20, 22) if sum(rgb) > 300 else (235, 235, 230)
        if chest:
            try:
                font = ImageFont.load_default(size=8)
            except TypeError:
                font = ImageFont.load_default()
            bb = dr.textbbox((0, 0), chest, font=font)
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            dr.text((size[0] * 0.09 - w / 2 - bb[0], size[1] * chest_v - h / 2 - bb[1]), chest, fill=ink, font=font)
        if zip_v:
            y0, y1 = int(size[1] * zip_v[0]), int(size[1] * zip_v[1])
            dark = tuple(int(c * 0.45) for c in rgb)
            dr.line([(0, y0), (0, y1)], fill=dark, width=1)
            dr.line([(size[0] - 1, y0), (size[0] - 1, y1)], fill=dark, width=1)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def vertex_normals(P, F):
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    N = np.zeros_like(P, dtype=float)
    for c in range(3):
        np.add.at(N, F[:, c], fn)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def write_garment_glb(P, UV, F, png: bytes, name: str, N=None) -> bytes:
    """N: vertex normals (default: from F over P). Pass the normals of the welded mesh, copied to the seam's
    duplicates, or the duplicates shade apart from their twins (a lighter patch along the front seam)."""
    P = P.astype(np.float32)
    UV = UV.astype(np.float32)
    idx = F.astype(np.uint32).ravel()
    N = (vertex_normals(P, F) if N is None else N).astype(np.float32)
    parts, views, off = [], [], 0
    for arr, target in ((P, 34962), (N, 34962), (UV, 34962), (idx, 34963), (np.frombuffer(png, np.uint8), None)):
        b = arr.tobytes()
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(b)}
        if target:
            v["target"] = target
        views.append(v)
        pad = (-len(b)) % 4
        parts.append(b + b"\x00" * pad)
        off += len(b) + pad
    blob = b"".join(parts)
    g = {"asset": {"version": "2.0", "generator": f"Edon garment_grow {VERSION}"},
         "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": name, "mesh": 0}],
         "meshes": [{"name": name, "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                                                    "indices": 3, "material": 0}]}],
         "accessors": [
             {"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
              "min": P.min(0).tolist(), "max": P.max(0).tolist()},
             {"bufferView": 1, "componentType": 5126, "count": len(N), "type": "VEC3"},
             {"bufferView": 2, "componentType": 5126, "count": len(UV), "type": "VEC2"},
             {"bufferView": 3, "componentType": 5125, "count": len(idx), "type": "SCALAR"}],
         "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
         "images": [{"bufferView": 4, "mimeType": "image/png"}],
         "samplers": [{"magFilter": 9728, "minFilter": 9984, "wrapS": 10497, "wrapT": 10497}],
         "textures": [{"source": 0, "sampler": 0}],
         "materials": [{"name": name, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                              "metallicFactor": 0.0, "roughnessFactor": 0.9},
                        "doubleSided": True}]}
    return write_glb(g, blob)


def grow_set(body_raw: bytes, out_dir: Path, set_name="el_roble", only=None, wrap_iters=WRAP_ITERS) -> dict:
    rig = ea.Rig(body_raw)
    specs = SETS[set_name]
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, spec in specs.items():
        if only and name not in only:
            continue
        P, F, st = grow(rig, spec, name, wrap_iters=wrap_iters)
        y0 = float(rig.P[:, 1].min())
        P2, UV, F2, wrapped = cylinder_uvs(P, F, rig.height, y0)
        N2 = vertex_normals(P, F)[cylinder_uvs.last_orig]
        names = rig.joint_names
        head = rig.bind[:, :3, 3]
        H = rig.height
        yp = head[names.index("spine_03"), 1] + 0.02 * H if "spine_03" in names else y0 + 0.75 * H
        vfun = lambda yy: 1.0 - (yy - y0) / H  # noqa: E731
        zip_v = None
        if spec.get("zip") and "neck_01" in names and "pelvis" in names:
            zip_v = (vfun(head[names.index("neck_01"), 1] - 0.02 * H), vfun(head[names.index("pelvis"), 1] - 0.03 * H))
        png = texture_png(spec["colour"], spec.get("print"), print_v=vfun(yp), chest=spec.get("chest"),
                          chest_v=vfun(yp - 0.01 * H), zip_v=zip_v)
        glb = write_garment_glb(P2, UV, F2, png, f"ElRoble_{name}", N=N2)
        p = out_dir / f"el_roble_{name}.glb"
        p.write_bytes(glb)
        st.update({"file": p.name, "sha256": _sha(glb), "bytes": len(glb), "triangles": int(len(F2)),
                   "glb_vertices": int(len(P2)), "seam_faces_split": wrapped, "colour": spec["colour"],
                   "print": spec.get("print"), "chest": spec.get("chest"), "zip": bool(spec.get("zip")),
                   "texture_px": [128, 256], "samplers": "NEAREST 9728/9984"})
        rows.append(st)
    rep = {"tool": "garment_grow", "version": VERSION, "set": set_name, "source_type": SOURCE_TYPE,
           "body_sha256": _sha(body_raw), "body_height_m": round(rig.height, 4),
           "body_joints": len(rig.joint_names), "garments": rows, "looks": LOOKS if set_name == "el_roble" else {},
           "note": "SYNTHETIC: garments grown by rule from the body's surface; no NeDo network was run "
                   "(NeDo: no code, weights or docs on this machine)"}
    return rep


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    st = a[a.index("--set") + 1] if "--set" in a else "el_roble"
    if a[:1] == ["specs"]:
        print(json.dumps({"set": SETS.get(st), "looks": LOOKS, "colours": COLOURS}, indent=1))
        return 0
    if len(a) >= 3 and a[0] == "grow":
        only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
        try:
            wi = int(a[a.index("--wrap") + 1]) if "--wrap" in a else WRAP_ITERS
            rep = grow_set(Path(a[1]).read_bytes(), Path(a[2]), st, only, wrap_iters=wi)
        except (GrowError, ea.AnimError, OSError) as e:
            print(f"GARMENT GROW: refused: {e}")
            return 3
        js = json.dumps(rep, indent=1)
        if "--json" in a:
            Path(a[a.index("--json") + 1]).write_text(js)
        print(js)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
