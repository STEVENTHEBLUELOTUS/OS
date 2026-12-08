"""Headless visual-review contact sheet (Cycles on CPU; EEVEE/Workbench need OpenGL).

blender -b --factory-startup --python acceptance/blender_contact_sheet.py -- OUT.png A.glb [B.glb ...]
    [--clips Walking,Backflip_Jump] [--fractions 0.25,0.5,0.75] [--size 256]

Rows = files, columns = rest pose + each clip at the given fractions of its frame range (an empty
--clips gives the rest pose only). The camera frames the evaluated mesh of each tile from a
front-three-quarter view. Importer helper objects (the bone-display Icosphere) are hidden.
A sheet is evidence for a human reviewer; it is not an automated visual pass.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
out_png, files, clips, size = None, [], ["Walking", "Backflip_Jump"], 256
FRACTIONS = (0.25, 0.5, 0.75)
i = 0
while i < len(argv):
    if argv[i] == "--clips":
        clips = [c for c in argv[i + 1].split(",") if c]; i += 2
    elif argv[i] == "--fractions":
        FRACTIONS = tuple(float(x) for x in argv[i + 1].split(",")); i += 2
    elif argv[i] == "--size":
        size = int(argv[i + 1]); i += 2
    elif out_png is None:
        out_png = argv[i]; i += 1
    else:
        files.append(argv[i]); i += 1


def setup_scene():
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.cycles.samples = 16
    s.cycles.use_denoising = False
    s.render.resolution_x = size
    s.render.resolution_y = size
    s.render.film_transparent = False
    world = bpy.data.worlds.new("w") if not s.world else s.world
    s.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.82, 0.85, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    bpy.ops.object.light_add(type="SUN", location=(2, -3, 4))
    bpy.context.active_object.data.energy = 3.0
    bpy.ops.object.camera_add()
    s.camera = bpy.context.active_object
    s.camera.data.lens = 50
    return s


def character_mesh():
    shapes = set()
    for o in bpy.context.scene.objects:
        if o.type == "ARMATURE":
            for pb in o.pose.bones:
                if pb.custom_shape:
                    shapes.add(pb.custom_shape.name)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in shapes
              and not any(c.name == "glTF_not_exported" for c in o.users_collection)]
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and o not in meshes:
            o.hide_render = True
    return meshes


def frame_camera(scene, meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        m = np.array(ev.matrix_world)
        pts.append(co @ m[:3, :3].T + m[:3, 3])
        ev.to_mesh_clear()
    p = np.concatenate(pts)
    lo, hi = p.min(0), p.max(0)
    center = Vector(((lo + hi) / 2).tolist())
    radius = float(np.linalg.norm(hi - lo)) / 2
    dist = radius / math.tan(math.radians(18)) * 0.78
    direction = Vector((0.55, -1.0, 0.25)).normalized()
    cam = scene.camera
    cam.location = center + direction * dist
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()


def render_tile(scene, path):
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


tiles = []  # (row, col, path, label)
tmp = os.path.splitext(out_png)[0] + "_tiles"
os.makedirs(tmp, exist_ok=True)
for r, f in enumerate(files):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if f.lower().endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=f)
    else:
        bpy.ops.import_scene.gltf(filepath=f)
    scene = setup_scene()
    meshes = character_mesh()
    arm = next((o for o in scene.objects if o.type == "ARMATURE"), None)  # None for static props
    if arm is not None:
        if arm.animation_data is None:
            arm.animation_data_create()
        for tr in arm.animation_data.nla_tracks:
            tr.mute = True
        arm.animation_data.action = None
        for pb in arm.pose.bones:
            pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0); pb.scale = (1, 1, 1)
    scene.frame_set(0)
    frame_camera(scene, meshes)
    c = 0
    path = os.path.join(tmp, f"r{r}_c{c}.png"); render_tile(scene, path); tiles.append((r, c, path)); c += 1
    for clip in clips:
        act = bpy.data.actions.get(clip) or next((a for a in bpy.data.actions if a.name.startswith(clip + "_")), None)
        if act is None and len(bpy.data.actions) == 1:
            act = bpy.data.actions[0]                    # e.g. a Mixamo FBX with its single clip
        if act is None or arm is None:
            print("missing clip", clip, "in", f); c += len(FRACTIONS); continue
        arm.animation_data.action = act
        lo, hi = act.frame_range
        for fr in FRACTIONS:
            t = lo + (hi - lo) * fr
            scene.frame_set(int(math.floor(t)), subframe=t - math.floor(t))
            frame_camera(scene, meshes)
            path = os.path.join(tmp, f"r{r}_c{c}.png"); render_tile(scene, path); tiles.append((r, c, path)); c += 1
cols = 1 + len(clips) * len(FRACTIONS)
sheet = np.ones((len(files) * size, cols * size, 4), dtype=np.float32)
for r, c, path in tiles:
    img = bpy.data.images.load(path)
    px = np.array(img.pixels[:], dtype=np.float32).reshape(size, size, 4)
    y0 = (len(files) - 1 - r) * size  # Blender images are bottom-up
    sheet[y0:y0 + size, c * size:(c + 1) * size] = px
    bpy.data.images.remove(img)
out = bpy.data.images.new("sheet", width=cols * size, height=len(files) * size, alpha=True)
out.pixels = sheet.ravel()
out.filepath_raw = out_png
out.file_format = "PNG"
out.save()
print("SHEET", out_png, "rows", len(files), "cols", cols)
