"""Garment Studio V1 (V9.7): skin a garment to a rigged body and check it by the preset-cast clothes rules.

  python3 -I acceptance/garment_studio.py fit BODY_RIG.glb GARMENT.glb OUT.glb [--json REPORT.json] [--name Garment]
          [--cull] [--smooth 3] [--clips A,B] [--pose-fps 5] [--source SOURCE_GARMENT.glb] [--write-failed]
          [--no-orient] [--no-push-out] [--no-cover-normals] [--no-cull-shells]
  python3 -I acceptance/garment_studio.py variant RIG_WITH_GARMENT.glb OUT.glb --mesh Garment --texture SWATCH.png
  python3 -I acceptance/garment_studio.py swatch OUT.png R,G,B

fit: the garment (a static GLB modelled on the body in its bind pose) gets the body's weights (nearest surface point,
relaxed, continuous top-4), is checked for poke-through at rest and in every pose of the clips, for closed hems of 12+
vertices (and, with --source, within 0.5% of the height of the source hems), for 108+ triangles and 3+ rings across
each knee it covers, and for "GTA_SA" in any name; --cull removes the body faces under the garment interior. Output:
the body with the garment as a second mesh node on the same skin. See edon_garment.py.
V9.10.3 (CLI defaults on; the Python fit() keeps both off): each garment component's winding is turned to face away
from the body and written so (--no-orient keeps it), and the cloth is pushed out where the body pokes through at rest
(--no-push-out keeps the geometry). AgentGPT's 12-19 outfits were wound inward and the body broke through at the back.
V9.10.4 (Round 2; CLI defaults on, the Python fit() keeps both off): a body vertex is under the cloth only when it faces
the way the cloth faces (--no-cover-normals: V9.10.3; the A-pose arms beside a shirt's sides counted as pokes), and
with --cull a small body shell (under 4% of its faces) at least half under the cloth's interior is culled whole
(--no-cull-shells keeps it; the playtest hero's pendant poked through every shirt).
variant: the same file with the garment's base colour from another PNG (topology and weights byte for byte kept).
Exit codes: 0 PASS / written, 2 usage, 3 a gate failed (nothing written unless --write-failed) or unreadable input.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_anim as ea  # noqa: E402
import edon_garment as eg  # noqa: E402


VALUED = ("--json", "--name", "--smooth", "--clips", "--pose-fps", "--source", "--mesh", "--texture")


def _opt(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else None
    pos, i = [], 1
    while i < len(a):
        if a[i] in VALUED:
            i += 2
            continue
        if not a[i].startswith("--"):
            pos.append(a[i])
        i += 1
    try:
        if cmd == "fit" and len(pos) >= 3:
            body, garment, out = (Path(x) for x in pos[:3])
            clips = _opt(a, "--clips")
            src = _opt(a, "--source")
            rep, data = eg.fit(body.read_bytes(), garment.read_bytes(), name=_opt(a, "--name", "Garment"),
                               smooth=int(_opt(a, "--smooth", 3)), cull="--cull" in a,
                               clips=clips.split(",") if clips else None, pose_fps=float(_opt(a, "--pose-fps", 5)),
                               source_raw=Path(src).read_bytes() if src else None, out_name=out.name,
                               orient="--no-orient" not in a, push="--no-push-out" not in a,
                               cover_normals="--no-cover-normals" not in a, cull_shells="--no-cull-shells" not in a)
            rep["files"] = {"body": body.name, "garment": garment.name, "output": out.name}
            write = rep["result"] == "PASS" or "--write-failed" in a
            if write:
                out.write_bytes(data)
            rep["written"] = write
            if _opt(a, "--json"):
                Path(_opt(a, "--json")).write_text(json.dumps(rep, indent=1))
            pt = rep["poke_through"]
            print(f"GARMENT {garment.name} on {body.name}: {rep['result']}; pokes at rest {pt['rest_vertices']}, "
                  f"in poses {pt['pose_vertices']} ({pt['clips_audited']} clips); body faces culled "
                  f"{rep['body_under_garment']['faces_culled']}; hems "
                  f"{[(h['vertices'], 'closed' if h['closed'] else 'OPEN') for h in rep['hems']]}; knees "
                  f"{ {s: (k.get('triangles'), k.get('rings')) for s, k in rep['knees'].items() if k.get('covered')} }"
                  f"; {'written' if write else 'nothing written'}")
            fx = rep.get("fixes") or {}
            if fx:
                o, pu = fx.get("orient"), fx.get("push_out")
                print("  fixes: " + "; ".join(x for x in (
                    f"winding flipped on {o['flipped_components']} of {o['components']} components "
                    f"({o['flipped_faces']} faces)" if o else "",
                    f"cloth pushed out: pokes per pass {pu['pokes_per_pass']} (kept pass {pu['kept_pass']}), {pu['vertices_moved']} vertices "
                    f"moved, at most {pu['max_move_m']} m (cap {pu['cap_m']}, {pu['vertices_at_cap']} at the cap; "
                    f"{pu['closed_components_kept']} closed parts kept)" if pu else "") if x))
            for k, v in rep["gates"].items():
                if not v:
                    print(f"  - gate failed: {k}")
            return 0 if rep["result"] == "PASS" else 3
        if cmd == "variant" and len(pos) >= 2 and "--mesh" in a and "--texture" in a:
            data = eg.variant(Path(pos[0]).read_bytes(), _opt(a, "--mesh"), Path(_opt(a, "--texture")).read_bytes())
            hits = eg.name_hits(eg.read_glb(data)[0]) + (["file name"] if "gta_sa" in Path(pos[1]).name.lower() else [])
            if hits:
                print(f"GARMENT VARIANT: names gate failed: {hits[:5]} (nothing written)")
                return 3
            Path(pos[1]).write_bytes(data)
            print(f"GARMENT VARIANT {Path(pos[1]).name}: written ({len(data)} bytes)")
            return 0
        if cmd == "swatch" and len(pos) >= 2:
            rgb = tuple(int(x) for x in pos[1].split(","))
            if len(rgb) != 3 or not all(0 <= x <= 255 for x in rgb):
                raise ValueError("R,G,B must be three numbers 0-255")
            Path(pos[0]).write_bytes(eg.png_rgb(16, 16, rgb))
            return 0
    except (eg.GarmentError, ea.AnimError, ValueError, KeyError, IndexError, OSError) as e:
        print(f"GARMENT ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
