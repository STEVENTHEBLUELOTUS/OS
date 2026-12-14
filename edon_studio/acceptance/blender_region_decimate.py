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

V9.6 additions (Ezra, for big3's paddle hands, white seam triangles and coarse knees; FLAGGED, nothing is lowered):
- UV seams (--uv-seams off|guard|lock; off, the V9.5 behaviour, stays the default): a vertex on a UV seam (an edge
  whose two faces disagree on a UV) is a corner of an island border. Measured on the synthetic figures
  (docs/evidence/v96_seams_zones): Blender's collapse keeps every triangle's UVs inside one island (its loop UVs are
  interpolated only between equal UVs), so no triangle spans two islands in any mode; what it does is pull island
  borders inward (an island loses UV area) or, on a jagged hem, cut a chord over a notch (a little gutter). guard gives
  seam vertices the vertex-group weight 0.001 with factor 1000 (every edge that touches a seam costs more than any
  interior edge, so seams are simplified last, in the density pre-collapse too); lock (weight 0) keeps every seam
  vertex and fails honestly when the seams alone exceed the goal (11.75% of the figure's vertices are on seams:
  infeasible at 4,300). At 4,300 the seams outnumber the vertices a 4,300-triangle mesh can have, so guard changes
  little there; neither mode is the default until a real big3 measurement (acceptance/white_tris.py) shows a gain.
- Joint zones (--joint-zones on, the default): edon_joint_zones finds the hands, neck and knees on the source; at
  collapse time the body goal is split (edon_region_alloc.zone_goals: hands 4.9% of the budget each, neck and knees
  2.5%, at most 45% of the body goal); each zone collapses on its own with locked, welded borders and must reach
  its goal (gate "zones"). --joint-zones off gives the V9.5 behaviour.
- Metric uv_stretch: triangles whose UV edge is far longer than their 3D edge allows (more than twice the source's
  99.9th percentile of UV length / 3D length): a triangle stretched across an atlas gap. Reported, not gated.
- Metric uv_cover (edon_uv_cover): the source's islands rasterized at 512 (the shipped texture size, 1 texel of
  bleed); a result triangle with at least 20% of its interior off the islands samples the gutter. Reported;
  --uv-gate N adds the gate "uv_cover" (at most N such triangles; off by default, nothing existing is lowered).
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
import edon_joint_zones as jz  # noqa: E402
import edon_region_alloc as ra  # noqa: E402
import edon_uv_cover as uc  # noqa: E402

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
UV_SEAMS = argv[argv.index("--uv-seams") + 1] if "--uv-seams" in argv else "off"
JOINT_ZONES = (argv[argv.index("--joint-zones") + 1] if "--joint-zones" in argv else "on") == "on"
if UV_SEAMS not in ("guard", "lock", "off"):
    raise SystemExit("--uv-seams must be guard, lock or off")
UV_GATE = int(argv[argv.index("--uv-gate") + 1]) if "--uv-gate" in argv else None
GUARD_WEIGHT = 0.001              # vertex-group weight of a UV seam vertex in guard mode (0 would lock it)
GUARD_FACTOR = 1000.0             # Blender's maximum vertex-group factor: seam edges cost more than any interior edge
UV_STRETCH_FACTOR = 2.0
ZONE_RAW = {}                     # {zone: raw triangles} on the normalized mesh (V9.6)
BODY_RAW = 0                      # body triangles including the zones


def uv_seam_vertices(obj, eps=1e-6):
    """(vertex indices on a UV seam, seam edge count), or (None, 0) without a UV layer. A seam edge has two faces
    that give one of its end vertices different UVs."""
    me = obj.data
    if not me.uv_layers:
        return None, 0
    bm = bmesh.new()
    bm.from_mesh(me)
    uv = bm.loops.layers.uv.active
    seam, edges = set(), 0

    def uv_at(lp, v):
        return lp[uv].uv if lp.vert == v else lp.link_loop_next[uv].uv
    for e in bm.edges:
        ls = e.link_loops
        if len(ls) != 2:
            continue
        va, vb = e.verts
        if (uv_at(ls[0], va) - uv_at(ls[1], va)).length > eps or (uv_at(ls[0], vb) - uv_at(ls[1], vb)).length > eps:
            seam.update((va.index, vb.index))
            edges += 1
    bm.free()
    return seam, edges


def uv_ratio(obj, height):
    """Per triangle: longest UV edge / longest 3D edge (in heights). None without a UV layer."""
    me = obj.data
    if not me.uv_layers:
        return None
    nl = len(me.loops)
    uv = np.zeros(nl * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    lv = np.zeros(nl, np.int64)
    me.loops.foreach_get("vertex_index", lv)
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ls = np.zeros(len(me.polygons), np.int64)
    me.polygons.foreach_get("loop_start", ls)
    tot = np.zeros(len(me.polygons), np.int64)
    me.polygons.foreach_get("loop_total", tot)
    L = ls[tot == 3][:, None] + np.arange(3)[None, :]
    U, P = uv[L], co[lv[L]]
    ul = np.max([np.linalg.norm(U[:, i] - U[:, (i + 1) % 3], axis=1) for i in range(3)], axis=0)
    pl = np.max([np.linalg.norm(P[:, i] - P[:, (i + 1) % 3], axis=1) for i in range(3)], axis=0) / height
    return ul / np.maximum(pl, 1e-9)


def uv_arrays(obj):
    """(per-corner UVs, triangles [n, 3] of corner indices, per-corner positions) of the active UV layer, or None."""
    me = obj.data
    if not me.uv_layers:
        return None
    nl = len(me.loops)
    uv = np.zeros(nl * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    ls = np.zeros(len(me.polygons), np.int64)
    me.polygons.foreach_get("loop_start", ls)
    tot = np.zeros(len(me.polygons), np.int64)
    me.polygons.foreach_get("loop_total", tot)
    lv = np.zeros(nl, np.int64)
    me.loops.foreach_get("vertex_index", lv)
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return uv.reshape(-1, 2), ls[tot == 3][:, None] + np.arange(3)[None, :], co.reshape(-1, 3)[lv]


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
    """One object per region (and, V9.6, per joint zone), seam vertices locked; returns the joined, welded object.

    Zones collapse first, each to its share of the body goal (never under it: a zone that cannot get down to its
    goal keeps its floor); the rest of the body then gets the body goal minus what the zones kept. A body that
    cannot fit raises AllocatorFloorError("body", ...) with the floor of zones and rest together."""
    parts = []
    reg_all = face_attr(src, "edon_region_id")
    zone_g = {}
    if JOINT_ZONES and any(ZONE_RAW.values()):
        zone_g, _rest, note = ra.zone_goals(goals["body"], ZONE_RAW, BODY_RAW, BUDGET)
        decimate_regions.report["zone_split"] = {"body_goal": int(goals["body"]), "zone_goals": zone_g, "note": note}
    order = [(0, "face_core"), (1, "hair")] + [(3 + i, z) for i, z in enumerate(ra.ZONES) if z in zone_g] + [(2, "body")]
    zones_kept = 0
    for rid, rname in order:
        reg = reg_all
        if not (reg == rid).any():
            continue
        if rname in zone_g:
            goal_r = int(zone_g[rname])
        elif rname == "body" and zone_g:
            goal_r = int(goals["body"]) - zones_kept
        else:
            goal_r = int(goals[rname])
        obj = src.copy()
        obj.data = src.data.copy()
        bpy.context.scene.collection.objects.link(obj)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        layer = bm.faces.layers.int.get("edon_region_id")
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f[layer] != rid], context="FACES")
        seam_layer = bm.verts.layers.int.get("edon_seam")
        uv_lock = UV_SEAMS == "lock"
        locked = [v.index for v in bm.verts if v[seam_layer] in (1, 2) or (uv_lock and v[seam_layer] == 3)]
        guarded = [v.index for v in bm.verts if UV_SEAMS == "guard" and v[seam_layer] == 3]
        free = [v.index for v in bm.verts if not v[seam_layer]]
        uv_locked = sum(1 for v in bm.verts if v[seam_layer] == 3) if uv_lock else 0
        bm.to_mesh(obj.data)
        bm.free()
        obj.vertex_groups.clear()
        vg = obj.vertex_groups.new(name="SEAM_LOCK")
        if free:
            vg.add(free, 1.0, "REPLACE")
        if locked:
            vg.add(locked, 0.0, "REPLACE")
        if guarded:
            vg.add(guarded, GUARD_WEIGHT, "REPLACE")
        raw, goal = tri_count(obj), goal_r
        rep = {"raw": raw, "goal": goal, "ratio": 1.0, "seam_vertices_locked": len(locked),
               "uv_seam_vertices_locked": uv_locked, "uv_seam_vertices_guarded": len(guarded)}
        if raw > goal:
            mod = obj.modifiers.new("edon_collapse", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.vertex_group = "SEAM_LOCK"
            mod.vertex_group_factor = GUARD_FACTOR if guarded else 1.0
            mod.invert_vertex_group = False
            mod.use_collapse_triangulate = True
            mod.ratio = 0.002
            floor = tri_count(obj)
            if floor > goal and rname in zone_g:            # a zone keeps its floor; the rest of the body pays
                rep["floor"] = floor
                rep["ratio"] = 0.002
                apply_modifiers(obj)
            elif floor > goal:
                for o in parts + [obj]:
                    bpy.data.objects.remove(o, do_unlink=True)
                if rname == "body" and zone_g:
                    raise AllocatorFloorError("body", int(goals["body"]), floor + zones_kept, BODY_RAW)
                raise AllocatorFloorError(rname, goal, floor, raw)
            else:
                def count_at(r):
                    mod.ratio = r
                    return tri_count(obj)
                at_least = rname == "face_core" or rname in zone_g    # the face and the zones never land under
                best = ra.search_ratio(count_at, goal, at_least=at_least)
                mod.ratio = best
                rep["ratio"] = best
                apply_modifiers(obj)
        set_face_attr(obj, "edon_region_id", np.full(len(obj.data.polygons), rid))
        rep["achieved"] = tri_count(obj)
        if rname in zone_g:
            zones_kept += rep["achieved"]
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
    H_SRC = float(np.ptp(V[:, 2]))
    r_src = uv_ratio(src, H_SRC)
    uv_rep = {"mode": UV_SEAMS, "uv_layer": r_src is not None}
    seam0 = set()
    if r_src is not None and len(r_src):
        uv_rep["source_ratio_p999"] = float(np.percentile(r_src, 99.9))
        uv_rep["stretch_threshold"] = UV_STRETCH_FACTOR * uv_rep["source_ratio_p999"]
        uv_rep["source_stretched_triangles"] = int((r_src > uv_rep["stretch_threshold"]).sum())
        seam0, edges0 = uv_seam_vertices(src)
        uv_rep["source_seam_edges"] = edges0
        uv_rep["source_seam_vertices"] = len(seam0)
    UVM = uv_arrays(src)
    MASK = uc.coverage_mask(UVM[0], UVM[1]) if UVM is not None else None
    if MASK is not None:
        uv_rep["source_cover"] = uc.report(MASK, *UVM)
    norm = {"applied": False, "input": int(len(F)), "target": DENSITY_MULTIPLE * BUDGET, "method": "uniform COLLAPSE"}
    if NORMALIZE and len(F) > DENSITY_MULTIPLE * BUDGET:
        try:
            mod = src.modifiers.new("edon_density", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = DENSITY_MULTIPLE * BUDGET / len(F)
            mod.use_collapse_triangulate = True
            if UV_SEAMS != "off" and r_src is not None and seam0:          # V9.6: the pre-collapse spares seams too
                vg = src.vertex_groups.new(name="EDON_UV_LOCK")
                vg.add([i for i in range(len(V)) if i not in seam0], 1.0, "REPLACE")
                vg.add(sorted(seam0), 0.0 if UV_SEAMS == "lock" else GUARD_WEIGHT, "REPLACE")
                mod.vertex_group = "EDON_UV_LOCK"
                mod.vertex_group_factor = 1.0 if UV_SEAMS == "lock" else GUARD_FACTOR
                norm["uv_seam_vertices_" + ("locked" if UV_SEAMS == "lock" else "guarded")] = len(seam0)
            apply_modifiers(src)
            src.vertex_groups.clear()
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
    global ISLAND_SIZES, ZONE_RAW, BODY_RAW
    ISLAND_SIZES = np.bincount(isl, minlength=rep["islands_before"])
    ext = ids.astype(np.int32)
    BODY_RAW = int((ids == ra.BODY).sum())
    if JOINT_ZONES:
        try:
            zid, zrep = jz.find_zones(ra.normalize_zup_positions(V), F)
            for i, z in enumerate(ra.ZONES):
                ext[(ids == ra.BODY) & (zid == jz.ZONE_ID[z])] = 3 + i
            ZONE_RAW = {z: int((ext == 3 + i).sum()) for i, z in enumerate(ra.ZONES)}
            rep["joint_zones"] = {"mode": "on", "finder": zrep, "raw": ZONE_RAW}
        except Exception as exc:              # fail-soft: no zones, the V9.5 body; the report says why
            ZONE_RAW = {}
            rep["joint_zones"] = {"mode": "on", "error": str(exc)}
    else:
        rep["joint_zones"] = {"mode": "off"}
    set_face_attr(src, "edon_region_id", ext)
    set_face_attr(src, "edon_island", isl)
    seam = set(ra.boundary_vertices(F, ext).tolist())
    biggest = int(np.argmax(ISLAND_SIZES)) if len(ISLAND_SIZES) else -1
    small = [i for i, n in enumerate(ISLAND_SIZES) if n <= ISLAND_PROTECT_MAX and i != biggest]
    small_set = set(small)
    protect = set(np.unique(F[np.isin(isl, list(small_set))]).tolist()) if small else set()
    rep["islands_protected"] = len(small)
    rep["protected_island_triangles"] = int(sum(ISLAND_SIZES[i] for i in small))
    uvs = set()
    if UV_SEAMS != "off" and uv_rep["uv_layer"]:
        uvs, uv_edges = uv_seam_vertices(src)
        uv_rep["normalized_seam_edges"] = uv_edges
        uv_rep["normalized_seam_vertices"] = len(uvs)
        uv_rep["normalized_seam_vertex_share"] = round(len(uvs) / max(1, len(V)), 4)
    rep["uv_seams"] = uv_rep
    bm = bmesh.new()
    bm.from_mesh(src.data)
    lay = bm.verts.layers.int.new("edon_seam")
    for v in bm.verts:        # 2 = region/zone seam (welded after the join), 1 = small island, 3 = UV seam (V9.6)
        v[lay] = 2 if v.index in seam else (1 if v.index in protect else (3 if v.index in uvs else 0))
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
        reg_ext = face_attr(final, "edon_region_id")
        reg = np.where(reg_ext >= 3, ra.BODY, reg_ext)
        isl_after = set(face_attr(final, "edon_island").tolist())
        achieved = {r: int((reg == i).sum()) for i, r in enumerate(ra.REGIONS)}
        zone_ok = True
        if JOINT_ZONES and ZONE_RAW:
            split = (decimate_regions.report or {}).get("zone_split", {})
            zg = split.get("zone_goals", {})
            za = {z: int((reg_ext == 3 + i).sum()) for i, z in enumerate(ra.ZONES)}
            zone_ok = all(za[z] >= min(ZONE_RAW[z], zg[z]) for z in zg)
            rep["joint_zones"].update({"goals": zg, "achieved": za, "split_note": split.get("note")})
        r_out = uv_ratio(final, float(np.ptp(arrays(final)[0][:, 2])))
        if r_out is not None and "stretch_threshold" in rep["uv_seams"]:
            rep["uv_seams"]["result_stretched_triangles"] = int((r_out > rep["uv_seams"]["stretch_threshold"]).sum())
        UVR = uv_arrays(final)
        if MASK is not None and UVR is not None:
            rep["uv_seams"]["result_cover"] = uc.report(MASK, *UVR)
        sl = final.data.attributes.get("edon_seam")
        if sl is not None and rep["uv_seams"].get("normalized_seam_vertices"):
            vals = np.zeros(len(final.data.vertices), np.int32)
            sl.data.foreach_get("value", vals)
            rep["uv_seams"]["result_seam_vertices"] = int((vals == 3).sum())
        final_tris = tri_count(final)
        face_req = ra.face_core_required_tris(counts["face_core"], budget=BUDGET)
        flat_req = ra.face_core_required_tris(counts["face_core"])
        if "shape" not in rep:                         # no decimation: the source itself
            rep["shape"] = {"check": {"passed": True, "note": "no decimation needed"}, "tries": []}
        gates = {"budget": final_tris <= BUDGET,
                 "islands": len(isl_after) == rep["islands_before"],
                 "face": achieved["face_core"] >= face_req,
                 "shape": bool(rep["shape"]["check"]["passed"])}
        if JOINT_ZONES and ZONE_RAW:
            gates["zones"] = bool(zone_ok)
        if UV_GATE is not None:
            cov = rep["uv_seams"].get("result_cover")
            gates["uv_cover"] = bool(cov is not None and cov["off_island_triangles"] <= UV_GATE)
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
