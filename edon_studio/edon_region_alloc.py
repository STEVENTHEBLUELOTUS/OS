"""Fix #11 dense-source decimation planner (Sigma's design, FIX11_DESIGN_FOR_EZRA.md, production 8.2.0-v92adopted).

Pure numpy, deterministic, no Blender. The Blender stage (acceptance/blender_region_decimate.py) decides HOW to
collapse each region; this module decides HOW MANY triangles each region keeps, before anything collapses:

- the face core gets its gate minimum plus a 10% margin, up to half the budget, and yields first under pressure;
- the body never goes below a floor (35% of the budget), so limbs keep enough geometry to weight;
- body and hair share the rest in proportion to their raw counts, above their gate minimums (waterfill);
- if the gate minimums plus the body floor exceed the budget, the answer is INFEASIBLE with the budget that would
  be needed. Gates are never lowered.

One gate-semantics change is carried over from production and is FLAGGED wherever it is used (dense regime,
`face_core_required_tris`): when a source's face core alone has more triangles than the whole budget, the face
requirement becomes max(300, 10% of the face core) instead of 30% (which would exceed the budget). It is never
larger than the flat rule, so it can only turn an arithmetically impossible requirement into a possible one.
"""
from __future__ import annotations

import math

import numpy as np

FACE, HAIR, BODY = 0, 1, 2
REGIONS = ("face_core", "hair", "body")

# gate minimums (production quality_gates.py)
FACE_CORE_SURVIVAL_MIN = 0.30
FACE_CORE_ABS_MIN_TRIS = 300
HAIR_SURVIVAL_MIN = 0.08
BODY_SURVIVAL_MIN = 0.02
BODY_ABS_MIN_TRIS = 400
FACE_CORE_DENSE_PROPORTION_MIN = 0.10
# planner constants (production region_allocation.py)
FACE_MARGIN = 1.10
FACE_KEEP_SHARE = 0.50
DECIMATOR_TOLERANCE = 0.02
BODY_POSEMATCH_FLOOR_SHARE = 0.35
# normalized frame for region classification: 1.75 m tall, +Z up, facing -Y, feet at z = 0
NORMALIZED_HEIGHT = 1.75


def normalize_gltf_positions(P):
    """glTF positions (+Y up, facing +Z, any scale) -> the planner frame (+Z up, facing -Y, 1.75 m, feet at 0,
    centred on the bounding box in x and y)."""
    P = np.asarray(P, np.float64)
    Q = np.c_[P[:, 0], -P[:, 2], P[:, 1]]
    h = np.ptp(Q[:, 2])
    if h <= 0:
        raise ValueError("degenerate mesh: zero height")
    Q = Q * (NORMALIZED_HEIGHT / h)
    Q[:, 2] -= Q[:, 2].min()
    Q[:, 0] -= 0.5 * (Q[:, 0].min() + Q[:, 0].max())
    Q[:, 1] -= 0.5 * (Q[:, 1].min() + Q[:, 1].max())
    return Q


def normalize_zup_positions(P):
    """Blender-frame positions (+Z up, facing -Y; a glTF import) -> the planner frame (1.75 m, feet at 0, centred)."""
    P = np.asarray(P, np.float64)
    h = np.ptp(P[:, 2])
    if h <= 0:
        raise ValueError("degenerate mesh: zero height")
    Q = P * (NORMALIZED_HEIGHT / h)
    Q[:, 2] -= Q[:, 2].min()
    Q[:, 0] -= 0.5 * (Q[:, 0].min() + Q[:, 0].max())
    Q[:, 1] -= 0.5 * (Q[:, 1].min() + Q[:, 1].max())
    return Q


def classify_regions(verts_n, faces):
    """Per-triangle region ids (FACE/HAIR/BODY) and counts, in the normalized frame (production rules).

    face_core: centres with 1.50 <= z <= 1.72, |x| <= 0.12, y <= 0.02, plus ears 1.52 <= z <= 1.67,
    0.09 <= |x| <= 0.145; hair: z >= 1.60 and not face; body: the rest. If the boxes find no face triangle,
    a relative head band (top 22% of the height; face = front half within 0.6 of the head half-width;
    hair = top 10% outside the face) is used and recorded."""
    V = np.asarray(verts_n, np.float64)
    F = np.asarray(faces, np.int64)
    c = V[F].mean(axis=1)
    x, y, z = c[:, 0], c[:, 1], c[:, 2]
    face = ((z >= 1.50) & (z <= 1.72) & (np.abs(x) <= 0.12) & (y <= 0.02)) | \
           ((z >= 1.52) & (z <= 1.67) & (np.abs(x) >= 0.09) & (np.abs(x) <= 0.145))
    hair = (z >= 1.60) & ~face
    detector = "ABSOLUTE_BOXES"
    if not face.any():
        detector = "RELATIVE_HEAD_BAND_FALLBACK"
        z0, z1 = V[:, 2].min(), V[:, 2].max()
        head = z >= z1 - 0.22 * (z1 - z0)
        if head.any():
            hx = c[head, 0]
            cx, half = 0.5 * (hx.min() + hx.max()), 0.5 * (hx.max() - hx.min())
            front = y <= np.median(c[head, 1])
            face = head & front & (np.abs(x - cx) <= 0.6 * half)
        hair = (z >= z1 - 0.10 * (z1 - z0)) & ~face
    ids = np.full(len(F), BODY, np.int8)
    ids[hair] = HAIR
    ids[face] = FACE
    counts = {"face_core": int((ids == FACE).sum()), "hair": int((ids == HAIR).sum()),
              "body": int((ids == BODY).sum()), "region_detector": detector}
    return ids, counts


def gate_minimums(counts):
    f, h, b = (int(counts.get(r, 0)) for r in REGIONS)
    return {"face_core": max(math.ceil(FACE_CORE_SURVIVAL_MIN * f), min(f, FACE_CORE_ABS_MIN_TRIS)),
            "hair": math.ceil(HAIR_SURVIVAL_MIN * h),
            "body": max(math.ceil(BODY_SURVIVAL_MIN * b), min(b, BODY_ABS_MIN_TRIS))}


def face_core_required_tris(face_before, budget=None):
    """Face triangles the face gate requires. FLAGGED gate-semantics change (dense regime, production Pass 15):
    with a budget and a face core larger than the whole budget, max(300, 10%) capped by the budget and the face;
    otherwise the flat 30%. Never larger than the flat rule."""
    face_before = int(face_before)
    if face_before <= 0:
        return 0
    flat = math.ceil(FACE_CORE_SURVIVAL_MIN * face_before)
    if budget is not None and face_before > budget:
        dense = min(face_before, int(budget), max(FACE_CORE_ABS_MIN_TRIS,
                                                  math.ceil(FACE_CORE_DENSE_PROPORTION_MIN * face_before)))
        return min(dense, flat)
    return flat


def _waterfill(total, lower, upper, weight, iters=80):
    """x_i = clip(lam * w_i, lower_i, upper_i) with sum(x) = total (lam by bisection)."""
    keys = list(lower)
    lo_sum = sum(lower[k] for k in keys)
    hi_sum = sum(upper[k] for k in keys)
    if total <= lo_sum:
        return {k: float(lower[k]) for k in keys}
    if total >= hi_sum:
        return {k: float(upper[k]) for k in keys}

    def at(lam):
        return {k: min(max(lam * weight[k], lower[k]), upper[k]) for k in keys}
    a, b = 0.0, 1.0
    while sum(at(b).values()) < total:
        b *= 2.0
    for _ in range(iters):
        m = 0.5 * (a + b)
        if sum(at(m).values()) < total:
            a = m
        else:
            b = m
    return at(b) if sum(at(b).values()) <= total + 1e-9 else at(a)


def plan_region_allocation(counts, budget, body_floor_tris=None):
    """The production planner. Returns a plan dict (status PLANNED / INFEASIBLE / NO_DECIMATION_NEEDED)."""
    raw = {r: int(counts.get(r, 0)) for r in REGIONS}
    budget = int(budget)
    total = sum(raw.values())
    mins = gate_minimums(raw)
    base = {"budget": budget, "raw": raw, "gate_minimums": mins, "seam_locks_required": True}
    if total <= budget:
        return {**base, "status": "NO_DECIMATION_NEEDED", "feasible": True, "targets": dict(raw),
                "decimator_goals": dict(raw), "ratios": {r: 1.0 for r in REGIONS}, "predicted_total": total,
                "predicted_face_survival": 1.0, "predicted_face_gate_pass": True, "body_floor_tris": None,
                "body_floor_applied": False}
    if sum(mins.values()) > budget:
        return {**base, "status": "INFEASIBLE", "feasible": False, "required_budget": sum(mins.values()),
                "note": "gate minimums exceed the budget; gates are not lowered: re-generate or re-topologize "
                        "the source, or raise the budget"}
    face_gate_plan = math.ceil(FACE_CORE_SURVIVAL_MIN * raw["face_core"] * FACE_MARGIN)
    face_comfort = math.floor(FACE_KEEP_SHARE * budget)
    face_target = min(raw["face_core"], max(face_gate_plan, mins["face_core"], face_comfort))
    remaining = budget - face_target
    body_floor = int(body_floor_tris) if body_floor_tris is not None else round(BODY_POSEMATCH_FLOOR_SHARE * budget)
    body_lower = max(mins["body"], min(body_floor, raw["body"]))
    lower = {"body": body_lower, "hair": mins["hair"]}
    upper = {"body": raw["body"], "hair": raw["hair"]}
    if sum(lower.values()) > remaining:
        face_target = mins["face_core"]
        remaining = budget - face_target
        if sum(lower.values()) > remaining:
            return {**base, "status": "INFEASIBLE", "feasible": False, "body_floor_tris": body_floor,
                    "required_budget": mins["face_core"] + sum(lower.values()),
                    "note": "face minimum + hair minimum + body floor exceed the budget; gates are not lowered"}
    share = _waterfill(remaining, lower, upper, {"body": raw["body"], "hair": raw["hair"]})
    targets = {"face_core": int(face_target), "hair": int(math.floor(share["hair"])),
               "body": int(math.floor(share["body"]))}
    floors = {"face_core": mins["face_core"], "hair": mins["hair"], "body": body_lower}
    goals = {r: (raw[r] if targets[r] >= raw[r] else max(floors[r], math.floor(targets[r] * (1 - DECIMATOR_TOLERANCE))))
             for r in REGIONS}
    surv = goals["face_core"] / raw["face_core"] if raw["face_core"] else 1.0
    return {**base, "status": "PLANNED", "feasible": True, "targets": targets, "decimator_goals": goals,
            "goal_floors": floors, "ratios": {r: (goals[r] / raw[r] if raw[r] else 1.0) for r in REGIONS},
            "predicted_total": sum(goals.values()), "predicted_face_survival": surv,
            "predicted_face_gate_pass": goals["face_core"] >= mins["face_core"],
            "body_floor_tris": body_floor, "body_floor_applied": body_lower > mins["body"]}


def effective_minimums(plan):
    """Re-plan lower bounds: face uses the dense-regime requirement (flagged), body its floor, hair its minimum."""
    raw, mins, budget = plan["raw"], plan["gate_minimums"], plan["budget"]
    face_eff = min(mins["face_core"], face_core_required_tris(raw["face_core"], budget=budget))
    return {"face_core": face_eff, "hair": mins["hair"],
            "body": max(mins["body"], plan.get("goal_floors", {}).get("body", mins["body"]))}


def replan_with_floors(plan, floors, budget):
    """After a region could not collapse to its goal (measured floor), raise it to the floor and cut the region
    with the most slack above max(effective minimum, measured floor, body floor) until the goals fit. Returns the
    new plan, or None when nothing is left to cut (the build then fails honestly; gates are not lowered)."""
    goals = dict(plan["decimator_goals"])
    raw = plan["raw"]
    for r, f in floors.items():
        goals[r] = min(raw[r], max(goals[r], int(f)))
    eff = effective_minimums(plan)
    bound = {r: max(eff[r], int(floors.get(r, 0))) for r in REGIONS}
    over = sum(goals.values()) - int(budget)
    while over > 0:
        slack = {r: goals[r] - bound[r] for r in REGIONS}
        r = max(slack, key=slack.get)
        if slack[r] <= 0:
            return None
        cut = min(over, slack[r])
        goals[r] -= cut
        over -= cut
    out = dict(plan)
    out.update({"decimator_goals": goals, "predicted_total": sum(goals.values()), "measured_floors": dict(floors),
                "replan_bounds": bound, "face_rule": "dense_regime" if eff["face_core"] < plan["gate_minimums"]["face_core"] else "flat",
                "ratios": {r: (goals[r] / raw[r] if raw[r] else 1.0) for r in REGIONS},
                "predicted_face_survival": goals["face_core"] / raw["face_core"] if raw["face_core"] else 1.0})
    return out


def verify_plan(plan, achieved, dense_regime=False):
    """Post-decimation check: total within the budget and the face gate (flat, or the flagged dense rule)."""
    raw_face = plan["raw"]["face_core"]
    need = face_core_required_tris(raw_face, budget=plan["budget"] if dense_regime else None)
    total = sum(int(achieved.get(r, 0)) for r in REGIONS)
    return {"total": total, "within_budget": total <= plan["budget"], "face_required": need,
            "face_survival": achieved.get("face_core", 0) / raw_face if raw_face else 1.0,
            "face_survival_ok": achieved.get("face_core", 0) >= need,
            "face_rule": "dense_regime" if dense_regime and need < math.ceil(FACE_CORE_SURVIVAL_MIN * raw_face) else "flat"}


def boundary_vertices(faces, region):
    """Vertices used by faces of two or more regions: the seams that region decimation must lock."""
    F = np.asarray(faces, np.int64)
    reg = np.asarray(region)
    seen = {}
    for fi, tri in enumerate(F):
        for v in tri:
            seen.setdefault(int(v), set()).add(int(reg[fi]))
    return np.array(sorted(v for v, rs in seen.items() if len(rs) > 1), np.int64)


def global_ratio_baseline(counts, budget):
    """What one global collapse ratio implies (the mechanism measured starving faces), for comparison only."""
    raw = {r: int(counts.get(r, 0)) for r in REGIONS}
    ratio = min(1.0, budget / max(1, sum(raw.values())))
    return {"ratio": ratio, "face_core": math.floor(raw["face_core"] * ratio),
            "face_survival": ratio, "face_gate_pass": ratio >= FACE_CORE_SURVIVAL_MIN}
