"""Apply the pre-registered gates to an enmd_quality.py report, under the held-out policies.

Policies (PREREGISTRATION_V926.md): (a) strict G2: held-out <= baseline; (b) floor G2: held-out <= the
train-vs-held-out teacher gap; (c) per-performer: BLOCKED until the raw clips exist. G1, G3..G8 are the
V9.2.5 gates and apply under every policy.
usage: python3 enmd_gates.py QUALITY.json BASELINE_CKPT_KEY [OUT.json]"""
import json, sys
from pathlib import Path


def actions_of(rec):
    return [a for a in rec["per_action"] if not a.startswith("_")]


def vel_err(rec, teacher):
    acts = actions_of(rec)
    return sum(abs(rec["physical"][a]["foot_skate_m_per_s"] - teacher[a]["foot_skate_m_per_s"]) for a in acts) / len(acts)


def evaluate(c, base, teacher):
    acts = actions_of(base)
    worst = max(c["per_action"][a]["fk_rms_m"] / base["per_action"][a]["fk_rms_m"] for a in acts)
    held = c["v92_gate"]["held_out_performer_fk_rms_m"]
    floor = c["salsa_decomposition"]["teacher_gap_fk_rms_m"]
    common = {
        "G1_teacher_mse_below_v4": c["v92_gate"]["teacher_euler_mse"] < base["v92_gate"]["teacher_euler_mse"],
        "G3_stress_all_pass": c["stress"].get("passed_cases") == c["stress"].get("total_cases") == 22207,
        "G4_penetration_within_1mm": c["physical"]["_max_penetration_m"] <= base["physical"]["_max_penetration_m"] + 0.001,
        "G5_mean_action_fk_below_v4": c["per_action"]["_mean_fk_rms_m"] < base["per_action"]["_mean_fk_rms_m"],
        "G6_no_action_fk_5pct_worse": worst <= 1.05,
        "G7_foot_velocity_error_not_above_v4": vel_err(c, teacher) <= vel_err(base, teacher),
        "G8_jerk_within_10pct": c["physical"]["_mean_jerk_rms_rad_s3"] <= 1.10 * base["physical"]["_mean_jerk_rms_rad_s3"],
    }
    pol_a = dict(common, G2a_heldout_not_above_v4=held <= base["v92_gate"]["held_out_performer_fk_rms_m"])
    pol_b = dict(common, G2b_heldout_not_above_teacher_gap_floor=held <= floor)
    detail = {"teacher_euler_mse": c["v92_gate"]["teacher_euler_mse"], "held_out_fk_rms_m": held,
              "teacher_gap_floor_m": floor,
              "salsa_fit_fk_rms_m": c["salsa_decomposition"]["fit_to_train_teacher_fk_rms_m"],
              "mean_action_fk_rms_m": c["per_action"]["_mean_fk_rms_m"], "worst_action_fk_ratio": worst,
              "worst_action": max(acts, key=lambda a: c["per_action"][a]["fk_rms_m"] / base["per_action"][a]["fk_rms_m"]),
              "max_penetration_m": c["physical"]["_max_penetration_m"], "foot_velocity_error_m_per_s": vel_err(c, teacher),
              "mean_jerk": c["physical"]["_mean_jerk_rms_rad_s3"],
              "stress": f"{c['stress'].get('passed_cases')}/{c['stress'].get('total_cases')}"}
    return {"policy_a": {"gates": pol_a, "all_pass": all(pol_a.values())},
            "policy_b": {"gates": pol_b, "all_pass": all(pol_b.values())},
            "policy_c": {"status": "BLOCKED: per-performer clips, build_mocap_teacher_v2.py and its build record not supplied"},
            "detail": detail}


def main():
    rep = json.load(open(sys.argv[1])); cks = rep["checkpoints"]
    base = cks[sys.argv[2]]; teacher = rep["teacher_physical"]
    out = {}
    for k, c in cks.items():
        r = evaluate(c, base, teacher); out[k] = r
        fa = [n for n, ok in r["policy_a"]["gates"].items() if not ok]
        fb = [n for n, ok in r["policy_b"]["gates"].items() if not ok]
        print(f"{Path(k).parent.name}/{Path(k).name}: (a) {'PASS' if not fa else 'FAIL ' + ','.join(x.split('_')[0] for x in fa)}"
              f" | (b) {'PASS' if not fb else 'FAIL ' + ','.join(x.split('_')[0] for x in fb)} | (c) BLOCKED")
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
