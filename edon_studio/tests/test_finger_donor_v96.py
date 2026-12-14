"""V9.6 (Lane 3): acceptance/finger_donor.py puts finger weights back on a rigid-mitten rig.

Synthetic rig, both sides: a 1.75 m torso, forearms, palms and five boxed fingers (three non-leaf joints and a leaf
each, the production template's names). The donor is finely subdivided with finger weights by segment; the target is
coarse with every hand vertex on the hand bone (what edon_fit_rig.rigid_low_poly_hands does under 3,000 hand vertices),
plus a cuff 3 cm off the hand that the donor surface does not cover.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "acceptance"))
import finger_donor as fd  # noqa: E402
import fitrig_synth as fs  # noqa: E402
from edon_fit_rig import FINGER_PARTS, accessor  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

NODE = shutil.which("node")
VALIDATOR = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = NODE is not None and (ROOT / "tools" / "node" / "node_modules" / "gltf-validator").exists()
from finger_synth import SEG, box, rig  # noqa: E402,F401  (V9.7: moved to tests/finger_synth.py)


def weights(raw):
    g, blob = read_glb(raw)
    prim = g["meshes"][0]["primitives"][0]
    return (accessor(g, blob, prim["attributes"]["POSITION"]), accessor(g, blob, prim["attributes"]["JOINTS_0"]).astype(int),
            accessor(g, blob, prim["attributes"]["WEIGHTS_0"]))


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    d = tmp_path_factory.mktemp("donor")
    donor, names = rig(True)
    target, _ = rig(False, cuff=True)
    (d / "donor.glb").write_bytes(donor)
    (d / "target.glb").write_bytes(target)
    code = fd.main([str(d / "donor.glb"), str(d / "target.glb"), str(d / "out.glb"), str(d / "rep.json")])
    return {"code": code, "rep": json.loads((d / "rep.json").read_text()), "d": d, "names": names,
            "target": target, "out": (d / "out.glb").read_bytes() if (d / "out.glb").exists() else None}


def test_target_starts_as_a_mitten_and_the_donor_has_30(result):
    s = result["rep"]["sides"]
    assert s["l"]["target_before"] == 0 and s["r"]["target_before"] == 0
    assert s["l"]["donor_fingers_weighted"] == 15 and s["r"]["donor_fingers_weighted"] == 15


def test_all_30_non_leaf_finger_joints_weighted_after(result):
    rep = result["rep"]
    assert result["code"] == 0 and rep["result"] == "PASS", rep
    assert rep["sides"]["l"]["target_after"] == 15 and rep["sides"]["r"]["target_after"] == 15
    assert rep["bleed_vertices"] == 0


def test_each_finger_vertex_follows_its_own_finger(result):
    P, J, W = weights(result["out"])
    names = result["names"]
    zs = {p: (k - 2) * 0.02 for k, p in enumerate(FINGER_PARTS)}
    finger = (np.abs(P[:, 0]) > 0.69) & (np.abs(P[:, 1] - 1.0) < 0.01)
    assert finger.sum() > 0
    for i in np.where(finger)[0]:
        dom = names[J[i][np.argmax(W[i])]]
        part = min(zs, key=lambda p: abs(zs[p] - P[i, 2]))
        assert dom.startswith(part + "_0"), (P[i], dom)
        assert abs(W[i].sum() - 1.0) < 1e-5


def test_only_weight_bytes_change_and_far_vertices_keep_theirs(result):
    rep = result["rep"]
    assert rep["bytes_changed_outside_weights"] == 0 and len(result["out"]) == len(result["target"])
    P0, J0, W0 = weights(result["target"])
    P1, J1, W1 = weights(result["out"])
    cuff = np.abs(P0[:, 1] - 1.045) < 0.006
    assert cuff.sum() == 24 and rep["vertices_kept_too_far"] >= 24
    assert (J1[cuff] == J0[cuff]).all() and np.allclose(W1[cuff], W0[cuff])
    arm = (np.abs(P0[:, 0]) < 0.58) & (np.abs(P0[:, 0]) > 0.3)        # forearm: not the hand
    assert (J1[arm] == J0[arm]).all() and np.allclose(W1[arm], W0[arm])


def test_frames_that_disagree_write_nothing(tmp_path):
    donor, _ = rig(True, shift=0.1)
    target, _ = rig(False)
    (tmp_path / "d.glb").write_bytes(donor)
    (tmp_path / "t.glb").write_bytes(target)
    code = fd.main([str(tmp_path / "d.glb"), str(tmp_path / "t.glb"), str(tmp_path / "o.glb"), str(tmp_path / "r.json")])
    rep = json.loads((tmp_path / "r.json").read_text())
    assert code == 3 and rep["gates"]["frames_agree"] is False and not (tmp_path / "o.glb").exists()


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="gltf-validator not installed (cd tools/node && npm install)")
def test_output_passes_khronos(result):
    out = subprocess.run([NODE, str(VALIDATOR), str(result["d"] / "out.glb")], capture_output=True, text=True, timeout=120)
    assert "errors 0" in out.stdout, out.stdout + out.stderr


def test_real_fitted_rigs_mitten_gets_the_fingers_back(tmp_path):
    """edon_fit_rig.build twice on one synthetic figure: the default (rigid mitten under 3,000 hand vertices) is the
    target, rigid_hands_below=0 (fingers kept) is the donor. The template's finger joints come back on the mitten."""
    import edon_fit_rig as fr
    tpl_bytes = fs.template_glb()
    tpl = fr.Template(tpl_bytes)
    glb, _, _, _ = fs.character_glb(drop=60.0)
    mitten, rep_m, _ = fr.build(glb, tpl_bytes, smooth=2, tpl=tpl)
    fingers, rep_f, _ = fr.build(glb, tpl_bytes, smooth=2, tpl=tpl, rigid_hands_below=0)
    assert rep_m["rigid_hands"] == ["l", "r"] and rep_f["rigid_hands"] == []
    (tmp_path / "donor.glb").write_bytes(fingers)
    (tmp_path / "target.glb").write_bytes(mitten)
    code = fd.main([str(tmp_path / "donor.glb"), str(tmp_path / "target.glb"), str(tmp_path / "out.glb"),
                    str(tmp_path / "rep.json")])
    rep = json.loads((tmp_path / "rep.json").read_text())
    assert code == 0 and rep["skeleton_max_offset"] < 1e-4 and rep["bytes_changed_outside_weights"] == 0
    for s in ("l", "r"):
        side = rep["sides"][s]
        assert side["target_before"] == 0 and side["donor_fingers_weighted"] > 0
        assert side["target_after"] == side["donor_fingers_weighted"], side
