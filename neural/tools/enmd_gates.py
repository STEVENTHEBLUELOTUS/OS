"""Apply the pre-registered gates (PREREGISTRATION_ENMD_V925.md, G1-G8) to an enmd_quality.py report.
usage: python3 enmd_gates.py QUALITY.json BASELINE_CKPT_PATH [OUT.json]"""
import json, sys
from pathlib import Path
rep = json.load(open(sys.argv[1])); base_key = sys.argv[2]
cks = rep["checkpoints"]; base = cks[base_key]; teacher = rep["teacher_physical"]
ACTIONS = [a for a in base["per_action"] if not a.startswith("_")]


def vel_err(r):
    return sum(abs(r["physical"][a]["foot_skate_m_per_s"] - teacher[a]["foot_skate_m_per_s"]) for a in ACTIONS) / len(ACTIONS)


def gates(c):
    g = {}
    g["G1_teacher_mse_below_v4"] = c["v92_gate"]["teacher_euler_mse"] < base["v92_gate"]["teacher_euler_mse"]
    g["G2_heldout_not_above_v4"] = c["v92_gate"]["held_out_performer_fk_rms_m"] <= base["v92_gate"]["held_out_performer_fk_rms_m"]
    g["G3_stress_all_pass"] = c["stress"].get("passed_cases") == c["stress"].get("total_cases") == 22207
    g["G4_penetration_within_1mm"] = c["physical"]["_max_penetration_m"] <= base["physical"]["_max_penetration_m"] + 0.001
    g["G5_mean_action_fk_below_v4"] = c["per_action"]["_mean_fk_rms_m"] < base["per_action"]["_mean_fk_rms_m"]
    worst = max(c["per_action"][a]["fk_rms_m"] / base["per_action"][a]["fk_rms_m"] for a in ACTIONS)
    g["G6_no_action_fk_5pct_worse"] = worst <= 1.05
    g["G7_foot_velocity_error_not_above_v4"] = vel_err(c) <= vel_err(base)
    g["G8_jerk_within_10pct"] = c["physical"]["_mean_jerk_rms_rad_s3"] <= 1.10 * base["physical"]["_mean_jerk_rms_rad_s3"]
    detail = {"teacher_euler_mse": c["v92_gate"]["teacher_euler_mse"],
              "held_out_fk_rms_m": c["v92_gate"]["held_out_performer_fk_rms_m"],
              "salsa_fit_fk_rms_m": c["salsa_decomposition"]["fit_to_train_teacher_fk_rms_m"],
              "teacher_gap_floor_m": c["salsa_decomposition"]["teacher_gap_fk_rms_m"],
              "mean_action_fk_rms_m": c["per_action"]["_mean_fk_rms_m"], "worst_action_fk_ratio": worst,
              "worst_action": max(ACTIONS, key=lambda a: c["per_action"][a]["fk_rms_m"] / base["per_action"][a]["fk_rms_m"]),
              "max_penetration_m": c["physical"]["_max_penetration_m"], "foot_velocity_error_m_per_s": vel_err(c),
              "mean_jerk": c["physical"]["_mean_jerk_rms_rad_s3"],
              "stress": f'{c["stress"].get("passed_cases")}/{c["stress"].get("total_cases")}'}
    return g, detail


out = {}
for k, c in cks.items():
    g, d = gates(c)
    out[k] = {"gates": g, "all_pass": all(g.values()), "detail": d}
    fails = [n for n, ok in g.items() if not ok]
    print(f"{Path(k).parent.name}/{Path(k).name}: {'ALL PASS' if not fails else 'FAIL ' + ', '.join(fails)}")
if len(sys.argv) > 3:
    Path(sys.argv[3]).write_text(json.dumps(out, indent=1))
