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

V9.4 additions (Ezra, after the first 38-character run; FLAGGED as gate additions, nothing is lowered):
- a shape gate (`front_silhouette`, `limb_gap_check`): budget, island and face gates passed a body whose arms and
  legs had fused (source 1fab24, body collapsed to its measured floor) and one whose legs had webbed together
  (10a2a406). In the front view of the source, gaps at least 1.5 cm wide (between the legs, between arm and torso)
  may close over at most 5 cm of body height, and parts at least 2 cm wide may vanish over at most 8 cm;
- a shape re-plan (`body_allocation`): when the shape gate fails, the body takes triangles from the face, never
  below the face gate (dense rule where it applies) plus the decimator tolerance;
- `search_ratio(at_least=True)` for the face: landing one triangle under the face goal failed the face gate
  (577 of 578);
- planning with the dense face rule (Steven, 2026-12-12, FLAGGED): when Sigma's flat-minimum plan is INFEASIBLE
  and the face core alone exceeds the budget, the plan is made with the dense requirement the face gate already
  accepts. Plans the flat rule can make are unchanged (see `plan_region_allocation`).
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
FACE_OVERSHOOT_SLACK = 2           # V9.4: the face is searched to REACH its goal; one collapse moves the count by 2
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


def plan_region_allocation(counts, budget, body_floor_tris=None, dense_fallback=True):
    """The production planner. Returns a plan dict (status PLANNED / INFEASIBLE / NO_DECIMATION_NEEDED).

    Sigma's design plans with the flat gate minimums. V9.4 (Steven, 2026-12-12: "do whatever we need to do to fit
    them all"; FLAGGED): when that plan is INFEASIBLE and the face core alone exceeds the budget, the plan is made
    again with the dense face requirement the face gate already accepts (`face_core_required_tris`). The flat plan
    is kept under "flat_plan"; plans the flat rule can make are unchanged."""
    raw = {r: int(counts.get(r, 0)) for r in REGIONS}
    budget = int(budget)
    mins = gate_minimums(raw)
    plan = _plan_with_minimums(raw, budget, body_floor_tris, mins, dense=False)
    if plan["status"] != "INFEASIBLE" or not dense_fallback or raw["face_core"] <= budget:
        return plan
    dense_mins = dict(mins)
    dense_mins["face_core"] = face_core_required_tris(raw["face_core"], budget)
    dense = _plan_with_minimums(raw, budget, body_floor_tris, dense_mins, dense=True)
    dense["flat_plan"] = {k: plan.get(k) for k in ("status", "required_budget", "note", "gate_minimums")}
    dense["face_rule"] = "dense_regime"
    dense["planning_note"] = ("flat-minimum plan INFEASIBLE and the face core exceeds the budget: planned with the "
                              "flagged dense face rule (Steven, 2026-12-12)")
    return dense


def _plan_with_minimums(raw, budget, body_floor_tris, mins, dense=False):
    total = sum(raw.values())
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
    if dense:      # the margin is planned over the requirement that applies (Sigma's 30% x 1.10 in the flat rule)
        face_gate_plan = math.ceil(mins["face_core"] * FACE_MARGIN)
    else:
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
    goals = _fit_goals(goals, {r: min(raw[r], floors[r]) for r in REGIONS}, budget - FACE_OVERSHOOT_SLACK) or goals
    surv = goals["face_core"] / raw["face_core"] if raw["face_core"] else 1.0
    return {**base, "status": "PLANNED", "feasible": True, "targets": targets, "decimator_goals": goals,
            "goal_floors": floors, "ratios": {r: (goals[r] / raw[r] if raw[r] else 1.0) for r in REGIONS},
            "predicted_total": sum(goals.values()), "predicted_face_survival": surv,
            "predicted_face_gate_pass": goals["face_core"] >= mins["face_core"],
            "body_floor_tris": body_floor, "body_floor_applied": body_lower > mins["body"]}


def _fit_goals(goals, bound, limit):
    """Cut the goals with the most room above their bound until they sum to at most `limit`; None if impossible."""
    goals = dict(goals)
    over = sum(goals.values()) - int(limit)
    while over > 0:
        slack = {r: goals[r] - bound[r] for r in REGIONS}
        r = max(slack, key=slack.get)
        if slack[r] <= 0:
            return None
        cut = min(over, slack[r])
        goals[r] -= cut
        over -= cut
    return goals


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
    over = sum(goals.values()) - (int(budget) - FACE_OVERSHOOT_SLACK)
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


# ---- V9.4 shape gate -------------------------------------------------------------------------------------------
SHAPE_PX = NORMALIZED_HEIGHT / 800            # 2.19 mm pixels in the planner frame
SHAPE_BOX = (-1.0, 1.0, -0.02, 1.80)          # front view x0, x1, z0, z1 (m, planner frame)
SHAPE_BODY_TOP = 1.42                          # m; rows above are the head (face and hair have their own gates)
SHAPE_GAP_MIN = 0.015                          # m; narrower source gaps (between fingers) are not checked
SHAPE_PART_MIN = 0.02                          # m; narrower source parts are not checked
SHAPE_CLOSED_MAX = 0.05                        # m of body height over which a checked gap may close
SHAPE_LOST_MAX = 0.08                          # m of body height over which a checked part may vanish (~half a hand)
SHAPE_REPLAN_STEPS = 4                         # decimations tried by the shape re-plan


def planner_frame(P):
    """(scale, offset) that takes +Z-up positions to the planner frame (1.75 m, feet at 0, bounding box centred in
    x and y), so a decimated copy can be put in exactly the frame of its source."""
    P = np.asarray(P, np.float64)
    h = np.ptp(P[:, 2])
    if h <= 0:
        raise ValueError("degenerate mesh: zero height")
    off = np.array([0.5 * (P[:, 0].min() + P[:, 0].max()), 0.5 * (P[:, 1].min() + P[:, 1].max()), P[:, 2].min()])
    return NORMALIZED_HEIGHT / h, off


def to_planner_frame(P, frame):
    scale, off = frame
    return (np.asarray(P, np.float64) - off) * scale


def front_silhouette(P, F, px=SHAPE_PX, box=SHAPE_BOX, max_points=2_000_000):
    """Filled front view (x across, z up; row 0 at z0) of a triangle mesh in the planner frame. Each triangle is
    sampled on a barycentric grid finer than half a pixel, so every pixel lying inside a triangle is filled."""
    x0, x1, z0, z1 = box
    W, H = int(round((x1 - x0) / px)), int(round((z1 - z0) / px))
    mask = np.zeros((H, W), bool)
    F = np.asarray(F, np.int64).reshape(-1, 3)
    if len(F) == 0:
        return mask
    P2 = np.asarray(P, np.float64)[:, [0, 2]]
    A, B, C = P2[F[:, 0]], P2[F[:, 1]], P2[F[:, 2]]
    L = np.max([np.linalg.norm(B - A, axis=1), np.linalg.norm(C - B, axis=1), np.linalg.norm(A - C, axis=1)], axis=0)
    k = np.clip(np.ceil(L / (0.5 * px)).astype(np.int64), 1, 4000)
    for kk in np.unique(k):
        sel = np.nonzero(k == kk)[0]
        i, j = np.meshgrid(np.arange(kk + 1), np.arange(kk + 1), indexing="ij")
        keep = (i + j) <= kk
        u, v = (i[keep] / kk)[None, :, None], (j[keep] / kk)[None, :, None]
        step = max(1, max_points // u.shape[1])
        for c0 in range(0, len(sel), step):
            s = sel[c0:c0 + step]
            a, b, c = A[s][:, None, :], B[s][:, None, :], C[s][:, None, :]
            pts = (a + u * (b - a) + v * (c - a)).reshape(-1, 2)
            ix = np.floor((pts[:, 0] - x0) / px).astype(np.int64)
            iz = np.floor((pts[:, 1] - z0) / px).astype(np.int64)
            ok = (ix >= 0) & (ix < W) & (iz >= 0) & (iz < H)
            mask[iz[ok], ix[ok]] = True
    return mask


def _runs(row):
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    return np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]


def limb_gap_check(src, res, px=SHAPE_PX, z0=SHAPE_BOX[2], top=SHAPE_BODY_TOP, gap_min=SHAPE_GAP_MIN,
                   part_min=SHAPE_PART_MIN, closed_max=SHAPE_CLOSED_MAX, lost_max=SHAPE_LOST_MAX):
    """Compare front silhouettes (source, result; same frame) row by row below `top`. A row counts as closed when a
    source gap at least gap_min wide is more than half filled in the result, and as lost when a source part at least
    part_min wide is less than half covered. Fused legs or arms close tens of cm (measured: 16.8 and 59.9 cm);
    rounding at the crotch top and a filled thumb web close at most 3.3 cm on the V9.4 characters."""
    rows = min(src.shape[0], res.shape[0], int(round((top - z0) / px)))
    closed, lost, gap_rows, part_rows = [], [], 0, 0
    for z in range(rows):
        row = src[z]
        if not row.any():
            continue
        s, e = _runs(row)
        r = res[z]
        gaps = [(g0, g1) for g0, g1 in zip(e[:-1], s[1:]) if (g1 - g0) * px >= gap_min]
        if gaps:
            gap_rows += 1
            if any(r[g0:g1].mean() > 0.5 for g0, g1 in gaps):
                closed.append(z)
        parts = [(a, b) for a, b in zip(s, e) if (b - a) * px >= part_min]
        if parts:
            part_rows += 1
            if any(r[a:b].mean() < 0.5 for a, b in parts):
                lost.append(z)
    closed_m, lost_m = len(closed) * px, len(lost) * px

    def span(z):
        return [round(z0 + z[0] * px, 3), round(z0 + (z[-1] + 1) * px, 3)] if z else None
    return {"closed_m": round(closed_m, 4), "lost_m": round(lost_m, 4), "closed_span_m": span(closed),
            "lost_span_m": span(lost), "gap_rows_checked": gap_rows, "part_rows_checked": part_rows,
            "thresholds_m": {"closed_max": closed_max, "lost_max": lost_max, "gap_min": gap_min,
                             "part_min": part_min, "body_top": top, "pixel": px},
            "passed": bool(closed_m <= closed_max + 1e-9 and lost_m <= lost_max + 1e-9)}


def body_allocation(counts, budget, body, floors=None):
    """Shape re-plan: a plan with the body fixed at `body` triangles, hair at its gate minimum (or measured floor)
    and the face given the rest. None when the face would fall below its gate (the flagged dense rule where it
    applies) plus the decimator tolerance, or below a measured face floor. Gates are never lowered."""
    raw = {r: int(counts.get(r, 0)) for r in REGIONS}
    budget = int(budget)
    mins = gate_minimums(raw)
    floors = floors or {}
    hair = min(raw["hair"], max(mins["hair"], int(floors.get("hair", 0))))
    body = min(raw["body"], max(int(body), int(floors.get("body", 0))))
    body_goal = body if body >= raw["body"] else max(mins["body"], math.floor(body * (1 - DECIMATOR_TOLERANCE)))
    face_need = min(raw["face_core"], max(math.ceil(face_core_required_tris(raw["face_core"], budget)
                                                    * (1 + DECIMATOR_TOLERANCE)), int(floors.get("face_core", 0))))
    face = min(raw["face_core"], budget - hair - body - FACE_OVERSHOOT_SLACK)
    if face < face_need or body_goal < mins["body"]:
        return None
    goals = {"face_core": face, "hair": hair, "body": body_goal}
    return {"status": "PLANNED", "feasible": True, "budget": budget, "raw": raw, "gate_minimums": mins,
            "seam_locks_required": True, "targets": {"face_core": face, "hair": hair, "body": body},
            "decimator_goals": goals, "goal_floors": {"face_core": face_need, "hair": mins["hair"], "body": mins["body"]},
            "ratios": {r: (goals[r] / raw[r] if raw[r] else 1.0) for r in REGIONS},
            "predicted_total": sum(goals.values()),
            "predicted_face_survival": face / raw["face_core"] if raw["face_core"] else 1.0,
            "predicted_face_gate_pass": face >= face_need, "body_floor_tris": body, "body_floor_applied": True,
            "shape_replan": True, "measured_floors": dict(floors)}


def max_shape_body(counts, budget, floors=None):
    """The largest body the shape re-plan may give (face at its need, hair at its minimum or floor)."""
    raw = {r: int(counts.get(r, 0)) for r in REGIONS}
    floors = floors or {}
    mins = gate_minimums(raw)
    hair = min(raw["hair"], max(mins["hair"], int(floors.get("hair", 0))))
    face_need = min(raw["face_core"], max(math.ceil(face_core_required_tris(raw["face_core"], int(budget))
                                                    * (1 + DECIMATOR_TOLERANCE)), int(floors.get("face_core", 0))))
    return min(raw["body"], int(budget) - hair - face_need - FACE_OVERSHOOT_SLACK)


def search_ratio(count_at, goal, at_least=False, lo=0.002, hi=1.0, steps=24):
    """Bisection over a collapse ratio, count_at(ratio) -> triangles (non-decreasing in ratio). at_least=False: the
    largest ratio whose count is <= goal (hair, body). at_least=True: the smallest ratio whose count is >= goal
    (the face, which must not land under its goal)."""
    best = hi if at_least else lo
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        n = count_at(mid)
        if at_least:
            if n >= goal:
                best, hi = mid, mid
            else:
                lo = mid
        elif n <= goal:
            best, lo = mid, mid
        else:
            hi = mid
    return best


# ---- V9.6 joint zones (hands, neck, knees) inside the body region -------------------------------------------------
# FLAGGED gate addition (Ezra, V9.6, for big3's paddle hands and coarse knees). The planner above is unchanged: it
# still decides the body's goal. At collapse time the body goal is split: each zone found by edon_joint_zones keeps
# at least its share of the budget (hands 4.9% each = 211 of 4,300, the Council's ~210-triangle hands; neck and knees
# 2.5% = 108), never less than the body's average survival and never more than its raw count; all zones together
# take at most ZONE_MAX_BODY_SHARE of the body goal. The rest of the body collapses to what is left. Zones are
# collapsed like regions: their borders are locked and welded, so no crack opens at a zone edge.
ZONES = ("hand_l", "hand_r", "neck", "knee_l", "knee_r")
ZONE_BUDGET_SHARE = {"hand_l": 0.049, "hand_r": 0.049, "neck": 0.025, "knee_l": 0.025, "knee_r": 0.025}
ZONE_MIN_TRIS = {"hand_l": 60, "hand_r": 60, "neck": 24, "knee_l": 24, "knee_r": 24}
ZONE_MAX_BODY_SHARE = 0.45


def zone_goals(body_goal, zone_raw, body_raw, budget):
    """Split a body goal between the joint zones and the rest of the body.

    zone_raw: {zone: raw triangles inside the body}; body_raw: all body triangles (zones included).
    Returns ({zone: goal}, rest_goal, note). A zone with no triangles gets no goal."""
    body_goal, body_raw, budget = int(body_goal), int(body_raw), int(budget)
    if body_raw <= 0 or body_goal >= body_raw:
        return {z: int(n) for z, n in zone_raw.items() if n > 0}, max(0, body_goal - sum(zone_raw.values())), "no cut"
    surv = body_goal / body_raw
    goals = {}
    for z, n in zone_raw.items():
        n = int(n)
        if n <= 0:
            continue
        want = max(round(ZONE_BUDGET_SHARE.get(z, 0.0) * budget), ZONE_MIN_TRIS.get(z, 0), math.ceil(surv * n))
        goals[z] = min(n, int(want))
    cap = math.floor(ZONE_MAX_BODY_SHARE * body_goal)
    note = "zones at their shares"
    total = sum(goals.values())
    if total > cap:
        floor = {z: min(int(zone_raw[z]), math.ceil(surv * int(zone_raw[z]))) for z in goals}
        room = cap - sum(floor.values())
        extra = {z: goals[z] - floor[z] for z in goals}
        ex_sum = sum(extra.values())
        if room <= 0 or ex_sum <= 0:
            goals = floor
        else:
            goals = {z: floor[z] + math.floor(extra[z] * room / ex_sum) for z in goals}
        note = f"zones scaled to {ZONE_MAX_BODY_SHARE:.0%} of the body goal"
    rest = body_goal - sum(goals.values())
    return goals, rest, note
