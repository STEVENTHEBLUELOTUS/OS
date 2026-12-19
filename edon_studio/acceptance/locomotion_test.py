#!/usr/bin/env python3
"""Locomotion acceptance (V9.10.2, Steven 12-19): walk / run / jump / ride / swim clips of rigged GLBs.

Steven's ask: verify rig + clips for walk, run, jump, ride and swim - loop quality, root motion, foot sliding,
transitions between states, mount alignment for ride, buoyancy / waterline for swim - and where a clip or asset is
missing, say so and name it instead of reporting a result. AgentGPT's relay (12-19): its Meshy ride and swim clips fail
the loop and root-motion checks; fold the correction into this test.

Input: one or more skinned GLBs on one skeleton (a game build that carries all its clips, or one GLB per clip as Meshy
exports them). Clips are sampled the glTF way by edon_anim (STEP, LINEAR with slerp, CUBICSPLINE). Clips are matched to
states by name (STATES below: the UAL names our builds carry, then common Meshy / Mixamo names; a one-clip file also
matches by its file name) or given with --clip STATE=FILE[:CLIP]. The gates are read from locomotion_gates.json,
registered before the first run; the report carries its SHA-256.

Per clip:
- loop (looping states): largest local-rotation difference of any animated joint between the first and last frame, and
  the pose step across the seam against the clip's own median step;
- root motion: hips horizontal travel and yaw over the clip (in place when travel <= in_place_max_frac x height);
- foot sliding (walk, run, jump): stance contacts from foot and toe joint heights; the slide is the stance foot's
  horizontal speed minus the ground speed (the median stance-foot velocity of an in-place clip; zero for root motion);
- jump: hips excursion and rise, airborne time;
- ride (with --mount/--mount-xf/--rider-xf): seat gap under the rider's lowest hip and thigh vertices (rays down onto
  the mount's triangles), feet gap, pelvis sway;
- swim (with --water-y/--swim-xf): head above water, share of the body under water, and the root height that would
  meet the gates.
Transitions: crossfades between states as Godot plays them (A keeps running, B starts at 0, transition_blend_s long),
from transition_phases points of a looping A: peak joint angular speed in the blend against the peak inside A and B,
and the hips' largest per-frame step.

--fix OUT.glb: every looping clip that fails the loop or root-motion gates gets a corrected copy, appended as a new clip
(name + "_EdonFix", before a trailing "_Loop"), originals kept (rollback). The fix finds the longest window whose ends
match best (pose and pose one frame either side), removes the hips' horizontal travel over it (in place), spreads the
remaining end mismatch of every channel linearly over the window, and resamples at the gates' fps; geometry bytes are
not touched (new data is appended). The fixed clips are measured again; a fix that bends a joint by more than
fix_max_correction_deg fails (regenerate the clip instead).

Exit: 0 every tested state present passes; 3 a measured gate fails; 4 nothing fails but a state or check is MISSING;
2 usage. Run with python3 -I (the tool puts its own folders on sys.path).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edon_anim as ea  # noqa: E402
from edon_fit_rig import accessor  # noqa: E402
from edon_gltf_fix import append_animation, read_glb  # noqa: E402

GATES = Path(__file__).resolve().parent / "locomotion_gates.json"

STATES = {
    "idle": ["Idle_Loop", "*idle*"],
    "walk": ["Walk_Loop", "*walk*"],
    "run": ["Jog_Fwd_Loop", "Sprint_Loop", "*run*", "*jog*", "*sprint*"],
    "jump": ["Jump_Start", "Jump_Loop", "Jump_Land", "*jump*"],
    "ride": ["Driving_Loop", "*ride*", "*riding*", "*driv*", "*bike*", "*bicycl*", "*cycling*", "*horse*"],
    "swim": ["Swim_Fwd_Loop", "Swim_Idle_Loop", "*swim*"],
}
TESTED = ("walk", "run", "jump", "ride", "swim")
LOOPING = ("idle", "walk", "run", "ride", "swim")
TRANSITIONS = [("idle", "walk"), ("walk", "idle"), ("walk", "run"), ("run", "walk"), ("walk", "jump"),
               ("jump", "walk"), ("run", "jump"), ("jump", "run"), ("jump:start", "jump:loop"),
               ("jump:loop", "jump:land"), ("swim:idle", "swim"), ("swim", "swim:idle")]
LEAF = re.compile(r"(leaf|_end$|end$|_nub$|headtop|_tip$)", re.I)
FINGER = {"thumb", "index", "middle", "ring", "pinky", "little", "finger", "fingers"}


class LocoError(Exception):
    pass


# ---------------------------------------------------------------- names and landmarks
def tokens(name: str) -> list:
    n = re.sub(r"^(mixamorig\d*[:_]|armature[|:]|rig[|:]|def[-_]|bip\d*[ _]|cc_base_)", "", name, flags=re.I)
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", n)
    n = re.sub(r"([A-Za-z])(\d)", r"\1 \2", n)
    return [t for t in re.split(r"[^a-z0-9]+", n.lower()) if t]


def side(tk: list) -> str:
    if "l" in tk or "left" in tk:
        return "l"
    if "r" in tk or "right" in tk:
        return "r"
    return ""


def part(tk: list) -> str:
    s = set(tk)
    if s & {"end", "leaf", "tip", "nub", "top"}:
        return ""
    if s & FINGER:
        return "finger"
    if "pelvis" in s or "hips" in s or (s == {"hip"}):
        return "hips"
    if s & {"toe", "toes", "ball", "toebase"}:
        return "toe"
    if s & {"foot", "ankle"}:
        return "foot"
    if s & {"hand", "wrist"}:
        return "hand"
    if "head" in s:
        return "head"
    if "thigh" in s or "upleg" in s or "upperleg" in s or ({"up", "leg"} <= s) or ({"upper", "leg"} <= s):
        return "thigh"
    return ""


def depth(rig, node: int) -> int:
    d = 0
    while rig.parent[node] >= 0:
        node = int(rig.parent[node])
        d += 1
    return d


def landmarks(rig, override: dict | None = None) -> dict:
    """Skeleton landmarks (node indices) by name: hips, head, foot/toe/hand/thigh per side; shallowest match wins
    (a toe must sit under its foot when one is found). `override` maps a landmark to a node name."""
    found: dict = {}
    for j in rig.joints:
        j = int(j)
        tk = tokens(rig.names[j])
        p = part(tk)
        if not p or p == "finger":
            continue
        key = p if p in ("hips", "head") else f"{p}_{side(tk)}" if side(tk) else ""
        if not key:
            continue
        found.setdefault(key, []).append(j)
    out = {}
    for key, js in found.items():
        js = sorted(js, key=lambda j: (depth(rig, j), j))
        if key.startswith("toe_"):
            foot = found.get("foot_" + key[4:])
            if foot:
                f0 = sorted(foot, key=lambda j: (depth(rig, j), j))[0]
                under = [j for j in js if _under(rig, j, f0)]
                js = under or js
        out[key] = js[0]
    for k, name in (override or {}).items():
        if name not in rig.names:
            raise LocoError(f"landmark {k}: no node named {name!r}")
        out[k] = rig.names.index(name)
    return out


def _under(rig, j: int, anc: int) -> bool:
    while j >= 0:
        if j == anc:
            return True
        j = int(rig.parent[j])
    return False


# ---------------------------------------------------------------- loading
def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Source:
    """Clips gathered from one or more GLBs on one skeleton; clips from other files are re-pointed by node name."""

    def __init__(self, paths: list):
        if not paths:
            raise LocoError("no GLB given")
        self.files = []
        self.clips = []                      # (state-agnostic) dicts: name, file, clip
        base = None
        for p in paths:
            raw = Path(p).read_bytes()
            rig = ea.Rig(raw)
            info = {"file": Path(p).name, "sha256": sha256(raw), "bytes": len(raw), "joints": len(rig.joints),
                    "clips": len(rig.clips)}
            if base is None:
                base = rig
                self.base_raw = raw
                self.base_path = Path(p)
            else:
                missing = [n for n in (rig.names[j] for j in rig.joints) if n not in base.names]
                if missing:
                    raise LocoError(f"{Path(p).name}: {len(missing)} joints are not on the first file's skeleton "
                                    f"(e.g. {missing[:3]})")
            remap = {i: base.names.index(n) for i, n in enumerate(rig.names) if n in base.names}
            for c in rig.clips:
                chans = [ea.Channel(remap[ch.node], ch.path, ch.times, ch.values, ch.interp)
                         for ch in c.channels if ch.node in remap]
                self.clips.append({"name": c.name, "file": Path(p).name, "stem": Path(p).stem,
                                   "single": len(rig.clips) == 1, "clip": ea.Clip(c.name, chans)})
            self.files.append(info)
        self.rig = base

    def match(self, patterns: list) -> list:
        out, seen = [], set()
        for pat in patterns:
            for k, c in enumerate(self.clips):
                if k in seen:
                    continue
                names = [c["name"]] + ([c["stem"]] if c["single"] else [])
                if any(fnmatch.fnmatch(n.lower(), pat.lower()) for n in names):
                    out.append(c)
                    seen.add(k)
        return out


def role(state: str, name: str) -> str:
    n = name.lower()
    if state == "jump":
        if "start" in n or "takeoff" in n or "take_off" in n:
            return "start"
        if "land" in n:
            return "land"
        if "loop" in n or "air" in n or "fall" in n:
            return "loop"
        return "oneshot"
    if state == "swim":
        return "idle" if ("idle" in n or "tread" in n) else "fwd"
    return "loop" if state in LOOPING else "oneshot"


def looping(state: str, r: str) -> bool:
    return state in LOOPING or (state == "jump" and r == "loop")


# ---------------------------------------------------------------- sampling helpers
def sampled(rig, clip, fps, times=None):
    times = rig.frames(clip, fps) if times is None else np.asarray(times, float)
    t, q, s = rig.local_pose(clip, times)
    G = rig.world(t, q, s)
    return times, t, q, s, G


def rot_nodes(rig, clip) -> list:
    rn = {ch.node for ch in clip.channels if ch.path == "rotation"}
    return [int(j) for j in rig.joints if int(j) in rn and not LEAF.search(rig.names[int(j)])]


def rest_skin(rig):
    G, M = rig.pose(None, [0.0])
    V = rig.deform(rig.blend(M))[0]
    return G[0], V


def ang_speed(q, nodes, times):
    """Peak joint angular speed (deg/s) per frame step, (T-1,) max over nodes."""
    if len(times) < 2 or not nodes:
        return np.zeros(max(len(times) - 1, 0))
    a = np.degrees(ea.qangle(q[1:, nodes], q[:-1, nodes]))
    dt = np.diff(times)[:, None]
    return (a / np.where(dt > 0, dt, 1.0)).max(1)


def yaw_of(R) -> float:
    return float(np.degrees(np.arctan2(R[0, 2] - R[2, 0], R[0, 0] + R[2, 2])))


# ---------------------------------------------------------------- metrics
def loop_metrics(q, P, nodes, hips, height, g, rig):
    ang = np.degrees(ea.qangle(q[0, nodes], q[-1, nodes])) if nodes else np.zeros(0)
    k = int(np.argmax(ang)) if len(ang) else -1
    rel = P[:, nodes] - P[:, [hips]] if nodes else np.zeros((len(P), 0, 3))
    two = np.linalg.norm(rel[2:] - rel[:-2], axis=-1).mean(1) if len(P) > 2 and nodes else np.zeros(0)
    seam = float(np.linalg.norm(rel[1] - rel[-2], axis=-1).mean()) if len(P) > 2 and nodes else 0.0
    med = float(np.median(two)) if len(two) else 0.0
    ratio = seam / med if med > 1e-9 else (0.0 if seam < 1e-9 else float("inf"))
    hips_dy = float(P[-1, hips, 1] - P[0, hips, 1])
    out = {"endpoint_max_deg": round(float(ang.max()) if len(ang) else 0.0, 4),
           "endpoint_mean_deg": round(float(ang.mean()) if len(ang) else 0.0, 4),
           "worst_joint": rig.names[nodes[k]] if k >= 0 else None,
           "seam_step_ratio": round(ratio, 3) if np.isfinite(ratio) else None,
           "hips_endpoint_dy_m": round(hips_dy, 4)}
    ok = out["endpoint_max_deg"] <= g["loop_max_deg"] and np.isfinite(ratio) and ratio <= g["loop_seam_ratio"] \
        and abs(hips_dy) <= g["in_place_max_frac"] * height
    out["verdict"] = "PASS" if ok else "FAIL"
    return out


def root_metrics(G, P, hips, height, times, g):
    h = P[:, hips]
    disp = h[-1, [0, 2]] - h[0, [0, 2]]
    path = float(np.linalg.norm(np.diff(h[:, [0, 2]], axis=0), axis=1).sum()) if len(h) > 1 else 0.0
    R0, R1 = G[0, hips, :3, :3], G[-1, hips, :3, :3]
    yaw = yaw_of(R1 @ np.linalg.inv(R0))
    dur = float(times[-1] - times[0]) if len(times) > 1 else 0.0
    travel = float(np.linalg.norm(disp))
    out = {"hips_travel_m": round(travel, 4), "hips_path_m": round(path, 4),
           "travel_frac_of_height": round(travel / height, 4), "yaw_change_deg": round(yaw, 3),
           "speed_mps": round(travel / dur, 4) if dur > 0 else 0.0,
           "hips_y_range_m": round(float(np.ptp(h[:, 1])), 4)}
    out["in_place"] = bool(travel <= g["in_place_max_frac"] * height)
    out["verdict"] = "PASS" if out["in_place"] and abs(yaw) <= g["yaw_drift_max_deg"] else "FAIL"
    return out


def contact_mask(P, j, times, floor_y, height, g):
    y = P[:, j, 1]
    vy = np.gradient(y, times) if len(times) > 1 else np.zeros_like(y)
    return (y - floor_y < g["contact_height_frac"] * height) & (np.abs(vy) < g["contact_speed_frac"] * height)


def foot_metrics(P, lm, times, height, g, rest_y, in_place, hips_speed):
    joints = [lm[k] for k in ("foot_l", "toe_l", "foot_r", "toe_r") if k in lm]
    if not any(k in lm for k in ("foot_l", "toe_l")) or not any(k in lm for k in ("foot_r", "toe_r")):
        return {"verdict": "MISSING", "reason": "foot joints not found on both sides"}
    if len(times) < 3:
        return {"verdict": "MISSING", "reason": "clip too short to sample"}
    vel, frac = [], {}
    for sd in ("l", "r"):
        any_c = np.zeros(len(times), bool)
        for k in (f"foot_{sd}", f"toe_{sd}"):
            if k not in lm:
                continue
            j = lm[k]
            floor_y = min(float(rest_y[j]), float(P[:, j, 1].min()))
            c = contact_mask(P, j, times, floor_y, height, g)
            any_c |= c
            v = np.gradient(P[:, j][:, [0, 2]], times, axis=0)
            vel.append(v[c])
        frac[sd] = round(float(any_c.mean()), 4)
    V = np.vstack(vel) if vel else np.zeros((0, 2))
    if len(V) == 0:
        return {"verdict": "FAIL", "reason": "no foot contact in the clip", "contact_frac": frac}
    ground = np.median(V, axis=0) if in_place else np.zeros(2)
    speed = float(np.linalg.norm(ground)) if in_place else float(hips_speed)
    s = np.linalg.norm(V - ground, axis=1)
    out = {"contact_frac": frac, "ground_speed_mps": round(speed, 4),
           "slide_p50_mps": round(float(np.percentile(s, 50)), 4), "slide_p95_mps": round(float(np.percentile(s, 95)), 4),
           "contact_samples": int(len(V))}
    out["slide_p95_frac_of_speed"] = round(out["slide_p95_mps"] / speed, 4) if speed > 1e-9 else None
    out["diagnosis"] = foot_diagnosis(P, lm, times, height, g, rest_y, ground)
    ok = speed >= g["slide_min_ground_speed_mps"] and out["slide_p95_mps"] <= g["slide_p95_frac_of_speed"] * speed
    out["verdict"] = "PASS" if ok else "FAIL"
    if speed < g["slide_min_ground_speed_mps"]:
        out["reason"] = "ground speed below slide_min_ground_speed_mps: no stride"
    return out


def foot_diagnosis(P, lm, times, height, g, rest_y, ground):
    """INFO (no verdict): skid per step with a strict contact (within strict_contact_frac x height of the joint's
    lowest point), split into touchdown / mid-stance / lift-off thirds of each contact, and how far each foot joint
    goes below its rest height (floor penetration)."""
    hs = g.get("strict_contact_frac", 0.01) * height
    dt = float(np.mean(np.diff(times)))
    skid = {"touchdown": 0.0, "mid": 0.0, "liftoff": 0.0}
    steps = 0
    pen = {}
    for k in ("foot_l", "toe_l", "foot_r", "toe_r"):
        if k not in lm:
            continue
        j = lm[k]
        y = P[:, j, 1]
        pen[k] = round(max(0.0, float(rest_y[j] - y.min())), 4)
        floor_y = min(float(rest_y[j]), float(y.min()))
        c = (y - floor_y) < hs
        v = np.gradient(P[:, j][:, [0, 2]], times, axis=0)
        sp = np.linalg.norm(v - ground, axis=1)
        # contact runs (a run that wraps the clip end counts once)
        edges = np.flatnonzero(np.diff(np.r_[0, c.astype(int), 0]))
        runs = list(zip(edges[::2], edges[1::2]))
        if len(runs) > 1 and runs[0][0] == 0 and runs[-1][1] == len(c):
            first, last = runs.pop(0), runs.pop()
            runs.append((last[0], last[1] + first[1]))            # indices past the end wrap
        for a0, a1 in runs:
            ids = np.arange(a0, a1) % len(c)
            if len(ids) < 2:
                continue
            steps += 1
            thirds = np.array_split(ids, 3)
            for name, part_ids in zip(("touchdown", "mid", "liftoff"), thirds):
                skid[name] += float(sp[part_ids].sum() * dt)
    total = sum(skid.values())
    return {"strict_contact_m": round(hs, 4), "contacts": steps,
            "skid_cm_per_contact": round(100 * total / steps, 2) if steps else None,
            "skid_share": {k: round(v / total, 3) for k, v in skid.items()} if total > 0 else None,
            "floor_penetration_m": pen}


def jump_metrics(P, lm, times, height, g, rest_y, r):
    h = P[:, lm["hips"], 1]
    out = {"hips_excursion_m": round(float(np.ptp(h)), 4), "hips_rise_above_start_m": round(float(h.max() - h[0]), 4),
           "hips_rise_above_rest_m": round(float(h.max() - rest_y[lm["hips"]]), 4)}
    air = np.ones(len(times), bool)
    for k in ("foot_l", "toe_l", "foot_r", "toe_r"):
        if k in lm:
            j = lm[k]
            air &= P[:, j, 1] - rest_y[j] >= g["contact_height_frac"] * height
    dt = float(np.mean(np.diff(times))) if len(times) > 1 else 0.0
    out["airborne_s"] = round(float(air.sum()) * dt, 4)
    out["airborne_frac"] = round(float(air.mean()), 4)
    if r in ("oneshot", "start"):
        ok = out["hips_excursion_m"] >= g["jump_min_excursion_frac"] * height
        out["verdict"] = "PASS" if ok else "FAIL"
        if not ok:
            out["reason"] = "hips barely move: not a jump"
    else:
        out["verdict"] = "INFO"
    return out


# ---------------------------------------------------------------- mount and water
def static_mesh(raw: bytes):
    """Triangles of every mesh in a GLB, in its scene space: (V, F)."""
    g, blob = read_glb(raw)
    nodes = g.get("nodes", [])
    parent = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}

    def local(nd):
        if "matrix" in nd:
            return np.array(nd["matrix"], float).reshape(4, 4).T
        return ea.trs(np.array(nd.get("translation", [0, 0, 0]), float), np.array(nd.get("rotation", [0, 0, 0, 1]), float),
                      np.array(nd.get("scale", [1, 1, 1]), float))

    def world(i):
        M = local(nodes[i])
        while i in parent:
            i = parent[i]
            M = local(nodes[i]) @ M
        return M
    Vs, Fs, base = [], [], 0
    for i, nd in enumerate(nodes):
        if "mesh" not in nd:
            continue
        M = world(i)
        for p in g["meshes"][nd["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4 or "POSITION" not in p.get("attributes", {}):
                continue
            V = accessor(g, blob, p["attributes"]["POSITION"])
            F = (accessor(g, blob, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p
                 else np.arange(len(V)).reshape(-1, 3))
            Vs.append(V @ M[:3, :3].T + M[:3, 3])
            Fs.append(F + base)
            base += len(V)
    if not Vs:
        raise LocoError("the mount has no triangles")
    return np.vstack(Vs), np.vstack(Fs)


def placement(spec: str) -> np.ndarray:
    v = [float(x) for x in spec.split(",")]
    if len(v) not in (4, 5):
        raise LocoError(f"placement {spec!r}: want x,y,z,yaw_deg[,scale]")
    s = v[4] if len(v) == 5 else 1.0
    a = np.radians(v[3])
    M = np.eye(4)
    M[:3, :3] = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]]) * s
    M[:3, 3] = v[:3]
    return M


def surface_below(V, F, pts, top):
    """Height of the highest triangle surface at each point's (x, z) that lies below `top` (nan when none)."""
    A, B, C = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    lo = np.minimum(np.minimum(A, B), C)
    hi = np.maximum(np.maximum(A, B), C)
    out = np.full(len(pts), np.nan)
    for i, p in enumerate(pts):
        m = (lo[:, 0] <= p[0]) & (hi[:, 0] >= p[0]) & (lo[:, 2] <= p[2]) & (hi[:, 2] >= p[2]) & (lo[:, 1] <= top[i])
        if not m.any():
            continue
        a, b, c = A[m], B[m], C[m]
        d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
        ok = np.abs(d) > 1e-14
        d = np.where(ok, d, 1.0)
        w0 = ((b[:, 2] - c[:, 2]) * (p[0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[2] - c[:, 2])) / d
        w1 = ((c[:, 2] - a[:, 2]) * (p[0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[2] - c[:, 2])) / d
        w2 = 1 - w0 - w1
        inside = ok & (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        y = w0 * a[:, 1] + w1 * b[:, 1] + w2 * c[:, 1]
        y = y[inside & (y <= top[i])]
        if len(y):
            out[i] = float(y.max())
    return out


def skinned(rig, q, t, s, idx=None):
    G = rig.world(t, q, s)
    B = rig.blend(rig.skin_mats(G), idx=idx)
    P = rig.P if idx is None else rig.P[idx]
    return rig.deform(B, P)


def top_joint(rig) -> np.ndarray:
    """Skin joint index (into rig.joints) carrying each vertex's largest weight."""
    return rig.J[np.arange(len(rig.J)), np.argmax(rig.W, axis=1)]


def ride_metrics(rig, clip, lm, height, g, mount_raw, mount_xf, rider_xf, fps):
    """Seat contact: the rider's lowest hip/thigh vertices against the highest mount surface at their (x, z) that is no
    higher than the hips joint + seat_window_m (a surface above a vertex = the rider is inside the mount there). Feet:
    the lowest foot vertices against the mount's lowest surface at their (x, z) (below it = poking out under it)."""
    V, F = static_mesh(mount_raw)
    V = V @ mount_xf[:3, :3].T + mount_xf[:3, 3]
    times = rig.frames(clip, min(fps, 30))
    t, q, s = rig.local_pose(clip, times)
    tj = top_joint(rig)
    hipish = [k for k in ("hips", "thigh_l", "thigh_r") if k in lm]
    if not hipish:
        return {"verdict": "MISSING", "reason": "no hips/thigh joints to find the seat contact"}
    jset = {int(np.where(rig.joints == lm[k])[0][0]) for k in hipish}
    idx = np.where(np.isin(tj, list(jset)))[0]
    feet = [k for k in ("foot_l", "toe_l", "foot_r", "toe_r") if k in lm]
    fset = {int(np.where(rig.joints == lm[k])[0][0]) for k in feet}
    fidx = np.where(np.isin(tj, list(fset)))[0]
    Gw = rig.world(t, q, s)
    hy = (Gw[:, lm["hips"], :3, 3] @ rider_xf[:3, :3].T + rider_xf[:3, 3])[:, 1]
    Ps = skinned(rig, q, t, s, idx) @ rider_xf[:3, :3].T + rider_xf[:3, 3]
    Pf = skinned(rig, q, t, s, fidx) @ rider_xf[:3, :3].T + rider_xf[:3, 3] if len(fidx) else None
    win = g.get("seat_window_m", 0.35)
    gaps, sinks, below, seat_y = [], [], [], []
    for k in range(len(times)):
        y = Ps[k, :, 1]
        pts = Ps[k, np.argsort(y)[:max(8, len(y) // 33)]]
        surf = surface_below(V, F, pts, np.full(len(pts), hy[k] + win))
        ok = np.isfinite(surf)
        if ok.any():
            gp = pts[ok, 1] - surf[ok]
            gaps.append(float(np.median(gp)))
            sinks.append(float(gp.min()))
            seat_y.append(float(np.median(surf[ok])))
        if Pf is not None:
            lowf = Pf[k, np.argsort(Pf[k, :, 1])[:max(4, Pf.shape[1] // 33)]]
            flip = np.array([1.0, -1.0, 1.0])
            bottom = -surface_below(V * flip, F, lowf * flip, np.full(len(lowf), 1e6))   # lowest mount surface
            okb = np.isfinite(bottom)
            below.append(float((lowf[okb, 1] < bottom[okb] - 0.01).mean()) if okb.any() else 0.0)
    hp = Gw[:, lm["hips"], :3, 3] @ rider_xf[:3, :3].T
    sway = float(np.linalg.norm(np.ptp(hp, axis=0)))
    out = {"frames": len(times), "seat_hits": len(gaps), "seat_window_m": win,
           "seat_surface_y_median": round(float(np.median(seat_y)), 4) if seat_y else None,
           "hips_joint_y_median": round(float(np.median(hy)), 4),
           "seat_gap_median_m": round(float(np.median(gaps)), 4) if gaps else None,
           "seat_gap_range_m": [round(min(gaps), 4), round(max(gaps), 4)] if gaps else None,
           "deepest_sink_m": round(min(sinks), 4) if sinks else None,
           "feet_below_mount_bottom_frac": round(float(np.mean(below)), 4) if below else None,
           "pelvis_sway_m": round(sway, 4)}
    if not gaps:
        out["verdict"] = "FAIL"
        out["reason"] = "no mount surface under the rider's hips within the seat window"
        return out
    ok = (max(gaps) <= g["ride_seat_gap_max_m"] and min(sinks) >= -g["ride_seat_sink_max_m"]
          and sway <= g["ride_pelvis_sway_max_frac"] * height and (not below or max(below) == 0.0))
    out["verdict"] = "PASS" if ok else "FAIL"
    out["rider_dy_to_seat_m"] = round(-float(min(sinks)), 4)          # lowest hip vertex onto the seat, every frame
    reasons = []
    if min(sinks) < -g["ride_seat_sink_max_m"]:
        reasons.append(f"rider sunk {round(-min(sinks), 3)} m into the mount under the hips")
    if max(gaps) > g["ride_seat_gap_max_m"]:
        reasons.append(f"rider floats {round(max(gaps), 3)} m above the seat")
    if below and max(below) > 0:
        reasons.append("feet poke out below the mount's lowest surface")
    if sway > g["ride_pelvis_sway_max_frac"] * height:
        reasons.append("pelvis sways more than allowed")
    if reasons:
        out["reason"] = "; ".join(reasons)
    return out


def swim_metrics(rig, clip, lm, height, g, water_y, swim_xf, fps):
    times = rig.frames(clip, min(fps, 30))
    t, q, s = rig.local_pose(clip, times)
    Pv = skinned(rig, q, t, s) @ swim_xf[:3, :3].T + swim_xf[:3, 3]
    G = rig.world(t, q, s)
    head = G[:, lm["head"], :3, 3] @ swim_xf[:3, :3].T + swim_xf[:3, 3] if "head" in lm else None
    hips = G[:, lm["hips"], :3, 3] @ swim_xf[:3, :3].T + swim_xf[:3, 3]

    def measure(dy):
        sub = (Pv[:, :, 1] + dy < water_y).mean(1)
        above = (head[:, 1] + dy > water_y).mean() if head is not None else None
        return sub, above
    sub, above = measure(0.0)
    out = {"frames": len(times), "water_y": water_y,
           "submerged_frac_mean": round(float(sub.mean()), 4),
           "submerged_frac_range": [round(float(sub.min()), 4), round(float(sub.max()), 4)],
           "head_above_frac": round(float(above), 4) if above is not None else None,
           "hips_minus_water_m": round(float(np.median(hips[:, 1]) - water_y), 4),
           "lowest_vertex_minus_water_m": round(float(Pv[:, :, 1].min() - water_y), 4)}
    if above is None:
        out["verdict"] = "MISSING"
        out["reason"] = "no head joint"
        return out
    ok = above >= g["swim_head_above_frac_min"] and g["swim_submerged_frac_min"] <= sub.mean() <= g["swim_submerged_frac_max"]
    out["verdict"] = "PASS" if ok else "FAIL"
    best = None
    for dy in np.arange(-1.5, 1.5001, 0.01):
        sb, ab = measure(dy)
        if ab >= g["swim_head_above_frac_min"] and g["swim_submerged_frac_min"] <= sb.mean() <= g["swim_submerged_frac_max"]:
            score = abs(sb.mean() - 0.6)
            if best is None or score < best[0] - 1e-12:
                best = (score, float(dy), float(sb.mean()), float(ab))
    if best:
        out["root_dy_to_pass_m"] = round(best[1], 3)
        out["root_y_to_pass"] = round(float(swim_xf[1, 3]) + best[1], 3)
        out["at_that_height"] = {"submerged_frac_mean": round(best[2], 4), "head_above_frac": round(best[3], 4)}
    else:
        out["root_dy_to_pass_m"] = None
        out["reason_no_height"] = "no root height between -1.5 and +1.5 m meets the gates"
    return out


# ---------------------------------------------------------------- transitions
def transition(rig, a, b, ra_loop, g, fps, height, lm):
    xf = g["transition_blend_s"]
    n = max(2, int(round(xf * fps)) + 1)
    u = np.linspace(0.0, xf, n)
    w = u / xf
    ca, cb = a["clip"], b["clip"]
    phases = np.linspace(0.0, 1.0, g["transition_phases"], endpoint=False) if ra_loop else np.array([1.0])
    nodes = sorted(set(rot_nodes(rig, ca)) | set(rot_nodes(rig, cb)))
    ta_all, _, qa_all, _, _ = sampled(rig, ca, fps)
    tb_all, _, qb_all, _, _ = sampled(rig, cb, fps)
    peak_in = max(float(ang_speed(qa_all, nodes, ta_all).max(initial=0.0)),
                  float(ang_speed(qb_all, nodes, tb_all).max(initial=0.0)))
    own_step = 0.0
    for c_ in (ca, cb):
        Gc = sampled(rig, c_, fps)[4]
        hc = Gc[:, lm["hips"], :3, 3]
        own_step = max(own_step, float(np.linalg.norm(np.diff(hc, axis=0), axis=1).max(initial=0.0)))
    worst = None
    for ph in phases:
        start = ca.t0 + ph * ca.duration
        if ra_loop and ca.duration > 0:
            tA = ca.t0 + np.mod(start - ca.t0 + u, ca.duration)
        else:
            tA = np.minimum(start + u, ca.t1)
        tAa, tAq, tAs = rig.local_pose(ca, tA)
        tBa, tBq, tBs = rig.local_pose(cb, cb.t0 + u)
        N = tAq.shape[1]
        q = ea.slerp(tAq.reshape(-1, 4), tBq.reshape(-1, 4), np.repeat(w, N)).reshape(n, N, 4)
        tt = tAa + (tBa - tAa) * w[:, None, None]
        ss = tAs + (tBs - tAs) * w[:, None, None]
        G = rig.world(tt, q, ss)
        peak = float(ang_speed(q, nodes, u).max(initial=0.0))
        hp = G[:, lm["hips"], :3, 3]
        step = float(np.linalg.norm(np.diff(hp, axis=0), axis=1).max(initial=0.0))
        ratio = peak / peak_in if peak_in > 1e-9 else 0.0
        rec = {"phase": round(float(ph), 4), "peak_deg_s": round(peak, 2), "speed_ratio": round(ratio, 3),
               "hips_step_m": round(step, 4)}
        if worst is None or (ratio, step) > (worst["speed_ratio"], worst["hips_step_m"]):
            worst = rec
    abs_lim = g["transition_hips_step_frac"] * height
    ok_v1 = worst["speed_ratio"] <= g["transition_speed_ratio"] and worst["hips_step_m"] <= abs_lim
    lim = max(abs_lim, g.get("transition_hips_step_own_ratio", 0.0) * own_step) if g.get("version", 1) >= 2 else abs_lim
    ok = worst["speed_ratio"] <= g["transition_speed_ratio"] and worst["hips_step_m"] <= lim
    return {"from": a["name"], "to": b["name"], "blend_s": xf, "phases": int(len(phases)),
            "peak_inside_clips_deg_s": round(peak_in, 2), "hips_step_inside_clips_m": round(own_step, 4),
            "hips_step_limit_m": round(lim, 4), "worst": worst, "verdict_v1_gate": "PASS" if ok_v1 else "FAIL",
            "verdict": "PASS" if ok else "FAIL"}


# ---------------------------------------------------------------- the fix
def fixed_name(name: str) -> str:
    return name[:-5] + "_EdonFix_Loop" if name.endswith("_Loop") else name + "_EdonFix"


def best_window(q, nodes, g, N):
    """Longest (a, b) whose ends match best: mean joint angle at a-1/a/a+1 vs b-1/b/b+1."""
    if not nodes or N < 8:
        return 0, N - 1, 0.0
    Q = q[:, nodes]
    D = np.degrees(ea.qangle(Q[:, None], Q[None, :])).mean(-1)           # (N, N)
    D3 = D.copy()
    D3[1:-1, 1:-1] = (D[:-2, :-2] + D[1:-1, 1:-1] + D[2:, 2:]) / 3.0
    lo = max(2, int(np.ceil(g["fix_window_min_frac"] * (N - 1))))
    ii, jj = np.triu_indices(N, k=lo)
    keep = (ii >= 1) & (jj <= N - 2) | ((ii == 0) & (jj == N - 1))
    ii, jj = ii[keep], jj[keep]
    vals = D3[ii, jj]
    m = float(vals.min())
    good = vals <= max(m * 1.25, m + 0.5)
    cand = np.where(good)[0]
    k = cand[np.lexsort((vals[cand], -(jj[cand] - ii[cand])))[0]]
    return int(ii[k]), int(jj[k]), float(vals[k])


def fix_clip(rig, clip, lm, g, fps, height):
    times, t, q, s, G = sampled(rig, clip, fps)
    N = len(times)
    nodes_rot = rot_nodes(rig, clip)
    lp = loop_metrics(q, G[..., :3, 3], nodes_rot, lm["hips"], height, g, rig)
    if lp["verdict"] == "PASS":
        a, b, dwin = 0, N - 1, float(lp["endpoint_mean_deg"])
    else:
        a, b, dwin = best_window(q, nodes_rot, g, N)
    ch_nodes = {}
    for ch in clip.channels:
        ch_nodes.setdefault(ch.node, set()).add(ch.path)
    tw, qw, sw = t[a:b + 1].copy(), q[a:b + 1].copy(), s[a:b + 1].copy()
    span = max(b - a, 1)
    sk = (np.arange(b - a + 1) / span)[:, None]
    # in place: remove the hips' horizontal travel over the window from the motion carrier's translation
    hips = lm["hips"]
    carrier = hips
    while carrier >= 0 and "translation" not in ch_nodes.get(carrier, set()):
        carrier = int(rig.parent[carrier])
    moved = None
    if carrier >= 0:
        D = G[b, hips, :3, 3] - G[a, hips, :3, 3]
        D[1] = 0.0
        moved = [round(float(D[0]), 4), round(float(D[2]), 4)]
        par = int(rig.parent[carrier])
        for k in range(b - a + 1):
            corr = -D * sk[k, 0]
            if par >= 0:
                corr = np.linalg.solve(G[a + k, par, :3, :3], corr)
            tw[k, carrier] += corr
    # spread the remaining end mismatch of every channel over the window
    worst = 0.0
    for nd, paths in ch_nodes.items():
        if "rotation" in paths:
            dq = ea.qmul(qw[-1, nd], ea.qconj(qw[0, nd]))
            worst = max(worst, float(np.degrees(ea.qangle(qw[-1, nd], qw[0, nd]))) if not LEAF.search(rig.names[nd]) else 0.0)
            ident = np.tile([0.0, 0.0, 0.0, 1.0], (b - a + 1, 1))
            corr = ea.slerp(ident, np.tile(ea.qconj(dq), (b - a + 1, 1)), sk[:, 0])
            qw[:, nd] = ea.qnorm(ea.qmul(corr, qw[:, nd]))
        if "translation" in paths:
            tw[:, nd] -= sk * (tw[-1, nd] - tw[0, nd])
        if "scale" in paths:
            sw[:, nd] -= sk * (sw[-1, nd] - sw[0, nd])
    new_t = times[a:b + 1] - times[a]
    chans = []
    for nd in sorted(ch_nodes):
        for path in ("translation", "rotation", "scale"):
            if path in ch_nodes[nd]:
                arr = {"translation": tw, "rotation": qw, "scale": sw}[path][:, nd]
                chans.append((nd, path, arr))
    info = {"window_frames": [a, b], "window_s": [round(float(times[a]), 4), round(float(times[b]), 4)],
            "kept_frac": round((b - a) / max(N - 1, 1), 4), "window_end_match_deg": round(dwin, 4),
            "removed_hips_travel_xz_m": moved, "carrier": rig.names[carrier] if carrier >= 0 else None,
            "max_correction_deg": round(worst, 3)}
    return new_t, chans, info


# ---------------------------------------------------------------- the run
def measure_clip(rig, c, state, r, lm, height, g, fps, rest_y, args):
    clip = c["clip"]
    times, t, q, s, G = sampled(rig, clip, fps)
    P = G[..., :3, 3]
    nodes = rot_nodes(rig, clip)
    rec = {"name": c["name"], "file": c["file"], "role": r, "duration_s": round(clip.duration, 4),
           "keys_max": int(max((len(ch.times) for ch in clip.channels), default=0)), "channels": len(clip.channels),
           "animated_joints": len(nodes)}
    checks = {}
    rm = root_metrics(G, P, lm["hips"], height, times, g)
    if looping(state, r):
        checks["loop"] = loop_metrics(q, P, nodes, lm["hips"], height, g, rig)
        checks["root_motion"] = rm
    else:
        rm = dict(rm)
        rm["verdict"] = "INFO"
        checks["root_motion"] = rm
    if state in ("walk", "run") or (state == "jump" and r in ("oneshot", "start", "land")):
        fm = foot_metrics(P, lm, times, height, g, rest_y, rm["in_place"], rm["speed_mps"])
        if state == "jump" and fm.get("verdict") == "FAIL" and fm.get("reason", "").startswith("ground speed"):
            fm["verdict"] = "INFO"           # a jump in place has no stride; its feet only need to stay planted
            fm.pop("reason", None)
        checks["foot_slide"] = fm
    if state == "jump":
        checks["jump"] = jump_metrics(P, lm, times, height, g, rest_y, r)
    if state == "ride":
        if args.mount and args.mount_xf and args.rider_xf:
            checks["mount"] = ride_metrics(rig, clip, lm, height, g, Path(args.mount).read_bytes(),
                                           placement(args.mount_xf), placement(args.rider_xf), fps)
        else:
            checks["mount"] = {"verdict": "MISSING", "reason": "no mount model and placements (--mount, --mount-xf, "
                               "--rider-xf): seat alignment not measured"}
    if state == "swim":
        if args.water_y is not None and args.swim_xf:
            checks["waterline"] = swim_metrics(rig, clip, lm, height, g, args.water_y, placement(args.swim_xf), fps)
        else:
            checks["waterline"] = {"verdict": "MISSING", "reason": "no water height and swimmer placement (--water-y, "
                                   "--swim-xf): buoyancy not measured"}
    rec["checks"] = checks
    vs = [v["verdict"] for v in checks.values()]
    rec["verdict"] = "FAIL" if "FAIL" in vs else ("MISSING" if "MISSING" in vs else "PASS")
    return rec


def run(paths, args, g) -> dict:
    src = Source(paths)
    rig = src.rig
    over = dict(kv.split("=", 1) for kv in (args.joint or []))
    lm = landmarks(rig, over)
    for k in ("hips",):
        if k not in lm:
            raise LocoError("no hips/pelvis joint found (give --joint hips=NAME)")
    G0, V0 = rest_skin(rig)
    height = float(np.ptp(V0[:, 1])) or 1.0
    rest_y = G0[:, :3, 3][:, 1]
    fps = args.fps or g["fps"]
    report = {"tool": "locomotion_test", "version": 1, "gates_file": GATES.name,
              "gates_sha256": sha256(GATES.read_bytes()) if Path(args.gates) == GATES else sha256(Path(args.gates).read_bytes()),
              "fps": fps, "files": src.files, "height_m": round(height, 4),
              "landmarks": {k: rig.names[v] for k, v in sorted(lm.items())}, "states": {}, "transitions": []}
    chosen = {}
    forced = {}
    for kv in args.clip or []:
        st, spec = kv.split("=", 1)
        f, _, cn = spec.partition(":")
        hits = [c for c in src.clips if c["file"] == Path(f).name and (not cn or c["name"] == cn)]
        if not hits:
            raise LocoError(f"--clip {kv}: no such clip")
        forced.setdefault(st, []).extend(hits)
    for st in STATES:
        cl = forced.get(st) or src.match(STATES[st])
        chosen[st] = cl
    for st in TESTED:
        cl = chosen[st]
        if not cl:
            report["states"][st] = {"verdict": "MISSING", "reason": "no clip matched " + ", ".join(STATES[st]),
                                    "clips": []}
            continue
        recs = [measure_clip(rig, c, st, role(st, c["name"]), lm, height, g, fps, rest_y, args) for c in cl]
        vs = [r["verdict"] for r in recs]
        report["states"][st] = {"verdict": "FAIL" if "FAIL" in vs else ("MISSING" if "MISSING" in vs else "PASS"),
                                "clips": recs}
    # transitions
    def pick(spec):
        st, _, rl = spec.partition(":")
        cl = chosen.get(st) or []
        if st == "jump" and not rl:
            return None
        if rl:
            cl = [c for c in cl if role(st, c["name"]) == rl]
        return cl[0] if cl else None
    for a_spec, b_spec in TRANSITIONS:
        if a_spec == "jump":
            ja = [c for c in chosen["jump"] if role("jump", c["name"]) in ("land", "oneshot")]
            a = ja[0] if ja else None
        else:
            a = pick(a_spec)
        if b_spec == "jump":
            jb = [c for c in chosen["jump"] if role("jump", c["name"]) in ("start", "oneshot")]
            b = jb[0] if jb else None
        else:
            b = pick(b_spec)
        if a is None or b is None:
            report["transitions"].append({"from": a_spec, "to": b_spec, "verdict": "MISSING",
                                          "reason": "no clip for " + (a_spec if a is None else b_spec)})
            continue
        st_a, _, rl_a = a_spec.partition(":")
        ra_loop = looping(st_a, role(st_a, a["name"]))
        tr = transition(rig, a, b, ra_loop, g, fps, height, lm)
        tr["pair"] = f"{a_spec}>{b_spec}"
        report["transitions"].append(tr)
    # fixes
    if args.fix:
        data = src.base_raw
        if len(src.files) > 1:
            report["fix_note"] = "clips from other files are written onto the first file's skeleton"
        fixes = []
        for st in TESTED:
            for c in chosen[st]:
                r = role(st, c["name"])
                if not looping(st, r):
                    continue
                rec = next(x for x in report["states"][st]["clips"] if x["name"] == c["name"] and x["file"] == c["file"])
                lv = rec["checks"].get("loop", {}).get("verdict")
                rv = rec["checks"].get("root_motion", {}).get("verdict")
                if lv == "PASS" and rv == "PASS":
                    continue
                new_t, chans, info = fix_clip(rig, c["clip"], lm, g, fps, height)
                name = fixed_name(c["name"])
                data = append_animation(data, name, new_t, chans)
                fixes.append({"state": st, "clip": c["name"], "file": c["file"], "fixed_clip": name, **info})
        Path(args.fix).write_bytes(data)
        report["fix"] = {"out": Path(args.fix).name, "sha256": sha256(data), "fixes": fixes}
        if fixes:
            frig = ea.Rig(data)
            for fx in fixes:
                clip = frig.clip(fx["fixed_clip"])
                c = {"name": fx["fixed_clip"], "file": Path(args.fix).name, "clip": clip}
                after = measure_clip(frig, c, fx["state"], role(fx["state"], fx["clip"]), lm, height, g, fps, rest_y, args)
                fx["after"] = {k: v.get("verdict") for k, v in after["checks"].items()}
                fx["after_loop"] = after["checks"].get("loop")
                fx["after_root"] = after["checks"].get("root_motion")
                big = fx["max_correction_deg"] > g["fix_max_correction_deg"]
                fixed_ok = fx["after"].get("loop") == "PASS" and fx["after"].get("root_motion") == "PASS"
                fx["verdict"] = "PASS" if fixed_ok and not big else "FAIL"
                if big:
                    fx["reason"] = (f"the fix bends a joint by {fx['max_correction_deg']} deg "
                                    f"(> {g['fix_max_correction_deg']}): regenerate the clip")
    # summary
    sv = {st: report["states"][st]["verdict"] for st in TESTED}
    tv = [t["verdict"] for t in report["transitions"]]
    report["summary"] = {"states": sv, "transitions_pass": tv.count("PASS"), "transitions_fail": tv.count("FAIL"),
                         "transitions_missing": tv.count("MISSING")}
    if "fix" in report:
        report["summary"]["fixes"] = {f["fixed_clip"]: f["verdict"] for f in report["fix"]["fixes"]}
    return report


def exit_code(report) -> int:
    vs = list(report["summary"]["states"].values()) + [t["verdict"] for t in report["transitions"]]
    if "FAIL" in vs:
        return 3
    if "MISSING" in vs:
        return 4
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("glb", nargs="+", help="skinned GLB(s) on one skeleton")
    ap.add_argument("--out", required=True, help="report JSON")
    ap.add_argument("--gates", default=str(GATES))
    ap.add_argument("--fps", type=float, default=0.0)
    ap.add_argument("--clip", action="append", help="STATE=FILE[:CLIP] (repeatable): use this clip for the state")
    ap.add_argument("--joint", action="append", help="LANDMARK=NODE (repeatable), e.g. hips=Hips")
    ap.add_argument("--mount", help="mount model GLB (ride)")
    ap.add_argument("--mount-xf", help="mount placement x,y,z,yaw_deg[,scale]")
    ap.add_argument("--rider-xf", help="rider placement x,y,z,yaw_deg[,scale] in the same space")
    ap.add_argument("--water-y", type=float, help="water surface height (swim)")
    ap.add_argument("--swim-xf", help="swimmer placement x,y,z,yaw_deg[,scale]")
    ap.add_argument("--fix", help="write a copy with corrected loop clips appended")
    args = ap.parse_args(argv)
    g = json.loads(Path(args.gates).read_text())
    try:
        report = run(args.glb, args, g)
    except (LocoError, ea.AnimError) as e:
        print("LOCOMOTION ERROR", e)
        return 2
    Path(args.out).write_text(json.dumps(report, indent=1))
    for st, v in report["summary"]["states"].items():
        clips = report["states"][st]["clips"]
        print(f"{st:5s} {v:7s} " + "; ".join(f"{c['name']} {c['verdict']} " + ",".join(
            f"{k}={x['verdict']}" for k, x in c["checks"].items()) for c in clips) if clips else
            f"{st:5s} {v:7s} {report['states'][st].get('reason', '')}")
    s = report["summary"]
    print(f"transitions PASS {s['transitions_pass']} FAIL {s['transitions_fail']} MISSING {s['transitions_missing']}")
    if "fixes" in s:
        print("fixes", json.dumps(s["fixes"]))
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
