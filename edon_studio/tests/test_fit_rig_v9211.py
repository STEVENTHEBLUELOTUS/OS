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
    rig, rep, _ = fr.build(glb, TPL_BYTES, smooth=0, tpl=TPL)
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
