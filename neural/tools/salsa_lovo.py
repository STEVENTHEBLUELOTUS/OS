"""Leave-one-video-out salsa teachers: how far each dancer video is from a teacher built without it.

usage: python3 -I salsa_lovo.py TREE GLB CLIPS_RESULTS.json SUITE V4_CKPT V2_TEACHER.npz WORK_DIR OUT.json

For every source video that has clips included in the teacher: build the teacher with that video's clips held out
(build_teacher_split.py, Sigma's original builder; the two clips whose presence in training fails the builder's
sanity check stay out of training as in v4's teacher), then measure in absolute joint positions (240 phases):
- floor: the teacher built WITHOUT the video vs the video's own mean cycle (what an honest model can reach);
- v4: enmd_v4.npz (trained on a teacher that included every one of these videos) vs the same cycle.
v4 below the floor means v4's advantage on that video comes from having trained on it.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
EXCLUDE_FROM_TRAINING = ["Salsa_4Yl8rDUqW0Y_P3", "Salsa_sZdtybCPGqo_P2"]


def main(argv):
    tree, glb, results, suite, v4, v2, work, out = argv[:8]
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(suite).resolve()))
    from edon_core import motion_brain as m
    from edon_core.fk import Skeleton
    v2m = json.loads(str(np.load(v2)["meta_json"]))
    included = v2m["included_clips"]
    vid = lambda c: c[len("Salsa_"):c.rindex("_P")]
    videos = sorted({vid(c) for c in included})
    ph = np.linspace(0, 2 * np.pi, 240, endpoint=False, dtype=np.float32)
    J = len(m.BONES)
    fk = lambda om, ref: Skeleton(m.TEMPLATE_PATH, m.BONES, ref_quats=np.asarray(ref, np.float64)).forward(
        np.asarray(om, np.float64).reshape(-1, J, 3))
    rms = lambda a, b: float(np.sqrt(np.mean(np.sum((a - b) ** 2, axis=-1))))
    P4 = fk(m.MotionBrain(v4).predict_axisangle(["salsa"] * len(ph), ph, 1.0, 1.0), np.load(v2)["ref_quats_all"])
    rows = {}
    for v in videos:
        held = [c for c in included if vid(c) == v]
        excl = [c for c in EXCLUDE_FROM_TRAINING if c not in held]
        npz = work / f"teacher_without_{v}.npz"
        cmd = [sys.executable, "-I", str(HERE / "build_teacher_split.py"), tree, glb, results, str(npz),
               str(work / f"build_without_{v}.json")] + held + (["--exclude"] + excl if excl else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode or not npz.exists():
            rows[v] = {"held_out_clips": held, "error": (r.stdout + r.stderr).strip().splitlines()[-1][:200]}
            print(v, "BUILD FAILED:", rows[v]["error"], flush=True)
            continue
        t = np.load(npz)
        H = fk(m._interp_table(np.asarray(t["axisangle_table_holdout"], np.float32), ph), t["ref_quats_holdout"])
        T = fk(m._interp_table(np.asarray(t["axisangle_table_all"], np.float32), ph), t["ref_quats_all"])
        rows[v] = {"held_out_clips": held, "floor_mm": round(1000 * rms(T, H), 2), "v4_mm": round(1000 * rms(P4, H), 2)}
        print(v, rows[v], flush=True)
    ok = [r for r in rows.values() if "floor_mm" in r]
    summary = {"videos": len(rows), "built": len(ok),
               "mean_floor_mm": round(float(np.mean([r["floor_mm"] for r in ok])), 2) if ok else None,
               "mean_v4_mm": round(float(np.mean([r["v4_mm"] for r in ok])), 2) if ok else None,
               "videos_where_v4_is_below_the_floor": sum(1 for r in ok if r["v4_mm"] < r["floor_mm"])}
    Path(out).write_text(json.dumps({"summary": summary, "per_video": rows}, indent=1))
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
