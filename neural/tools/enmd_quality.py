"""ENMD quality report for one or more checkpoints (teacher-independent metrics + V9.2 gate metrics).

usage: python3 -I enmd_quality.py SUITE OUT.json CKPT [CKPT ...]   (or import and call load(SUITE))

Metrics (all from the checkpoint's own output through the UAL65 template FK):
- v92_gate: the V9.2 evaluate() metrics, unchanged (teacher Euler MSE on 2,560 fixed rows;
  held-out-performer salsa FK RMS).
- salsa_decomposition: FK RMS of prediction vs TRAIN teacher (fit), vs HOLDOUT teacher (held-out),
  and the teacher-vs-teacher gap (a floor no model trained on the train teacher can beat by fitting).
- per_action_fk_rms_m: world-space fidelity to the teacher on a 96-phase x 3 energy x 3 stride grid.
- physical (energy = stride = 1, default tempo, 240 phases, periodic): worst ground penetration below
  the training band, fraction of frames below it, foot skate (mean horizontal speed of planted feet,
  in-place clip frame), joint-angle jerk RMS, rail fraction. The same metrics for the teacher itself.
- stress: the suite's 22,207-case stress battery summary.
"""
import hashlib, json, sys, tempfile
from pathlib import Path
import numpy as np
import importlib.util

m = v92 = SK = BIND = FEET = J = None
BIND_FOOT_Y = GROUND_Y = None
run_stress_battery = None


def load(suite):
    """Import the suite (motion_brain, FK, stress battery) from SUITE and set module globals."""
    global m, v92, SK, BIND, FEET, J, BIND_FOOT_Y, GROUND_Y, run_stress_battery
    suite = Path(suite).resolve()
    if str(suite) not in sys.path:
        sys.path.insert(0, str(suite))
    from edon_core import motion_brain as _m
    from edon_core.fk import Skeleton
    from edon_core.robustness import run_stress_battery as _rsb
    spec = importlib.util.spec_from_file_location("v92trainer", suite / "experiments/v92/train_enmd_candidate.py")
    _v92 = importlib.util.module_from_spec(spec); spec.loader.exec_module(_v92)
    m, v92, run_stress_battery = _m, _v92, _rsb
    J = len(m.BONES)
    SK = Skeleton(m.TEMPLATE_PATH, m.BONES, ref_quats=m.ref_quats('all'))
    BIND = Skeleton(m.TEMPLATE_PATH, m.BONES).bind_positions()
    FEET = [m.BONES.index(b) for b in ('foot_l', 'ball_l', 'foot_r', 'ball_r')]
    BIND_FOOT_Y = float(min(BIND[i, 1] for i in FEET))
    GROUND_Y = BIND_FOOT_Y - 0.03                      # same band as the training penetration loss


def fk(aa):
    return SK.forward(np.asarray(aa, dtype=np.float64).reshape(-1, J, 3))


def rms(a, b):
    return float(np.sqrt(np.mean(np.sum((a - b) ** 2, axis=-1))))


def physical(aa_cycle, euler_cycle, cycle_s):
    """Metrics over one periodic cycle sampled at len(aa_cycle) equally spaced phases."""
    n = len(aa_cycle)
    dt = cycle_s / n
    pos = fk(aa_cycle)
    feet_y = pos[:, FEET, 1]
    pen = float(max(0.0, GROUND_Y - feet_y.min()))
    below = float(np.mean(feet_y < GROUND_Y))
    speeds = []
    for k, fi in enumerate(FEET):
        p = pos[:, fi]
        nxt = np.roll(p, -1, axis=0)
        planted = (p[:, 1] <= BIND_FOOT_Y + 0.02) & (nxt[:, 1] <= BIND_FOOT_Y + 0.02)
        v = np.linalg.norm((nxt - p)[:, [0, 2]], axis=1) / dt
        speeds.extend(v[planted].tolist())
    skate = float(np.mean(speeds)) if speeds else 0.0
    e = np.asarray(euler_cycle, dtype=np.float64)
    jerk = (np.roll(e, -2, 0) - 3 * np.roll(e, -1, 0) + 3 * e - np.roll(e, 1, 0)) / dt ** 3
    return {"penetration_m": pen, "frames_below_band": below, "foot_skate_m_per_s": skate,
            "jerk_rms_rad_s3": float(np.sqrt(np.mean(jerk ** 2))),
            "rail_fraction": float(np.mean(np.abs(e) >= m.JOINT_RAIL_RAD - 1e-6))}


def per_action_fidelity(brain):
    out = {}
    ph = np.linspace(0, 2 * np.pi, 96, endpoint=False, dtype=np.float32)
    grid = [(e, s) for e in (0.75, 1.0, 1.25) for s in (0.75, 1.0, 1.25)]
    for a in m.ACTIONS:
        P = np.tile(ph, len(grid)); E = np.repeat([g[0] for g in grid], len(ph)).astype(np.float32)
        S = np.repeat([g[1] for g in grid], len(ph)).astype(np.float32)
        T = np.full(len(P), m.ACTION_CYCLE_S[a], np.float32)
        pred = brain.predict_axisangle([a] * len(P), P, E, S, T)
        tgt = m.teacher_batch_axisangle([a] * len(P), P, E, S, T)
        out[a] = {"fk_rms_m": rms(fk(pred), fk(tgt)),
                  "axisangle_rms_rad": float(np.sqrt(np.mean((pred - tgt) ** 2)))}
    out["_mean_fk_rms_m"] = float(np.mean([out[a]["fk_rms_m"] for a in m.ACTIONS]))
    return out


def physical_all(brain=None):
    out = {}
    ph = np.linspace(0, 2 * np.pi, 240, endpoint=False, dtype=np.float32)
    for a in m.ACTIONS:
        cyc = m.ACTION_CYCLE_S[a]
        if brain is None:
            aa = m.teacher_batch_axisangle([a] * len(ph), ph, 1.0, 1.0, cyc)
            eu = np.clip(m.axisangle_to_euler(aa), -m.JOINT_RAIL_RAD, m.JOINT_RAIL_RAD)
        else:
            aa = brain.predict_axisangle([a] * len(ph), ph, 1.0, 1.0, cyc)
            eu = brain.predict_batch([a] * len(ph), ph, 1.0, 1.0, cyc)
        out[a] = physical(aa, eu, cyc)
    for key in ("penetration_m", "foot_skate_m_per_s", "jerk_rms_rad_s3"):
        out["_max_" + key] = float(max(out[a][key] for a in m.ACTIONS))
    out["_mean_foot_skate_m_per_s"] = float(np.mean([out[a]["foot_skate_m_per_s"] for a in m.ACTIONS]))
    out["_mean_jerk_rms_rad_s3"] = float(np.mean([out[a]["jerk_rms_rad_s3"] for a in m.ACTIONS]))
    return out


def salsa_decomposition(brain):
    ph = np.linspace(0, 2 * np.pi, 240, endpoint=False, dtype=np.float32)
    pred = brain.predict_axisangle(['salsa'] * len(ph), ph, 1.0, 1.0)
    tr = m.salsa_axisangle(ph, 1.0, 1.0, table='all')
    ho = m.rechart_axisangle(m.salsa_axisangle(ph, 1.0, 1.0, table='holdout'), m.ref_quats('holdout'), m.ref_quats('all'))
    P, T, H = fk(pred), fk(tr), fk(ho)
    return {"fit_to_train_teacher_fk_rms_m": rms(P, T), "held_out_performer_fk_rms_m": rms(P, H),
            "teacher_gap_fk_rms_m": rms(T, H)}


def stress(ckpt):
    with tempfile.TemporaryDirectory() as td:
        r = run_stress_battery(ckpt, Path(td) / "stress.json")
    keep = {k: v for k, v in r.items() if not isinstance(v, (list, dict))}
    return keep


def full_record(ckpt_path):
    """Every metric for one checkpoint file (same content as a main() report entry)."""
    p = Path(ckpt_path); brain = m.MotionBrain(p)
    return {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "hidden_units": int(brain.w1.shape[1]),
            "v92_gate": {k: v for k, v in v92.evaluate(p).items()},
            "salsa_decomposition": salsa_decomposition(brain), "per_action": per_action_fidelity(brain),
            "physical": physical_all(brain), "stress": stress(p)}


def main():
    load(sys.argv[1])
    out_path = Path(sys.argv[2]); report = {"ground_band_y_m": GROUND_Y, "bind_foot_y_m": BIND_FOOT_Y,
                                             "salsa_cycle_s": m.ACTION_CYCLE_S['salsa'],
                                             "teacher_physical": physical_all(None), "checkpoints": {}}
    for ck in sys.argv[3:]:
        p = Path(ck); brain = m.MotionBrain(p)
        report["checkpoints"][str(p)] = {
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "hidden_units": int(brain.w1.shape[1]),
            "v92_gate": {k: v for k, v in v92.evaluate(p).items()},
            "salsa_decomposition": salsa_decomposition(brain),
            "per_action": per_action_fidelity(brain),
            "physical": physical_all(brain),
            "stress": stress(p)}
    out_path.write_text(json.dumps(report, indent=1))
    for ck, r in report["checkpoints"].items():
        g, d, pa, ph = r["v92_gate"], r["salsa_decomposition"], r["per_action"], r["physical"]
        print(f"{Path(ck).parent.name}/{Path(ck).name}: teacherMSE {g['teacher_euler_mse']:.6g} | heldout {g['held_out_performer_fk_rms_m']:.6f} m"
              f" | salsa fit {d['fit_to_train_teacher_fk_rms_m']:.5f} m | mean action FK {pa['_mean_fk_rms_m']:.5f} m"
              f" | max pen {ph['_max_penetration_m']:.4f} m | mean skate {ph['_mean_foot_skate_m_per_s']:.4f} m/s"
              f" | mean jerk {ph['_mean_jerk_rms_rad_s3']:.1f} | stress {r['stress']}")


if __name__ == "__main__":
    main()
