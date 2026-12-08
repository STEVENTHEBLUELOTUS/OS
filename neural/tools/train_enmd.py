"""Run edon_core.motion_brain.train_model with explicit parameters into a scratch run folder."""
import argparse, hashlib, json, sys, time, platform
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument("--suite", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--seed", type=int, required=True); ap.add_argument("--rows-per-action", type=int, required=True)
ap.add_argument("--salsa-rows", type=int, required=True); ap.add_argument("--epochs", type=int, required=True)
ap.add_argument("--hidden", type=int, default=96); ap.add_argument("--lr", type=float, default=0.002)
ap.add_argument("--warm-start", default=None)
ap.add_argument("--extra", default="{}", help="JSON of extra keyword arguments for train_model")
a = ap.parse_args()
sys.path.insert(0, str(Path(a.suite).resolve()))
import numpy as np
from edon_core import motion_brain as m
out = Path(a.out); out.mkdir(parents=True, exist_ok=False)
t0 = time.time()
rep = m.train_model(output=out / "checkpoint.npz", report_path=out / "training_report.json", seed=a.seed,
                    rows_per_action=a.rows_per_action, salsa_rows=a.salsa_rows, epochs=a.epochs,
                    hidden=a.hidden, warm_start=a.warm_start, learning_rate=a.lr, **json.loads(a.extra))
meta = {"argv": sys.argv, "seconds": round(time.time() - t0, 1), "python": platform.python_version(),
        "numpy": np.__version__, "checkpoint_sha256": hashlib.sha256((out / "checkpoint.npz").read_bytes()).hexdigest(),
        "teacher_sha256": hashlib.sha256(m.SALSA_TEACHER.read_bytes()).hexdigest(),
        "template_sha256": hashlib.sha256(m.TEMPLATE_PATH.read_bytes()).hexdigest()}
(out / "run_meta.json").write_text(json.dumps(meta, indent=1))
print(json.dumps(meta))
