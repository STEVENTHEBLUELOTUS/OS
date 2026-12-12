"""Fix #11 (Sigma's dense-source decimation design, FIX11_DESIGN_FOR_EZRA.md) — the pure planner.

The numbers in these tests come from the design document (production 8.2.0-v92adopted) where it states them
(Hunyuan-class source after density normalization: face core 7,602 triangles; hair minimum 369; budget 4,300).
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_region_alloc as ra  # noqa: E402

HUNYUAN = {"face_core": 7602, "hair": 4605, "body": 40000}     # hair_min = ceil(0.08 * 4605) = 369


def test_gate_minimums_match_the_production_rules():
    m = ra.gate_minimums({"face_core": 7602, "hair": 4605, "body": 40000})
    assert m == {"face_core": 2281, "hair": 369, "body": 800}
    small = ra.gate_minimums({"face_core": 200, "hair": 10, "body": 300})
    assert small == {"face_core": 200, "hair": 1, "body": 300}      # absolute floors capped by raw


def test_dense_regime_face_requirement_never_exceeds_the_flat_rule():
    assert ra.face_core_required_tris(7602, budget=4300) == 761      # the design's measured case
    assert ra.face_core_required_tris(7602) == math.ceil(0.30 * 7602)  # no budget: flat rule
    assert ra.face_core_required_tris(3000, budget=4300) == 900      # face below budget: flat rule
    for face in (1, 50, 299, 301, 4301, 10000, 100000):
        assert ra.face_core_required_tris(face, budget=4300) <= ra.face_core_required_tris(face)
    assert ra.face_core_required_tris(0, budget=4300) == 0


def test_no_decimation_needed():
    p = ra.plan_region_allocation({"face_core": 500, "hair": 300, "body": 1000}, 4300)
    assert p["status"] == "NO_DECIMATION_NEEDED" and p["targets"] == {"face_core": 500, "hair": 300, "body": 1000}
    assert all(r == 1.0 for r in p["ratios"].values())


def test_infeasible_minimums_are_reported_never_lowered():
    p = ra.plan_region_allocation({"face_core": 3000, "hair": 60000, "body": 1000}, 4300)
    assert p["status"] == "INFEASIBLE" and not p["feasible"]
    assert p["required_budget"] == 900 + 4800 + 400                    # the gate minimums' sum
    assert "not lowered" in p["note"]
    # a face core larger than the budget plans with the flagged dense rule (Steven, 2026-12-12), but a hair
    # minimum alone above the budget stays INFEASIBLE under both rules
    q = ra.plan_region_allocation({"face_core": 20000, "hair": 60000, "body": 1000}, 4300)
    assert q["status"] == "INFEASIBLE" and q["required_budget"] == 2000 + 4800 + 400
    assert q["flat_plan"]["required_budget"] == 6000 + 4800 + 400


def test_body_floor_share_040_is_infeasible_and_035_fits_on_the_hunyuan_case():
    p40 = ra.plan_region_allocation(HUNYUAN, 4300, body_floor_tris=round(0.40 * 4300))
    flat40 = p40["flat_plan"]                     # Sigma's design: 2,281 + 369 + 1,720 = 4,370 > 4,300
    assert flat40["status"] == "INFEASIBLE" and "body floor" in flat40["note"]
    assert p40["status"] == "PLANNED" and p40["face_rule"] == "dense_regime"   # Steven 2026-12-12: plan anyway
    assert p40["decimator_goals"]["face_core"] >= ra.face_core_required_tris(HUNYUAN["face_core"], 4300) == 761
    p35 = ra.plan_region_allocation(HUNYUAN, 4300)
    assert p35["status"] == "PLANNED" and p35["body_floor_tris"] == 1505
    assert p35["targets"]["face_core"] == 2281                         # face yields to exactly its gate minimum
    assert p35["body_floor_applied"]
    assert p35["targets"]["body"] >= 1505 and p35["targets"]["hair"] >= 369
    assert sum(p35["targets"].values()) <= 4300


def test_face_gets_its_margin_or_half_the_budget_when_there_is_room():
    p = ra.plan_region_allocation({"face_core": 3000, "hair": 3000, "body": 40000}, 4300)
    assert p["status"] == "PLANNED"
    assert p["targets"]["face_core"] == max(math.ceil(0.30 * 3000 * 1.10), 900, 2150)   # comfort share wins
    assert p["predicted_face_survival"] >= 0.30 and p["predicted_face_gate_pass"]


def test_waterfill_respects_floors_ceilings_and_proportions():
    p = ra.plan_region_allocation({"face_core": 1000, "hair": 100, "body": 20000}, 4300)
    t = p["targets"]
    assert t["hair"] <= 100                                           # never above raw
    assert sum(t.values()) <= 4300 and t["body"] >= 1505
    q = ra.plan_region_allocation({"face_core": 2000, "hair": 0, "body": 30000}, 4300)
    assert q["targets"]["hair"] == 0                                  # an empty region gets nothing


def test_decimator_goals_aim_two_percent_under_but_never_below_a_floor():
    p = ra.plan_region_allocation(HUNYUAN, 4300)
    g, t, m = p["decimator_goals"], p["targets"], p["gate_minimums"]
    for r in ("face_core", "hair", "body"):
        assert g[r] <= t[r]
        assert g[r] >= max(m[r], math.floor(t[r] * 0.98)) or g[r] == HUNYUAN[r]
    assert g["face_core"] >= 2281 and g["body"] >= 1505


def test_replan_raises_floored_regions_and_cuts_the_largest_slack():
    p = ra.plan_region_allocation(HUNYUAN, 4300)
    r = ra.replan_with_floors(p, {"hair": 641}, 4300)                # the design's measured hair floor
    assert r is not None
    assert r["decimator_goals"]["hair"] >= 641
    assert sum(r["decimator_goals"].values()) <= 4300
    assert r["decimator_goals"]["body"] >= 1505                       # the body floor is a hard bound
    assert r["decimator_goals"]["face_core"] >= ra.face_core_required_tris(7602, budget=4300)
    impossible = ra.replan_with_floors(p, {"hair": 4600, "body": 3000}, 4300)
    assert impossible is None                                         # fails honestly, gates not lowered


def test_verify_plan():
    p = ra.plan_region_allocation(HUNYUAN, 4300)
    ok = ra.verify_plan(p, {"face_core": 2281, "hair": 400, "body": 1600})
    assert ok["within_budget"] and ok["face_survival_ok"]
    bad = ra.verify_plan(p, {"face_core": 700, "hair": 400, "body": 1600})
    assert not bad["face_survival_ok"]                                # flat rule without a budget
    dense = ra.verify_plan(p, {"face_core": 761, "hair": 641, "body": 1618}, dense_regime=True)
    assert dense["face_survival_ok"]                                  # dense-regime rule, flagged in the report
    assert dense["face_rule"] == "dense_regime"


def test_boundary_vertices_are_the_seams_between_regions():
    faces = np.array([[0, 1, 2], [1, 3, 2], [3, 4, 2]])
    region = np.array([0, 0, 1])
    assert sorted(ra.boundary_vertices(faces, region).tolist()) == [2, 3]


def test_classify_regions_finds_face_hair_and_body_in_the_normalized_frame():
    # triangles whose centres sit in the face box, the hair band and the body (z up, facing -y)
    def tri(c):
        c = np.asarray(c, float)
        return [c + [0.001, 0, 0], c + [-0.001, 0, 0], c + [0, 0, 0.001]]
    centres = [(0.0, -0.08, 1.62), (0.11, 0.0, 1.60), (0.0, 0.08, 1.70), (0.0, 0.0, 1.0), (0.3, 0.0, 0.2)]
    V = np.array([p for c in centres for p in tri(c)])
    F = np.arange(len(V)).reshape(-1, 3)
    ids, counts = ra.classify_regions(V, F)
    assert ids.tolist() == [ra.FACE, ra.FACE, ra.HAIR, ra.BODY, ra.BODY]
    assert counts["face_core"] == 2 and counts["hair"] == 1 and counts["body"] == 2
    assert counts["region_detector"] == "ABSOLUTE_BOXES"


def test_classify_regions_falls_back_to_a_relative_head_band():
    # a short figure (0.9 m) never reaches the absolute face box
    rng = np.random.default_rng(1)
    V = np.c_[rng.uniform(-0.2, 0.2, 3000), rng.uniform(-0.1, 0.1, 3000), rng.uniform(0, 0.9, 3000)]
    F = np.arange(3000).reshape(-1, 3)
    ids, counts = ra.classify_regions(V, F)
    assert counts["region_detector"] == "RELATIVE_HEAD_BAND_FALLBACK"
    assert counts["face_core"] > 0


def test_normalize_gltf_to_the_planner_frame():
    # glTF: +Y up, facing +Z, any height; planner frame: +Z up, facing -Y, 1.75 m, feet at z = 0
    P = np.array([[0.0, 0.0, 0.0], [0.0, 2.0, 0.1], [0.3, 1.0, 0.0]])
    Q = ra.normalize_gltf_positions(P)
    assert np.isclose(Q[:, 2].min(), 0) and np.isclose(Q[:, 2].max(), 1.75)
    assert Q[1, 1] < Q[0, 1]                                          # forward (+Z glTF) becomes -Y


def test_blender_frame_and_gltf_frame_normalize_to_the_same_points():
    P = np.array([[0.0, 0.0, 0.0], [0.05, 1.9, 0.12], [0.4, 1.0, -0.05]])       # glTF
    B = np.c_[P[:, 0], -P[:, 2], P[:, 1]]                                        # what Blender's importer makes
    assert np.allclose(ra.normalize_gltf_positions(P), ra.normalize_zup_positions(B))


# ---- V9.4 shape gate ---------------------------------------------------------------------------------------------
def _boxes(rects, depth=0.1):
    """Front-facing rectangles (x0, x1, z0, z1) in the planner frame as triangles (two per rectangle)."""
    V, F = [], []
    for x0, x1, z0, z1 in rects:
        b = len(V)
        V += [(x0, 0.0, z0), (x1, 0.0, z0), (x1, 0.0, z1), (x0, 0.0, z1)]
        F += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
    return np.array(V, float), np.array(F, np.int64)


LEGS = [(-0.15, -0.03, 0.0, 0.85), (0.03, 0.15, 0.0, 0.85), (-0.15, 0.15, 0.85, 1.40)]   # 6 cm gap, hip, torso


def _check(src_rects, res_rects):
    return ra.limb_gap_check(ra.front_silhouette(*_boxes(src_rects)), ra.front_silhouette(*_boxes(res_rects)))


def test_front_silhouette_fills_every_pixel_inside_a_triangle():
    m = ra.front_silhouette(*_boxes([(-0.25, 0.25, 0.2, 0.7)]))
    px, (x0, _, z0, _) = ra.SHAPE_PX, ra.SHAPE_BOX
    inner = m[int((0.2 - z0) / px) + 1:int((0.7 - z0) / px) - 1, int((-0.25 - x0) / px) + 1:int((0.25 - x0) / px) - 1]
    assert inner.all()
    assert abs(m.sum() * px * px - 0.25) < 0.01


def test_identical_shapes_pass_with_nothing_closed_or_lost():
    r = _check(LEGS, LEGS)
    assert r["passed"] and r["closed_m"] == 0 and r["lost_m"] == 0 and r["gap_rows_checked"] > 300


def test_legs_webbed_together_fail_the_shape_gate():
    """10a2a406 at 4,300: the legs webbed together from the crotch down (16.8 cm of gap closed)."""
    r = _check(LEGS, LEGS + [(-0.03, 0.03, 0.30, 0.85)])
    assert not r["passed"] and r["closed_m"] == pytest.approx(0.55, abs=0.01)
    assert r["closed_span_m"][0] == pytest.approx(0.30, abs=0.01)


def test_crotch_rounding_and_finger_gaps_are_tolerated():
    rounded = _check(LEGS, LEGS + [(-0.03, 0.03, 0.82, 0.85)])            # 3 cm of the gap top filled
    assert rounded["passed"] and 0.02 < rounded["closed_m"] < 0.04
    fingers = [(-0.15, -0.03, 0.0, 0.85), (-0.025, -0.015, 0.0, 0.85), (0.03, 0.15, 0.0, 0.85),
               (-0.15, 0.15, 0.85, 1.40)]                                    # gaps of 1.2 cm only: not checked
    r = _check([(-0.15, -0.025, 0.4, 0.6), (-0.013, 0.0, 0.4, 0.6), (-0.15, 0.15, 0.6, 1.4)],
               [(-0.15, 0.0, 0.4, 0.6), (-0.15, 0.15, 0.6, 1.4)])
    assert r["passed"] and r["closed_m"] == 0
    assert _check(fingers, fingers)["passed"]


def test_a_lost_hand_fails_and_a_thinned_arm_passes():
    hand = LEGS + [(0.30, 0.36, 0.70, 0.88)]                               # 6 cm wide, 18 cm long, beside the hip
    lost = _check(hand, LEGS)
    assert not lost["passed"] and lost["lost_m"] == pytest.approx(0.18, abs=0.01)
    thinned = _check(hand, LEGS + [(0.31, 0.35, 0.70, 0.88)])             # 4 of 6 cm kept: covered
    assert thinned["passed"] and thinned["lost_m"] == 0


def test_rows_above_the_body_top_are_left_to_the_face_and_hair_gates():
    head = LEGS + [(-0.10, 0.10, 1.40, 1.75)]
    assert _check(head, LEGS)["passed"]


def test_result_is_compared_in_the_source_frame_not_its_own():
    """A result whose head top lost 20 cm (left to the face/hair gates) must not be stretched back to 1.75 m: the
    hand beside the hip would move up 9 cm and read as lost."""
    hand = [(0.30, 0.36, 0.70, 0.88)]
    V, F = _boxes(LEGS + hand + [(-0.10, 0.10, 1.40, 1.75)])
    Vr, Fr = _boxes(LEGS + hand + [(-0.10, 0.10, 1.40, 1.55)])
    frame = ra.planner_frame(V)
    same = ra.limb_gap_check(ra.front_silhouette(ra.to_planner_frame(V, frame), F),
                             ra.front_silhouette(ra.to_planner_frame(Vr, frame), Fr))
    own = ra.limb_gap_check(ra.front_silhouette(ra.normalize_zup_positions(V), F),
                            ra.front_silhouette(ra.normalize_zup_positions(Vr), Fr))
    assert same["closed_m"] == 0 and same["lost_m"] == 0
    assert own["closed_m"] + own["lost_m"] > 0


def test_body_allocation_gives_the_face_the_rest_and_never_breaks_its_gate():
    counts = {"face_core": 1925, "hair": 1176, "body": 48499}            # 1fab24 after density normalization
    floors = {"hair": 210}
    need = math.ceil(ra.face_core_required_tris(1925, 4300) * (1 + ra.DECIMATOR_TOLERANCE))
    assert need == 590
    assert ra.max_shape_body(counts, 4300, floors) == 4300 - 210 - 590 - ra.FACE_OVERSHOOT_SLACK
    p = ra.body_allocation(counts, 4300, 3000, floors)
    assert p["targets"] == {"face_core": 1088, "hair": 210, "body": 3000}
    assert p["decimator_goals"]["body"] == 2940 and sum(p["decimator_goals"].values()) <= 4300
    assert ra.body_allocation(counts, 4300, 3499, floors) is None and ra.body_allocation(counts, 4300, 3498, floors)


def test_body_allocation_uses_the_flagged_dense_face_rule():
    counts = {"face_core": 4928, "hair": 2480, "body": 44192}            # 10a2a406: face core denser than the budget
    assert ra.face_core_required_tris(4928, 4300) == 493
    assert ra.max_shape_body(counts, 4300, {"hair": 360}) == 4300 - 360 - math.ceil(493 * 1.02) - ra.FACE_OVERSHOOT_SLACK


def test_face_ratio_search_never_lands_under_its_goal():
    """1fab24: the face goal was 578 and the largest ratio with count <= 578 gave 577 (one collapse removes two
    triangles), failing the face gate."""
    def count(r):
        n = int(r * 1000)
        return n - 1 if n == 578 else n
    under = ra.search_ratio(count, 578)
    assert count(under) == 577
    at_least = ra.search_ratio(count, 578, at_least=True)
    assert count(at_least) >= 578


def test_plans_leave_room_for_the_face_landing_one_collapse_over():
    """2,400 run: after a hair floor re-plan the goals summed to exactly 2,400, the face (searched to reach its goal)
    landed one triangle over and the build failed the budget at 2,401 (sources 00ede9e9 and 0f91004e)."""
    counts = {"face_core": 3106, "hair": 162, "body": 10358}                # 00ede9e9 normalized at 2,400
    plan = ra.plan_region_allocation(counts, 2400)
    assert plan["predicted_total"] <= 2400 - ra.FACE_OVERSHOOT_SLACK
    re = ra.replan_with_floors(plan, {"hair": 76}, 2400)
    assert sum(re["decimator_goals"].values()) <= 2400 - ra.FACE_OVERSHOOT_SLACK
    assert re["decimator_goals"]["hair"] == 76
    counts2 = {"face_core": 3099, "hair": 1361, "body": 11208}             # 0f91004e
    re2 = ra.replan_with_floors(ra.plan_region_allocation(counts2, 2400), {"hair": 334}, 2400)
    assert sum(re2["decimator_goals"].values()) <= 2400 - ra.FACE_OVERSHOOT_SLACK
    p = ra.body_allocation(counts2, 2400, 1500, {"hair": 334})
    assert p is None or sum(p["decimator_goals"].values()) <= 2400 - ra.FACE_OVERSHOOT_SLACK


# the six sources INFEASIBLE at 4,300 under the flat planning rule (normalized counts from the V9.4 run)
DENSE_SIX = {"0e946acf": {"face_core": 5805, "hair": 25630, "body": 20165},
             "46b155c3": {"face_core": 8307, "hair": 6786, "body": 36507},
             "563ec8ab": {"face_core": 9005, "hair": 4755, "body": 37839},
             "739516bc": {"face_core": 11312, "hair": 9518, "body": 30770},
             "8d1926": {"face_core": 5909, "hair": 15903, "body": 29788},
             "d1994f43": {"face_core": 11359, "hair": 7156, "body": 33085}}


def test_faces_larger_than_the_budget_plan_with_the_dense_rule_after_the_flat_plan_fails():
    """Steven, 2026-12-12: 'we can do whatever we need to do to fit them all'. When Sigma's flat-minimum plan is
    INFEASIBLE and the face core alone exceeds the budget, planning uses the same flagged dense rule the face gate
    already accepts. Plans the flat rule can make are unchanged."""
    for name, counts in DENSE_SIX.items():
        p = ra.plan_region_allocation(counts, 4300)
        assert p["status"] == "PLANNED", name
        assert p["flat_plan"]["status"] == "INFEASIBLE", name
        need = ra.face_core_required_tris(counts["face_core"], 4300)
        assert p["decimator_goals"]["face_core"] >= need and p["face_rule"] == "dense_regime", name
        assert sum(p["decimator_goals"].values()) <= 4300 - ra.FACE_OVERSHOOT_SLACK, name
    flat = ra.plan_region_allocation(HUNYUAN, 4300)
    assert "flat_plan" not in flat and flat["targets"]["face_core"] == 2281
