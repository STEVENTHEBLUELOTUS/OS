"""Limb census (Sigma's Stage-5 check, with the hand-chain rule of fix #11's dependency 6.3): per side, vertices whose
dominant bone is the forearm, and whose dominant bone is the hand OR one of its fingers. Gate minimum 3 each."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "acceptance")); sys.path.insert(0, str(ROOT / "tests"))
import edon_fit_rig as fr  # noqa: E402
import fitrig_synth as fs  # noqa: E402
import limb_census as lc  # noqa: E402

TPL_BYTES = fs.template_glb()


def test_fitted_synthetic_rig_has_a_healthy_census():
    glb, *_ = fs.character_glb()
    rig, _, _ = fr.build(glb, TPL_BYTES, smooth=2, tpl=fr.Template(TPL_BYTES))
    c = lc.census(rig)
    for side in ("l", "r"):
        assert c[f"forearm_{side}"] >= 3 and c[f"hand_chain_{side}"] >= 3
    assert c["passed"]


def test_hand_chain_counts_fingers_with_the_wrist():
    names = ["root", "lowerarm_l", "hand_l", "index_01_l", "lowerarm_r", "hand_r", "middle_02_r"]
    dom = np.array([1, 1, 1, 2, 3, 3, 3, 4, 4, 4, 6, 6, 6])   # left: 3 forearm, 1 hand + 3 finger; right: 3 + 0 + 3
    c = lc.census_from_dominant(names, dom)
    assert c["hand_l"] == 1 and c["hand_chain_l"] == 4                # the wrist alone would read 1 (FAIL)
    assert c["hand_r"] == 0 and c["hand_chain_r"] == 3
    assert c["passed"]
    assert not lc.census_from_dominant(names, np.array([1, 1, 4, 4, 4]))["passed"]
