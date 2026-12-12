"""Fix #11 dense-source decimation, Blender stage (Sigma's design, FIX11_DESIGN_FOR_EZRA.md; planner: edon_region_alloc).

blender -b --factory-startup --python acceptance/blender_region_decimate.py -- STATIC.glb OUT.glb REPORT.json
    [--budget 4300] [--body-floor-tris N] [--no-density-normalize] [--no-pre-weld] [--island-protect-max 64]

1. Raw region counts are recorded first (face core / hair / body, in the 1.75 m planner frame).
   Then vertices closer than a millionth of the height are welded (V9.4): some generated sources keep copies of a
   vertex a micron apart, invisible cracks that Blender's collapse treats as open boundaries it will not reduce
   (the SEIS model: 62,394 boundary edges, all closed by this weld; without it the body stalled at 25,084 triangles).
2. Density normalization: above 12 x budget, one uniform collapse to 12 x budget (fail-soft).
3. Regions and islands are tagged on the normalized mesh; the planner decides each region's triangle goal
   (face priority, body floor 35% of the budget, waterfill, or an honest INFEASIBLE; when the face core alone
   exceeds the budget and the flat plan is INFEASIBLE, the flagged dense face rule plans it, Steven 2026-12-12).
   acceptance/decimate_fit.py raises a failing character's budget until every gate passes.
4. Each region is collapsed on its own with its seam vertices locked (SEAM_LOCK weight 0), and islands of at most
   64 triangles locked whole (V9.4): hair and body take the largest ratio in [0.002, 1] whose triangle count fits
   the goal, the face the smallest whose count reaches it (24 bisection steps). A region that cannot reach its goal
   reports its measured floor; the planner re-plans around it (at most 5 attempts) or the build fails honestly.
5. The regions are joined and their seams welded (0.0001).
6. Shape gate (V9.4 addition, edon_region_alloc.limb_gap_check): the front silhouette of the welded source and of
   the result, in the source's frame. If gaps between legs or between arm and torso closed, or parts vanished,
   the body takes triangles from the face (never below the face gate) and the regions are collapsed again: the
   largest body first, then a bisection toward the smallest body that passes (at most 4 tries).
7. The gates: every island survives, the face gate (flat 30%, or the flagged dense-regime rule when the face core
   alone exceeds the budget), the shape gate and the hard budget. Any failure exits 3; the instruments (vertex
   group, attributes) never ship. Tangents are exported when a material uses a normal map.
There is no older graded decimator in this suite, so this is the decimator (Sigma's "force" mode).
"""
import json
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_region_alloc as ra  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT, REPORT = argv[0], argv[1], argv[2]
BUDGET = int(argv[argv.index("--budget") + 1]) if "--budget" in argv else 4300
BODY_FLOOR = int(argv[argv.index("--body-floor-tris") + 1]) if "--body-floor-tris" in argv else None
NORMALIZE = "--no-density-normalize" not in argv
PRE_WELD = "--no-pre-weld" not in argv
PRE_WELD_FRACTION = 1e-6          # of the character's height
ISLAND_PROTECT_MAX = int(argv[argv.index("--island-protect-max") + 1]) if "--island-protect-max" in argv else 64
# islands this small (studs, buttons, eyes) are locked whole; 0 turns the protection off
DENSITY_MULTIPLE = 12
MAX_ATTEMPTS = 5


class AllocatorFloorError(Exception):
    def __init__(self, region, goal, floor, raw):
        super().__init__(f"{region}: goal {goal} below the measured floor {floor} (raw {raw})")
        self.region, self.goal, self.floor, self.raw = region, goal, floor, raw


def tri_count(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    n = sum(len(p.vertices) - 2 for p in me.polygons)
    ev.to_mesh_clear()
    return n


def apply_modifiers(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    old = obj.data
    obj.modifiers.clear()
    obj.data = new
    bpy.data.meshes.remove(old)


def arrays(obj):
    me = obj.data
    V = np.array([obj.matrix_world @ v.co for v in me.vertices], np.float64)
    F = np.array([p.vertices[:] for p in me.polygons], np.int64)
    return V, F


def islands(F, n):
    parent = np.arange(n)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b, c in F:
        for u, v in ((a, b), (b, c)):
            ru, rv = find(u), find(v)
            if ru != rv:
                parent[ru] = rv
    roots = np.array([find(int(f[0])) for f in F])
    _, ids = np.unique(roots, return_inverse=True)
    return ids


def set_face_attr(obj, name, values):
    me = obj.data
    attr = me.attributes.get(name) or me.attributes.new(name, "INT", "FACE")
    attr.data.foreach_set("value", np.asarray(values, np.int32))


def face_attr(obj, name):
    a = obj.data.attributes[name]
    out = np.zeros(len(a.data), np.int32)
    a.data.foreach_get("value", out)
    return out


def decimate_regions(src, goals, seam):
    """One object per region, seam vertices locked; returns the joined, welded object."""
    parts = []
    for rid, rname in enumerate(ra.REGIONS):
        reg = face_attr(src, "edon_region_id")
        if not (reg == rid).any():
            continue
        obj = src.copy()
        obj.data = src.data.copy()
        bpy.context.scene.collection.objects.link(obj)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        layer = bm.faces.layers.int.get("edon_region_id")
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f[layer] != rid], context="FACES")
        seam_layer = bm.verts.layers.int.get("edon_seam")
        locked = [v.index for v in bm.verts if v[seam_layer]]
        free = [v.index for v in bm.verts if not v[seam_layer]]
        bm.to_mesh(obj.data)
        bm.free()
        obj.vertex_groups.clear()
        vg = obj.vertex_groups.new(name="SEAM_LOCK")
        if free:
            vg.add(free, 1.0, "REPLACE")
        if locked:
            vg.add(locked, 0.0, "REPLACE")
        raw, goal = tri_count(obj), int(goals[rname])
        rep = {"raw": raw, "goal": goal, "ratio": 1.0, "seam_vertices_locked": len(locked)}
        if raw > goal:
            mod = obj.modifiers.new("edon_collapse", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.vertex_group = "SEAM_LOCK"
            mod.vertex_group_factor = 1.0
            mod.invert_vertex_group = False
            mod.use_collapse_triangulate = True
            mod.ratio = 0.002
            floor = tri_count(obj)
            if floor > goal:
                for o in parts + [obj]:
                    bpy.data.objects.remove(o, do_unlink=True)
                raise AllocatorFloorError(rname, goal, floor, raw)
            def count_at(r):
                mod.ratio = r
                return tri_count(obj)
            best = ra.search_ratio(count_at, goal, at_least=(rname == "face_core"))   # the face never lands under
            mod.ratio = best
            rep["ratio"] = best
            apply_modifiers(obj)
        set_face_attr(obj, "edon_region_id", np.full(len(obj.data.polygons), rid))
        rep["achieved"] = tri_count(obj)
        parts.append(obj)
        decimate_regions.report[rname] = rep
    bpy.ops.object.select_all(action="DESELECT")
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    bm = bmesh.new()
    bm.from_mesh(joined.data)
    sl = bm.verts.layers.int.get("edon_seam")
    bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v[sl] == 2], dist=0.0001)   # weld the region seams only
    bm.to_mesh(joined.data)
    bm.free()
    return joined


decimate_regions.report = {}
ISLAND_SIZES = None


def _drop(obj):
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if me.users == 0:
        bpy.data.meshes.remove(me)


def shape_replan(src, seam, final, plan, floors, attempts, shape_of, counts, rep):
    """V9.4 shape gate (edon_region_alloc.limb_gap_check). When the first result fails it, the body takes triangles
    from the face (never below the face gate plus the decimator tolerance): the largest body first, then a
    bisection toward the smallest body that passes. If even the largest body fails, the first result is kept and
    the shape gate fails it; nothing is lowered."""
    shape = shape_of(final)
    body0 = plan["decimator_goals"]["body"]
    tries = [{"body_goal": body0, "achieved": dict((r, v.get("achieved")) for r, v in decimate_regions.report.items()),
              **{k: shape[k] for k in ("closed_m", "lost_m", "closed_span_m", "lost_span_m", "passed")}}]
    if not shape["passed"]:
        b_fail, b_pass, best = body0, None, None
        b_try = ra.max_shape_body(counts, BUDGET, floors)
        for _ in range(ra.SHAPE_REPLAN_STEPS):
            if b_try is None or b_try <= b_fail:
                break
            p2 = ra.body_allocation(counts, BUDGET, b_try, floors)
            if p2 is None:
                break
            decimate_regions.report = {}
            try:
                obj = decimate_regions(src, p2["decimator_goals"], seam)
            except AllocatorFloorError as e:
                floors[e.region] = e.floor
                tries.append({"body_goal": p2["decimator_goals"]["body"], "floor_error": str(e)})
                b_try = min(b_try, ra.max_shape_body(counts, BUDGET, floors))
                continue
            s2 = shape_of(obj)
            attempts.append({"attempt": len(attempts) + 1, "shape_replan": True, "goals": p2["decimator_goals"],
                             "regions": decimate_regions.report})
            tries.append({"body_goal": p2["decimator_goals"]["body"],
                          "achieved": dict((r, v.get("achieved")) for r, v in decimate_regions.report.items()),
                          **{k: s2[k] for k in ("closed_m", "lost_m", "closed_span_m", "lost_span_m", "passed")}})
            if s2["passed"]:
                if best:
                    _drop(best[0])
                best, b_pass = (obj, p2, s2), b_try
            else:
                _drop(obj)
                b_fail = b_try
            if best is None:
                break                         # the largest body the face gate allows still fails
            if b_pass - b_fail <= max(20, BUDGET // 100):
                break
            b_try = (b_fail + b_pass) // 2
        if best:
            _drop(final)
            final, plan, shape = best
    rep["shape"] = {"check": shape, "tries": tries,
                    "rule": "front view of the welded source vs the result in the source's planner frame; gaps >= "
                            f"{ra.SHAPE_GAP_MIN} m may close over <= {ra.SHAPE_CLOSED_MAX} m of body height, parts >= "
                            f"{ra.SHAPE_PART_MIN} m may vanish over <= {ra.SHAPE_LOST_MAX} m (V9.4 gate addition)"}
    return final, plan


def main():
    t0 = time.time()
    rep = {"source": SRC, "budget": BUDGET, "mode": "force (this suite has no graded decimator)",
           "density_multiple": DENSITY_MULTIPLE}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=SRC, merge_vertices=True)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if len(meshes) != 1:
        raise SystemExit(f"expected one mesh object, found {len(meshes)}")
    src = meshes[0]
    bpy.ops.object.select_all(action="DESELECT")
    src.select_set(True)
    bpy.context.view_layer.objects.active = src
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    V, F = arrays(src)
    tri = sum(len(p.vertices) - 2 for p in src.data.polygons)
    if tri != len(F):
        bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.quads_convert_to_tris(); bpy.ops.object.mode_set(mode="OBJECT")
        V, F = arrays(src)
    _, raw_counts = ra.classify_regions(ra.normalize_zup_positions(V), F)
    rep["raw_counts"] = raw_counts
    rep["raw_triangles"] = int(len(F))
    if PRE_WELD:
        H = float(np.ptp(V[:, 2]))
        bm = bmesh.new()
        bm.from_mesh(src.data)
        b0, v0, f0 = sum(1 for e in bm.edges if e.is_boundary), len(bm.verts), len(bm.faces)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=PRE_WELD_FRACTION * H)
        b1 = sum(1 for e in bm.edges if e.is_boundary)
        rep["pre_weld"] = {"applied": True, "tolerance_m": PRE_WELD_FRACTION * H, "merged_vertices": v0 - len(bm.verts),
                           "faces_removed": f0 - len(bm.faces), "boundary_edges_before": b0, "boundary_edges_after": b1}
        bm.to_mesh(src.data)
        bm.free()
        V, F = arrays(src)
    else:
        rep["pre_weld"] = {"applied": False}
    frame = ra.planner_frame(V)                    # the result is compared in the SOURCE's frame, never its own
    src_mask = ra.front_silhouette(ra.to_planner_frame(V, frame), F)

    def shape_of(obj):
        Vr, Fr = arrays(obj)
        return ra.limb_gap_check(src_mask, ra.front_silhouette(ra.to_planner_frame(Vr, frame), Fr))
    norm = {"applied": False, "input": int(len(F)), "target": DENSITY_MULTIPLE * BUDGET, "method": "uniform COLLAPSE"}
    if NORMALIZE and len(F) > DENSITY_MULTIPLE * BUDGET:
        try:
            mod = src.modifiers.new("edon_density", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = DENSITY_MULTIPLE * BUDGET / len(F)
            mod.use_collapse_triangulate = True
            apply_modifiers(src)
            norm["applied"] = True
        except Exception as exc:          # fail-soft: the mesh is left as it was
            norm["error"] = str(exc)
    V, F = arrays(src)
    norm["output"] = int(len(F))
    rep["density_normalization"] = norm
    ids, counts = ra.classify_regions(ra.normalize_zup_positions(V), F)
    rep["normalized_counts"] = counts
    isl = islands(F, len(V))
    rep["islands_before"] = int(isl.max() + 1) if len(isl) else 0
    global ISLAND_SIZES
    ISLAND_SIZES = np.bincount(isl, minlength=rep["islands_before"])
    set_face_attr(src, "edon_region_id", ids)
    set_face_attr(src, "edon_island", isl)
    seam = set(ra.boundary_vertices(F, ids).tolist())
    biggest = int(np.argmax(ISLAND_SIZES)) if len(ISLAND_SIZES) else -1
    small = [i for i, n in enumerate(ISLAND_SIZES) if n <= ISLAND_PROTECT_MAX and i != biggest]
    small_set = set(small)
    protect = set(np.unique(F[np.isin(isl, list(small_set))]).tolist()) if small else set()
    rep["islands_protected"] = len(small)
    rep["protected_island_triangles"] = int(sum(ISLAND_SIZES[i] for i in small))
    bm = bmesh.new()
    bm.from_mesh(src.data)
    lay = bm.verts.layers.int.new("edon_seam")
    for v in bm.verts:
        v[lay] = 2 if v.index in seam else (1 if v.index in protect else 0)    # 2 = region seam, 1 = small island
    bm.to_mesh(src.data)
    bm.free()
    plan = ra.plan_region_allocation(counts, BUDGET, body_floor_tris=BODY_FLOOR)
    rep["plan"] = plan
    rep["global_ratio_baseline"] = ra.global_ratio_baseline(counts, BUDGET)
    status = plan["status"]
    final = src
    if status == "INFEASIBLE":
        rep["result"] = "INFEASIBLE"
    elif status == "PLANNED":
        floors, attempts = {}, []
        src.hide_set(True)
        for attempt in range(MAX_ATTEMPTS):
            decimate_regions.report = {}
            try:
                final = decimate_regions(src, plan["decimator_goals"], seam)
                attempts.append({"attempt": attempt + 1, "goals": plan["decimator_goals"], "regions": decimate_regions.report})
                break
            except AllocatorFloorError as e:
                floors[e.region] = e.floor
                attempts.append({"attempt": attempt + 1, "goals": plan["decimator_goals"], "floor_error": str(e)})
                plan = ra.replan_with_floors(plan, floors, BUDGET)
                if plan is None:
                    break
        if plan is not None and final is not src:
            final, plan = shape_replan(src, seam, final, plan, floors, attempts, shape_of, counts, rep)
        rep["attempts"] = attempts
        if plan is None or final is src:
            rep["result"] = "FAIL: measured region floors + gate minimums exceed the budget; gates are not lowered"
            status = "FAIL"
        else:
            rep["final_plan"] = plan
    if status in ("PLANNED", "NO_DECIMATION_NEEDED"):
        reg = face_attr(final, "edon_region_id")
        isl_after = set(face_attr(final, "edon_island").tolist())
        achieved = {r: int((reg == i).sum()) for i, r in enumerate(ra.REGIONS)}
        final_tris = tri_count(final)
        face_req = ra.face_core_required_tris(counts["face_core"], budget=BUDGET)
        flat_req = ra.face_core_required_tris(counts["face_core"])
        if "shape" not in rep:                         # no decimation: the source itself
            rep["shape"] = {"check": {"passed": True, "note": "no decimation needed"}, "tries": []}
        gates = {"budget": final_tris <= BUDGET,
                 "islands": len(isl_after) == rep["islands_before"],
                 "face": achieved["face_core"] >= face_req,
                 "shape": bool(rep["shape"]["check"]["passed"])}
        lost = sorted(set(range(rep["islands_before"])) - isl_after)
        rep["islands_lost"] = [{"island": int(i), "faces_before": int(ISLAND_SIZES[i])} for i in lost]
        rep.update({"achieved": achieved, "final_triangles": final_tris, "islands_after": len(isl_after),
                    "face_required": face_req, "face_rule": "dense_regime" if face_req < flat_req else "flat",
                    "face_flat_requirement": flat_req, "face_survival": achieved["face_core"] / max(1, counts["face_core"]),
                    "gates": gates, "result": "PASS" if all(gates.values()) else "FAIL"})
        final.vertex_groups.clear()
        for name in ("edon_region_id", "edon_island", "edon_seam"):
            a = final.data.attributes.get(name)
            if a:
                final.data.attributes.remove(a)
        final.data.use_auto_smooth = True
        final.data.auto_smooth_angle = math.radians(60)
        for p in final.data.polygons:
            p.use_smooth = True
        if final.data.has_custom_normals:
            bpy.ops.object.select_all(action="DESELECT")
            final.select_set(True)
            bpy.context.view_layer.objects.active = final
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
        for o in list(bpy.context.scene.objects):
            if o is not final:
                bpy.data.objects.remove(o, do_unlink=True)
        # tangents whenever a normal map is used (Khronos MESH_PRIMITIVE_GENERATED_TANGENT_SPACE otherwise), as
        # blender_to_static_glb.py does; without one they would be UNUSED_MESH_TANGENT
        has_normal_map = any(n.type == "NORMAL_MAP" and n.inputs["Color"].is_linked
                             for m in final.data.materials if m and m.node_tree for n in m.node_tree.nodes)
        rep["tangents_exported"] = has_normal_map
        if rep["result"] == "PASS":
            bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=False, export_yup=True,
                                      export_apply=True, export_animations=False, export_skins=False,
                                      export_morph=False, export_tangents=has_normal_map, export_cameras=False,
                                      export_lights=False, export_extras=False)
    rep["seconds"] = round(time.time() - t0, 1)
    Path(REPORT).write_text(json.dumps(rep, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    print("REGION_DECIMATE", rep.get("result"), "final", rep.get("final_triangles"), "achieved", rep.get("achieved"))
    sys.exit(0 if rep.get("result") == "PASS" else 3)


main()
