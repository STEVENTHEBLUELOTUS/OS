"""Import one FBX/OBJ/GLB and export it as a single-mesh static GLB (V9.2.11).

blender -b --factory-startup --python acceptance/blender_to_static_glb.py -- OUT.glb SOURCE [--report R.json]
    [--recalc-normals]   (make face winding consistent, e.g. for 3MF print meshes)

Nothing is decimated: every triangle of the source is kept (Mesh.validate() may only remove
invalid or degenerate faces; the report states the count before and after). Parents are cleared with their
transforms kept, every mesh is joined into one object, armatures/empties/cameras/lights are
removed, shape keys are dropped, and the result is exported Y-up, with MikkTSpace tangents only
when the material has a normal map (Khronos warns about missing tangents with one, unused without).
The report lists the triangle count Blender saw, the material count (more than one material
means more than one glTF primitive, which the full-resolution rig refuses) and the bounds.
"""
import json
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
out, src = argv[0], argv[1]
report_path = argv[argv.index("--report") + 1] if "--report" in argv else None
recalc_normals = "--recalc-normals" in argv   # for untextured print meshes (3MF) with mixed winding

bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath=src)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=src)
elif ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=src)
else:
    raise SystemExit(f"unsupported source type {ext}")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("no mesh objects in source")
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
for o in list(bpy.context.scene.objects):
    if o.type != "MESH":
        bpy.data.objects.remove(o, do_unlink=True)
for o in meshes:
    for m in list(o.modifiers):
        o.modifiers.remove(m)
    if o.data.shape_keys:
        o.shape_key_clear()
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
ob = bpy.context.view_layer.objects.active
ob.name = "Character"
me = ob.data
if recalc_normals:
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
# Count triangles from polygon sizes. Do NOT call me.calc_loop_triangles() here: in Blender 4.0.2 it
# makes the glTF exporter drop some meshes with custom normals ("Array length mismatch").
tris_before = sum(p.loop_total - 2 for p in me.polygons)
used = sorted({p.material_index for p in me.polygons})
xs = [v.co.x for v in me.vertices]; ys = [v.co.y for v in me.vertices]; zs = [v.co.z for v in me.vertices]


# tangents only matter with a normal map (Khronos warns UNUSED_MESH_TANGENT otherwise)
has_normal_map = any(n.type == "NORMAL_MAP" and n.inputs["Color"].is_linked
                     for m in me.materials if m and m.node_tree for n in m.node_tree.nodes)


def export():
    bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=False, export_yup=True,
                              export_apply=True, export_animations=False, export_skins=False,
                              export_morph=False, export_tangents=has_normal_map, export_cameras=False,
                              export_lights=False, export_extras=False)


export()
repaired, normals_cleared = False, False
if os.path.getsize(out) < 1024:
    # Last resort only (it can delete faces): Blender's mesh validation, then export again.
    repaired = bool(me.validate(verbose=False, clean_customdata=False))
    export()
if os.path.getsize(out) < 1024 and me.has_custom_normals:
    # Some Meshy OBJs carry a custom-normal layer one face short; the exporter then drops the mesh.
    # Clear it (Blender recomputes smooth normals from the geometry) and export again.
    bpy.context.view_layer.objects.active = ob
    bpy.ops.mesh.customdata_custom_splitnormals_clear()
    for poly in me.polygons:
        poly.use_smooth = True
    normals_cleared = True
    export()
if os.path.getsize(out) < 1024:
    raise SystemExit("export produced no mesh data")
tris = sum(p.loop_total - 2 for p in me.polygons)
rep = {"source": os.path.basename(src), "objects_joined": len(meshes), "triangles_blender": tris,
       "triangles_before_validate": tris_before, "mesh_validate_repaired": repaired,
       "custom_normals_cleared": normals_cleared, "tangents_exported": has_normal_map,
       "materials_used": len(used), "material_slots": len(ob.material_slots),
       "bounds_blender_zup": [[min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]],
       "out_bytes": os.path.getsize(out)}
print("STATIC_GLB", json.dumps(rep))
if report_path:
    with open(report_path, "w") as f:
        json.dump(rep, f, indent=2)
