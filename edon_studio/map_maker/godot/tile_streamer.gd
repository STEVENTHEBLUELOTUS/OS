extends Node
# V9.10 streaming swap: Sigma's round-5 scan tiles at their Boriken-island anchors (anchors.json, from
# edon_studio/map_maker/boriken_anchors.py), built ahead as the camera comes near, shown in place of the island's own
# detail there, and freed when it leaves.
#
# Per tile: UNLOADED -> (within r_load, at most one build per frame) LOADED: built hidden, its swap lists made
# -> (within r_show, no overlapping tile shown or nearer) SHOWN -> (beyond r_show x 1.1, or an overlapping tile is
# nearer and within its own r_show) LOADED -> (beyond r_unload) freed. Overlapping tiles (exclusive_pairs) are never
# shown together, and a swap between two of them happens within one frame (hides run before shows).
#
# While a tile is shown, nothing of the island rises above the tile's floor (anchor ground - 0.5; the tile sits at
# anchor ground + 0.5) over its footprint:
#  - instanced detail (the island's MultiMeshes: buildings, trees, rocks, lamps) whose box overlaps the footprint and
#    reaches above the floor: scaled to 0.0001 in place;
#  - the island's merged meshes (terrain, highways, coast and river ribbons): a copy with every vertex over the
#    footprint lowered to the floor, ramping back up over `feather` units outside it, is swapped in;
#  - other island meshes (landmarks, boats, piers, beach props, lakes) overlapping it above the floor, and island
#    labels over it: hidden;
#  - the round-11 Viejo San Juan inset (its plane, prisms and label) when its plane overlaps the footprint: hidden.
# Hiding the tile restores the island exactly (instance transforms from the untouched buffer, the original mesh
# objects, the original visibility); island_restored() checks that.

const SHOW_HYSTERESIS := 1.1
const UNLOADED := 0
const LOADED := 1
const SHOWN := 2
const HIDE_SCALE := 0.0001
const TILE_SCRIPT := "res://scripts/scan_tile_node.gd"

var anchors: Dictionary = {}
var island: Node3D
var target: Node3D
var enabled := true        # false: every shown tile is hidden and nothing loads (for before/after renders)
var state := {}            # tile -> UNLOADED | LOADED | SHOWN
var nodes := {}            # tile -> its scan_tile_node
var builds := {}           # tile -> [[tile build ms, swap list ms], ...]
var exclusive := {}        # tile -> [tiles it may not be shown with]
var swap := {}             # tile -> {"inst": [[mm item, PackedInt32Array]], "low": [[lowerable, idx, ys]], "nodes": [...]}
var events: Array = []     # [frame, tile, "load" | "show" | "hide" | "free"]
var max_shown_overlapping := 0
var frame := 0
var layout_error := ""
var embed_nodes: Array = []
var mms: Array = []        # island MultiMeshes: {"mm", "kind", "orig" (buffer as built), "aabb" (mesh box)}
var lowerables: Array = [] # island ArrayMesh nodes: {"node", "mesh" (original), "arrays", "verts", "prim"}
var props: Array = []      # other island MeshInstance3D nodes
var labels: Array = []     # island Label3D nodes (not the inset's)
var vis0 := {}             # node -> its visibility as built
var inst_hidden := {}      # Vector2i(mm item, instance) -> shown tiles hiding it
var node_hidden := {}      # node -> shown tiles hiding it


func setup(anchor_data: Dictionary, island_node: Node3D, follow: Node3D) -> void:
	anchors = anchor_data
	island = island_node
	target = follow
	for t in anchors.tiles:
		state[t] = UNLOADED
		builds[t] = []
		exclusive[t] = []
	for p in anchors.exclusive_pairs:
		exclusive[p.tiles[0]].append(p.tiles[1])
		exclusive[p.tiles[1]].append(p.tiles[0])
	_find_embed()
	_classify_island()


func _find_embed() -> void:
	# Round 2 adds the inset as: its ground PlaneMesh (plane_size square), then one ArrayMesh per prism colour, then
	# its Label3D ("La Santa María — detailed tile ..."). Take exactly that run of children; refuse any other shape.
	var emb = anchors.get("round11_embed", null)
	if emb == null:
		return
	var kids := island.get_children()
	var p := -1
	var l := -1
	for i in kids.size():
		var c = kids[i]
		if p < 0 and c is MeshInstance3D and c.mesh is PlaneMesh \
				and absf((c.mesh as PlaneMesh).size.x - float(emb.plane_size)) < 0.01 \
				and Vector2(c.position.x, c.position.z).distance_to(Vector2(float(emb.anchor[0]), float(emb.anchor[1]))) < 0.01:
			p = i
		elif p >= 0 and c is Label3D and (c as Label3D).text.begins_with("La Santa Mar"):
			l = i
			break
	if p < 0 or l < 0 or l - p - 1 != int(emb.colour_groups):
		layout_error = "round-11 inset not found as plane + %d prism meshes + label (plane %d, label %d)" % [
			int(emb.colour_groups), p, l]
		return
	for i in range(p, l + 1):
		if i > p and i < l and not (kids[i] is MeshInstance3D and kids[i].mesh is ArrayMesh):
			layout_error = "round-11 inset child %d is not a prism mesh" % i
			return
		embed_nodes.append(kids[i])


func _classify_island() -> void:
	for c in island.get_children():
		if c in embed_nodes:
			continue
		if c is MultiMeshInstance3D and c.multimesh != null:
			var mm: MultiMesh = c.multimesh
			var kind := "other"
			if mm.mesh is BoxMesh:
				kind = "buildings"
			elif mm.mesh is SphereMesh:
				kind = "trees"
			elif mm.mesh is CylinderMesh:
				kind = "rocks" if (mm.mesh as CylinderMesh).top_radius < 0.5 else "lamps"
			var item := {"mm": mm, "kind": kind, "orig": mm.buffer, "aabb": mm.mesh.get_aabb(), "node": c}
			if mm.instance_count > 0 and (item.orig.size() != 12 * mm.instance_count or not c.global_transform.is_equal_approx(Transform3D())):
				layout_error = "island multimesh %s: buffer %d floats for %d instances" % [c.name, item.orig.size(), mm.instance_count]
				return
			mms.append(item)
			var m := mms.size() - 1
			for i in [0, mm.instance_count - 1]:
				if mm.instance_count > 0 and not _orig_xf(m, i).is_equal_approx(mm.get_instance_transform(i)):
					layout_error = "island multimesh %s: buffer layout not row-major 3x4" % c.name
					return
		elif c is MeshInstance3D and c.mesh is ArrayMesh:
			if c.mesh.get_surface_count() != 1 or not c.global_transform.is_equal_approx(Transform3D()):
				layout_error = "island mesh %s: %d surfaces / moved" % [c.name, c.mesh.get_surface_count()]
				return
			var arrs: Array = c.mesh.surface_get_arrays(0)
			var verts: PackedVector3Array = arrs[Mesh.ARRAY_VERTEX]
			if verts.is_empty():
				layout_error = "island mesh %s: vertices could not be read back" % c.name
				return
			lowerables.append({"node": c, "mesh": c.mesh, "arrays": arrs, "verts": verts,
				"prim": c.mesh.surface_get_primitive_type(0)})
		elif c is MeshInstance3D:
			props.append(c)
		elif c is Label3D:
			labels.append(c)
	for n in props + labels + embed_nodes:
		vis0[n] = n.visible


func _orig_xf(m: int, i: int) -> Transform3D:
	# instance i of island multimesh m as round 2 built it (its buffer is row-major 3x4: x y z columns, origin)
	var b: PackedFloat32Array = mms[m].orig
	var k := i * 12
	return Transform3D(Vector3(b[k], b[k + 4], b[k + 8]), Vector3(b[k + 1], b[k + 5], b[k + 9]),
		Vector3(b[k + 2], b[k + 6], b[k + 10]), Vector3(b[k + 3], b[k + 7], b[k + 11]))


static func _inside(f: Array, x: float, z: float) -> bool:
	return x >= float(f[0]) and x <= float(f[2]) and z >= float(f[1]) and z <= float(f[3])


static func _overlaps(f: Array, bb: AABB) -> bool:
	return bb.position.x < float(f[2]) and bb.end.x > float(f[0]) and bb.position.z < float(f[3]) and bb.end.z > float(f[1])


static func _rect_dist(f: Array, x: float, z: float) -> float:
	var dx := maxf(maxf(float(f[0]) - x, 0.0), x - float(f[2]))
	var dz := maxf(maxf(float(f[1]) - z, 0.0), z - float(f[3]))
	return sqrt(dx * dx + dz * dz)


func _swap_lists(t: String) -> Dictionary:
	# What tile t hides or lowers, from the island as round 2 built it (never from its current, swapped state).
	var a = anchors.tiles[t]
	var f: Array = a.footprint_tile
	var floor_y := float(a.floor_y)
	var feather := float(a.feather)
	var out := {"inst": [], "low": [], "nodes": []}
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		var box: AABB = mms[m].aabb
		var idx := PackedInt32Array()
		for i in mm.instance_count:
			var bb: AABB = _orig_xf(m, i) * box
			if bb.end.y > floor_y and _overlaps(f, bb):
				idx.append(i)
		if idx.size() > 0:
			out.inst.append([m, idx])
	var outer := [float(f[0]) - feather, float(f[1]) - feather, float(f[2]) + feather, float(f[3]) + feather]
	for l in lowerables.size():
		var it = lowerables[l]
		var bb: AABB = it.mesh.get_aabb()
		if bb.end.y <= floor_y or not _overlaps(outer, bb):
			continue
		var v: PackedVector3Array = it.verts
		var idx := PackedInt32Array()
		var ys := PackedFloat32Array()
		for i in v.size():
			var p := v[i]
			if p.y <= floor_y:
				continue
			var d := _rect_dist(f, p.x, p.z)
			if d < feather:
				idx.append(i)
				ys.append(lerpf(floor_y, p.y, d / feather))
		if idx.size() > 0:
			out.low.append([l, idx, ys])
	for n in props:
		var bb: AABB = n.global_transform * n.get_aabb()
		if bb.end.y > floor_y and _overlaps(f, bb):
			out.nodes.append(n)
	for n in labels:
		if _inside(f, n.global_position.x, n.global_position.z):
			out.nodes.append(n)
	if a.hides_round11_embed:
		out.nodes.append_array(embed_nodes)
	return out


func _dist(t: String) -> float:
	var p: Vector3 = target.global_position
	var an = anchors.tiles[t].anchor
	return Vector2(p.x, p.z).distance_to(Vector2(float(an[0]), float(an[1])))


func _gives_way(t: String, d: Dictionary) -> bool:
	# an overlapping tile that is loaded, nearer, and within its own show radius takes the place
	for o in exclusive[t]:
		if state[o] != UNLOADED and d[o] < d[t] and d[o] < float(anchors.tiles[o].r_show):
			return true
	return false


func _process(_delta: float) -> void:
	frame += 1
	var d := {}
	for t in anchors.tiles:
		d[t] = _dist(t)
	var order: Array = anchors.tiles.keys()
	order.sort_custom(func(a, b): return d[a] < d[b])
	for t in order:                                   # 1. hides first, so a swap happens within the frame
		if state[t] == SHOWN and (not enabled or d[t] > float(anchors.tiles[t].r_show) * SHOW_HYSTERESIS or _gives_way(t, d)):
			_hide(t)
	for t in order:                                   # 2. shows, nearest first
		if enabled and state[t] == LOADED and d[t] < float(anchors.tiles[t].r_show) and not _gives_way(t, d):
			var clear := true
			for o in exclusive[t]:
				if state[o] == SHOWN:
					clear = false
			if clear:
				_show(t)
	for t in order:                                   # 3. frees, then at most one build
		if state[t] == LOADED and d[t] > float(anchors.tiles[t].r_unload):
			_free(t)
	for t in order:
		if enabled and state[t] == UNLOADED and d[t] < float(anchors.tiles[t].r_load):
			_build(t)
			break
	var shown_pairs := 0
	for p in anchors.exclusive_pairs:
		if state[p.tiles[0]] == SHOWN and state[p.tiles[1]] == SHOWN:
			shown_pairs += 1
	max_shown_overlapping = max(max_shown_overlapping, shown_pairs)


func _build(t: String) -> void:
	var a = anchors.tiles[t]
	var t0 := Time.get_ticks_msec()
	var n: Node3D = load(TILE_SCRIPT).new()
	n.name = "tile_" + t
	n.tile_name = t
	n.gw0 = float(a.ground_scan_units[0])
	n.gh0 = float(a.ground_scan_units[1])
	n.label_text = a.label
	n.position = Vector3(float(a.anchor[0]), float(a.tile_origin_y), float(a.anchor[1]))
	n.scale = Vector3.ONE * float(a.node_scale)
	n.visible = false
	add_child(n)                       # _ready builds the tile now (on the main thread: this is the hitch)
	var t1 := Time.get_ticks_msec()
	swap[t] = _swap_lists(t)
	builds[t].append([t1 - t0, Time.get_ticks_msec() - t1])
	nodes[t] = n
	state[t] = LOADED
	events.append([frame, t, "load"])


func _show(t: String) -> void:
	nodes[t].visible = true
	var s = swap[t]
	for e in s.inst:
		var m: int = e[0]
		for i in e[1]:
			var key := Vector2i(m, i)
			inst_hidden[key] = inst_hidden.get(key, 0) + 1
			if inst_hidden[key] == 1:
				mms[m].mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * HIDE_SCALE), _orig_xf(m, i).origin))
	for n in s.nodes:
		node_hidden[n] = node_hidden.get(n, 0) + 1
		n.visible = false
	state[t] = SHOWN
	_relower()
	events.append([frame, t, "show"])


func _hide(t: String) -> void:
	nodes[t].visible = false
	var s = swap[t]
	for e in s.inst:
		var m: int = e[0]
		for i in e[1]:
			var key := Vector2i(m, i)
			inst_hidden[key] -= 1
			if inst_hidden[key] <= 0:
				inst_hidden.erase(key)
				mms[m].mm.set_instance_transform(i, _orig_xf(m, i))
	for n in s.nodes:
		node_hidden[n] -= 1
		if node_hidden[n] <= 0:
			node_hidden.erase(n)
			n.visible = vis0[n]
	state[t] = LOADED
	_relower()
	events.append([frame, t, "hide"])


func _relower() -> void:
	# each island merged mesh: the original when no shown tile touches it, else a copy lowered under every shown tile
	var per := {}
	for t in state:
		if state[t] == SHOWN:
			for e in swap[t].low:
				if not per.has(e[0]):
					per[e[0]] = []
				per[e[0]].append(e)
	for l in lowerables.size():
		var it = lowerables[l]
		if not per.has(l):
			if it.node.mesh != it.mesh:
				it.node.mesh = it.mesh
			continue
		var v: PackedVector3Array = it.verts.duplicate()
		for e in per[l]:
			var idx: PackedInt32Array = e[1]
			var ys: PackedFloat32Array = e[2]
			for k in idx.size():
				var p := v[idx[k]]
				if ys[k] < p.y:
					p.y = ys[k]
					v[idx[k]] = p
		var arrs: Array = it.arrays.duplicate()
		arrs[Mesh.ARRAY_VERTEX] = v
		var low := ArrayMesh.new()
		low.add_surface_from_arrays(it.prim, arrs)
		low.surface_set_material(0, it.mesh.surface_get_material(0))
		it.node.mesh = low


func _free(t: String) -> void:
	nodes[t].queue_free()
	nodes.erase(t)
	swap.erase(t)
	state[t] = UNLOADED
	events.append([frame, t, "free"])


# ---- measurements for the stream test (read from the scene as it is now, not from the swap lists) ----

func centre_hidden(t: String) -> Dictionary:
	# island instances whose centre is inside t's footprint that are hidden now, by kind
	var f: Array = anchors.tiles[t].footprint_tile
	var out := {"buildings": 0, "trees": 0, "rocks": 0, "lamps": 0, "other": 0}
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		for i in mm.instance_count:
			var xf := mm.get_instance_transform(i)
			if _inside(f, xf.origin.x, xf.origin.z) and xf.basis.get_scale().x < 0.001:
				out[mms[m].kind] += 1
	return out


func hidden_instances() -> int:
	var n := 0
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		for i in mm.instance_count:
			if mm.get_instance_transform(i).basis.get_scale().x < 0.001:
				n += 1
	return n


func poke_through(t: String) -> Dictionary:
	# what of the island still rises above t's floor over t's footprint
	var a = anchors.tiles[t]
	var f: Array = a.footprint_tile
	var fy := float(a.floor_y)
	var inst := 0
	var verts := 0
	var others: Array = []
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		var box: AABB = mms[m].aabb
		for i in mm.instance_count:
			var xf := mm.get_instance_transform(i)
			if xf.basis.get_scale().x < 0.001:
				continue
			var bb: AABB = xf * box
			if bb.end.y > fy and _overlaps(f, bb):
				inst += 1
	for it in lowerables:
		if not it.node.is_visible_in_tree():
			continue
		var v: PackedVector3Array = it.node.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
		for p in v:
			if p.y > fy + 0.001 and _inside(f, p.x, p.z):
				verts += 1
	for n in props + embed_nodes:
		if n.is_visible_in_tree() and not (n is Label3D):
			var bb: AABB = n.global_transform * n.get_aabb()
			if bb.end.y > fy and _overlaps(f, bb):
				others.append(str(n.name))
	for n in labels + embed_nodes:
		if n is Label3D and n.is_visible_in_tree() and _inside(f, n.global_position.x, n.global_position.z):
			others.append(str(n.name))
	return {"instances": inst, "vertices": verts, "nodes": others}


func lowered_vertices() -> int:
	var n := 0
	for it in lowerables:
		if it.node.mesh != it.mesh:
			var now: PackedVector3Array = it.node.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
			for i in now.size():
				if now[i] != it.verts[i]:
					n += 1
	return n


func island_restored() -> bool:
	for item in mms:
		if item.mm.buffer != item.orig:
			return false
	for it in lowerables:
		if it.node.mesh != it.mesh:
			return false
	for n in vis0:
		if n.visible != vis0[n]:
			return false
	return inst_hidden.is_empty() and node_hidden.is_empty()


func embed_visible() -> bool:
	for e in embed_nodes:
		if not e.visible:
			return false
	return not embed_nodes.is_empty()


func shown_tiles() -> Array:
	var out: Array = []
	for t in state:
		if state[t] == SHOWN:
			out.append(t)
	return out
