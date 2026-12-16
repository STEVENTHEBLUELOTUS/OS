"""Gutter dilation measurements (SYNTHETIC): the test fixture, and a 2048 -> 512 atlas for timing.

  python3 docs/evidence/v99_council_handoff/probes/probe_gutter.py OUT_DIR > gutter_fixture_and_atlas.json

Writes fixture_{off,auto}.glb and atlas2048_{off,auto}.glb to OUT_DIR (probe_rim.py OUT_DIR reads them)."""
import json, sys, time
from pathlib import Path
E = Path(__file__).resolve().parents[4] / "edon_studio"   # the repo's edon_studio/
sys.path[:0] = [str(E), str(E / "tests"), str(E / "acceptance")]
import numpy as np
import edon_textures as tx
import white_tris as wt
import gutter_synth as T

out = {}
src = T.glb()
out["fixture"] = {"white_source": wt.white_triangles(src)["white_triangles"], "triangles": wt.white_triangles(src)["triangles"]}
for mode in ("off", "auto"):
    t0 = time.time(); g, rep = tx.downscale_glb_textures(src, T.CAP, gutter=mode); dt = time.time() - t0
    w = wt.white_triangles(g)
    out["fixture"][mode] = {"white_triangles": w["white_triangles"], "white_on_seams": w["white_on_seams"],
                            "seconds": round(dt, 2), "gutter": rep["images"][0].get("gutter")}
    Path(sys.argv[1], f"fixture_{mode}.glb").write_bytes(g)

# 2048 -> 512: 12 islands of 150-300 texels at odd offsets, about 4,000 triangles (quads of ~16 texels)
rng = np.random.default_rng(42)
S = 2048
Tx = np.full((S, S, 3), 255, np.uint8)
isl = []
for i in range(12):
    w_, h_ = rng.integers(150, 300, 2)
    x0, y0 = (i % 4) * 500 + 37 + rng.integers(0, 50), (i // 4) * 650 + 41 + rng.integers(0, 50)
    col = rng.integers(110, 215, 3)
    Tx[y0:y0 + h_, x0:x0 + w_] = col
    isl.append((int(x0), int(y0), int(w_), int(h_)))
P, UV, F = [], [], []
for x0, y0, w_, h_ in isl:
    nx, ny = max(1, w_ // 16), max(1, h_ // 16)
    base = len(P)
    for j in range(ny + 1):
        for i in range(nx + 1):
            u, v = x0 + w_ * i / nx, y0 + h_ * j / ny
            P.append((u / S, -v / S, 0.0)); UV.append((u / S, v / S))
    for j in range(ny):
        for i in range(nx):
            a = base + j * (nx + 1) + i
            F += [(a, a + 1, a + nx + 2), (a, a + nx + 2, a + nx + 1)]
P, UV, F = np.array(P, np.float32), np.array(UV, np.float32), np.array(F, np.uint32)
T.island_mesh = lambda uv_offset=(0.0, 0.0): (P, UV, F)
big = T.glb(Tx)
out["atlas_2048"] = {"triangles": int(len(F)), "white_source": wt.white_triangles(big)["white_triangles"]}
for mode in ("off", "auto"):
    t0 = time.time(); g, rep = tx.downscale_glb_textures(big, 512, gutter=mode); dt = time.time() - t0
    w = wt.white_triangles(g)
    gg = rep["images"][0].get("gutter") or {}
    out["atlas_2048"][mode] = {"white_triangles": w["white_triangles"], "white_on_seams": w["white_on_seams"],
                               "seconds_total": round(dt, 2), "gutter_seconds": gg.get("seconds"),
                               "passes": gg.get("passes"), "gutter_share": gg.get("gutter_share")}
    Path(sys.argv[1], f"atlas2048_{mode}.glb").write_bytes(g)
print(json.dumps(out, indent=1))
