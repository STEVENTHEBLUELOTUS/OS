"""Everything on the island stands on its ground (V9.11.1, island loop 1).

Round 2 gave buildings, trees, rocks and lamps heights of their own (the audit's baseline: 903 of 7,917 buildings
floating by up to 22 m, 405 under the ground, 1,307 standing on a highway, 2,741 of 4,134 lamps on one). With collision
made from what is drawn, a person walks into the underside of a floating house and a car into a house on the road.

  python3 -I map_maker/island_seat.py ISLAND_JSON OUT_JSON [--report FILE] [--water-y 3.5]

ISLAND_JSON is Sigma's boriken_real.json (read, never changed); OUT_JSON the same island with:
  buildings  a base BURY m under the lowest ground beneath the footprint (a foundation on a slope), a top as high over
             the ground at the middle as before, and at least STOREY m over the highest ground beneath; those whose
             footprint reaches a drawn highway (motorway, trunk, primary) or whose middle is under the sea are cleared
             (the counts say how many); footprints are taken turned then sized, true rectangles: round 2's script sizes
             after turning, which draws a sheared box; island_play.gd squares the drawn ones up the same way
  trees      the foot of the crown on the ground; those on a highway or in the sea cleared
  rocks      the base a little under the lowest ground around it
  lamps      on the ground; those on a highway moved to its edge (LAMP_OUT m past the ribbon), then those in the sea
             cleared
Everything else is byte for byte the same data. The anchors must be made from OUT_JSON (they list buildings by index).
Exit codes: 0 written, 2 usage, 3 refused (not an edon-boriken-real island).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))     # -I leaves the tool's own folder off sys.path
import island_audit as ia  # noqa: E402

VERSION = "9.11.1"
BURY = 0.6            # m of foundation under the lowest ground
STOREY = 3.0          # m a building keeps over the highest ground beneath it
ROAD_CLEAR = 1.0      # m between a highway's ribbon and a building's wall
LAMP_OUT = 1.5        # m from the ribbon's edge to a lamp
TREE_CLEAR = 0.6      # share of a crown's radius that may not reach over a highway
DRAWN = ("motorway", "trunk", "primary")
STEP = 2.0            # m between samples of a footprint and of a road's centre line


def _centre_lines(roads, step=STEP):
    """Samples along the drawn highways: xz, unit direction, half width."""
    P, D, W = [], [], []
    for r in roads:
        p = np.asarray(r.get("pts", []), float)
        if r.get("cls") not in DRAWN or p.ndim != 2 or len(p) < 2:
            continue
        a, b = p[:-1][:, [0, 2]], p[1:][:, [0, 2]]
        for s, e in zip(a, b):
            n = float(np.hypot(*(e - s)))
            if n < 1e-6:
                continue
            t = np.linspace(0, 1, max(2, int(np.ceil(n / step)) + 1))[:, None]
            P.append(s + t * (e - s))
            D.append(np.repeat(((e - s) / n)[None], len(t), 0))
            W.append(np.full(len(t), float(r.get("width", 0)) / 2.0))
    if not P:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
    return np.concatenate(P), np.concatenate(D), np.concatenate(W)


def _footprints(b: np.ndarray):
    """Sample points of each footprint (turned, then sized), STEP m apart: x, z of shape (n, k, k)."""
    k = int(np.ceil(max(b[:, 3].max(), b[:, 5].max()) / STEP)) + 1 if len(b) else 2
    e = np.linspace(-0.5, 0.5, min(max(k, 5), 41))
    ex, ez = np.meshgrid(e, e, indexing="ij")
    c, s = np.cos(b[:, 6])[:, None, None], np.sin(b[:, 6])[:, None, None]
    lx, lz = ex[None] * b[:, 3, None, None], ez[None] * b[:, 5, None, None]
    return b[:, 0, None, None] + lx * c + lz * s, b[:, 2, None, None] - lx * s + lz * c


def _reach_road(b: np.ndarray, P, W, tree):
    """True where a building's rectangle comes within ROAD_CLEAR of a highway's ribbon."""
    hit = np.zeros(len(b), bool)
    if not len(P) or not len(b):
        return hit
    c, s = np.cos(b[:, 6]), np.sin(b[:, 6])
    near = tree.query_ball_point(b[:, [0, 2]], 0.5 * np.hypot(b[:, 3], b[:, 5]) + W.max() + ROAD_CLEAR + STEP)
    for i, q in enumerate(near):
        if q:
            d = P[q] - b[i, [0, 2]]
            lx, lz = d[:, 0] * c[i] - d[:, 1] * s[i], d[:, 0] * s[i] + d[:, 1] * c[i]        # into the building's frame
            gap = np.hypot(np.maximum(np.abs(lx) - b[i, 3] / 2, 0), np.maximum(np.abs(lz) - b[i, 5] / 2, 0))
            hit[i] = bool(np.any(gap < W[q] + ROAD_CLEAR))
    return hit


def seat(data: dict, water_y: float = 3.5):
    """(the island with everything on its ground, a report). `data` is not changed."""
    from scipy.spatial import cKDTree
    T = ia.Terrain(data.get("terrain", {}))
    P, D, W = _centre_lines(data.get("roads", []))
    tree = cKDTree(P) if len(P) else None
    out = {k: v for k, v in data.items()}
    rep = {}

    rows = data.get("buildings", [])
    b = np.asarray([r[:7] for r in rows], float).reshape(-1, 7)
    x, z = _footprints(b)
    h = T.height(x, z)
    mid = T.height(b[:, 0], b[:, 2])
    with np.errstate(all="ignore"):
        lo, hi = np.nanmin(h.reshape(len(b), -1), 1) if len(b) else np.zeros(0), \
            np.nanmax(h.reshape(len(b), -1), 1) if len(b) else np.zeros(0)
    off, sea = np.isnan(mid) | np.isnan(lo), mid < water_y
    road = _reach_road(b, P, W, tree) if len(P) else np.zeros(len(b), bool)
    base, top = lo - BURY, np.maximum(mid + b[:, 4], hi + STOREY)
    keep = ~(off | sea | road)
    new = []
    for i in np.nonzero(keep)[0]:
        r = copy.deepcopy(rows[i])
        r[1], r[4] = round(float((base[i] + top[i]) / 2), 2), round(float(top[i] - base[i]), 2)
        new.append(r)
    out["buildings"] = new
    was_lo, was_hi = b[:, 1] - b[:, 4] / 2, b[:, 1] + b[:, 4] / 2
    rep["buildings"] = {"count": len(rows), "kept": len(new), "floating_before": int((was_lo - hi > 0.3).sum()),
                        "sunk_before": int((was_hi < lo).sum()), "cleared_from_roads": int((road & ~sea & ~off).sum()),
                        "cleared_from_water": int((sea | off).sum()),
                        "tallest_foundation_m": round(float((mid - base)[keep].max()), 2) if keep.any() else 0.0}

    for name in ("trees", "extra_trees"):
        rows = data.get(name, [])
        a = np.asarray([r[:4] for r in rows], float).reshape(-1, 4)
        g = T.height(a[:, 0], a[:, 2])
        sea = np.isnan(g) | (g < water_y)
        road = np.zeros(len(a), bool)
        if tree is not None and len(a):
            near = tree.query_ball_point(a[:, [0, 2]], W.max() + TREE_CLEAR * a[:, 3])
            road = np.array([bool(q) and bool(np.any(np.hypot(*(P[q] - a[i, [0, 2]]).T) < W[q] + TREE_CLEAR * a[i, 3]))
                             for i, q in enumerate(near)])
        new = []
        for i in np.nonzero(~(sea | road))[0]:
            r = list(rows[i])
            r[1] = round(float(g[i]), 2)
            new.append(r)
        out[name] = new
        rep[name] = {"count": len(rows), "kept": len(new), "floating_before": int((a[:, 1] - g > 0.3).sum()),
                     "sunk_before": int((a[:, 1] - g < -1.0).sum()), "cleared_from_roads": int((road & ~sea).sum()),
                     "cleared_from_water": int(sea.sum())}

    rows = data.get("rocks", [])
    a = np.asarray([r[:4] for r in rows], float).reshape(-1, 4)
    ang = np.linspace(0, 2 * np.pi, 8, endpoint=False)
    ring = T.height(a[:, 0, None] + a[:, 3, None] * np.cos(ang), a[:, 2, None] + a[:, 3, None] * np.sin(ang)) \
        if len(a) else np.zeros((0, 8))
    g = np.fmin(T.height(a[:, 0], a[:, 2]), np.nanmin(ring, 1) if len(a) else np.zeros(0))
    new = []
    for i, r in enumerate(rows):
        r = list(r)
        if not np.isnan(g[i]):
            r[1] = round(float(g[i] - 0.2 + 0.8 * a[i, 3]), 2)
        new.append(r)
    out["rocks"] = new
    rep["rocks"] = {"count": len(rows), "kept": len(new)}

    rows = data.get("lamps", [])
    a = np.asarray([r[:3] for r in rows], float).reshape(-1, 3)
    xz = a[:, [0, 2]].copy()
    moved = np.zeros(len(a), bool)
    if tree is not None and len(a):
        for step in range(6):                                  # past one road's edge may be another road
            near = tree.query_ball_point(xz, W.max() + 0.5)
            any_on = False
            for i, q in enumerate(near):
                if not q:
                    continue
                q = np.asarray(q)
                d = np.hypot(*(P[q] - xz[i]).T)
                on = d < W[q] + 0.5
                if not on.any():
                    continue
                k = q[on][np.argmin(d[on])]
                n = np.array([-D[k][1], D[k][0]])
                side = 1.0 if (xz[i] - P[k]) @ n >= 0 else -1.0
                along = (xz[i] - P[k]) @ D[k]
                xz[i] = P[k] + D[k] * along + n * side * (W[k] + LAMP_OUT)
                moved[i] = any_on = True
            if not any_on:
                break
    still = np.zeros(len(a), bool)
    if tree is not None and len(a):
        still = np.array([bool(q) and bool(np.any(np.hypot(*(P[q] - xz[i]).T) < W[q] + 0.3)) for i, q in
                          enumerate(tree.query_ball_point(xz, W.max() + 0.5))])
    g = T.height(xz[:, 0], xz[:, 1])
    sea = np.isnan(g) | (g < water_y)
    new = []
    for i in np.nonzero(~(sea | still))[0]:
        r = list(rows[i])
        r[0], r[1], r[2] = round(float(xz[i, 0]), 2), round(float(g[i]), 2), round(float(xz[i, 1]), 2)
        new.append(r)
    out["lamps"] = new
    rep["lamps"] = {"count": len(rows), "kept": len(new), "moved_off_roads": int((moved & ~still & ~sea).sum()),
                    "cleared_at_junctions": int((still & ~sea).sum()), "cleared_from_water": int(sea.sum())}
    return out, rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Everything on the island stands on its ground.")
    ap.add_argument("island")
    ap.add_argument("out")
    ap.add_argument("--report")
    ap.add_argument("--water-y", type=float, default=3.5)
    a = ap.parse_args(argv)
    raw = Path(a.island).read_bytes()
    try:
        out, rep = seat(json.loads(raw), a.water_y)
    except (ia.AuditError, ValueError, KeyError, IndexError) as e:
        print(f"ISLAND SEAT: refused: {e}")
        return 3
    body = json.dumps(out, ensure_ascii=False).encode()
    Path(a.out).write_bytes(body)
    rep = {"format": "edon-island-seat/1", "version": VERSION, "input_sha256": hashlib.sha256(raw).hexdigest(),
           "output_sha256": hashlib.sha256(body).hexdigest(), **rep}
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=1))
    for k in ("buildings", "trees", "extra_trees", "rocks", "lamps"):
        print(f"ISLAND SEAT {k}: {rep[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
