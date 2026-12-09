"""Held-out salsa FK RMS in absolute joint positions, so models trained under different teachers compare fairly.

usage: python3 -I enmd_heldout_abs.py SUITE HOLDOUT_TEACHER.npz OUT.json LABEL=CKPT@CHART_TEACHER.npz [...]

ENMD outputs axis-angle residuals relative to the reference rotations (ref_quats_all) of the salsa teacher it was
trained with, for every action. Evaluating a model inside a suite whose teacher has different reference rotations
misreads its poses (V9.4: the video-grouped H1 teacher's references differ from v2's by up to 0.059 per quaternion
component). Here each model's salsa cycle (240 phases, energy = stride = 1) goes through FK with ITS OWN training
chart, and the held-out mean cycle through FK with the held-out table's own references; the RMS is over world joint
positions. With CHART = HOLDOUT = the v2 teacher this reproduces the V9.2 rule's held-out number for v4.
"""
import json
import sys
from pathlib import Path

import numpy as np


def main(argv):
    suite, holdout_npz, out = argv[:3]
    sys.path.insert(0, str(Path(suite).resolve()))
    from edon_core import motion_brain as m
    from edon_core.fk import Skeleton
    ph = np.linspace(0, 2 * np.pi, 240, endpoint=False, dtype=np.float32)
    J = len(m.BONES)

    def fk(omega, ref):
        return Skeleton(m.TEMPLATE_PATH, m.BONES, ref_quats=np.asarray(ref, np.float64)).forward(
            np.asarray(omega, np.float64).reshape(-1, J, 3))

    def rms(a, b):
        return float(np.sqrt(np.mean(np.sum((a - b) ** 2, axis=-1))))

    ho = np.load(holdout_npz)
    H = fk(m._interp_table(np.asarray(ho["axisangle_table_holdout"], np.float32), ph), ho["ref_quats_holdout"])
    T = fk(m._interp_table(np.asarray(ho["axisangle_table_all"], np.float32), ph), ho["ref_quats_all"])
    rep = {"holdout_teacher": str(holdout_npz), "phases": 240,
           "train_vs_holdout_teacher_fk_rms_m": rms(T, H), "models": {}}
    for spec in argv[3:]:
        label, rest = spec.split("=", 1)
        ckpt, chart = rest.split("@", 1)
        pred = m.MotionBrain(ckpt).predict_axisangle(["salsa"] * len(ph), ph, 1.0, 1.0)
        ch = np.load(chart)
        P = fk(pred, ch["ref_quats_all"])
        C = fk(m._interp_table(np.asarray(ch["axisangle_table_all"], np.float32), ph), ch["ref_quats_all"])
        rep["models"][label] = {"checkpoint": ckpt, "chart_teacher": chart,
                                "held_out_fk_rms_m": rms(P, H),
                                "fit_to_own_train_teacher_fk_rms_m": rms(P, C)}
        print(f"{label}: held-out {rms(P, H) * 1000:.2f} mm | fit to own teacher {rms(P, C) * 1000:.2f} mm", flush=True)
    print(f"floor (train vs held-out teacher): {rep['train_vs_holdout_teacher_fk_rms_m'] * 1000:.2f} mm")
    Path(out).write_text(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
