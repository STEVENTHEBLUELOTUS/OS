#!/usr/bin/env python3
"""Fitted collision capsule for a skinned character (V9.10.2, Steven 12-19: "characters in the map: measure hero LOD
and fitted collision capsule, report numbers").

A game character collides as a vertical capsule on its body origin. This tool measures the capsule that the
character's own mesh needs, from its skinned vertices. It looks at the rest pose and at every sampled frame of the
locomotion clips: idle, walk, run and jump, by the exact names acceptance/locomotion_test.py looks for first
(Idle_Loop, Walk_Loop, Jog_Fwd_Loop, Sprint_Loop, Jump_Start, Jump_Loop, Jump_Land). Only for a state with no exact
name does it use that state's wildcards (*walk* and so on), skipping clips of poses that have another collision
shape (crouch, sit, swim, ride ...). Use --clip PATTERN to pick other clips.

Each vertex belongs to a part, chosen by the joint that carries its largest weight:
- arms: each side's upper-arm joint and everything under it (forearm, hand, fingers);
- legs: each side's thigh joint and everything under it;
- trunk: every other joint (pelvis, spine, neck, head, clavicles, and hair and clothes weighted to them).
If a rig's names are not found, give the joints with --arm-root NAME and --leg-root NAME (twice each).

The capsule axis is vertical. It runs through the centre of the smallest circle that holds the trunk seen from
above, over the rest pose and every frame. Clips that travel are first brought back in place: the hips' straight-line
travel over the clip is subtracted (it is marked "root motion removed"). Radii are measured about that axis:
- trunk_max: holds the trunk in every frame. This is the fitted radius. Arms and striding legs reach outside it, as
  they do with any game capsule;
- trunk_p95: in each frame, the radius that holds 95% of the trunk's vertices; the largest over all frames (long
  hair or a coat tail swinging out is in trunk_max, mostly not here);
- body_rest and body_max: trunk plus legs, in the rest pose and in every frame;
- body_p95: in each frame, the radius that holds 95% of the trunk and leg vertices; the largest over all frames;
- full_rest: every vertex, arms included, in the rest pose (for reference).
Height runs from the lowest to the highest rest-pose vertex. Each clip also lists its smallest and largest frame
extent. The fitted capsule is Godot's CapsuleShape3D: radius = trunk_max, height = the rest height (Godot 4 counts
the caps in the height). Its centre sits at the middle of the rest extent.

--compare NAME=R,H (in metres) checks another capsule against the fitted one. Example: the interior test's walker,
interior=0.36,1.76 (0.09 x 0.44 units at quarter scale, where 1 unit = 4 m). A compared capsule passes when its radius
holds the trunk (R >= trunk_max) and its height is within --height-tol of the rest height (default 5%).
--scale S also gives every number in world units (S = 0.25 for the quarter-scale map).

Exit: 0 report written, every compared capsule passes; 3 a compared capsule fails; 2 usage, unreadable file or rig
refused. Run it with python3 -I (the tool puts its own folders on sys.path).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_anim as ea  # noqa: E402
import locomotion_test as lt  # noqa: E402

DEFAULT_STATES = ("idle", "walk", "run", "jump")
# poses that use another collision shape (or none): never matched by a state's wildcard
OTHER_SHAPE = ("crouch", "sit", "swim", "driv", "ride", "riding", "crawl", "prone", "lying", "death", "dead", "sleep")
VERSION = 1


class CapsuleRefused(Exception):
    """The rig cannot be measured as asked (no skin, arm or leg joints not found, a name that is not a joint)."""


# ---------------------------------------------------------------- parts
def _depth(rig, j: int) -> int:
    return lt.depth(rig, j)


def _arm_root(tk: list) -> bool:
    s = set(tk)
    if s & lt.FINGER or s & {"fore", "forearm", "lower", "lowerarm", "hand", "elbow", "wrist", "twist"}:
        return False
    return "upperarm" in s or "arm" in s or {"up", "arm"} <= s or {"upper", "arm"} <= s


def find_roots(rig, kind: str, override: list | None = None) -> dict:
    """{side: node index} of the arm ('arm') or leg ('leg') chain roots: the shallowest matching joint per side."""
    if override:
        out = {}
        for name in override:
            if name not in rig.names:
                raise CapsuleRefused(f"--{kind}-root {name!r}: no node of that name")
            j = rig.names.index(name)
            if j not in {int(x) for x in rig.joints}:
                raise CapsuleRefused(f"--{kind}-root {name!r} is not a skin joint")
            sd = lt.side(lt.tokens(name)) or f"#{len(out)}"
            if sd in out:
                raise CapsuleRefused(f"--{kind}-root: two joints for side {sd!r}")
            out[sd] = j
        if len(out) != 2:
            raise CapsuleRefused(f"--{kind}-root must be given twice (one joint per side)")
        return out
    found: dict = {}
    for j in (int(x) for x in rig.joints):
        tk = lt.tokens(rig.names[j])
        hit = _arm_root(tk) if kind == "arm" else lt.part(tk) == "thigh"
        sd = lt.side(tk)
        if hit and sd:
            found.setdefault(sd, []).append(j)
    out = {sd: sorted(js, key=lambda j: (_depth(rig, j), j))[0] for sd, js in found.items()}
    if sorted(out) != ["l", "r"]:
        raise CapsuleRefused(f"{kind} joints not found on both sides (found {sorted(out)}): give --{kind}-root NAME "
                             "twice")
    return out


def subtree(rig, root: int) -> set:
    kids: dict = {}
    for i, p in enumerate(rig.parent):
        kids.setdefault(int(p), []).append(i)
    out, stack = set(), [root]
    while stack:
        k = stack.pop()
        out.add(k)
        stack.extend(kids.get(k, []))
    return out


def parts(rig, arm_roots: dict, leg_roots: dict) -> np.ndarray:
    """Per vertex: 0 trunk, 1 legs, 2 arms (by the joint with the largest weight)."""
    arms = set().union(*(subtree(rig, j) for j in arm_roots.values()))
    legs = set().union(*(subtree(rig, j) for j in leg_roots.values()))
    if arms & legs:
        raise CapsuleRefused("the arm and leg chains share joints")
    node = rig.joints[lt.top_joint(rig)]
    out = np.zeros(len(node), np.int8)
    out[np.isin(node, sorted(legs))] = 1
    out[np.isin(node, sorted(arms))] = 2
    return out


# ---------------------------------------------------------------- geometry
def hull2(P: np.ndarray) -> np.ndarray:
    """Convex hull of 2-D points (monotone chain), counter-clockwise, no repeated end point."""
    P = np.unique(np.asarray(P, float), axis=0)
    if len(P) <= 2:
        return P

    def half(pts):
        h: list = []
        for p in pts:
            while len(h) >= 2 and ((h[-1][0] - h[-2][0]) * (p[1] - h[-2][1])
                                   - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(p)
        return h
    lo, up = half(P), half(P[::-1])
    return np.array(lo[:-1] + up[:-1])


def _circle2(a, b):
    c = (a + b) / 2
    return c, float(np.hypot(*(a - c)))


def _circle3(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-15:                                   # collinear: the widest pair
        best = max(((a, b), (a, c), (b, c)), key=lambda pq: np.hypot(*(pq[0] - pq[1])))
        return _circle2(*best)
    sa, sb, sc = a @ a, b @ b, c @ c
    ux = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
    uy = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
    u = np.array([ux, uy])
    return u, float(np.hypot(*(a - u)))


def min_circle(P: np.ndarray, eps: float = 1e-9):
    """Smallest enclosing circle (Welzl, iterative, fixed shuffle) of 2-D points: (centre, radius)."""
    P = hull2(P)
    if len(P) == 0:
        raise CapsuleRefused("no points")
    P = P[np.random.default_rng(0).permutation(len(P))]
    c, r = P[0].copy(), 0.0
    for i in range(1, len(P)):
        if np.hypot(*(P[i] - c)) > r + eps:
            c, r = P[i].copy(), 0.0
            for j in range(i):
                if np.hypot(*(P[j] - c)) > r + eps:
                    c, r = _circle2(P[i], P[j])
                    for k in range(j):
                        if np.hypot(*(P[k] - c)) > r + eps:
                            c, r = _circle3(P[i], P[j], P[k])
    return c, r


# ---------------------------------------------------------------- clips
def pick_clips(rig, patterns: list | None) -> list:
    """(state or 'clip', clip) pairs. --clip patterns are taken as given. Otherwise, per locomotion state: the clips
    its exact names match (Idle_Loop; Walk_Loop; Jog_Fwd_Loop, Sprint_Loop; Jump_Start, Jump_Loop, Jump_Land), and
    only when none does, its wildcards (*walk* ...) without clips of other shapes (crouch, sit, swim, ride ...)."""
    out, seen = [], set()

    def take(state, pat, skip_other):
        for k, c in enumerate(rig.clips):
            low = c.name.lower()
            if k in seen or not fnmatch.fnmatch(low, pat.lower()):
                continue
            if skip_other and any(w in low for w in OTHER_SHAPE):
                continue
            out.append((state, c))
            seen.add(k)
    if patterns:
        for pat in patterns:
            take("clip", pat, False)
        return out
    for state in DEFAULT_STATES:
        exact = [p for p in lt.STATES[state] if not any(ch in p for ch in "*?[")]
        n0 = len(out)
        for pat in exact:
            take(state, pat, False)
        if len(out) == n0:
            for pat in lt.STATES[state]:
                if any(ch in pat for ch in "*?["):
                    take(state, pat, True)
    return out


def clip_positions(rig, clip, fps: float, hips: int | None, height: float, in_place_frac: float):
    """Skinned vertices (T, V, 3) over the clip; the hips' straight-line horizontal travel is removed when it is more
    than in_place_frac x height. Returns (positions, times, travel_m, root_motion_removed)."""
    times = rig.frames(clip, fps)
    t, q, s = rig.local_pose(clip, times)
    P = lt.skinned(rig, q, t, s)
    travel, removed = 0.0, False
    if hips is not None and len(times) > 1:
        G = rig.world(t, q, s)
        h = G[:, hips, :3, 3]
        d = h[-1] - h[0]
        travel = float(np.hypot(d[0], d[2]))
        if travel > in_place_frac * height:
            u = (times - times[0]) / max(times[-1] - times[0], 1e-12)
            P = P.copy()
            P[:, :, 0] -= (u * d[0])[:, None]
            P[:, :, 2] -= (u * d[2])[:, None]
            removed = True
    return P, times, travel, removed


# ---------------------------------------------------------------- report
def r6(x):
    return None if x is None else round(float(x), 6)


def fit(raw: bytes, patterns: list | None = None, fps: float = 30.0, arm_root: list | None = None,
        leg_root: list | None = None, in_place_frac: float = 0.03) -> dict:
    try:
        rig = ea.Rig(raw)
    except ea.AnimError as e:
        raise CapsuleRefused(str(e)) from e
    arm_roots = find_roots(rig, "arm", arm_root)
    leg_roots = find_roots(rig, "leg", leg_root)
    part = parts(rig, arm_roots, leg_roots)
    trunk, body = part == 0, part <= 1
    if not trunk.any():
        raise CapsuleRefused("no vertex is weighted to the trunk")
    lm = lt.landmarks(rig)
    hips = lm.get("hips")
    _, V0 = lt.rest_skin(rig)
    bottom, top = float(V0[:, 1].min()), float(V0[:, 1].max())
    height = top - bottom
    frames = [("rest", None, V0[None], np.array([0.0]), 0.0, False)]
    for state, c in pick_clips(rig, patterns):
        P, times, travel, removed = clip_positions(rig, c, fps, hips, height, in_place_frac)
        frames.append((state, c.name, P, times, travel, removed))
    allxz = np.vstack([F[:, trunk][:, :, [0, 2]].reshape(-1, 2) for _, _, F, _, _, _ in frames])
    centre, _ = min_circle(allxz)

    def radial(F, mask):
        return np.hypot(F[:, mask, 0] - centre[0], F[:, mask, 2] - centre[1])
    rows = []
    worst = {"trunk_max": 0.0, "trunk_p95": 0.0, "body_max": 0.0, "body_p95": 0.0}
    for state, name, F, times, travel, removed in frames:
        rt, rb = radial(F, trunk), radial(F, body)
        ext = F[:, :, 1].max(1) - F[:, :, 1].min(1)
        row = {"state": state, "clip": name, "frames": int(len(F)),
               "trunk_max": r6(rt.max()), "trunk_p95": r6(np.percentile(rt, 95, axis=1).max()),
               "body_max": r6(rb.max()),
               "body_p95": r6(np.percentile(rb, 95, axis=1).max()),
               "extent_min": r6(ext.min()), "extent_max": r6(ext.max()),
               "top_max": r6(F[:, :, 1].max()), "bottom_min": r6(F[:, :, 1].min()),
               "hips_travel_m": r6(travel), "root_motion_removed": removed}
        rows.append(row)
        for k in worst:
            worst[k] = max(worst[k], row[k])
    full_rest = float(np.hypot(V0[:, 0] - centre[0], V0[:, 2] - centre[1]).max())
    body_rest = rows[0]["body_max"]
    R = worst["trunk_max"]
    names = {"arms": sorted(rig.names[j] for j in arm_roots.values()),
             "legs": sorted(rig.names[j] for j in leg_roots.values())}
    return {"tool": "capsule_fit", "version": VERSION, "units": "glTF metres",
            "sha256": hashlib.sha256(raw).hexdigest(), "joints": len(rig.joints), "vertices": int(len(part)),
            "parts": {"trunk": int(trunk.sum()), "legs": int((part == 1).sum()), "arms": int((part == 2).sum())},
            "chain_roots": names, "fps": fps, "in_place_frac": in_place_frac,
            "clips_measured": [r["clip"] for r in rows[1:]],
            "axis": {"x": r6(centre[0]), "z": r6(centre[1]),
                     "from": "smallest circle holding the trunk seen from above, rest pose and every frame"},
            "rest": {"bottom": r6(bottom), "top": r6(top), "height": r6(height)},
            "radii": {"trunk_max": r6(R), "trunk_p95": r6(worst["trunk_p95"]), "body_rest": body_rest, "body_max": r6(worst["body_max"]),
                      "body_p95": r6(worst["body_p95"]), "full_rest": r6(full_rest)},
            "fitted": {"radius": r6(R), "height": r6(height), "centre": [r6(centre[0]), r6(bottom + height / 2),
                                                                         r6(centre[1])],
                       "godot": f"CapsuleShape3D radius {R:.4f} height {height:.4f} (caps included), shape at "
                                f"({centre[0]:.4f}, {bottom + height / 2:.4f}, {centre[1]:.4f})"},
            "per_clip": rows}


def compare(rep: dict, name: str, R: float, H: float, tol: float) -> dict:
    fr, fh = rep["fitted"]["radius"], rep["fitted"]["height"]
    holds = R + 1e-9 >= fr
    dh = (H - fh) / fh if fh else None
    ok = holds and dh is not None and abs(dh) <= tol
    return {"name": name, "radius": R, "height": H, "radius_over_fitted": r6(R / fr) if fr else None,
            "height_off": r6(dh), "holds_trunk": holds, "height_within_tol": dh is not None and abs(dh) <= tol,
            "body_p95_held": R + 1e-9 >= rep["radii"]["body_p95"], "verdict": "PASS" if ok else "FAIL"}


def scaled(rep: dict, s: float) -> dict:
    f = rep["fitted"]
    return {"scale": s, "radius": r6(f["radius"] * s), "height": r6(f["height"] * s),
            "centre": [r6(v * s) for v in f["centre"]],
            "radii": {k: r6(v * s) for k, v in rep["radii"].items()}}


def _cap(spec: str):
    try:
        name, v = spec.split("=", 1)
        R, H = (float(x) for x in v.split(","))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"--compare wants NAME=R,H, got {spec!r}") from e
    if R <= 0 or H <= 0:
        raise argparse.ArgumentTypeError("--compare: radius and height must be positive")
    return name, R, H


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("glb")
    ap.add_argument("--out", required=True)
    ap.add_argument("--clip", action="append", help="clip name pattern (repeatable); default idle/walk/run/jump")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--arm-root", action="append")
    ap.add_argument("--leg-root", action="append")
    ap.add_argument("--compare", action="append", type=_cap, default=[])
    ap.add_argument("--height-tol", type=float, default=0.05)
    ap.add_argument("--scale", type=float, default=None)
    a = ap.parse_args(argv)
    try:
        raw = Path(a.glb).read_bytes()
        rep = fit(raw, a.clip, a.fps, a.arm_root, a.leg_root)
    except (OSError, CapsuleRefused, lt.LocoError) as e:
        print(f"CAPSULE REFUSED: {e}")
        return 2
    rep["file"] = Path(a.glb).name
    rep["compare"] = [compare(rep, n, R, H, a.height_tol) for n, R, H in a.compare]
    rep["height_tol"] = a.height_tol
    if a.scale:
        rep["world"] = scaled(rep, a.scale)
    Path(a.out).write_text(json.dumps(rep, indent=1))
    f, r = rep["fitted"], rep["radii"]
    print(f"CAPSULE {rep['file']}: {f['godot']}; trunk_max {r['trunk_max']}, body_rest {r['body_rest']}, "
          f"body_p95 {r['body_p95']}, body_max {r['body_max']}, full_rest {r['full_rest']} m over "
          f"{len(rep['clips_measured'])} clips")
    if a.scale:
        w = rep["world"]
        print(f"CAPSULE world (x{a.scale}): radius {w['radius']} height {w['height']} units")
    for c in rep["compare"]:
        print(f"CAPSULE compare {c['name']}: R {c['radius']} H {c['height']} -> radius x{c['radius_over_fitted']} of "
              f"the fitted, height off {c['height_off']}: {c['verdict']}")
    return 3 if any(c["verdict"] == "FAIL" for c in rep["compare"]) else 0


if __name__ == "__main__":
    sys.exit(main())
