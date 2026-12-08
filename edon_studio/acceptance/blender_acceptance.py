"""Headless Blender acceptance for Edon characters.

Run (from edon_studio/):
    blender -b --factory-startup --python acceptance/blender_acceptance.py -- \
        --inputs A.glb B.glb --out build/acceptance/blender.json [--samples 9]

For each input file it records: file SHA-256 and size, import success or error,
evaluated triangle and vertex counts, armature bone counts (joints), action count,
and for every action it samples evenly spaced frames, evaluates the dependency graph
and checks the evaluated vertices for NaN and maximum displacement from the first sample.

Exit code 0 only if every input imported and every sampled frame evaluated cleanly.
Nothing here certifies visual quality; it is numerical evidence for a native run.
"""

import hashlib
import json
import math
import os
import sys

import bpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acceptance_policy import blender_record_passed

SCHEMA = "edon.acceptance.blender.1"


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"inputs": [], "out": "blender_acceptance.json", "samples": 9}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--inputs":
            i += 1
            while i < len(argv) and not argv[i].startswith("--"):
                opts["inputs"].append(argv[i])
                i += 1
            continue
        if a == "--out":
            opts["out"] = argv[i + 1]
            i += 2
            continue
        if a == "--samples":
            opts["samples"] = max(2, int(argv[i + 1]))
            i += 2
            continue
        raise SystemExit("unknown argument: " + a)
    if not opts["inputs"]:
        raise SystemExit("no --inputs given")
    return opts


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise ValueError("Blender importer not used for " + ext)


HELPER_COLLECTION = "glTF_not_exported"


def _helper_objects():
    """Mesh objects the importer adds that are not character geometry.

    Blender's glTF importer creates an 'Icosphere' (42 vertices, 80 triangles) in the
    'glTF_not_exported' collection and uses it as every bone's display shape."""
    shapes = set()
    for o in bpy.context.scene.objects:
        if o.type == "ARMATURE" and o.pose:
            for pb in o.pose.bones:
                if pb.custom_shape is not None:
                    shapes.add(pb.custom_shape.name)
    out = []
    for o in bpy.context.scene.objects:
        if o.type != "MESH":
            continue
        reasons = []
        if any(c.name == HELPER_COLLECTION for c in o.users_collection):
            reasons.append("in " + HELPER_COLLECTION)
        if o.name in shapes:
            reasons.append("bone custom shape")
        if reasons:
            out.append((o, reasons))
    return out


def _mesh_objects():
    helpers = {o.name for o, _ in _helper_objects()}
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in helpers]


def _evaluated_stats(depsgraph):
    tris = 0
    verts = 0
    for obj in _mesh_objects():
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            verts += len(me.vertices)
            for poly in me.polygons:
                tris += max(len(poly.vertices) - 2, 0)
        finally:
            ev.to_mesh_clear()
    return tris, verts


def _evaluated_positions(depsgraph):
    pts = []
    for obj in _mesh_objects():
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            mat = ev.matrix_world
            for v in me.vertices:
                w = mat @ v.co
                pts.append((w.x, w.y, w.z))
        finally:
            ev.to_mesh_clear()
    return pts


def _play_actions(armatures, samples, errors):
    results = []
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    arm = armatures[0] if armatures else None
    for action in bpy.data.actions:
        rec = {"name": action.name, "frame_start": None, "frame_end": None,
               "frames_sampled": 0, "nan_vertices": 0, "max_displacement_m": 0.0, "error": None}
        try:
            if arm is None:
                raise RuntimeError("no armature to play this action on")
            lo, hi = action.frame_range
            rec["frame_start"], rec["frame_end"] = float(lo), float(hi)
            if arm.animation_data is None:
                arm.animation_data_create()
            arm.animation_data.action = action
            for track in arm.animation_data.nla_tracks:
                track.is_solo = False
                track.mute = True
            first = None
            for k in range(samples):
                f = lo + (hi - lo) * k / (samples - 1) if samples > 1 else lo
                scene.frame_set(math.floor(f), subframe=f-math.floor(f))
                depsgraph.update()
                pts = _evaluated_positions(depsgraph)
                rec["frames_sampled"] += 1
                bad = sum(1 for p in pts for c in p if not math.isfinite(c))
                rec["nan_vertices"] += bad
                if not pts:
                    raise RuntimeError("no evaluated mesh vertices")
                if first is None:
                    first = pts
                    continue
                if len(first) != len(pts) or not pts:
                    raise RuntimeError("evaluated vertex count changed or is empty")
                n = len(first)
                worst = 0.0
                for i in range(n):
                    a, b = first[i], pts[i]
                    d = math.dist(a, b) if all(math.isfinite(c) for c in a + b) else 0.0
                    if d > worst:
                        worst = d
                rec["max_displacement_m"] = max(rec["max_displacement_m"], worst)
        except Exception as exc:  # record and continue with the next clip
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
            errors.append("action %s: %s" % (action.name, rec["error"]))
        results.append(rec)
    return results


def _check_file(path, samples):
    rec = {"path": path, "bytes": os.path.getsize(path), "sha256": _sha256(path),
           "imported": False, "error": None, "triangles": None, "vertices": None,
           "joints": None, "armatures": 0, "actions": [], "errors": []}
    try:
        _reset()
        _import(path)
        rec["imported"] = True
    except Exception as exc:
        rec["error"] = "import failed: %s: %s" % (type(exc).__name__, exc)
        rec["errors"].append(rec["error"])
        return rec

    depsgraph = bpy.context.evaluated_depsgraph_get()
    rec["triangles"], rec["vertices"] = _evaluated_stats(depsgraph)
    armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    rec["armatures"] = len(armatures)
    rec["mesh_inventory"] = [{"name": o.name, "vertices": len(o.data.vertices),
                              "triangles": sum(max(len(poly.vertices)-2, 0) for poly in o.data.polygons),
                              "bound_armature": o.find_armature().name if o.find_armature() else None}
                             for o in _mesh_objects()]
    rec["importer_helper_objects"] = [
        {"name": o.name, "vertices": len(o.data.vertices),
         "triangles": sum(max(len(poly.vertices)-2, 0) for poly in o.data.polygons),
         "excluded_because": reasons}
        for o, reasons in _helper_objects()]
    rec["joints"] = max((len(a.data.bones) for a in armatures), default=0)
    rec["actions"] = _play_actions(armatures, samples, rec["errors"])
    return rec


def main():
    opts = _args()
    report = {"schema": SCHEMA, "blender_version": bpy.app.version_string,
              "samples_per_clip": opts["samples"], "files": []}
    all_ok = True
    for path in opts["inputs"]:
        rec = _check_file(path, opts["samples"])
        if not blender_record_passed(rec, opts["samples"]):
            all_ok = False
        report["files"].append(rec)
        print("%s imported=%s tris=%s joints=%s actions=%d errors=%d" % (
            os.path.basename(path), rec["imported"], rec["triangles"], rec["joints"],
            len(rec["actions"]), len(rec["errors"]) + (1 if rec["error"] else 0)))
    report["all_passed"] = all_ok
    os.makedirs(os.path.dirname(os.path.abspath(opts["out"])), exist_ok=True)
    with open(opts["out"], "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("wrote", opts["out"], "all_passed", all_ok)
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
