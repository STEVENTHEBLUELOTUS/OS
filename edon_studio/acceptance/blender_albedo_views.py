"""Render a GLB lit and albedo-only, full body and three close-ups (Cycles, CPU), for a person's visual grade (V9.10).

blender -b --factory-startup --python acceptance/blender_albedo_views.py -- FILE.glb OUT_DIR [--size 640]

A skinned GLB renders at its bind pose (the armature's rest position); framing uses the skinned meshes only (the
glTF importer adds a unit icosphere as the joints' display shape, which would skew the bounds), or every mesh when
nothing is skinned. Views (ortho camera, standing character, Z up in Blender): full_front, full_back, hem_front and
hem_back (33-55% of the height: shorts' hem, shirt's bottom), arm_r_front (45-80% of the height, the third of the
width on -X). Albedo-only replaces each material's surface with an emission of its base-colour input (the same
image node, the same interpolation), so a white wedge still there comes from the texture and the UVs, not from
lighting or normals. Writes NAME_lit.png and NAME_albedo.png for each view. Used for big3's white wedges and the
re-bake evidence in docs/evidence/v910_council_pack.
"""
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT = argv[0], argv[1]
SIZE = int(argv[argv.index("--size") + 1]) if "--size" in argv else 640
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=SRC)
s = bpy.context.scene
for ob in s.objects:
    if ob.type == "ARMATURE":
        ob.data.pose_position = "REST"
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = 16
s.cycles.use_denoising = False
s.render.resolution_x = s.render.resolution_y = SIZE
s.view_settings.view_transform = "Standard"
world = bpy.data.worlds.new("w")
s.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.82, 0.85, 1)
bpy.ops.object.light_add(type="SUN", location=(2, -3, 4))
sun = bpy.context.active_object
sun.data.energy = 3.0
sun.rotation_euler = (0.9, 0.0, 0.6)
bpy.ops.object.camera_add()
cam = bpy.context.active_object
s.camera = cam
cam.data.type = "ORTHO"

mesh = [o for o in s.objects if o.type == "MESH" and any(md.type == "ARMATURE" for md in o.modifiers)] \
    or [o for o in s.objects if o.type == "MESH"]
dg = bpy.context.evaluated_depsgraph_get()
pts = []
for o in mesh:
    ev = o.evaluated_get(dg)
    m = ev.to_mesh()
    pts += [ev.matrix_world @ v.co for v in m.vertices]
    ev.to_mesh_clear()
import numpy as np
A = np.array([tuple(p) for p in pts])
lo = Vector(A.min(0).tolist())
hi = Vector(A.max(0).tolist())
H = hi.z - lo.z
print("BOUNDS", tuple(round(x, 3) for x in A.min(0)), tuple(round(x, 3) for x in A.max(0)), tuple(lo), tuple(hi))


def frame(zlo, zhi, front=True, xlo=None, xhi=None):
    sel = (A[:, 2] >= zlo) & (A[:, 2] <= zhi)
    if xlo is not None:
        sel &= (A[:, 0] >= xlo) & (A[:, 0] <= xhi)
    x0, x1 = np.percentile(A[sel, 0], [0.5, 99.5])
    cx, cz = (x0 + x1) / 2, (zlo + zhi) / 2
    span = max(x1 - x0, zhi - zlo) * 1.08
    cam.data.ortho_scale = span
    d = -4 if front else 4
    cam.location = (cx, d, cz)
    cam.rotation_euler = (1.5708, 0, 0 if front else 3.14159)


VIEWS = {
    "full_front": (lo.z, hi.z, True, None, None),
    "full_back": (lo.z, hi.z, False, None, None),
    "hem_front": (lo.z + 0.33 * H, lo.z + 0.55 * H, True, None, None),
    "hem_back": (lo.z + 0.33 * H, lo.z + 0.55 * H, False, None, None),
    "arm_r_front": (lo.z + 0.45 * H, lo.z + 0.80 * H, True, lo.x, lo.x + 0.33 * (hi.x - lo.x)),
}


def render(tag):
    for name, (z0, z1, fr, x0, x1) in VIEWS.items():
        frame(z0, z1, fr, x0, x1)
        s.render.filepath = os.path.join(OUT, f"{name}_{tag}.png")
        bpy.ops.render.render(write_still=True)


render("lit")
for mat in bpy.data.materials:
    if not mat.use_nodes:
        continue
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf and bsdf.inputs["Base Color"].links else None
    em = nt.nodes.new("ShaderNodeEmission")
    if src is not None:
        nt.links.new(src, em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
world.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.5, 0.5, 1)
render("albedo")
print("RENDERED", OUT)
