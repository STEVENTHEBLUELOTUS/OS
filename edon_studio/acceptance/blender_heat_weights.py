"""Bone-heat skin weights for a fitted rig, computed on a watertight voxel proxy (V9.2.11).

blender -b --factory-startup --python acceptance/blender_heat_weights.py -- RIGGED.glb OUT.npz [--voxel 0.01]

The fitted rig (edon_fit_rig.py) supplies the skeleton. Clothing layers (open shirts over tees, sleeve
and trouser hems, shoe collars) make nearest-surface weights jump between neighbouring vertices, so
weights are solved on a voxel-remeshed copy of the character (one closed surface, no layers) with
Blender's bone-heat method, then copied to every original vertex with "nearest face interpolated".
The character mesh itself is not changed: only the weights are written out, keyed by vertex position
(glTF axes), for edon_fit_rig.py to put into the GLB.
"""
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
voxel = float(argv[argv.index("--voxel") + 1]) if "--voxel" in argv else 0.01

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent == arm)
arm.animation_data_clear()
arm.data.pose_position = "REST"
for o in list(bpy.context.scene.objects):
    if o.type == "MESH" and o is not mesh:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.context.view_layer.update()

# proxy: a copy without skinning, voxel-remeshed into one closed surface
proxy = mesh.copy()
proxy.data = mesh.data.copy()
bpy.context.scene.collection.objects.link(proxy)
proxy.parent = None
proxy.matrix_world = mesh.matrix_world.copy()
for m in list(proxy.modifiers):
    proxy.modifiers.remove(m)
proxy.vertex_groups.clear()
rm = proxy.modifiers.new("remesh", "REMESH")
rm.mode = "VOXEL"
rm.voxel_size = voxel
rm.use_smooth_shade = True
bpy.ops.object.select_all(action="DESELECT")
proxy.select_set(True)
bpy.context.view_layer.objects.active = proxy
bpy.ops.object.modifier_apply(modifier=rm.name)
print("HEAT proxy vertices", len(proxy.data.vertices))

bpy.ops.object.select_all(action="DESELECT")
proxy.select_set(True)
arm.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
empty = [vg.name for vg in proxy.vertex_groups
         if not any(vg.index == g.group for v in proxy.data.vertices for g in v.groups if g.weight > 0)]
print("HEAT groups", len(proxy.vertex_groups), "empty", len(empty))

# copy to the original mesh: nearest face interpolated
for m in list(mesh.modifiers):
    if m.type == "ARMATURE":
        mesh.modifiers.remove(m)
mesh.vertex_groups.clear()
dt = mesh.modifiers.new("dt", "DATA_TRANSFER")
dt.object = proxy
dt.use_vert_data = True
dt.data_types_verts = {"VGROUP_WEIGHTS"}
dt.vert_mapping = "POLYINTERP_NEAREST"
dt.layers_vgroup_select_src = "ALL"
dt.layers_vgroup_select_dst = "NAME"
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
bpy.context.view_layer.objects.active = mesh
bpy.ops.object.datalayout_transfer(modifier=dt.name)
bpy.ops.object.modifier_apply(modifier=dt.name)

names = [b.name for b in arm.data.bones]
col = {vg.index: names.index(vg.name) for vg in mesh.vertex_groups if vg.name in names}
n = len(mesh.data.vertices)
W = np.zeros((n, len(names)), np.float32)
for v in mesh.data.vertices:
    for g in v.groups:
        if g.group in col:
            W[v.index, col[g.group]] = g.weight
co = np.array([mesh.matrix_world @ v.co for v in mesh.data.vertices], np.float64)
gltf = np.stack([co[:, 0], co[:, 2], -co[:, 1]], 1)   # Blender Z-up -> glTF Y-up
np.savez_compressed(out, positions=gltf, weights=W, names=np.array(names), empty=np.array(empty))
print("HEAT wrote", out, "vertices", n, "unweighted", int((W.sum(1) <= 0).sum()))
