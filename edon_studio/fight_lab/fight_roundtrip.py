"""Round-trip check: re-import an exported fight GLB and compare the clip to the authored poses.

blender -b --factory-startup --python-exit-code 1 --python fight_lab/fight_roundtrip.py -- \
    EXPORTED.glb CLIP_NAME VERTS.npz OUT.json [--tolerance 1e-4] [--fps 30]

VERTS.npz (from fight_author.py) holds the authored, fighter-local deformed vertices at check frames.
The exported clip is played in a fresh scene at --fps (default 30, the clip's own rate) and the same frames are compared vertex by
vertex. Exit 1 if any frame differs by more than the tolerance (metres).
"""
import json
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
glb, clip, verts_path, out = argv[:4]
tol = float(argv[argv.index("--tolerance") + 1]) if "--tolerance" in argv else 1e-4
fps = int(argv[argv.index("--fps") + 1]) if "--fps" in argv else 30

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = fps
bpy.ops.import_scene.gltf(filepath=glb)
arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
shapes = {pb.custom_shape.name for pb in arm.pose.bones if pb.custom_shape}
meshes = sorted([o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in shapes
                 and not any(c.name == "glTF_not_exported" for c in o.users_collection)], key=lambda o: o.name)
ad = arm.animation_data or arm.animation_data_create()
for tr in ad.nla_tracks:
    tr.mute = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fight_export import pick_action  # noqa: E402
act = bpy.data.actions[pick_action([a.name for a in bpy.data.actions], clip, arm.name)]
for pb in arm.pose.bones:          # glTF: joints the clip does not animate sit at rest
    pb.location = (0, 0, 0); pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)
ad.action = act
ref = np.load(verts_path, allow_pickle=False)
names = [str(n) for n in ref["mesh_names"]]
report = {"glb": glb, "clip": act.name, "frame_range": list(act.frame_range), "tolerance_m": tol,
          "mesh_names_match": names == [m.name for m in meshes], "frames": {}}
worst = 0.0
for key in ref.files:
    if not key.startswith("frame_"):
        continue
    fr = int(key.split("_")[1])
    bpy.context.scene.frame_set(fr)
    dg = bpy.context.evaluated_depsgraph_get()
    vs = []
    for m in meshes:
        ev = m.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        mw = np.array(ev.matrix_world)
        vs.append(co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
        ev.to_mesh_clear()
    v = np.concatenate(vs)
    a = ref[key]
    err = float(np.linalg.norm(v - a, axis=1).max()) if v.shape == a.shape else float("inf")
    report["frames"][fr] = err
    worst = max(worst, err)
report["max_vertex_error_m"] = worst
report["passed"] = bool(report["mesh_names_match"] and worst <= tol)
with open(out, "w") as fh:
    json.dump(report, fh, indent=1)
print("ROUNDTRIP", act.name, "max error %.3g m" % worst, "passed", report["passed"])
if not report["passed"]:
    sys.exit(1)
