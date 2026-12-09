"""V9.2.11 fitted UAL65 rig: A-pose characters get arm weights on their arms, not their ribs.

Steven: "the arms look glitchy ... it looks like the ribs are kinda merging with the arms". The V9.2.2
transfer copied weights from the nearest point of a T-pose template, so an A-pose arm lying beside the
ribs took the ribs' weights. These tests use synthetic capsule figures (tests/fitrig_synth.py).
"""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import edon_fit_rig as fr  # noqa: E402
import fitrig_synth as fs  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

TPL_BYTES = fs.template_glb()
TPL = fr.Template(TPL_BYTES)
ARM_IDX = [TPL.k[f"{a}_{s}"] for a in fs.ARM for s in ("l", "r")]


def _static(drop=60.0, scale=1.08, arm_scale=1.1):
    glb, truth, bones, _ = fs.character_glb(drop=drop, scale=scale, arm_scale=arm_scale)
    _, _, _, P, F = fr.read_static(glb)
    return glb, truth, np.array(bones), P, F


def _arm_mask(bones):
    return np.array([b.split("_")[0] in ("upperarm", "lowerarm", "hand", "middle") for b in bones])


def _skin(glb):
    g, blob = read_glb(glb)
    prim = g["meshes"][0]["primitives"][0]
    P = fr.accessor(g, blob, prim["attributes"]["POSITION"])
    J = fr.accessor(g, blob, prim["attributes"]["JOINTS_0"]).astype(int)
    W = fr.accessor(g, blob, prim["attributes"]["WEIGHTS_0"])
    D = np.zeros((len(P), len(TPL.names)))
    for c in range(4):
        np.add.at(D, (np.arange(len(P)), J[:, c]), W[:, c])
    return g, blob, P, D


def _rest_globals(g, clip=None):
    """Joint world matrices from node TRS (rest) or from a clip's first key."""
    ids = g["skins"][0]["joints"]
    over = {}
    if clip is not None:
        blob = clip[1]
        an = next(a for a in g["animations"] if a["name"] == clip[0])
        for ch in an["channels"]:
            v = fr.accessor(g, blob, an["samplers"][ch["sampler"]]["output"])[0]
            over[(ch["target"]["node"], ch["target"]["path"])] = v
    par = {c: i for i, n in enumerate(g["nodes"]) for c in n.get("children", [])}
    memo = {}

    def world(i):
        if i in memo:
            return memo[i]
        n = g["nodes"][i]
        M = np.eye(4)
        M[:3, :3] = fr.quat_to_mat(over.get((i, "rotation"), n.get("rotation", [0, 0, 0, 1])))
        M[:3, 3] = over.get((i, "translation"), n.get("translation", [0, 0, 0]))
        memo[i] = (world(par[i]) @ M) if i in par else M
        return memo[i]
    return np.stack([world(i) for i in ids])


def test_landmarks_recover_joints_of_aposed_figures():
    for drop in (30.0, 45.0, 60.0):
        glb, truth, bones, P, F = _static(drop=drop)
        lm = fr.landmarks(P, F, TPL)
        for nm, j in (("shoulder", "upperarm"), ("elbow", "lowerarm"), ("wrist", "hand"),
                      ("hip", "thigh"), ("knee", "calf"), ("ankle", "foot")):
            for s in ("l", "r"):
                err = np.linalg.norm(lm[f"{nm}_{s}"] - truth[f"{j}_{s}"])
                assert err < 0.04, (drop, nm, s, err)


def test_old_tpose_transfer_reproduces_ribs_on_arms_and_fitted_rig_fixes_it():
    glb, truth, bones, P, F = _static(drop=60.0)
    arm = _arm_mask(bones)
    # V9.2.2 behaviour: scale to the template height and copy from the T-pose body
    lo, hi = P.min(0), P.max(0)
    tlo, thi = TPL.body_P.min(0), TPL.body_P.max(0)
    k = (thi[1] - tlo[1]) / (hi[1] - lo[1])
    Pf = np.c_[(P[:, 0] - (lo[0] + hi[0]) / 2) * k + (tlo[0] + thi[0]) / 2, (P[:, 1] - lo[1]) * k + tlo[1],
               (P[:, 2] - (lo[2] + hi[2]) / 2) * k + (tlo[2] + thi[2]) / 2]
    old, _ = fr.nearest_surface_weights(Pf, TPL.body_P, TPL.body_F, TPL.body_J, TPL.body_W, len(TPL.names))
    assert old[arm][:, ARM_IDX].sum(1).mean() < 0.5      # the bug: arm skin follows the ribs
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=0, tpl=TPL, rigid_hands_below=0)
    _, _, _, D = _skin(rig)
    assert D[arm][:, ARM_IDX].sum(1).mean() > 0.95
    correct = np.array([TPL.k[b] for b in bones])
    assert D[np.arange(len(P)), correct][arm].mean() > 0.85
    torso = np.isin(bones, ["spine_01", "spine_02", "spine_03"])
    assert D[torso][:, ARM_IDX].sum(1).mean() < 0.05


def test_pelvis_lands_on_its_target_for_small_characters():
    # regression: the root's children kept the template translation, so a 1-unit-tall model had
    # its pelvis inside the head
    glb, truth, bones, P, F = _static(scale=0.55)
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=0, tpl=TPL)
    g, blob = read_glb(rig)
    ibm = fr.accessor(g, blob, g["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    pelvis = np.linalg.inv(ibm[TPL.k["pelvis"]])[:3, 3]
    assert abs(pelvis[1] - truth["pelvis"][1]) < 0.03


def test_rest_pose_is_the_bind_pose():
    glb, truth, bones, P, F = _static()
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    g, blob = read_glb(rig)
    ibm = fr.accessor(g, blob, g["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    G = _rest_globals(g)
    assert np.abs(G @ ibm - np.eye(4)).max() < 1e-4


def test_clip_rotations_keep_meaning_and_translations_use_character_lengths():
    glb, truth, bones, P, F = _static(drop=60.0, arm_scale=1.1)
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=0, tpl=TPL)
    g, blob = read_glb(rig)
    G = _rest_globals(g, ("TPose", blob))
    k = TPL.k
    up, lo = G[k["upperarm_l"], :3, 3], G[k["lowerarm_l"], :3, 3]
    assert abs(up[1] - lo[1]) < 0.01                    # the template's T-pose puts the arm horizontal
    assert lo[0] > up[0]
    want = np.linalg.norm(truth["lowerarm_l"] - truth["upperarm_l"])
    assert abs(np.linalg.norm(lo - up) - want) < 0.03   # with the character's (longer) upper arm
    tg = TPL.g
    for a_new, a_old in zip(g["animations"], tg["animations"]):
        for ch_new, ch_old in zip(a_new["channels"], a_old["channels"]):
            if ch_new["target"]["path"] == "rotation":
                v_new = fr.accessor(g, blob, a_new["samplers"][ch_new["sampler"]]["output"])
                v_old = fr.accessor(tg, TPL.blob, a_old["samplers"][ch_old["sampler"]]["output"])
                assert np.allclose(v_new, v_old, atol=1e-6)


def test_wave_clip_moves_the_arm_and_not_the_ribs():
    glb, truth, bones, P, F = _static(drop=60.0)
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    g, blob, Pm, D = _skin(rig)
    ibm = fr.accessor(g, blob, g["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    G = _rest_globals(g, ("Wave", blob))
    G1 = G.copy()
    an = next(a for a in g["animations"] if a["name"] == "Wave")
    over = {}
    for ch in an["channels"]:
        v = fr.accessor(g, blob, an["samplers"][ch["sampler"]]["output"])[1]
        over[(ch["target"]["node"], ch["target"]["path"])] = v
    # second key: evaluate again with the raised arm
    ids = g["skins"][0]["joints"]
    par = {c: i for i, n in enumerate(g["nodes"]) for c in n.get("children", [])}
    memo = {}

    def world(i):
        if i in memo:
            return memo[i]
        n = g["nodes"][i]
        M = np.eye(4)
        M[:3, :3] = fr.quat_to_mat(over.get((i, "rotation"), n.get("rotation", [0, 0, 0, 1])))
        M[:3, 3] = over.get((i, "translation"), n.get("translation", [0, 0, 0]))
        memo[i] = (world(par[i]) @ M) if i in par else M
        return memo[i]
    G1 = np.stack([world(i) for i in ids])
    Ph = np.c_[Pm, np.ones(len(Pm))]

    def skin(Gs):
        M = Gs @ ibm
        return np.einsum("vj,jab,vb->va", D, M, Ph)[:, :3]
    move = np.linalg.norm(skin(G1) - skin(G), axis=1)
    torso = np.isin(bones, ["spine_01", "spine_02", "spine_03"])
    upper_l = bones == "upperarm_l"
    assert np.median(move[upper_l]) > 0.05                   # the left arm rises
    assert np.percentile(move[torso], 99) < 0.02              # the ribs stay put


def test_smoothing_keeps_seam_duplicates_identical():
    # two triangles that share an edge position but not vertex indices (a UV seam)
    P = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], float)
    F = np.array([[0, 1, 2], [3, 5, 4]])
    D = np.array([[1, 0], [1, 0], [1, 0], [0, 1], [0, 1], [0, 1]], np.float32)
    out = fr.smooth_weights(D, F, P, 3)
    assert np.allclose(out[1], out[3]) and np.allclose(out[2], out[4])


def test_closest_point_on_triangles_matches_brute_force():
    rng = np.random.default_rng(1)
    a, b, c = rng.normal(size=(200, 3)), rng.normal(size=(200, 3)), rng.normal(size=(200, 3))
    p = rng.normal(size=(200, 3)) * 2
    q, bary = fr.closest_on_triangles(p, a, b, c)
    g = np.linspace(0, 1, 121)
    U, V = np.meshgrid(g, g)
    m = U + V <= 1
    U, V = U[m], V[m]
    for i in range(200):
        pts = a[i] + U[:, None] * (b[i] - a[i]) + V[:, None] * (c[i] - a[i])
        assert np.linalg.norm(q[i] - p[i]) <= np.sqrt(((pts - p[i]) ** 2).sum(1).min()) + 1e-9
    assert np.allclose(bary.sum(1), 1) and (bary > -1e-9).all()


def test_far_heat_influences_are_replaced():
    glb, truth, bones, P, F = _static()
    lm = fr.landmarks(P, F, TPL)
    G, _, _ = fr.fit_bind(TPL, fr.targets(TPL, lm), lm)
    head = np.flatnonzero(bones == "Head")[:20]
    Dh = np.zeros((len(P), len(TPL.names)), np.float32)
    Dh[:, TPL.k["spine_02"]] = 1.0
    Dh[head] = 0
    Dh[head, TPL.k["pelvis"]] = 0.9                      # bone heat gone wrong: head -> pelvis
    Dh[head, TPL.k["Head"]] = 0.1
    Dt = np.zeros_like(Dh)
    Dt[:, TPL.k["Head"]] = 1.0
    out, n = fr.reject_far_influences(Dh, Dt, P, G, TPL, lm["height"])
    assert n >= len(head)
    assert np.allclose(out[head, TPL.k["Head"]], 1.0) and np.allclose(out[head, TPL.k["pelvis"]], 0.0)


def test_static_converter_never_calls_calc_loop_triangles():
    # Blender 4.0.2: calling it before the glTF export made some Meshy OBJs export with no mesh
    src = (ROOT / "acceptance" / "blender_to_static_glb.py").read_text()
    code = [ln for ln in src.splitlines() if not ln.strip().startswith("#")]
    assert not any("calc_loop_triangles(" in ln for ln in code)


def test_rigged_synthetic_glb_passes_khronos_if_installed():
    node_mod = ROOT / "tools" / "node" / "node_modules" / "gltf-validator"
    if not node_mod.exists():
        pytest.skip("gltf-validator not installed")
    glb, truth, bones, P, F = _static()
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    out = ROOT / "build" / "test_fit_rig_v9211.glb"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(rig)
    r = subprocess.run(["node", str(ROOT / "tools" / "node" / "validate.mjs"), str(out)], capture_output=True, text=True)
    assert "errors 0" in r.stdout, r.stdout + r.stderr


def test_hand_weight_on_a_sash_by_the_hip_is_removed():
    # a sash (connected to the body far from the arm) hangs right next to the A-pose hand: bone heat or
    # nearest-surface can give it hand weight, and it then stretches towards the hand when the arm rises
    glb, truth, bones, P, F = _static(drop=60.0)
    lm = fr.landmarks(P, F, TPL)
    G, _, _ = fr.fit_bind(TPL, fr.targets(TPL, lm), lm)
    hand = truth["hand_l"]
    # sash: a strip of triangles from the pelvis surface down to just beside the left hand
    top = np.array([0.15, 0.95 * 1.08, 0.0])
    bot = hand + np.array([-0.04, -0.02, 0.0])
    strip = np.array([top + (bot - top) * t + np.array([0, 0, dz]) for t in np.linspace(0, 1, 30) for dz in (-0.01, 0.01)])
    base = len(P)
    sF = np.array([[base + 2 * i, base + 2 * i + 1, base + 2 * i + 2] for i in range(29)] +
                  [[base + 2 * i + 1, base + 2 * i + 3, base + 2 * i + 2] for i in range(29)])
    pel = np.flatnonzero(bones == "pelvis")
    near = pel[np.argmin(np.linalg.norm(P[pel] - top, axis=1))]
    link = [[near, base, base + 1]]                         # glue the sash to the pelvis surface

    def glue(a, b):                                          # Meshy bodies are one connected surface
        ia, ib = np.flatnonzero(bones == a), np.flatnonzero(bones == b)
        d = np.linalg.norm(P[ia][:, None] - P[ib][None], axis=2)
        i, j = np.unravel_index(np.argmin(d), d.shape)
        return [ia[i], ib[j], ib[(j + 1) % len(ib)]]
    for a, b in (("upperarm_l", "spine_03"), ("lowerarm_l", "upperarm_l"), ("hand_l", "lowerarm_l"),
                 ("spine_03", "spine_02"), ("spine_02", "spine_01"), ("spine_01", "pelvis")):
        link.append(glue(a, b))
    P2 = np.vstack([P, strip])
    F2 = np.vstack([F, sF, np.array(link)])
    D = np.zeros((len(P2), len(TPL.names)), np.float32)
    D[:base, TPL.k["spine_02"]] = 1.0
    arm = _arm_mask(bones)
    D[np.flatnonzero(arm), TPL.k["lowerarm_l"]] = 1.0
    D[np.flatnonzero(arm)] = 0
    for i in np.flatnonzero(arm):
        D[i, TPL.k[bones[i]]] = 1.0
    D[base:, TPL.k["pelvis"]] = 0.5
    D[base:, TPL.k["hand_l"]] = 0.5                          # the bad hand weight on the sash
    out, n = fr.restrict_arm_influence(D.copy(), P2, F2, G, TPL, lm["height"])
    assert n >= 50
    assert np.allclose(out[base:, TPL.k["hand_l"]], 0) and np.allclose(out[base:].sum(1), 1)
    assert np.allclose(out[np.flatnonzero(bones == "hand_l"), TPL.k["hand_l"]], 1)   # the real hand keeps it


def test_hinge_blend_makes_the_knee_a_narrow_ring_uniform_hinge():
    # a knee whose thigh->calf transition is spread over +-15 cm folds like a rubber hose in a chambered kick
    glb, truth, bones, P, F = _static()
    lm = fr.landmarks(P, F, TPL)
    G, _, _ = fr.fit_bind(TPL, fr.targets(TPL, lm), lm)
    H = lm["height"]
    knee = G[TPL.k["calf_l"], :3, 3]
    leg = np.isin(bones, ["thigh_l", "calf_l"])
    D = np.zeros((len(P), len(TPL.names)), np.float32)
    D[:, TPL.k["spine_02"]] = 1.0
    t = np.clip(0.5 - (P[:, 1] - knee[1]) / 0.30, 0, 1)        # wide linear blend: 15 cm each side
    D[leg] = 0
    D[leg, TPL.k["calf_l"]] = t[leg]
    D[leg, TPL.k["thigh_l"]] = 1 - t[leg]
    out = fr.hinge_blend(D.copy(), P, G, TPL, H, hinges=(("thigh", "calf", "foot", 0.022),))
    above = leg & (P[:, 1] > knee[1] + 0.03 * H)
    below = leg & (P[:, 1] < knee[1] - 0.03 * H)
    assert D[above, TPL.k["calf_l"]].max() > 0.2                 # the wide blend reaches far up the thigh
    assert out[above, TPL.k["calf_l"]].max() < 1e-6 and out[below, TPL.k["thigh_l"]].max() < 1e-6
    assert np.allclose(out[leg][:, [TPL.k["thigh_l"], TPL.k["calf_l"]]].sum(1), 1)
    ring = leg & (np.abs(P[:, 1] - knee[1]) < 0.002)               # same height -> same split, all around
    if ring.sum() > 3:
        assert np.ptp(out[ring, TPL.k["calf_l"]]) < 0.05


def test_top4_is_continuous_when_the_4th_and_5th_influences_swap():
    D = np.array([[0.30, 0.25, 0.20, 0.13, 0.12], [0.30, 0.25, 0.20, 0.12, 0.13]], np.float32)
    J, W = fr.top4(D)
    dense = np.zeros((2, 5))
    for i in range(2):
        dense[i, J[i]] += W[i]
    assert np.abs(dense[0] - dense[1]).max() < 0.05               # a hard cut jumps by 0.13 here
    assert np.allclose(W.sum(1), 1)


def test_pocket_lock_keeps_the_hand_with_the_hips_and_leaves_the_other_arm():
    sys.path.insert(0, str(ROOT / "acceptance"))
    import pocket_lock as pl
    glb, truth, bones, P, F = _static(drop=60.0)
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    locked, report = pl.lock_hands(rig, ["l"])
    g0, b0 = read_glb(rig)
    g1, b1 = read_glb(locked)
    k = TPL.k

    def at(g, blob, clip, key):
        ids = g["skins"][0]["joints"]
        par = {c: i for i, n in enumerate(g["nodes"]) for c in n.get("children", [])}
        an = next(a for a in g["animations"] if a["name"] == clip)
        over = {(ch["target"]["node"], ch["target"]["path"]): fr.accessor(g, blob, an["samplers"][ch["sampler"]]["output"])[key]
                for ch in an["channels"]}
        memo = {}

        def world(i):
            if i in memo:
                return memo[i]
            n = g["nodes"][i]
            M = np.eye(4)
            M[:3, :3] = fr.quat_to_mat(over.get((i, "rotation"), n.get("rotation", [0, 0, 0, 1])))
            M[:3, 3] = over.get((i, "translation"), n.get("translation", [0, 0, 0]))
            memo[i] = (world(par[i]) @ M) if i in par else M
            return memo[i]
        return np.stack([world(i) for i in ids])
    Gb = _rest_globals(g0)
    G0, G1 = at(g0, b0, "Wave", 1), at(g1, b1, "Wave", 1)
    rel_bind = np.linalg.inv(Gb[k["pelvis"]]) @ Gb[k["hand_l"]]
    rel_lock = np.linalg.inv(G1[k["pelvis"]]) @ G1[k["hand_l"]]
    rel_wave = np.linalg.inv(G0[k["pelvis"]]) @ G0[k["hand_l"]]
    assert np.linalg.norm(rel_wave[:3, 3] - rel_bind[:3, 3]) > 0.1           # the wave lifts the free hand
    assert np.linalg.norm(rel_lock[:3, 3] - rel_bind[:3, 3]) < 0.01          # the locked hand stays put
    assert np.allclose(G1[k["hand_r"]], G0[k["hand_r"]], atol=1e-6)          # the other arm is untouched
    used = {sm[x] for an in g1["animations"] for sm in an["samplers"] for x in ("input", "output")}
    used |= {g1["skins"][0]["inverseBindMatrices"]} | set(g1["meshes"][0]["primitives"][0]["attributes"].values())
    used.add(g1["meshes"][0]["primitives"][0]["indices"])
    assert used == set(range(len(g1["accessors"])))                          # nothing left unused


def test_failed_bone_heat_falls_back_to_fully_smoothed_template_weights(tmp_path):
    glb, truth, bones, P, F = _static()
    npz = tmp_path / "heat.npz"
    np.savez(npz, positions=P, weights=np.zeros((len(P), len(TPL.names)), np.float32),
             names=np.array(TPL.names), empty=np.array(TPL.names))
    a, rep_a, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL, heat=str(npz))
    b, rep_b, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL)
    assert "bone heat failed" in rep_a["weight_source"]
    _, _, _, Da = _skin(a)
    _, _, _, Db = _skin(b)
    assert np.allclose(Da, Db, atol=1e-6)        # same as a build without heat (not 10 passes, not empty)


def test_strip_static_recovers_the_original_mesh_from_a_rigged_glb():
    sys.path.insert(0, str(ROOT / "acceptance"))
    import glb_strip_static as gs
    glb, truth, bones, P, F = _static()
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    back = gs.strip(rig)
    g, blob, mn, P2, F2 = fr.read_static(back)          # read_static refuses anything still skinned/animated
    assert np.array_equal(P2, P) and np.array_equal(F2, F)
    assert "JOINTS_0" not in g["meshes"][0]["primitives"][0]["attributes"]


def test_partial_heat_failure_is_rejected(tmp_path):
    # Blender once returned a heat solve where calves, feet and toes had no weight at all; nearby bones
    # covered those vertices, so nothing was "unweighted" and the old check accepted it
    glb, truth, bones, P, F = _static()
    base, _, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL)
    _, _, _, D = _skin(base)
    for b in ("calf_l", "calf_r", "foot_l", "foot_r", "ball_l", "ball_r"):
        k = TPL.k[b]
        thigh = TPL.k["thigh_" + b[-1]]
        D[:, thigh] += D[:, k]
        D[:, k] = 0
    npz = tmp_path / "partial.npz"
    np.savez(npz, positions=P, weights=D.astype(np.float32), names=np.array(TPL.names), empty=np.array([]))
    out, rep, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL, heat=str(npz))
    assert "bone heat failed" in rep["weight_source"] and "calf_l" in rep["weight_source"]


def test_low_poly_hands_become_rigid_and_detailed_hands_keep_fingers():
    # low-poly fingers are a few long triangles that tear when clips curl them (two characters flagged
    # in nearly every clip); the synthetic figure's hands are small, so the default makes them rigid
    glb, truth, bones, P, F = _static()
    fingers = [TPL.k[n] for n in TPL.names if n.split("_")[0] in ("index", "middle", "ring", "pinky", "thumb")]
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    _, _, _, D = _skin(rig)
    assert rep["rigid_hands"] == ["l", "r"] and D[:, fingers].max() == 0
    rig2, rep2, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL, rigid_hands_below=0)
    _, _, _, D2 = _skin(rig2)
    assert rep2["rigid_hands"] == [] and D2[:, fingers].max() > 0.5


def test_shoes_are_rigid_with_no_toe_bend():
    # a toe bend stretched Leo's sneaker soles in every kick; sneakers and boots do not bend at the ball
    glb, truth, bones, P, F = _static()
    rig, rep, (P2, F2, G, _) = fr.build(glb, TPL_BYTES, smooth=2, tpl=TPL)
    _, _, _, D = _skin(rig)
    for s in ("l", "r"):
        assert D[:, TPL.k[f"ball_{s}"]].max() == 0 and D[:, TPL.k[f"ball_leaf_{s}"]].max() == 0
    H = np.ptp(P[:, 1])
    ankle = G[TPL.k["foot_l"], :3, 3]
    w = [h for h in fr.HINGES if h[0] == "calf"][0][3]             # ankle blend half-width (fraction of H)
    shoe = (bones == "foot_l") & (P[:, 1] < ankle[1] - (w + 0.005) * H)   # below the ankle blend
    assert shoe.sum() > 20
    assert D[shoe, TPL.k["foot_l"]].min() > 0.95                   # the shoe moves as one piece


def test_a_fused_hand_may_be_allowed_to_stay_empty(tmp_path):
    # a hand modelled fused to the thigh gets no heat weight of its own (it should follow the leg); the whole
    # solve must not be thrown away for it when the character's markers allow it
    glb, truth, bones, P, F = _static()
    base, _, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL)
    _, _, _, D = _skin(base)
    D[:, TPL.k["thigh_r"]] += D[:, TPL.k["hand_r"]]
    D[:, TPL.k["hand_r"]] = 0
    npz = tmp_path / "fused.npz"
    np.savez(npz, positions=P, weights=D.astype(np.float32), names=np.array(TPL.names), empty=np.array(["hand_r"]))
    # the synthetic figure has no clavicle region and its source rig has rigid shoes (no toe weight)
    synthetic_gaps = ("clavicle_l", "clavicle_r", "ball_l", "ball_r")
    _, rep_strict, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL, heat=str(npz), heat_allow_missing=synthetic_gaps)
    _, rep_allow, _ = fr.build(glb, TPL_BYTES, smooth=6, tpl=TPL, heat=str(npz),
                               heat_allow_missing=synthetic_gaps + ("hand_r",))
    assert "bone heat failed" in rep_strict["weight_source"]
    assert rep_allow["weight_source"] == "bone_heat_voxel_proxy"


def _ankle_tube_stretch(hinges, theta_deg=60.0, H=1.8):
    """Peak edge stretch of a shin->foot tube (one connected surface, ankle at the origin) when the foot
    points by theta_deg, with bone-heat-like weights (linear over +-10 cm) passed through hinge_blend."""
    ring, rings, r = 24, 81, 0.04
    y = np.linspace(-0.2, 0.2, rings)
    a = np.linspace(0, 2 * np.pi, ring, endpoint=False)
    P = np.array([(r * np.cos(t), yy, r * np.sin(t)) for yy in y for t in a])
    F = []
    for i in range(rings - 1):
        for k in range(ring):
            p, q = i * ring + k, i * ring + (k + 1) % ring
            F += [(p, q, p + ring), (q, q + ring, p + ring)]
    F = np.array(F)
    G = np.tile(np.eye(4), (len(TPL.names), 1, 1))
    for nm, pos in (("thigh_l", (0, 0.85, 0)), ("calf_l", (0, 0.45, 0)), ("foot_l", (0, 0, 0)), ("ball_l", (0, -0.06, 0.12)),
                    ("upperarm_l", (5, 5, 5)), ("lowerarm_l", (5, 4.7, 5)), ("hand_l", (5, 4.4, 5))):
        G[TPL.k[nm], :3, 3] = pos
    for nm in ("thigh", "calf", "foot", "ball", "upperarm", "lowerarm", "hand"):   # right side far away
        G[TPL.k[f"{nm}_r"], :3, 3] = G[TPL.k[f"{nm}_l"], :3, 3] + 9
    D = np.zeros((len(P), len(TPL.names)))
    t = np.clip(0.5 - P[:, 1] / 0.2, 0, 1)                      # foot share: 0 at +10 cm, 1 at -10 cm
    D[:, TPL.k["foot_l"]], D[:, TPL.k["calf_l"]] = t, 1 - t
    D = fr.hinge_blend(D, P, G, TPL, H, hinges=hinges)
    th = np.radians(theta_deg)
    R = np.array([[1, 0, 0], [0, np.cos(th), -np.sin(th)], [0, np.sin(th), np.cos(th)]])
    wf = D[:, TPL.k["foot_l"]] / (D[:, TPL.k["foot_l"]] + D[:, TPL.k["calf_l"]])
    X = (1 - wf)[:, None] * P + wf[:, None] * (P @ R.T)          # LBS: calf still, foot rotated about the ankle
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    return float((np.linalg.norm(X[e[:, 0]] - X[e[:, 1]], axis=1) / np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)).max())


def test_ankle_blend_is_wide_enough_for_pointed_feet():
    # A 2.5%-of-height ankle blend (first V9.3 build) packed a pointed foot's bend into a narrow ring at the shoe
    # collar: Leo's four kick clips, kneeling and landing stretched past the screen's limit (36 of 47 clips; 43
    # with a 4.5% blend, which also keeps the shoe from being squeezed into the trouser cuff in the renders).
    ankle = [h for h in fr.HINGES if h[0] == "calf"]
    assert ankle and ankle[0][3] >= 0.045
    narrow = _ankle_tube_stretch((("calf", "foot", "ball", 0.025),))
    default = _ankle_tube_stretch(None)
    assert default < narrow and default < 1.5, (default, narrow)


def test_plain_top4_keeps_the_proportions_of_dense_blends():
    # Where many small weights are nearly equal (long dreads over the shoulders, dense 3MF prints) a continuous
    # top-4 must drop the tied bones, which sharpened the long-dread man's shoulders (screen 37 -> 30 of 43).
    # The plain top-4 (V9.2.11) keeps the four largest in proportion; the batch keeps whichever screens better.
    D = np.array([[0.30, 0.20, 0.10, 0.10, 0.10, 0.10, 0.10]], np.float32)
    J, W = fr.top4(D, "plain")
    assert J[0].tolist() == [0, 1, 2, 3] and np.allclose(W[0], np.array([0.3, 0.2, 0.1, 0.1]) / 0.7, atol=1e-6)
    Jc, Wc = fr.top4(D, "continuous")
    assert np.allclose(Wc[0], [2 / 3, 1 / 3, 0, 0], atol=1e-6)    # 0.1 off each: the tied bones are dropped
    assert np.allclose(fr.top4(D)[1], Wc)                          # continuous (Codex) stays the default
    with pytest.raises(ValueError):
        fr.top4(D, "other")


def test_batch_keeps_the_top4_variant_with_more_screen_passes():
    sys.path.insert(0, str(ROOT / "acceptance"))
    import rig_batch
    pick = rig_batch.choose_top4
    assert pick({"continuous": {"SCREEN_PASS": 40}, "plain": {"SCREEN_PASS": 35}}) == "continuous"
    assert pick({"continuous": {"SCREEN_PASS": 30}, "plain": {"SCREEN_PASS": 37}}) == "plain"
    assert pick({"continuous": {"SCREEN_PASS": 39}, "plain": {"SCREEN_PASS": 39}}) == "continuous"   # tie: Codex's
    assert pick({"continuous": {"SCREEN_PASS": 20}, "plain": "screen failed"}) == "continuous"
    assert pick({"continuous": "screen failed", "plain": {"SCREEN_PASS": 20}}) == "plain"
