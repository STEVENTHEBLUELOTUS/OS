"""Limb census for a rigged GLB (Sigma's Stage-5 limb check; fix #11 dependency 6.3, the hand-chain rule).

usage: python3 -I acceptance/limb_census.py RIGGED.glb [OUT.json]

Per side: vertices whose dominant bone is the forearm (lowerarm_*), and whose dominant bone is the hand or any of
its fingers (the wrist alone undercounts hands whose fingers carry the weight). A decimated body can lose so much
arm geometry that weighting has nothing to work with; the census catches that. Gate minimum: 3 each.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_fit_rig as fr  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

GATE_MIN = 3
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def census_from_dominant(names, dominant):
    """names: skin joint names; dominant: per-vertex index into names."""
    dom = np.asarray(dominant)
    out = {}
    for s in ("l", "r"):
        fa = [k for k, n in enumerate(names) if n == f"lowerarm_{s}"]
        hand = [k for k, n in enumerate(names) if n == f"hand_{s}"]
        chain = hand + [k for k, n in enumerate(names) if n.endswith(f"_{s}") and n.split("_")[0] in FINGERS]
        out[f"forearm_{s}"] = int(np.isin(dom, fa).sum())
        out[f"hand_{s}"] = int(np.isin(dom, hand).sum())
        out[f"hand_chain_{s}"] = int(np.isin(dom, chain).sum())
    out["gate_min"] = GATE_MIN
    out["passed"] = all(out[f"{k}_{s}"] >= GATE_MIN for k in ("forearm", "hand_chain") for s in ("l", "r"))
    return out


def census(glb_bytes):
    g, blob = read_glb(glb_bytes)
    names = [g["nodes"][i]["name"] for i in g["skins"][0]["joints"]]
    J, W = [], []
    for m in g["meshes"]:
        for p in m["primitives"]:
            if "JOINTS_0" in p["attributes"]:
                J.append(fr.accessor(g, blob, p["attributes"]["JOINTS_0"]).astype(int))
                W.append(fr.accessor(g, blob, p["attributes"]["WEIGHTS_0"]))
    J, W = np.concatenate(J), np.concatenate(W)
    return census_from_dominant(names, J[np.arange(len(J)), np.argmax(W, 1)])


if __name__ == "__main__":
    c = census(Path(sys.argv[1]).read_bytes())
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(c, indent=1))
    print(json.dumps(c))
    sys.exit(0 if c["passed"] else 3)
