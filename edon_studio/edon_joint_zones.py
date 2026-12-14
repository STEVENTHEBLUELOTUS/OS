"""V9.6 joint zones for Fix #11: where the hands, neck and knees are on a static A-pose character, before any rig.

Why: at 4,300 triangles big3's hands kept 10 and 14 hand-chain vertices (paddles) and its knee/crouch clips fell from
39/43 to 20/43, while the budget, face, island and shape gates all passed (V9.5 evidence). The shape gate does not
look at fingers (source gaps under 1.5 cm are not checked) and the planner treats the whole body as one region, so
the collapse spends the body's triangles where the surface is flattest, not where it bends.

This module finds the zones on the decimation mesh itself, in the planner frame of edon_region_alloc (+Z up, facing
-Y, 1.75 m, feet at 0, centred): no template, no markers, numpy + scipy.ndimage (the fitter's silhouette tools):

- hands: each arm is traced in the front silhouette from below the shoulder to its tip (edon_fit_rig._track_arm,
  the same tracker the fitted rig uses); the hand zone is the arm's last HAND_REACH (13% of the height, a hand is
  10-11% of stature) along the arm axis, inside the arm's silhouette spans;
- neck: the narrowest row of the central run between the armpits and the top of the head, a band NECK_BELOW under
  it and NECK_ABOVE over it, within 1.6 neck half-widths of the midline;
- knees: half way between the hip (crotch + 4% of the height) and the ankle (4.5% of the height) on each side,
  a band of +-KNEE_HALF (4.5%, the knee hinge blend of the fitted rig).

Heuristics, not joints: a zone only decides where the decimator keeps more triangles, so a few centimetres either
way costs nothing. When a part cannot be found (a hand touching the body, legs inside a long skirt) the zone is
left empty or placed by proportion, and the report says which with a flag. Never used for weights.
"""
from __future__ import annotations

import numpy as np

import edon_fit_rig as fr

ZONES = ("hand_l", "hand_r", "neck", "knee_l", "knee_r")
ZONE_ID = {z: i + 1 for i, z in enumerate(ZONES)}          # 0 = no zone
HAND_REACH = 0.13
NECK_BELOW, NECK_ABOVE = 0.035, 0.02
NECK_WIDTH_FACTOR = 1.6
HIP_ABOVE_CROTCH = 0.04
ANKLE_HEIGHT = 0.045
KNEE_HALF = 0.045
KNEE_FALLBACK = 0.27                                        # knee height / stature when the crotch is not found
SEED_FRACTIONS = (0.72, 0.52)


def _front(V, F, H):
    S = fr.surface_samples(V, F, H / 800, seed=0)
    S2 = np.c_[S[:, 0], S[:, 2]]
    front = fr.Front(np.vstack([S2, np.c_[V[:, 0], V[:, 2]]]), H / 400)
    return S, S2, front


def _dilate_spans(spans, px):
    return {r: (a - px, b + px) for r, (a, b) in spans.items()}


def _in_spans(front, pts2, spans):
    rows = ((pts2[:, 1] - front.y0) / front.px).astype(int)
    cols = ((pts2[:, 0] - front.x0) / front.px).astype(int)
    lo = np.full(front.img.shape[0] + 2, 1 << 30)
    hi = np.full(front.img.shape[0] + 2, -1)
    for r, (a, b) in spans.items():
        if 0 <= r < len(lo):
            lo[r], hi[r] = a, b
    ok = (rows >= 0) & (rows < len(lo))
    m = np.zeros(len(pts2), bool)
    m[ok] = (cols[ok] >= lo[rows[ok]]) & (cols[ok] <= hi[rows[ok]])
    return m


def find_zones(V, F):
    """Per-triangle zone ids (0 none, ZONE_ID[...] otherwise) for a mesh in the planner frame, and a report."""
    V = np.asarray(V, np.float64)
    F = np.asarray(F, np.int64)
    zmin, zmax = V[:, 2].min(), V[:, 2].max()
    H = zmax - zmin
    S, S2, front = _front(V, F, H)
    C = V[F].mean(axis=1)
    C2 = np.c_[C[:, 0], C[:, 2]]
    band = np.abs(S[:, 2] - (zmin + 0.6 * H)) < 0.02 * H
    mid = float(np.median(S[band, 0])) if band.any() else 0.0
    ids = np.zeros(len(F), np.int8)
    rep = {"height": round(float(H), 4), "mid_x": round(mid, 4), "flags": [], "landmarks": {}}

    # ---- hands
    seed_rows = [front.row(front.y0 + f * H) for f in np.linspace(*SEED_FRACTIONS, 41)]
    arm_rows = {}
    for side, s in ((1, "l"), (-1, "r")):
        try:
            spans, armpit, tip_row, flags = fr._track_arm(front.img, front.col(mid), side, seed_rows)
        except fr.FitRigError as e:
            rep["flags"].append(f"hand_{s}_not_found: {e}")
            continue
        rep["flags"] += [f"{f}_{s}" for f in flags]
        A = S[fr._mask_points(front, S2, spans)]
        if len(A) < 50:
            rep["flags"].append(f"hand_{s}_too_few_arm_points")
            continue
        c = A.mean(0)
        d = np.linalg.svd(A - c, full_matrices=False)[2][0]
        if d[2] > 0:                                      # the arm axis points down the arm
            d = -d
        u = (A - c) @ d
        tip = A[np.argmax(u)]
        u_tip = float(u.max())
        sel = _in_spans(front, C2, _dilate_spans(spans, 2)) & ((C - c) @ d >= u_tip - HAND_REACH * H)
        sel &= (C[:, 0] - mid) * side > 0
        ids[sel & (ids == 0)] = ZONE_ID[f"hand_{s}"]
        arm_rows[s] = spans
        rep["landmarks"][f"fingertip_{s}"] = [round(float(x), 4) for x in tip]
        rep["landmarks"][f"wrist_{s}"] = [round(float(x), 4) for x in tip - d * HAND_REACH * H]
        rep["landmarks"][f"armpit_z_{s}"] = round(float(front.h(armpit)), 4)

    # ---- neck: narrowest central run between the armpits and the top of the head
    top_r = front.row(zmax - 0.04 * H)
    lo_z = max([rep["landmarks"].get(f"armpit_z_{s}", zmin + 0.80 * H) for s in ("l", "r")])
    best = None
    for r in range(front.row(lo_z), max(front.row(lo_z) + 1, top_r)):
        runs = [q for q in fr._runs(front.img[r]) if q[0] <= front.col(mid) <= q[1]]
        if runs:
            w = (runs[0][1] - runs[0][0] + 1) * front.px
            if best is None or w < best[0]:
                best = (w, r)
    if best is None:
        rep["flags"].append("neck_not_found")
    else:
        zn = front.h(best[1])
        half = 0.5 * best[0]
        sel = (C[:, 2] >= zn - NECK_BELOW * H) & (C[:, 2] <= zn + NECK_ABOVE * H)
        sel &= np.abs(C[:, 0] - mid) <= NECK_WIDTH_FACTOR * half + 0.01 * H
        ids[sel & (ids == 0)] = ZONE_ID["neck"]
        rep["landmarks"]["neck_z"] = round(float(zn), 4)
        rep["landmarks"]["neck_half_width"] = round(float(half), 4)

    # ---- knees: half way between hip (crotch + 4%) and ankle (4.5%)
    c0 = front.col(mid)
    firsts = []
    for cc in range(c0 - 2, c0 + 3):
        rr = np.flatnonzero(front.img[:, cc]) if 0 <= cc < front.img.shape[1] else []
        if len(rr):
            firsts.append(rr.min())
    crotch = front.h(int(np.median(firsts))) if firsts else None
    if crotch is None or crotch - zmin < 0.25 * H:
        kz = zmin + KNEE_FALLBACK * H
        rep["flags"].append("knee_height_by_proportion (crotch not found or legs joined: skirt or dress)")
    else:
        hip = crotch + HIP_ABOVE_CROTCH * H
        ankle = zmin + ANKLE_HEIGHT * H
        kz = ankle + 0.5 * (hip - ankle)
        rep["landmarks"]["crotch_z"] = round(float(crotch), 4)
    rep["landmarks"]["knee_z"] = round(float(kz), 4)
    for side, s in ((1, "l"), (-1, "r")):
        sel = (np.abs(C[:, 2] - kz) <= KNEE_HALF * H) & ((C[:, 0] - mid) * side > 0)
        sel &= np.abs(C[:, 0] - mid) < 0.22 * H
        if s in arm_rows:                                 # a hanging hand next to the knee stays a hand
            sel &= ~_in_spans(front, C2, _dilate_spans(arm_rows[s], 2))
        ids[sel & (ids == 0)] = ZONE_ID[f"knee_{s}"]
    rep["triangles"] = {z: int((ids == ZONE_ID[z]).sum()) for z in ZONES}
    return ids, rep
