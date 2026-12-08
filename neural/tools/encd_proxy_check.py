"""Compute ENCD's proxy label for GLB files using the suite's own feature extractor and target formula.
The target() function is taken verbatim from encd/experiment.py via the AST (that module imports torch)."""
import ast, json, sys
from pathlib import Path
SUITE = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(SUITE))
import numpy as np
from encd.features import extract
src = (SUITE / "encd/experiment.py").read_text()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "target")
ns = {"np": np}; exec(compile(ast.Module(body=[fn], type_ignores=[]), "encd_target", "exec"), ns)
out = {}
for p in sys.argv[2:]:
    a = extract(Path(p)); out[Path(p).name] = {"proxy_target": round(float(ns["target"](a["features"])), 4),
                                               "joints": a["summary"].get("skin_joint_count"),
                                               "animations": a["summary"].get("animation_count"),
                                               "triangles": a["summary"].get("triangles")}
print(json.dumps(out, indent=1))
