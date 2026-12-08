"""Deep ENMD run (PREREGISTRATION_V926.md section 2): 50,000 optimizer steps with a test every
--test-every steps and the full quality report + stress battery + gates every --full-every steps.

usage: python3 -I train_enmd_deep.py --suite SUITE --out RUN_DIR --seed 926001 [options]

Outputs in RUN_DIR: curve.jsonl (one line per test), checkpoints/step_XXXXX.npz, full_tests.json,
checkpoint.npz (best validation), last.npz (last step), training_report.json, run_meta.json.
At step 0 the fast tests are checked against the official evaluator for the warm-start checkpoint.
"""
import argparse, hashlib, json, os, platform, sys, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--suite", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--seed", type=int, required=True)
ap.add_argument("--rows-per-action", type=int, default=2000); ap.add_argument("--salsa-rows", type=int, default=8000)
ap.add_argument("--max-steps", type=int, default=50000); ap.add_argument("--lr", type=float, default=1e-3)
ap.add_argument("--lr-min", type=float, default=1e-5); ap.add_argument("--hidden", type=int, default=96)
ap.add_argument("--warm-start", required=True)
ap.add_argument("--test-every", type=int, default=100); ap.add_argument("--full-every", type=int, default=5000)
a = ap.parse_args()

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np
import enmd_quality as Q
import enmd_gates as G

Q.load(a.suite)
m = Q.m
out = Path(a.out); out.mkdir(parents=True, exist_ok=False); (out / "checkpoints").mkdir()
ALL = list(m.ACTIONS)


class ArrBrain(m.MotionBrain):
    def __init__(self, params, scale):
        self.w1, self.b1, self.w2, self.b2 = (np.asarray(p, dtype=np.float32) for p in params)
        self.scale = np.asarray(scale, dtype=np.float32)


# ---- fixed test sets, built once -------------------------------------------------------------
def v92_set():
    rng = np.random.default_rng(923001); actions = []; phase = []; energy = []; stride = []; tempo = []
    for act in m.ACTIONS:
        n = 256; actions.extend([act] * n); phase.extend(rng.uniform(0, 2 * np.pi, n))
        energy.extend(rng.uniform(.5, 1.7, n)); stride.extend(rng.uniform(.5, 1.7, n))
        tempo.extend(rng.uniform(1.2, 2.2, n) if act == 'salsa' else [m.ACTION_CYCLE_S[act]] * n)
    phase, energy, stride, tempo = [np.asarray(x, dtype=np.float32) for x in (phase, energy, stride, tempo)]
    target = m.teacher_batch_axisangle(actions, phase, energy, stride, tempo)
    return actions, phase, energy, stride, tempo, m.axisangle_to_euler(target)


V92 = v92_set()
PH240 = np.linspace(0, 2 * np.pi, 240, endpoint=False, dtype=np.float32)
SALSA_TR = Q.fk(m.salsa_axisangle(PH240, 1.0, 1.0, table='all'))
SALSA_HO = Q.fk(m.rechart_axisangle(m.salsa_axisangle(PH240, 1.0, 1.0, table='holdout'), m.ref_quats('holdout'), m.ref_quats('all')))
PH96 = np.linspace(0, 2 * np.pi, 96, endpoint=False, dtype=np.float32)
GRID = [(e, s) for e in (0.75, 1.0, 1.25) for s in (0.75, 1.0, 1.25)]
ACT_SETS = {}
for act in ALL:
    P = np.tile(PH96, len(GRID)); E = np.repeat([g[0] for g in GRID], len(PH96)).astype(np.float32)
    S = np.repeat([g[1] for g in GRID], len(PH96)).astype(np.float32); T = np.full(len(P), m.ACTION_CYCLE_S[act], np.float32)
    ACT_SETS[act] = (P, E, S, T, Q.fk(m.teacher_batch_axisangle([act] * len(P), P, E, S, T)))
TEACHER_PHYS = Q.physical_all(None)


def fast_tests(brain):
    acts, ph, en, st, te, target_euler = V92
    pred = brain.predict_axisangle(acts, ph, en, st, te)
    teacher_mse = float(np.mean((m.axisangle_to_euler(pred) - target_euler) ** 2))
    ps = Q.fk(brain.predict_axisangle(['salsa'] * len(PH240), PH240, 1.0, 1.0))
    held, fit = Q.rms(ps, SALSA_HO), Q.rms(ps, SALSA_TR)
    fks = []
    for act in ALL:
        P, E, S, T, tpos = ACT_SETS[act]
        fks.append(Q.rms(Q.fk(brain.predict_axisangle([act] * len(P), P, E, S, T)), tpos))
    phys = Q.physical_all(brain)
    vel = sum(abs(phys[x]["foot_skate_m_per_s"] - TEACHER_PHYS[x]["foot_skate_m_per_s"]) for x in ALL) / len(ALL)
    return {"teacher_euler_mse": teacher_mse, "held_out_fk_rms_m": held, "salsa_fit_fk_rms_m": fit,
            "mean_action_fk_rms_m": float(np.mean(fks)), "max_penetration_m": phys["_max_penetration_m"],
            "foot_velocity_error_m_per_s": vel, "mean_jerk": phys["_mean_jerk_rms_rad_s3"]}


# ---- baseline (warm start) and self-check against the official evaluator ---------------------------
base_path = Path(a.warm_start)
BASE_REC = Q.full_record(base_path)
base_fast = fast_tests(m.MotionBrain(base_path))
assert abs(base_fast["teacher_euler_mse"] - BASE_REC["v92_gate"]["teacher_euler_mse"]) < 1e-12, "fast test != official teacher MSE"
assert abs(base_fast["held_out_fk_rms_m"] - BASE_REC["v92_gate"]["held_out_performer_fk_rms_m"]) < 1e-9, "fast test != official held-out"
assert abs(base_fast["mean_action_fk_rms_m"] - BASE_REC["per_action"]["_mean_fk_rms_m"]) < 1e-12, "fast test != quality report"

curve = open(out / "curve.jsonl", "w")
curve.write(json.dumps({"step": 0, **base_fast}) + "\n"); curve.flush()
full = {"baseline": {"path": str(base_path), "record": BASE_REC}, "steps": {}}
t0 = time.time()


def on_step(step, params, scale):
    brain = ArrBrain(params, scale)
    rec = {"step": step, "seconds": round(time.time() - t0, 1), **fast_tests(brain)}
    curve.write(json.dumps(rec) + "\n"); curve.flush()
    if step % a.full_every == 0:
        ck = out / "checkpoints" / f"step_{step:05d}.npz"
        np.savez_compressed(ck, w1=params[0], b1=params[1], w2=params[2], b2=params[3], output_scale=scale)
        r = Q.full_record(ck)
        full["steps"][str(step)] = {"checkpoint": ck.name, "record": r,
                                    "gates": G.evaluate(r, BASE_REC, TEACHER_PHYS)}
        (out / "full_tests.json").write_text(json.dumps(full, indent=1))
        g = full["steps"][str(step)]["gates"]
        print(f"[deep] step {step}: teacher {rec['teacher_euler_mse']:.6g} heldout {rec['held_out_fk_rms_m']:.5f} "
              f"(a) {g['policy_a']['all_pass']} (b) {g['policy_b']['all_pass']}", flush=True)


rep = m.train_model(output=out / "checkpoint.npz", report_path=out / "training_report.json", seed=a.seed,
                    rows_per_action=a.rows_per_action, salsa_rows=a.salsa_rows, epochs=10 ** 6, hidden=a.hidden,
                    warm_start=a.warm_start, learning_rate=a.lr, skate_mode="teacher_velocity", skate_actions=tuple(ALL),
                    max_steps=a.max_steps, lr_min=a.lr_min, step_callback=on_step, callback_every=a.test_every,
                    last_output=out / "last.npz")
curve.close()
final = {}
for name in ("checkpoint.npz", "last.npz"):
    r = Q.full_record(out / name)
    final[name] = {"record": r, "gates": G.evaluate(r, BASE_REC, TEACHER_PHYS)}
full["final"] = final
(out / "full_tests.json").write_text(json.dumps(full, indent=1))
meta = {"argv": sys.argv, "seconds": round(time.time() - t0, 1), "python": platform.python_version(),
        "numpy": np.__version__, "omp_threads": os.environ.get("OMP_NUM_THREADS"),
        "best_sha256": hashlib.sha256((out / "checkpoint.npz").read_bytes()).hexdigest(),
        "last_sha256": hashlib.sha256((out / "last.npz").read_bytes()).hexdigest(),
        "steps_completed": rep.get("optimizer_steps_completed"), "epochs_completed": rep.get("epochs_completed")}
(out / "run_meta.json").write_text(json.dumps(meta, indent=1))
print("DONE", json.dumps(meta))
