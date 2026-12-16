"""Plain collapse decimation of a one-mesh static GLB to a triangle count: a validation target, never a game build.

blender -b --factory-startup --python acceptance/blender_plain_decimate.py -- IN.glb OUT.glb TRIANGLES

Blender's Decimate (collapse, triangulate) with no gates: no face priority, no shape gate, no joint zones (use
acceptance/blender_region_decimate.py for builds). It interpolates UVs, which is what stretches thin texture
features; V9.10 uses it to make real decimated targets from a delivered build (big3 at 2,400, 1,200 and 600 from its
4,300) and measure acceptance/texture_rebake.py on them, where blender_region_decimate.py refuses (its planner's
floors and gate minimums exceed those budgets). Up to 6 tries adjust the ratio to land within 10 triangles.
"""
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT, TARGET = argv[0], argv[1], int(argv[2])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=SRC)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
assert len(meshes) == 1, [o.name for o in meshes]
ob = meshes[0]
tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
bpy.context.view_layer.objects.active = ob
ratio = TARGET / tris
for _ in range(6):
    mod = ob.modifiers.new("dec", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True
    dg = bpy.context.evaluated_depsgraph_get()
    got = sum(len(p.vertices) - 2 for p in ob.evaluated_get(dg).data.polygons)
    if abs(got - TARGET) <= 10:
        break
    ratio *= TARGET / max(got, 1)
    ob.modifiers.remove(mod)
bpy.ops.object.modifier_apply(modifier=mod.name)
got = sum(len(p.vertices) - 2 for p in ob.data.polygons)
print(f"PLAIN_DECIMATE {tris} -> {got} triangles (ratio {ratio:.4f})")
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=False, export_apply=True,
                          export_image_format="AUTO", export_tangents=False, export_animations=False)
