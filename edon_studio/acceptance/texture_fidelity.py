"""How far a decimated build's base colour is from its high-resolution source, place by place (V9.10, edon_rebake).

Samples the target's surface by area, reads the colour the target shows there (its own sampler filter) and the
source's colour at the nearest source surface point that faces the same way, and reports the max-channel difference:
mean, p50/p90/p99, the share of the surface off by more than 0.25 and 0.5 and, for a skinned target, where (by the
dominant joint). The same file as SOURCE and TARGET measures 0. Reads only; writes the JSON report if asked.

Usage:
  python3 -I edon_studio/acceptance/texture_fidelity.py SOURCE.glb TARGET.glb [--points 40000] [--seed 0]
        [--json REPORT.json]
Exit 0 measured, 2 usage, 3 refused (the meshes are not in one frame: median distance from the target's vertices
to the source surface over 1% of the height; the numbers would compare different places).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python3 -I does not add the script's folder
import edon_rebake as rb  # noqa: E402

VALUED = ("--json", "--points", "--seed")


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in VALUED)]
    if len(pos) != 2 or any(f not in VALUED for f in a if f.startswith("--")):
        print(__doc__)
        return 2
    try:
        n = int(a[a.index("--points") + 1]) if "--points" in a else 40000
        seed = int(a[a.index("--seed") + 1]) if "--seed" in a else 0
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    if n < 100:
        print("--points takes at least 100")
        return 2
    src, tgt = Path(pos[0]), Path(pos[1])
    try:
        rep = rb.fidelity(src.read_bytes(), tgt.read_bytes(), points=n, seed=seed)
    except (rb.RebakeRefused, ValueError) as e:
        print(f"TEXTURE_FIDELITY REFUSED: {e}")
        return 3
    if not rep["frame"]["same_frame"]:
        print(f"TEXTURE_FIDELITY REFUSED: the meshes are not in one frame (median target-vertex distance "
              f"{rep['frame']['median']:.2%} of the height)")
        return 3
    rep.update(source=src.name, target=tgt.name)
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    print(f"TEXTURE_FIDELITY {tgt.name} vs {src.name}: {rep['points']} points, mean {rep['diff_mean']}, "
          f"p50 {rep['diff_p50']}, p90 {rep['diff_p90']}, p99 {rep['diff_p99']}, off > 0.25 "
          f"{rep['off_share_0.25']:.2%}, off > 0.5 {rep['off_share_0.5']:.2%}, too far {rep['too_far_points']}")
    for name, r in list(rep.get("by_joint", {}).items())[:6]:
        if r["off_points_0.25"]:
            print(f"TEXTURE_FIDELITY   {name}: {r['off_points_0.25']} of {r['points']} points off > 0.25")
    return 0


if __name__ == "__main__":
    sys.exit(main())
