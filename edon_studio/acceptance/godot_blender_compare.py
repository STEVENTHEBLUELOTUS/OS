"""Cross-engine playback check: Blender joint positions vs the Godot playback probe (V9.2.10).

blender -b --factory-startup --python-exit-code 1 --python acceptance/godot_blender_compare.py -- \
    GODOT_PLAYBACK.json OUT.json [--tolerance 0.0001] [--between-keys-tolerance 0.005] [--res-root PROJECT_DIR]

For every file and clip in the Godot report (acceptance/godot/playback.gd), the same GLB is imported in
Blender, the pose is reset to rest, the clip's action is evaluated at the same key times, and every
joint's world position (bone head, converted to glTF Y-up axes) is compared with Godot's. Samples at times
that are keys in every track must agree within --tolerance (metres); samples that some tracks interpolate
are held to --between-keys-tolerance, because glTF asks for slerp (Godot) and Blender's importer
interpolates quaternion components linearly. Exit 1 on any excess or a clip/joint missing in either engine.
"""
import json
import os
import sys

import bpy
from mathutils import Vector

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "fight_lab"))
sys.path.insert(0, _ROOT)
from fight_export import pick_action  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402


def common_key_times(path):
    """{clip: times that are keys in every sampler} (edon_gltf_fix.animation_common_key_times)."""
    return gf.animation_common_key_times(open(path, "rb").read())

argv = sys.argv[sys.argv.index("--") + 1:]
godot_path, out_path = argv[0], argv[1]
tol = float(argv[argv.index("--tolerance") + 1]) if "--tolerance" in argv else 1e-4
tol_between = float(argv[argv.index("--between-keys-tolerance") + 1]) if "--between-keys-tolerance" in argv else 5e-3
res_root = argv[argv.index("--res-root") + 1] if "--res-root" in argv else None


def disk_path(p):
    """Godot editor-import reports name files res://...; map them into the project folder."""
    if p.startswith("res://"):
        if not res_root:
            raise SystemExit("report uses res:// paths: pass --res-root PROJECT_DIR")
        return os.path.join(res_root, p[len("res://"):])
    return p
godot = json.load(open(godot_path))
report = {"schema": "edon.acceptance.godot_blender_compare.1", "godot_report": os.path.basename(godot_path),
          "godot_version": godot.get("godot_version"), "blender_version": bpy.app.version_string,
          "tolerance_m": tol, "between_keys_tolerance_m": tol_between, "files": [], "passed": True,
          "scope": "joint world positions at shared key times; skeleton only, not skinning or visuals"}

for frec in godot["files"]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    bpy.ops.import_scene.gltf(filepath=disk_path(frec["path"]))
    arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    ad = arm.animation_data or arm.animation_data_create()
    for tr in ad.nla_tracks:
        tr.mute = True
    names = [a.name for a in bpy.data.actions]
    shared = common_key_times(disk_path(frec["path"]))
    out = {"path": frec["path"], "clips": {}, "worst_m": 0.0, "worst_between_keys_m": 0.0, "missing": []}
    bones = frec["bones"]
    missing_bones = [b for b in bones if b not in arm.pose.bones]
    if missing_bones:
        out["missing"].append({"bones_not_in_blender": missing_bones[:10]})
    glb_names = list(shared)
    for gclip, crec in frec["clips"].items():
        # Godot's editor import strips a loop suffix ("Walk_Loop" -> "Walk") and sets the clip to loop
        clip = gclip if gclip in shared else next(
            (n for n in glb_names if n.lower() in (gclip.lower() + "_loop", gclip.lower() + "-loop")), gclip)
        try:
            act = bpy.data.actions[pick_action(names, clip, arm.name)]
        except KeyError:
            out["missing"].append(gclip)
            continue
        worst, worst_bone, worst_t, worst_between = 0.0, None, None, 0.0
        for smp in crec["samples"]:
            common = round(float(smp["t"]), 5) in shared.get(clip, set())
            for pb in arm.pose.bones:                      # glTF: joints the clip does not animate sit at rest
                pb.location = (0, 0, 0); pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)
            ad.action = act
            f = smp["t"] * fps
            bpy.context.scene.frame_set(int(f), subframe=f - int(f))
            for bi, b in enumerate(bones):
                if b not in arm.pose.bones:
                    continue
                w = arm.matrix_world @ arm.pose.bones[b].head
                g = Vector((w.x, w.z, -w.y))               # Blender Z-up -> glTF Y-up
                d = (g - Vector(smp["positions"][bi])).length
                if not common:
                    worst_between = max(worst_between, d)
                elif d > worst:
                    worst, worst_bone, worst_t = d, b, smp["t"]
        out["clips"][clip] = {"godot_name": gclip, "worst_m": worst, "bone": worst_bone, "t": worst_t, "worst_between_keys_m": worst_between,
                              "samples": len(crec["samples"]),
                              "common_key_samples": sum(1 for x in crec["samples"]
                                                        if round(float(x["t"]), 5) in shared.get(clip, set()))}
        out["worst_m"] = max(out["worst_m"], worst)
        out["worst_between_keys_m"] = max(out["worst_between_keys_m"], worst_between)
    out["clips_compared"] = len(out["clips"])
    out["passed"] = (not out["missing"] and out["worst_m"] <= tol and out["worst_between_keys_m"] <= tol_between
                     and out["clips_compared"] > 0)
    report["files"].append(out)
    report["passed"] = report["passed"] and out["passed"]
    print("COMPARE", os.path.basename(frec["path"]), out["clips_compared"], "clips, worst at shared keys",
          f"{out['worst_m']:.2e} m, between keys {out['worst_between_keys_m']:.2e} m, missing", out["missing"][:3],
          "passed", out["passed"])

with open(out_path, "w") as fh:
    json.dump(report, fh, indent=1)
sys.exit(0 if report["passed"] else 1)
