"""Re-bake a decimated build's textures from a high-resolution source of the same surface (V9.10, edon_rebake).

big3's white wedges on the shorts' hem and side stripe are the white trim, stretched over big triangles by the
decimation (they are in the albedo-only render and in the V9.5 render made before the texture cap). Re-baking puts
the source's colour back at every texel a decimated triangle covers; only image bytes change.

Usage:
  python3 -I edon_studio/acceptance/texture_rebake.py SOURCE.glb TARGET.glb OUT.glb [--slots base,mr]
        [--supersample 4] [--max-dist 0.02] [--no-fidelity] [--json REPORT.json]

  SOURCE  the full-resolution model (big3's master), or any GLB of the same surface in the same frame.
  TARGET  the decimated build (big3's 4,300 game build).
  --slots       base, mr, occlusion, emissive (comma list; default base,mr). Normal maps are never re-baked.
  --supersample bake at this many times each image's size, then box-filter down (default 4; at most 4096 px).
  --max-dist    a texel farther than this share of the height from the source keeps its colour (default 0.02).
  --no-fidelity skip the before/after fidelity measure (texture_fidelity.py) in the report.
Refused, nothing written (exit 3): the meshes are not in one frame (median distance from the target's vertices to
the source surface over 1% of the height), no image in the chosen slots, every image skipped.
Exit 0 written, 2 usage, 3 refused.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python3 -I does not add the script's folder
import edon_rebake as rb  # noqa: E402

VALUED = ("--json", "--slots", "--supersample", "--max-dist")


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in VALUED)]
    if len(pos) != 3 or any(f not in VALUED + ("--no-fidelity",) for f in a if f.startswith("--")):
        print(__doc__)
        return 2
    try:
        slots = tuple(a[a.index("--slots") + 1].split(",")) if "--slots" in a else ("base", "mr")
        ss = int(a[a.index("--supersample") + 1]) if "--supersample" in a else 4
        md = float(a[a.index("--max-dist") + 1]) if "--max-dist" in a else rb.MAX_DIST
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    if ss < 1 or not 0 < md <= 1:
        print("--supersample takes a whole number >= 1 and --max-dist a share in (0, 1]")
        return 2
    src, tgt, out = (Path(p) for p in pos)
    s_raw, t_raw = src.read_bytes(), tgt.read_bytes()
    try:
        raw, rep = rb.rebake(s_raw, t_raw, slots=slots, supersample=ss, max_dist=md)
    except (rb.RebakeRefused, ValueError) as e:
        print(f"TEXTURE_REBAKE REFUSED: {e}")
        return 3
    out.write_bytes(raw)
    rep.update(source=src.name, target=tgt.name, output=out.name)
    if "--no-fidelity" not in a:
        rep["fidelity_before"] = rb.fidelity(s_raw, t_raw)
        rep["fidelity_after"] = rb.fidelity(s_raw, raw)
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    f = rep["frame"]
    print(f"TEXTURE_REBAKE frame: median {f['median']:.4%} p95 {f['p95']:.4%} of the height "
          f"({f['vertices']} target vertices)")
    for r in rep["images"]:
        if "skipped" in r:
            print(f"TEXTURE_REBAKE image {r['image']} {'/'.join(r['slots'])}: skipped, {r['skipped']}")
            continue
        print(f"TEXTURE_REBAKE image {r['image']} {r['slot']} {r['size'][0]} x {r['size'][1]} (baked at "
              f"{r['bake_size'][0]}): {r['baked_from_source']} texels from the source, {r['kept_too_far']} kept "
              f"(too far), normal fallback {r['normal_fallback']}, overlap {r['overlap_texels']}")
    if "fidelity_before" in rep:
        b, c = rep["fidelity_before"], rep["fidelity_after"]
        print(f"TEXTURE_REBAKE fidelity (base colour vs source, max channel): mean {b['diff_mean']} -> "
              f"{c['diff_mean']}, p99 {b['diff_p99']} -> {c['diff_p99']}, off > 0.25 {b['off_share_0.25']:.2%} -> "
              f"{c['off_share_0.25']:.2%}")
    print(f"TEXTURE_REBAKE {out.name}: views changed {rep['views_changed']}, other views byte-identical "
          f"{rep['other_views_byte_identical']}, {rep['seconds']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
