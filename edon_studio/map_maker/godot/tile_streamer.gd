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
#
# V9.10.1 plate mode (the tile's anchors carry a trimmed plate, boriken_anchors.py --plate trim): the footprint is the
# plate, read through its give-way grid (world cells holding a lower bound of their distance to the plate), so the
# island shows right up to the city's edge:
#  - each island merged mesh near the plate gets a band as wide as the longest x-z edge of any of its triangles that
#    may touch the plate. A triangle touching the plate has every vertex within its longest edge of the touching point,
#    so "may touch" = every vertex's give-way distance (a lower bound) <= that edge; every vertex above the floor
#    within the band goes to the floor, so no triangle over the plate rises above the floor; past the band it ramps
#    back over `feather`;
#  - island instances and other meshes touching the plate and reaching above the floor are hidden; those beside it,
#    whose base is above the floor, move down by as much as the terrain under their centre was lowered (the terrain
#    mesh's band), so nothing floats over the lowered ground; island labels over the plate are hidden;
#  - poke_through() also counts the triangles that may touch the plate with a vertex above the floor.
#
# V9.10.1 sliced builds (Steven 12-16, "spread tile building over several frames"; slice_ms > 0): UNLOADED -> BUILDING
# -> LOADED. One tile builds at a time: its textures load on loader threads, then scan_tile_node.gd's sliced copy of
# Sigma's scan_tile(), its plate trim and the swap lists here all yield once slice_ms of work has run in a frame, so
# the build is spread over frames. A building
# tile is not shown, freed or given way to; the island stays as built around it. setup() checks that the sliced copy
# is Sigma's scan_tile() plus yield lines (else Sigma's own runs in one slice). frame_work records the streamer's own
# work per frame (its _process, plus the build slices resumed outside it). slice_ms 0: one-frame builds, as V9.10.

const SHOW_HYSTERESIS := 1.1
const UNLOADED := 0
const LOADED := 1
const SHOWN := 2
const BUILDING := 3
const HIDE_SCALE := 0.0001
const TILE_SCRIPT := "res://scripts/scan_tile_node.gd"
const EXTERIOR_SCRIPT := "res://scripts/exterior_v2.gd"
var _scripts: Array = []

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
var inst_drop := {}        # Vector2i(mm item, instance) -> {tile: how far it moves down} (plate mode)
var node_drop := {}        # node -> {tile: how far it moves down} (plate mode)
var xf0 := {}              # node -> its transform as built (plate mode moves some props down)
var give := {}             # tile -> its give-way grid {x0, z0, cell, nx, nz, v: PackedFloat64Array} (plate mode)
var terrain_l := -1        # index in lowerables of the island terrain (plate mode: the instances follow its band)
var bands := {}            # tile -> {lowerable index: band} as _swap_lists() measured them
var slice_ms := 0.0        # 0: a tile is built in one frame (V9.10); > 0: spread over frames, this much work per frame
var dist_mode := "anchor"   # V9.11.1: "plate" measures to the city's edge (its give-way grid), not to its centre: a
var plate_show := 200.0     # city shows before the hero reaches the ground it lowers (band + feather outside the plate)
var plate_load := 600.0     # and stays while any of its streets is near; world.gd keeps V9.10's "anchor" radii
var plate_unload := 800.0
var exterior := "sigma"    # V9.10.2: "v2" adds exterior_v2.gd's pass to every tile build; "sigma" = round 5's (rollback)
var slice_copy_ok := false # scan_tile_node.gd's scan_tile_sliced() is Sigma's scan_tile() plus yield lines (setup checks)
var slice_note := ""       # why it is not
var building := ""         # the tile being built (one at a time)
var frame_work := {}       # process frame -> usec of the streamer's own work in that frame


func setup(anchor_data: Dictionary, island_node: Node3D, follow: Node3D) -> void:
	anchors = anchor_data
	_scripts = [load(TILE_SCRIPT), load(EXTERIOR_SCRIPT)]   # V9.10.2: compiled here, not inside the first tile build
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
	_check_slice_copy()
	for t in anchors.tiles:
		var a = anchors.tiles[t]
		if a.has("plate"):
			var g = a.plate.give_way
			give[t] = {"x0": float(g.origin[0]), "z0": float(g.origin[1]), "cell": float(g.cell), "nx": int(g.nx),
				"nz": int(g.nz), "v": PackedFloat64Array(g.values)}
	if not give.is_empty():
		var want := int(anchors.get("island_terrain_vertices", -1))
		for l in lowerables.size():
			if lowerables[l].verts.size() == want:
				terrain_l = l
		if terrain_l < 0 and layout_error == "" and not anchors.get("bare", false):    # bare (V9.12): nothing gives way,
			# the ground is level under each city already
			layout_error = "plate mode: no island mesh has the terrain's %d vertices" % want


static func _fn_text(src: String, fname: String) -> String:
	# "func NAME(" up to the newline before the next line that starts with "func " (blank lines included)
	var a := src.find("\nfunc " + fname + "(")
	if a < 0:
		return ""
	var b := src.find("\nfunc ", a + 1)
	return "" if b < 0 else src.substr(a + 1, b - a)


func _check_slice_copy() -> void:
	var tile_script = load(TILE_SCRIPT)
	var sigma := _fn_text(FileAccess.get_file_as_string("res://scripts/main.gd"), "scan_tile")
	var ours := _fn_text(FileAccess.get_file_as_string(TILE_SCRIPT), "scan_tile_sliced")
	if sigma == "" or ours == "":
		slice_note = "scan_tile() / scan_tile_sliced() source not readable"
		return
	var kept := PackedStringArray()
	for line in ours.split("\n"):
		if line.strip_edges() != tile_script.SLICE_LINE:
			kept.append(line)
	var back := "\n".join(kept)
	back = "func scan_tile(" + back.substr(len("func scan_tile_sliced("))
	if back != sigma:
		slice_note = "scan_tile_sliced() less its yield lines is not main.gd's scan_tile()"
	elif sigma.sha256_text() != tile_script.SCAN_TILE_SHA256:
		slice_note = "main.gd's scan_tile() is not the round-5 one the copy was made from (sha256 %s)" % sigma.sha256_text()
	else:
		slice_copy_ok = true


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
			var index: PackedInt32Array = arrs[Mesh.ARRAY_INDEX] if arrs[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
			if index.is_empty():
				index.resize(verts.size() - verts.size() % 3)
				for i in index.size():
					index[i] = i
			lowerables.append({"node": c, "mesh": c.mesh, "arrays": arrs, "verts": verts,
				"prim": c.mesh.surface_get_primitive_type(0), "index": index})
		elif c is MeshInstance3D:
			props.append(c)
		elif c is Label3D:
			labels.append(c)
	for n in props + labels + embed_nodes:
		vis0[n] = n.visible
	for n in props:
		xf0[n] = n.transform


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


static func _gv(g: Dictionary, x: float, z: float) -> float:
	# give-way distance at world (x, z): cell floor((x - x0) / cell) as plate_trim.grid_lookup() reads it; INF outside
	var i := int(floor((x - float(g.x0)) / float(g.cell)))
	var j := int(floor((z - float(g.z0)) / float(g.cell)))
	if i < 0 or j < 0 or i >= int(g.nx) or j >= int(g.nz):
		return INF
	return g.v[j * int(g.nx) + i]


static func _gmin(g: Dictionary, bb: AABB) -> float:
	# smallest give-way distance over the cells an AABB's x-z rectangle covers (plate_trim.grid_rect_min)
	var c := float(g.cell)
	var i0 := maxi(0, int(floor((bb.position.x - float(g.x0)) / c)))
	var i1 := mini(int(g.nx) - 1, int(floor((bb.end.x - float(g.x0)) / c)))
	var j0 := maxi(0, int(floor((bb.position.z - float(g.z0)) / c)))
	var j1 := mini(int(g.nz) - 1, int(floor((bb.end.z - float(g.z0)) / c)))
	var m := INF
	for j in range(j0, j1 + 1):
		for i in range(i0, i1 + 1):
			m = minf(m, g.v[j * int(g.nx) + i])
	return m


static func _xz(p: Vector3, q: Vector3) -> float:
	return Vector2(p.x - q.x, p.z - q.z).length()


func _grid_box(g: Dictionary) -> Array:
	return [float(g.x0), float(g.z0), float(g.x0) + float(g.cell) * int(g.nx), float(g.z0) + float(g.cell) * int(g.nz)]


func _vertex_d(g: Dictionary, it) -> PackedFloat64Array:
	var v: PackedVector3Array = it.verts
	var d := PackedFloat64Array()
	d.resize(v.size())
	for i in v.size():
		d[i] = _gv(g, v[i].x, v[i].z)
	return d


func _vertex_d_sliced(g: Dictionary, it, sl) -> PackedFloat64Array:
	# _vertex_d(), yielding to sl (a coroutine)
	var v: PackedVector3Array = it.verts
	var d := PackedFloat64Array()
	d.resize(v.size())
	for i in v.size():
		if (i & 1023) == 0 and sl.over():
			await sl.next()
		d[i] = _gv(g, v[i].x, v[i].z)
	return d


func _band(it, d: PackedFloat64Array, warnings: Array, sl) -> float:
	# longest x-z edge of any triangle that may touch the plate (every vertex distance <= its longest edge)
	var v: PackedVector3Array = it.verts
	var idx: PackedInt32Array = it.index
	var band := 0.0
	for k in range(0, idx.size() - 2, 3):
		if (k & 2047) == 0 and sl.over():
			await sl.next()
		var a := idx[k]
		var b := idx[k + 1]
		var c := idx[k + 2]
		var lo := minf(d[a], minf(d[b], d[c]))
		if lo == INF:
			continue
		var e := maxf(_xz(v[a], v[b]), maxf(_xz(v[b], v[c]), _xz(v[c], v[a])))
		var hi := maxf(d[a], maxf(d[b], d[c]))
		if hi <= e:
			band = maxf(band, e)
		elif hi == INF and lo <= e:
			warnings.append("mesh %s: a triangle reaching past the give-way grid may touch the plate" % it.node.name)
	return band


static func _lowered(y: float, d: float, floor_y: float, band: float, feather: float) -> float:
	if y <= floor_y or d >= band + feather:
		return y
	if d <= band:
		return floor_y
	return lerpf(floor_y, y, (d - band) / feather)


func _swap_lists_plate(t: String, sl) -> Dictionary:
	var a = anchors.tiles[t]
	var g: Dictionary = give[t]
	var floor_y := float(a.floor_y)
	var feather := float(a.feather)
	var box := _grid_box(g)
	var out := {"inst": [], "drop": [], "low": [], "nodes": [], "pdrop": [], "warnings": []}
	bands[t] = {}
	var tband := 0.0
	for l in lowerables.size():
		var it = lowerables[l]
		var bb: AABB = it.mesh.get_aabb()
		if bb.end.y <= floor_y or not _overlaps(box, bb):
			continue
		var d: PackedFloat64Array = await _vertex_d_sliced(g, it, sl)
		var band: float = await _band(it, d, out.warnings, sl)
		bands[t][l] = band
		if band + feather > float(anchors.tiles[t].plate.give_way.get("margin", 500.0)):
			out.warnings.append("mesh %s: band %.1f + feather exceeds the give-way grid" % [it.node.name, band])
		if l == terrain_l:
			tband = band
		var v: PackedVector3Array = it.verts
		var idx := PackedInt32Array()
		var ys := PackedFloat32Array()
		for i in v.size():
			if (i & 1023) == 0 and sl.over():
				await sl.next()
			var y := _lowered(v[i].y, d[i], floor_y, band, feather)
			if y < v[i].y:
				idx.append(i)
				ys.append(y)
		if idx.size() > 0:
			out.low.append([l, idx, ys])
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		var mbox: AABB = mms[m].aabb
		var hide := PackedInt32Array()
		var drop := []
		for i in mm.instance_count:
			if (i & 255) == 0 and sl.over():
				await sl.next()
			var xf := _orig_xf(m, i)
			var bb: AABB = xf * mbox
			if bb.end.x < box[0] or bb.position.x > box[2] or bb.end.z < box[1] or bb.position.z > box[3]:
				continue
			if bb.end.y > floor_y and _gmin(g, bb) == 0.0:
				hide.append(i)
				continue
			var base := bb.position.y
			var dy := base - _lowered(base, _gv(g, xf.origin.x, xf.origin.z), floor_y, tband, feather)
			if dy > 0.0:
				drop.append([i, dy])
		if hide.size() > 0:
			out.inst.append([m, hide])
		if drop.size() > 0:
			out.drop.append([m, drop])
	for k in props.size():
		if (k & 63) == 0 and sl.over():
			await sl.next()
		var n = props[k]
		var bb: AABB = island.global_transform * xf0[n] * n.get_aabb()     # as built, not as another tile moved it
		if bb.end.y > floor_y and _gmin(g, bb) == 0.0:
			out.nodes.append(n)
			continue
		var c := bb.get_center()
		var dy := bb.position.y - _lowered(bb.position.y, _gv(g, c.x, c.z), floor_y, tband, feather)
		if dy > 0.0:
			out.pdrop.append([n, dy])
	for n in labels:
		if _gv(g, n.global_position.x, n.global_position.z) == 0.0:
			out.nodes.append(n)
	if a.hides_round11_embed:
		out.nodes.append_array(embed_nodes)
	return out


func _swap_lists(t: String, sl) -> Dictionary:
	# What tile t hides or lowers, from the island as round 2 built it (never from its current, swapped state), so
	# yielding to sl (a scan_tile_node Slicer) between frames cannot change the lists.
	if give.has(t):
		return await _swap_lists_plate(t, sl)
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
			if (i & 255) == 0 and sl.over():
				await sl.next()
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
			if (i & 1023) == 0 and sl.over():
				await sl.next()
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
	if dist_mode == "plate" and give.has(t):
		var g := _gv(give[t], p.x, p.z)               # inside the grid: a lower bound of the distance to the plate
		if g < INF:
			return g
		var f = anchors.tiles[t].footprint_tile         # past it: to the plate's box (the grid reaches 500 m past that)
		var qx := maxf(maxf(float(f[0]) - p.x, p.x - float(f[2])), 0.0)
		var qz := maxf(maxf(float(f[1]) - p.z, p.z - float(f[3])), 0.0)
		return maxf(Vector2(qx, qz).length(), float(anchors.tiles[t].plate.give_way.get("margin", 500.0)))
	var an = anchors.tiles[t].anchor
	return Vector2(p.x, p.z).distance_to(Vector2(float(an[0]), float(an[1])))


func _r_show(t: String) -> float:
	return plate_show if dist_mode == "plate" and give.has(t) else float(anchors.tiles[t].r_show)


func _r_load(t: String) -> float:
	return plate_load if dist_mode == "plate" and give.has(t) else float(anchors.tiles[t].r_load)


func _r_unload(t: String) -> float:
	return plate_unload if dist_mode == "plate" and give.has(t) else float(anchors.tiles[t].r_unload)


func _solid(t: String, on: bool) -> void:
	# V9.11.1: a loaded city that is not shown must not be solid (its walls and floor were, 700 m out)
	if not nodes.has(t):
		return
	for b in nodes[t].find_children("*", "StaticBody3D", true, false):
		if not b.has_meta("layer"):
			b.set_meta("layer", b.collision_layer)
		b.collision_layer = int(b.get_meta("layer")) if on else 0


func _gives_way(t: String, d: Dictionary) -> bool:
	# an overlapping tile that is loaded, nearer, and within its own show radius takes the place
	for o in exclusive[t]:
		if (state[o] == LOADED or state[o] == SHOWN) and d[o] < d[t] and d[o] < _r_show(o):
			return true
	return false


func _process(_delta: float) -> void:
	var w0 := Time.get_ticks_usec()
	frame += 1
	var d := {}
	for t in anchors.tiles:
		d[t] = _dist(t)
	var order: Array = anchors.tiles.keys()
	order.sort_custom(func(a, b): return d[a] < d[b])
	for t in order:                                   # 1. hides first, so a swap happens within the frame
		if state[t] == SHOWN and (not enabled or d[t] > _r_show(t) * SHOW_HYSTERESIS or _gives_way(t, d)):
			_hide(t)
	for t in order:                                   # 2. shows, nearest first
		if enabled and state[t] == LOADED and d[t] < _r_show(t) and not _gives_way(t, d):
			var clear := true
			for o in exclusive[t]:
				if state[o] == SHOWN:
					clear = false
			if clear:
				_show(t)
	for t in order:                                   # 3. frees, then at most one build
		if state[t] == LOADED and d[t] > _r_unload(t):
			_free(t)
	for t in order:
		if enabled and building == "" and state[t] == UNLOADED and d[t] < _r_load(t):
			_build(t)                 # sliced: runs its first slice now, then resumes on later frames
			break
	var shown_pairs := 0
	for p in anchors.exclusive_pairs:
		if state[p.tiles[0]] == SHOWN and state[p.tiles[1]] == SHOWN:
			shown_pairs += 1
	max_shown_overlapping = max(max_shown_overlapping, shown_pairs)
	var f := Engine.get_process_frames()
	frame_work[f] = frame_work.get(f, 0) + Time.get_ticks_usec() - w0


func make_tile(t: String, sl) -> Node3D:
	# a tile node set up as the streamer builds it; sl: a Slicer (budget 0: built in one call when added to the tree)
	var a = anchors.tiles[t]
	var n: Node3D = load(TILE_SCRIPT).new()
	n.name = "tile_" + t
	n.tile_name = t
	n.gw0 = float(a.ground_scan_units[0])
	n.gh0 = float(a.ground_scan_units[1])
	n.label_text = a.label
	n.plate = a.plate if a.has("plate") else {}
	n.position = Vector3(float(a.anchor[0]), float(a.tile_origin_y), float(a.anchor[1]))
	n.scale = Vector3.ONE * float(a.node_scale)
	n.visible = false
	n.slicer = sl
	n.exterior = exterior
	n.sliced_copy = slice_copy_ok
	return n


func _build(t: String) -> void:
	# one frame (slice_ms 0, V9.10: the whole build is this frame's hitch), or a coroutine spread over frames
	var sl = load(TILE_SCRIPT).Slicer.new(int(round(slice_ms * 1000.0)))
	building = t
	state[t] = BUILDING
	var n := make_tile(t, sl)
	add_child(n)                       # budget 0: _ready builds the tile now; sliced: nothing yet
	if sl.budget_us > 0:
		await n.build()
	var w1: int = sl.work_us()
	sl.phase = "swap_lists"
	swap[t] = await _swap_lists(t, sl)
	sl.finish()
	var w2: int = sl.work_us()
	var longest := 0
	for s in sl.slices:
		longest = maxi(longest, int(s[1]))
		if s[2]:                       # resumed outside _process, which timed the rest
			frame_work[s[0]] = frame_work.get(s[0], 0) + int(s[1])
	var first: int = sl.slices[0][0]
	var last: int = sl.slices[sl.slices.size() - 1][0]
	var top: Array = sl.slices.duplicate()
	top.sort_custom(func(a, b): return int(a[1]) > int(b[1]))
	var named: Array = []                # V9.10.2: the three longest slices, [ms, step at its start, step at its end]
	for s in top.slice(0, 3):
		named.append([snappedf(int(s[1]) / 1000.0, 0.01), str(s[3]) if s.size() > 3 else "", str(s[4]) if s.size() > 4 else ""])
	# [tile build ms, swap list ms, frames it spanned, slices, longest slice ms, the three longest slices]
	builds[t].append([int(round(w1 / 1000.0)), int(round((w2 - w1) / 1000.0)), last - first + 1, sl.slices.size(),
		snappedf(longest / 1000.0, 0.01), named])
	nodes[t] = n
	state[t] = LOADED
	_solid(t, false)
	building = ""
	events.append([frame, t, "load"])


func _place_inst(m: int, i: int) -> void:
	# an island instance as the shown tiles want it: hidden, moved down (the most any shown tile asks), or as built
	var key := Vector2i(m, i)
	var xf := _orig_xf(m, i)
	if inst_hidden.has(key):
		mms[m].mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * HIDE_SCALE), xf.origin))
	elif inst_drop.has(key):
		var dy := 0.0
		for t in inst_drop[key]:
			dy = maxf(dy, inst_drop[key][t])
		mms[m].mm.set_instance_transform(i, Transform3D(xf.basis, xf.origin - Vector3(0, dy, 0)))
	else:
		mms[m].mm.set_instance_transform(i, xf)


func _place_node(n: Node3D) -> void:
	n.visible = false if node_hidden.has(n) else vis0[n]
	if xf0.has(n):
		var dy := 0.0
		for t in node_drop.get(n, {}):
			dy = maxf(dy, node_drop[n][t])
		n.transform = xf0[n] if dy == 0.0 else Transform3D(xf0[n].basis, xf0[n].origin - Vector3(0, dy, 0))


func _show(t: String) -> void:
	nodes[t].visible = true
	_solid(t, true)
	var s = swap[t]
	for e in s.inst:
		var m: int = e[0]
		for i in e[1]:
			var key := Vector2i(m, i)
			inst_hidden[key] = inst_hidden.get(key, 0) + 1
			if inst_hidden[key] == 1:
				_place_inst(m, i)
	for e in s.get("drop", []):
		var m: int = e[0]
		for pair in e[1]:
			var key := Vector2i(m, pair[0])
			if not inst_drop.has(key):
				inst_drop[key] = {}
			inst_drop[key][t] = pair[1]
			_place_inst(m, pair[0])
	for n in s.nodes:
		node_hidden[n] = node_hidden.get(n, 0) + 1
		n.visible = false
	for e in s.get("pdrop", []):
		if not node_drop.has(e[0]):
			node_drop[e[0]] = {}
		node_drop[e[0]][t] = e[1]
		_place_node(e[0])
	state[t] = SHOWN
	_relower()
	events.append([frame, t, "show"])


func _hide(t: String) -> void:
	nodes[t].visible = false
	_solid(t, false)
	var s = swap[t]
	for e in s.inst:
		var m: int = e[0]
		for i in e[1]:
			var key := Vector2i(m, i)
			inst_hidden[key] -= 1
			if inst_hidden[key] <= 0:
				inst_hidden.erase(key)
				_place_inst(m, i)
	for e in s.get("drop", []):
		var m: int = e[0]
		for pair in e[1]:
			var key := Vector2i(m, pair[0])
			inst_drop[key].erase(t)
			if inst_drop[key].is_empty():
				inst_drop.erase(key)
			_place_inst(m, pair[0])
	for n in s.nodes:
		node_hidden[n] -= 1
		if node_hidden[n] <= 0:
			node_hidden.erase(n)
			_place_node(n)
	for e in s.get("pdrop", []):
		node_drop[e[0]].erase(t)
		if node_drop[e[0]].is_empty():
			node_drop.erase(e[0])
		_place_node(e[0])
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

func _over(t: String, x: float, z: float) -> bool:
	# a point over t's footprint: inside its rect (V9.10), or in a zero cell of its plate's give-way grid
	if give.has(t):
		return _gv(give[t], x, z) == 0.0
	return _inside(anchors.tiles[t].footprint_tile, x, z)


func _touches(t: String, bb: AABB) -> bool:
	if give.has(t):
		return _gmin(give[t], bb) == 0.0
	return _overlaps(anchors.tiles[t].footprint_tile, bb)


func centre_hidden(t: String) -> Dictionary:
	# island instances whose centre is over t's footprint that are hidden now, by kind
	var out := {"buildings": 0, "trees": 0, "rocks": 0, "lamps": 0, "other": 0}
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		for i in mm.instance_count:
			var xf := mm.get_instance_transform(i)
			if xf.basis.get_scale().x < 0.001 and _over(t, xf.origin.x, xf.origin.z):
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
	var fy := float(a.floor_y)
	var inst := 0
	var verts := 0
	var tris := 0
	var others: Array = []
	for m in mms.size():
		var mm: MultiMesh = mms[m].mm
		var box: AABB = mms[m].aabb
		for i in mm.instance_count:
			var xf := mm.get_instance_transform(i)
			if xf.basis.get_scale().x < 0.001:
				continue
			var bb: AABB = xf * box
			if bb.end.y > fy and _touches(t, bb):
				inst += 1
	for it in lowerables:
		if not it.node.is_visible_in_tree():
			continue
		var v: PackedVector3Array = it.node.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
		for p in v:
			if p.y > fy + 0.001 and _over(t, p.x, p.z):
				verts += 1
		if give.has(t):              # every triangle that may touch the plate must lie at or under the floor
			var d := _vertex_d(give[t], it)
			var idx: PackedInt32Array = it.index
			for k in range(0, idx.size() - 2, 3):
				var i0 := idx[k]
				var i1 := idx[k + 1]
				var i2 := idx[k + 2]
				var dm := maxf(d[i0], maxf(d[i1], d[i2]))
				if dm == INF or maxf(v[i0].y, maxf(v[i1].y, v[i2].y)) <= fy + 0.001:
					continue
				if dm <= maxf(_xz(v[i0], v[i1]), maxf(_xz(v[i1], v[i2]), _xz(v[i2], v[i0]))):
					tris += 1
	for n in props + embed_nodes:
		if n.is_visible_in_tree() and not (n is Label3D):
			var bb: AABB = n.global_transform * n.get_aabb()
			if bb.end.y > fy and _touches(t, bb):
				others.append(str(n.name))
	for n in labels + embed_nodes:
		if n is Label3D and n.is_visible_in_tree() and _over(t, n.global_position.x, n.global_position.z):
			others.append(str(n.name))
	return {"instances": inst, "vertices": verts, "triangles": tris, "nodes": others}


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
	for n in xf0:
		if n.transform != xf0[n]:
			return false
	return inst_hidden.is_empty() and node_hidden.is_empty() and inst_drop.is_empty() and node_drop.is_empty()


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
