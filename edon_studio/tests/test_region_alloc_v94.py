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
    p = ra.plan_region_allocation({"face_core": 20000, "hair": 1000, "body": 1000}, 4300)
    assert p["status"] == "INFEASIBLE" and not p["feasible"]
    assert p["required_budget"] == 6000 + 80 + 400                     # the gate minimums' sum
    assert "not lowered" in p["note"]


def test_body_floor_share_040_is_infeasible_and_035_fits_on_the_hunyuan_case():
    p40 = ra.plan_region_allocation(HUNYUAN, 4300, body_floor_tris=round(0.40 * 4300))
    assert p40["status"] == "INFEASIBLE" and "body floor" in p40["note"]   # 2,281 + 369 + 1,720 = 4,370 > 4,300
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
