"""Native Blender cross-file deformation equivalence (original vs candidate).

Run (from edon_studio/):
    blender -b --factory-startup --python-exit-code 1 --python acceptance/blender_crossfile.py -- \
        --a ORIGINAL.glb --b CANDIDATE.glb --out build/acceptance/crossfile.json \
        [--samples 17] [--tolerance 1e-5] [--allow-extra-clips-in-b]

Both files are imported into a fresh scene in turn. For the rest pose and for every action,
the evaluated world-space vertex positions of each character mesh are sampled at the same
fractional frame times, then compared vertex by vertex (meshes paired by object name, clips
paired by action name). Importer helper objects (the bone-display Icosphere) are excluded.

Every pose bone is reset to rest before each clip (glTF: joints a clip does not animate are at rest).
Fails closed: a different clip set (unless --allow-extra-clips-in-b, which permits clips only in B and
lists them), frame range, mesh name set or vertex count is a failure,
as is any sampled difference above --tolerance (metres, default 1e-5 = 0.01 mm; Blender
evaluates skinning in float32). This is numerical equivalence in one native evaluator, not
visual or engine certification.
"""

import hashlib
import json
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blender_acceptance import _helper_objects, _import, _reset  # noqa: E402

SCHEMA = "edon.acceptance.blender_crossfile.1"
REST = "__rest_pose__"


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"a": None, "b": None, "out": "crossfile.json", "samples": 17, "tolerance": 1e-5,
            "allow_extra": False}
    i = 0
    while i < len(argv):
        if argv[i] == "--allow-extra-clips-in-b":
            opts["allow_extra"] = True
            i += 1
            continue
        key = argv[i].lstrip("-")
        if key not in opts or i + 1 >= len(argv):
            raise SystemExit("unknown or incomplete argument: " + argv[i])
        val = argv[i + 1]
        opts[key] = int(val) if key == "samples" else float(val) if key == "tolerance" else val
        i += 2
    if not opts["a"] or not opts["b"]:
        raise SystemExit("--a and --b are required")
    opts["samples"] = max(2, opts["samples"])
    return opts


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _character_meshes():
    helpers = {o.name for o, _ in _helper_objects()}
    return sorted((o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in helpers),
                  key=lambda o: o.name)


def _positions(depsgraph):
    out = {}
    for obj in _character_meshes():
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            co = np.empty(len(me.vertices) * 3, dtype=np.float64)
            me.vertices.foreach_get("co", co)
            m = np.array(ev.matrix_world, dtype=np.float64)
            out[obj.name] = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        finally:
            ev.to_mesh_clear()
    return out


def _reset_pose(arm):
    """glTF: a joint a clip does not animate sits at its rest transform. Blender instead keeps whatever
    the previously evaluated clip left, so reset before every clip (V9.2.6 fix)."""
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def _sample_file(path, samples):
    _reset()
    _import(path)
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    armatures = [o for o in scene.objects if o.type == "ARMATURE"]
    arm = armatures[0] if len(armatures) == 1 else None
    info = {"path": path, "sha256": _sha256(path), "armatures": len(armatures),
            "meshes": {o.name: len(o.data.vertices) for o in _character_meshes()}, "clips": {}}
    data = {}

    if arm is not None:
        if arm.animation_data is None:
            arm.animation_data_create()
        for track in arm.animation_data.nla_tracks:
            track.is_solo = False
            track.mute = True
        arm.animation_data.action = None
        _reset_pose(arm)
    scene.frame_set(0)
    depsgraph.update()
    data[REST] = [_positions(depsgraph)]
    info["clips"][REST] = {"frame_start": 0.0, "frame_end": 0.0}

    if arm is None:
        return info, data
    for action in bpy.data.actions:
        lo, hi = (float(x) for x in action.frame_range)
        _reset_pose(arm)
        arm.animation_data.action = action
        frames = []
        for k in range(samples):
            f = lo + (hi - lo) * k / (samples - 1)
            scene.frame_set(math.floor(f), subframe=f - math.floor(f))
            depsgraph.update()
            frames.append(_positions(depsgraph))
        data[action.name] = frames
        info["clips"][action.name] = {"frame_start": lo, "frame_end": hi}
    return info, data


def compare(info_a, data_a, info_b, data_b, tolerance, allow_extra=False):
    problems = []
    if info_a["armatures"] != 1 or info_b["armatures"] != 1:
        problems.append("each file must have exactly one armature (got %d and %d)"
                        % (info_a["armatures"], info_b["armatures"]))
    if info_a["meshes"] != info_b["meshes"]:
        problems.append("character mesh names or vertex counts differ: %s vs %s"
                        % (info_a["meshes"], info_b["meshes"]))
    if not info_a["meshes"]:
        problems.append("no character meshes found")
    clips_a, clips_b = set(info_a["clips"]), set(info_b["clips"])
    extra_b = sorted(clips_b - clips_a)
    if clips_a - clips_b or (extra_b and not allow_extra):
        problems.append("clip sets differ: only in A %s, only in B %s"
                        % (sorted(clips_a - clips_b), extra_b))

    per_clip = []
    worst = 0.0
    comparisons = 0
    for name in sorted(clips_a & clips_b):
        ra, rb = info_a["clips"][name], info_b["clips"][name]
        rec = {"clip": name, "frame_start": ra["frame_start"], "frame_end": ra["frame_end"],
               "samples": len(data_a[name]), "max_vertex_error_m": None, "passed": False}
        if (abs(ra["frame_start"] - rb["frame_start"]) > 1e-6
                or abs(ra["frame_end"] - rb["frame_end"]) > 1e-6):
            rec["error"] = "frame range differs: %s vs %s" % (ra, rb)
            problems.append("%s: %s" % (name, rec["error"]))
            per_clip.append(rec)
            continue
        clip_worst = 0.0
        ok = True
        for fa, fb in zip(data_a[name], data_b[name]):
            for mesh in sorted(set(fa) & set(fb)):
                a, b = fa[mesh], fb[mesh]
                if a.shape != b.shape:
                    ok = False
                    continue
                if not (np.isfinite(a).all() and np.isfinite(b).all()):
                    ok = False
                    continue
                d = float(np.sqrt(((a - b) ** 2).sum(axis=1)).max()) if len(a) else 0.0
                clip_worst = max(clip_worst, d)
                comparisons += len(a)
        rec["max_vertex_error_m"] = clip_worst
        rec["passed"] = ok and clip_worst <= tolerance
        if not rec["passed"]:
            problems.append("%s: max vertex error %.3g m exceeds %.3g m or non-finite/shape mismatch"
                            % (name, clip_worst, tolerance))
        worst = max(worst, clip_worst)
        per_clip.append(rec)

    return {"tolerance_m": tolerance, "vertex_comparisons": comparisons, "extra_clips_in_b": extra_b,
            "allow_extra_clips_in_b": allow_extra,
            "max_vertex_error_m": worst, "clips_compared": len(per_clip),
            "clips_passed": sum(1 for c in per_clip if c["passed"]), "per_clip": per_clip,
            "problems": problems, "passed": not problems and bool(per_clip)}


def main():
    opts = _args()
    info_a, data_a = _sample_file(opts["a"], opts["samples"])
    info_b, data_b = _sample_file(opts["b"], opts["samples"])
    result = compare(info_a, data_a, info_b, data_b, opts["tolerance"], opts["allow_extra"])
    report = {"schema": SCHEMA, "blender_version": bpy.app.version_string,
              "samples_per_clip": opts["samples"], "a": info_a, "b": info_b, **result,
              "scope": "numerical evaluated-mesh equivalence in Blender; not visual or engine certification"}
    os.makedirs(os.path.dirname(os.path.abspath(opts["out"])), exist_ok=True)
    with open(opts["out"], "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("clips %d/%d passed | comparisons %d | max error %.3g m | tolerance %.3g m | passed %s"
          % (result["clips_passed"], result["clips_compared"], result["vertex_comparisons"],
             result["max_vertex_error_m"], opts["tolerance"], result["passed"]))
    for p in result["problems"][:10]:
        print("  problem:", p)
    if not result["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
