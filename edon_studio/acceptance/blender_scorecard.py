"""Render the standard scorecard tiles for one character (Blender, Cycles on CPU).

blender -b --factory-startup --python acceptance/blender_scorecard.py -- CHARACTER.glb OUT_DIR [--size 360]
    [--clips Walk_Loop,Dance_Loop,Punch_Cross]

Tiles (Sigma's graphics design, step 8): bind front, bind quarter, bind side, face close-up (front quarter), and
each clip at the middle of its range. Static GLBs get the bind tiles and the face close-up only. Writes the PNG
tiles and OUT_DIR/manifest.json (tile order, labels, missing clips); acceptance/scorecard.py lays them out.
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT = argv[0], argv[1]
SIZE = int(argv[argv.index("--size") + 1]) if "--size" in argv else 360
CLIPS = argv[argv.index("--clips") + 1].split(",") if "--clips" in argv else ["Walk_Loop", "Dance_Loop", "Punch_Cross"]
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=SRC)
s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = 16
s.cycles.use_denoising = False
s.render.resolution_x = s.render.resolution_y = SIZE
world = bpy.data.worlds.new("w")
s.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.82, 0.85, 1)
bpy.ops.object.light_add(type="SUN", location=(2, -3, 4))
bpy.context.active_object.data.energy = 3.0
bpy.ops.object.camera_add()
s.camera = bpy.context.active_object
s.camera.data.lens = 50

arm = next((o for o in s.objects if o.type == "ARMATURE"), None)
shapes = {pb.custom_shape.name for pb in arm.pose.bones if pb.custom_shape} if arm else set()
meshes = [o for o in s.objects if o.type == "MESH" and o.name not in shapes]
for o in s.objects:
    if o.type == "MESH" and o not in meshes:
        o.hide_render = True
if arm is not None:
    if arm.animation_data is None:
        arm.animation_data_create()
    for tr in arm.animation_data.nla_tracks:
        tr.mute = True
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)


def points():
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        m = np.array(ev.matrix_world)
        pts.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
        ev.to_mesh_clear()
    return np.concatenate(pts)


def aim(lo, hi, direction, tight=0.78):
    center = Vector(((lo + hi) / 2).tolist())
    radius = float(np.linalg.norm(hi - lo)) / 2
    cam = s.camera
    cam.location = center + Vector(direction).normalized() * (radius / math.tan(math.radians(18)) * tight)
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()


def render(name):
    s.render.filepath = os.path.join(OUT, name + ".png")
    bpy.ops.render.render(write_still=True)
    return name + ".png"


tiles, missing = [], []
s.frame_set(0)
P = points()
lo, hi = P.min(0), P.max(0)
for name, label, d in (("bind_front", "bind front", (0, -1, 0.1)), ("bind_quarter", "bind quarter", (0.55, -1, 0.25)),
                       ("bind_side", "bind side", (1, 0, 0.1))):
    aim(lo, hi, d)
    tiles.append({"file": render(name), "label": label})
head = P[P[:, 2] >= hi[2] - 0.13 * (hi[2] - lo[2])]                      # top 13% of the height
aim(head.min(0), head.max(0), (0.45, -1, 0.1), tight=0.95)
tiles.append({"file": render("face"), "label": "face close-up"})
for clip in CLIPS:
    act = bpy.data.actions.get(clip) or next((a for a in bpy.data.actions if a.name.startswith(clip + "_")), None)
    if arm is None or act is None:
        missing.append(clip)
        continue
    arm.animation_data.action = act
    a, b = act.frame_range
    t = a + 0.5 * (b - a)
    s.frame_set(int(math.floor(t)), subframe=t - math.floor(t))
    Q = points()
    aim(Q.min(0), Q.max(0), (0.55, -1, 0.25))
    tiles.append({"file": render(clip), "label": f"{clip} (middle)"})
json.dump({"source": SRC, "size": SIZE, "tiles": tiles, "missing_clips": missing,
           "rigged": arm is not None}, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
print("SCORECARD tiles", len(tiles), "missing", missing)
