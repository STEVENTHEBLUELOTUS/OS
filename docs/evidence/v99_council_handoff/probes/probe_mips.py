"""Does the gutter fill survive the mip chain? (SYNTHETIC; a simulated chain, not an engine import.)

The studio's samplers use minFilter 9984 (NEAREST_MIPMAP_NEAREST), so far triangles sample mip levels that the engine
builds on import from the capped image, by filtering it again. Level k is simulated here as the plain box cap of
the capped GLB to (size >> k) with gutter off (one box filter of 2**k; an engine filters level by level and rounds at
each step). Godot's own mip generation is not run here: no Godot in this session.

  python3 docs/evidence/v99_council_handoff/probes/probe_mips.py DIR      (DIR: the GLBs probe_gutter.py wrote)
"""
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[4] / "edon_studio"   # the repo's edon_studio/
sys.path[:0] = [str(E), str(E / "tests"), str(E / "acceptance")]
import numpy as np  # noqa: E402
import edon_textures as tx  # noqa: E402
import white_tris as wt  # noqa: E402
import gutter_synth as gs  # noqa: E402

d = Path(sys.argv[1])
out = {}
for name in ("fixture", "atlas2048"):
    out[name] = {}
    for mode in ("off", "auto"):
        raw = (d / f"{name}_{mode}.glb").read_bytes()
        size = gs.image0(raw).shape[1]
        rows = []
        k = 0
        while (size >> k) >= 4:
            g = raw if k == 0 else tx.downscale_glb_textures(raw, size >> k)[0]
            img = gs.image0(g)[..., :3]
            rows.append({"level": k, "size": size >> k,
                         "white_triangles": wt.white_triangles(g)["white_triangles"],
                         "near_white_texels": int((img >= 230).all(axis=-1).sum()),
                         "texels": int(img.shape[0] * img.shape[1])})
            k += 1
        out[name][mode] = rows
print(json.dumps(out, indent=1))
