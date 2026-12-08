"""Reproduce the V9.2 ENMD evaluation (experiments/v92/train_enmd_candidate.py::evaluate) for any checkpoint."""
import hashlib, json, sys
from pathlib import Path
SUITE = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SUITE))
import numpy as np
import importlib.util
spec = importlib.util.spec_from_file_location("v92trainer", SUITE / "experiments/v92/train_enmd_candidate.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)   # defines evaluate(); __main__ block not run
out = {}
for ck in sys.argv[2:]:
    p = Path(ck)
    r = mod.evaluate(p)
    r["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    out[p.name] = r
print(json.dumps(out, indent=1))
