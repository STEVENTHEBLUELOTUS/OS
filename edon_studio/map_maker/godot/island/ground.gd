# Edon island (V9.11.1, loop 1): the whole island solid, made from what is drawn.
#
# Round 2's island script draws the terrain, buildings, trees, rocks, lamps, piers, boats and landmarks and gives none
# of them collision. This node gives every one of them collision from the same data the island is drawn from, so
# nothing seen is walked through (water, road and coast strips, leaves and clouds apart) and nothing solid is unseen:
#  - terrain: its own triangles, in chunks of CHUNK x CHUNK grid cells, up-facing, one-sided. When the city streamer
#    swaps in the copy it lowers under a shown city, the chunks that copy changed get its triangles;
#  - buildings (box), trees (a trunk: the crown is leaves and is walked under), rocks (their drawn frustum), lamps
#    (post): one physics body per CELL m square, one shape per instance; an instance the streamer hides or lowers for a
#    city is switched off or moved with it;
#  - other solid meshes of the island (boxes and cylinders: piers, boats, landmarks, umbrella posts ...), the lakes'
#    discs, the falls and the round-11 San Juan inset left out;
#  - a shown city's edge: a bank from the plate's rim down to the ground beside it, so a person walks into the city
#    (its floor stands about a metre over the ground the streamer lowers around it). The city's own walls and floor are
#    made with the city (exterior_v2.gd), solid only while it is shown (tile_streamer.gd).
# Physics server bodies are used directly: 20,000 shapes as nodes would cost a node each. Godot 4.4.1 leaves a shape
# that is added to, or switched back on in, a body already in the world on a list it may never get to (40 physics frames
# measured: still not hit), so a body joins the world once its shapes are on it (_join) and a body whose shapes were
# switched or moved has its transform set again (_refresh), which registers them at once.
extends Node

const CHUNK := 8                # terrain grid cells along a chunk's side
const CELL := 250.0             # metres along a solids body's square
const TERRAIN_BIT := 2          # layer bit of the terrain only (rays that look for the ground alone)
const TRUNK_SHARE := 0.05       # trunk radius over crown radius
const TRUNK_MIN := 0.2
const TRUNK_MAX := 0.5
const BANK_W := 4.0             # the city bank's width at its narrowest
const BANK_MAX_W := 14.0
const BANK_SLOPE := 0.55        # tan of the steepest bank (29 degrees): wider where the ground beside is lower
const GONE := 0.01              # an instance scaled below this is hidden

var world: World3D
var streamer: Node
var verts: PackedVector3Array          # the terrain as drawn now
var nx := 0
var nz := 0
var x0 := 0.0
var z0 := 0.0
var dx := 0.0                          # mean spacing; the columns and rows themselves are rounded to 0.1 m
var dz := 0.0
var xs := PackedFloat64Array()         # each column's x and each row's z, as drawn
var zs := PackedFloat64Array()
var chunks: Array = []                 # {body, shape, idx}
var vert_chunks: Array = []            # vertex -> chunk indices that use it
var solids := {}                       # Vector2i(multimesh, instance) -> [body, shape index]
var props := {}                        # node -> [body, shape index, shape RID, local transform]
var cell_bodies := {}                  # Vector2i -> body RID
var shared := {}                       # shape key -> shape RID
var rids: Array = []
var bodies: Array = []                 # made and not yet in the world
var seen := 0
var touched := {}                      # tile -> {inst: {key: true}, nodes: {node: true}, chunks: {index: true}}
var banks := {}                        # tile -> its bank node
var stats := {}
var error := ""


func setup(w: World3D, st: Node, skip: Callable) -> void:
	world = w
	streamer = st
	if streamer.layout_error != "" or streamer.terrain_l < 0:
		error = "the streamer could not read the island: %s" % (streamer.layout_error if streamer.layout_error != "" else "no terrain")
		return
	var it = streamer.lowerables[streamer.terrain_l]
	verts = it.verts
	_read_grid()
	if error != "":
		return
	_build_terrain(it.index)
	_build_instances()
	_build_props(skip)
	_join()
	process_physics_priority = -10                 # before the hero moves


func _exit_tree() -> void:
	for r in rids:
		PhysicsServer3D.free_rid(r)
	rids.clear()


func _new_body(layer: int) -> RID:
	var b := PhysicsServer3D.body_create()
	PhysicsServer3D.body_set_mode(b, PhysicsServer3D.BODY_MODE_STATIC)
	PhysicsServer3D.body_set_collision_layer(b, layer)
	PhysicsServer3D.body_set_collision_mask(b, 0)
	rids.append(b)
	bodies.append(b)
	return b


func _join() -> void:
	for b in bodies:
		PhysicsServer3D.body_set_space(b, world.space)
	bodies.clear()


static func _refresh(changed_bodies: Dictionary) -> void:
	for b in changed_bodies:
		PhysicsServer3D.body_set_state(b, PhysicsServer3D.BODY_STATE_TRANSFORM, Transform3D.IDENTITY)


func _read_grid() -> void:
	nx = 1
	while nx < verts.size() and is_equal_approx(verts[nx].z, verts[0].z):
		nx += 1
	nz = verts.size() / nx
	if nx * nz != verts.size() or nx < 2 or nz < 2:
		error = "terrain is not a grid (%d vertices, first row %d)" % [verts.size(), nx]
		return
	x0 = verts[0].x
	z0 = verts[0].z
	dx = (verts[nx - 1].x - x0) / (nx - 1)
	dz = (verts[(nz - 1) * nx].z - z0) / (nz - 1)
	for i in nx:
		xs.append(verts[i].x)
	for j in nz:
		zs.append(verts[j * nx].z)


static func _line(v: PackedFloat64Array, first: float, step: float, p: float) -> int:
	# the grid interval p lies in (-1 outside)
	var n := v.size()
	if p < v[0] or p > v[n - 1]:
		return -1
	var i := clampi(int(floor((p - first) / step)), 0, n - 2)
	while i > 0 and p < v[i]:
		i -= 1
	while i < n - 2 and p > v[i + 1]:
		i += 1
	return i


func height(x: float, z: float, v: PackedVector3Array = PackedVector3Array()) -> float:
	# the drawn terrain's height at (x, z) (NAN off the grid), on the triangle that is drawn there
	var i := _line(xs, x0, dx, x)
	var j := _line(zs, z0, dz, z)
	if i < 0 or j < 0:
		return NAN
	var q := verts if v.is_empty() else v
	var fu := (x - xs[i]) / (xs[i + 1] - xs[i])
	var fw := (z - zs[j]) / (zs[j + 1] - zs[j])
	var k := j * nx + i
	var h10 := q[k + 1].y
	var h01 := q[k + nx].y
	if fu + fw <= 1.0:
		var h00 := q[k].y
		return h00 + fu * (h10 - h00) + fw * (h01 - h00)
	var h11 := q[k + nx + 1].y
	return h11 + (1.0 - fu) * (h01 - h11) + (1.0 - fw) * (h10 - h11)


func _build_terrain(index: PackedInt32Array) -> void:
	var cw := (nx - 1 + CHUNK - 1) / CHUNK
	var per := []
	per.resize(cw * ((nz - 1 + CHUNK - 1) / CHUNK))
	for k in per.size():
		per[k] = PackedInt32Array()
	vert_chunks.resize(verts.size())
	var bad := 0
	for t in range(0, index.size(), 3):
		var a := index[t]
		var b := index[t + 1]
		var c := index[t + 2]
		var m := mini(a, mini(b, c))
		var i := m % nx
		var j := m / nx
		if a == m + 1 or b == m + 1 or c == m + 1:
			pass                                          # the cell's lower triangle: (v, v+nx, v+1)
		elif a == m + nx - 1 or b == m + nx - 1 or c == m + nx - 1:
			i -= 1                                        # the upper one: (v+1, v+nx, v+nx+1)
		else:
			bad += 1
			continue
		# Godot's plane normal (a - c) x (a - b): make it point up
		var pa := verts[a]
		var pb := verts[b]
		var pc := verts[c]
		if (pa.z - pc.z) * (pa.x - pb.x) - (pa.x - pc.x) * (pa.z - pb.z) < 0.0:
			var s := b
			b = c
			c = s
		var k := (j / CHUNK) * cw + i / CHUNK
		per[k].append(a)
		per[k].append(b)
		per[k].append(c)
	if bad > 0:
		error = "%d terrain triangles off the grid's pattern" % bad
		return
	var tris := 0
	for idx: PackedInt32Array in per:
		if idx.is_empty():
			continue
		var sh := PhysicsServer3D.concave_polygon_shape_create()
		rids.append(sh)
		PhysicsServer3D.shape_set_data(sh, {"faces": _faces(idx, verts), "backface_collision": false})
		var body := _new_body(1 | TERRAIN_BIT)
		PhysicsServer3D.body_add_shape(body, sh)
		var c := chunks.size()
		chunks.append({"body": body, "shape": sh, "idx": idx})
		tris += idx.size() / 3
		for v in idx:
			if vert_chunks[v] == null:
				vert_chunks[v] = {}
			vert_chunks[v][c] = true
	stats["terrain_chunks"] = chunks.size()
	stats["terrain_triangles"] = tris


static func _faces(idx: PackedInt32Array, v: PackedVector3Array) -> PackedVector3Array:
	var f := PackedVector3Array()
	f.resize(idx.size())
	for k in idx.size():
		f[k] = v[idx[k]]
	return f


func _cell_body(p: Vector3) -> RID:
	var key := Vector2i(int(floor(p.x / CELL)), int(floor(p.z / CELL)))
	if not cell_bodies.has(key):
		cell_bodies[key] = _new_body(1)
	return cell_bodies[key]


func _shape(key: String, kind: int, data) -> RID:
	if not shared.has(key):
		var sh: RID
		match kind:
			0: sh = PhysicsServer3D.box_shape_create()
			1: sh = PhysicsServer3D.cylinder_shape_create()
			_: sh = PhysicsServer3D.convex_polygon_shape_create()
		PhysicsServer3D.shape_set_data(sh, data)
		rids.append(sh)
		shared[key] = sh
	return shared[key]


func _build_instances() -> void:
	var n := {"buildings": 0, "trees": 0, "rocks": 0, "lamps": 0, "hidden": 0}
	for m in streamer.mms.size():
		var it = streamer.mms[m]
		var kind: String = it.kind
		if kind == "other":
			continue
		var pts := PackedVector3Array()
		if kind == "rocks":
			pts = _unique(it.mm.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX])
		for i in it.mm.instance_count:
			var xf: Transform3D = streamer._orig_xf(m, i)
			var body := _cell_body(xf.origin)
			var at := PhysicsServer3D.body_get_shape_count(body)
			var s := xf.basis.get_scale()
			match kind:
				"buildings":
					var hx := snappedf(s.x * 0.5, 0.05)
					var hy := snappedf(s.y * 0.5, 0.05)
					var hz := snappedf(s.z * 0.5, 0.05)
					PhysicsServer3D.body_add_shape(body, _shape("b%.2f,%.2f,%.2f" % [hx, hy, hz], 0, Vector3(hx, hy, hz)),
						Transform3D(xf.basis.orthonormalized(), xf.origin))
				"trees":
					var r := snappedf(clampf(s.x * TRUNK_SHARE, TRUNK_MIN, TRUNK_MAX), 0.05)
					var h := snappedf(s.y * 2.0, 0.5)
					PhysicsServer3D.body_add_shape(body, _shape("t%.2f,%.1f" % [r, h], 1, {"radius": r, "height": h}),
						Transform3D(Basis(), xf.origin))
				"rocks":
					var q := PackedVector3Array()
					for p in pts:
						q.append(xf.basis * p)
					PhysicsServer3D.body_add_shape(body, _shape("r%d_%d" % [m, i], 2, q), Transform3D(Basis(), xf.origin))
				"lamps":
					var c: CylinderMesh = it.mm.mesh
					var lr := maxf(c.top_radius, c.bottom_radius) * s.x
					PhysicsServer3D.body_add_shape(body, _shape("l%.2f,%.2f" % [lr, c.height * s.y], 1,
						{"radius": lr, "height": c.height * s.y}), Transform3D(Basis(), xf.origin))
			solids[Vector2i(m, i)] = [body, at]
			n[kind] = int(n.get(kind, 0)) + 1
	stats["instances"] = n


static func _unique(v: PackedVector3Array) -> PackedVector3Array:
	var seen_v := {}
	var out := PackedVector3Array()
	for p in v:
		var k := p.snapped(Vector3(0.001, 0.001, 0.001))
		if not seen_v.has(k):
			seen_v[k] = true
			out.append(p)
	return out


func _build_props(skip: Callable) -> void:
	var boxes := 0
	var cyls := 0
	var skipped := 0
	for n: MeshInstance3D in streamer.props:
		if skip.is_valid() and skip.call(n):
			skipped += 1
			continue
		var g := n.global_transform
		var body := _cell_body(g.origin)
		var at := PhysicsServer3D.body_get_shape_count(body)
		var rot := Transform3D(g.basis.orthonormalized(), g.origin)
		var sh: RID
		if n.mesh is BoxMesh:
			sh = _shape("p%d" % n.get_instance_id(), 0, (n.mesh as BoxMesh).size * g.basis.get_scale() * 0.5)
			boxes += 1
		elif n.mesh is CylinderMesh:
			var pts := PackedVector3Array()
			var s := g.basis.get_scale()
			for p in _unique(n.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]):
				pts.append(p * s)
			sh = _shape("p%d" % n.get_instance_id(), 2, pts)
			cyls += 1
		else:
			skipped += 1                                  # clouds (spheres), planes (water)
			continue
		PhysicsServer3D.body_add_shape(body, sh, rot)
		props[n] = [body, at, rot]
	stats["props"] = {"boxes": boxes, "cylinders": cyls, "skipped": skipped, "bodies": cell_bodies.size()}


# ---------------------------------------------------------------------------- cities shown and hidden
func _physics_process(_dt: float) -> void:
	sync()


func sync() -> void:
	# follow the streamer's shows and hides since the last call (call before moving anything on a frame that may show)
	if error != "" or streamer.events.size() == seen:
		return
	var changed := {}
	var moved := {}
	var flips := false
	for e in streamer.events.slice(seen):
		if e[2] == "show" or e[2] == "hide":
			flips = true
			var t: String = e[1]
			if e[2] == "show" and streamer.swap.has(t):          # gone again already: hidden and freed since
				touched[t] = _touched(t)
			for k in touched.get(t, {}).get("chunks", {}):
				changed[k] = true
			for key in touched.get(t, {}).get("inst", {}):
				_sync_instance(key, moved)
			for n in touched.get(t, {}).get("nodes", {}):
				_sync_prop(n, moved)
	seen = streamer.events.size()
	if flips:
		_refresh(moved)
		_sync_terrain(changed)
		for t in streamer.shown_tiles():
			_bank(t)


func _touched(t: String) -> Dictionary:
	var out := {"inst": {}, "nodes": {}, "chunks": {}}
	var s = streamer.swap[t]
	for e in s.inst:
		for i in e[1]:
			out.inst[Vector2i(e[0], i)] = true
	for e in s.get("drop", []):
		for pair in e[1]:
			out.inst[Vector2i(e[0], pair[0])] = true
	for n in s.nodes:
		out.nodes[n] = true
	for e in s.get("pdrop", []):
		out.nodes[e[0]] = true
	for e in s.low:
		if e[0] == streamer.terrain_l:
			for v in e[1]:
				if vert_chunks[v] != null:
					for c in vert_chunks[v]:
						out.chunks[c] = true
	return out


func _sync_instance(key: Vector2i, moved: Dictionary) -> void:
	if not solids.has(key):
		return
	var s: Array = solids[key]
	moved[s[0]] = true
	var xf: Transform3D = streamer.mms[key.x].mm.get_instance_transform(key.y)
	var gone := xf.basis.get_scale().x < GONE
	PhysicsServer3D.body_set_shape_disabled(s[0], s[1], gone)
	if not gone:
		var old := PhysicsServer3D.body_get_shape_transform(s[0], s[1])
		PhysicsServer3D.body_set_shape_transform(s[0], s[1], Transform3D(old.basis, xf.origin))


func _sync_prop(n, moved: Dictionary) -> void:
	if not is_instance_valid(n) or not props.has(n):         # labels and the old San Juan inset have no collision
		return
	var s: Array = props[n]
	moved[s[0]] = true
	PhysicsServer3D.body_set_shape_disabled(s[0], s[1], not n.visible)
	PhysicsServer3D.body_set_shape_transform(s[0], s[1], Transform3D(s[2].basis, n.global_position))


func _sync_terrain(changed: Dictionary) -> void:
	var mesh: ArrayMesh = streamer.lowerables[streamer.terrain_l].node.mesh
	verts = mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	for k in changed:
		var c: Dictionary = chunks[k]
		PhysicsServer3D.shape_set_data(c.shape, {"faces": _faces(c.idx, verts), "backface_collision": false})
	stats["terrain_syncs"] = int(stats.get("terrain_syncs", 0)) + 1


# ---------------------------------------------------------------------------- the city's bank
func _bank(t: String) -> void:
	# From every edge of the plate's rim (its skirt's top edges, walked with the outside on a known side) a sloped
	# strip down to the drawn ground beside it, grass from the plate's own ground past the photo, solid.
	var n: Node3D = streamer.nodes[t]
	if banks.has(t) and is_instance_valid(banks[t]):
		banks[t].queue_free()
		banks.erase(t)
	var plate: MeshInstance3D = null
	for c in n.get_children():
		if c is MeshInstance3D and c.name == "plate":
			plate = c
	if plate == null:
		return
	var edges := []                                        # [a, b, outward] in world space
	var grass: Material = null
	for s in plate.mesh.get_surface_count():
		var arr: Array = plate.mesh.surface_get_arrays(s)
		var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
		if nn.is_empty():
			continue
		if absf(nn[0].y) > 0.5:
			grass = plate.mesh.surface_get_material(s)         # the last ground surface: the grass past the city photo
			continue
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		for q in range(0, v.size(), 6):                    # [a, b_low, b, a, a_low, b_low]
			edges.append([n.global_transform * v[q], n.global_transform * v[q + 2],
				(n.global_transform.basis * nn[q]).normalized()])
	if edges.is_empty():
		return
	var corner := {}                                       # rim corner -> sum of its edges' outward directions
	for e in edges:
		for p in [e[0], e[1]]:
			var k := (p as Vector3).snapped(Vector3(0.01, 1.0, 0.01))
			corner[k] = corner.get(k, Vector3.ZERO) + e[2]
	var outer := {}                                        # rim corner -> foot of the bank
	for e in edges:
		for p: Vector3 in [e[0], e[1]]:
			var k := p.snapped(Vector3(0.01, 1.0, 0.01))
			if outer.has(k):
				continue
			var d: Vector3 = corner[k]
			d.y = 0.0
			if d.length() < 0.05:
				d = e[2]
			d = d.normalized()
			var w := BANK_W
			var foot := p + d * w
			for tries in 6:
				var g := height(foot.x, foot.z)
				if is_nan(g):
					break
				foot.y = g - 0.05
				var need := absf(p.y - foot.y) / BANK_SLOPE
				if need <= w + 0.01:
					break
				w = minf(maxf(need, w + 1.0), BANK_MAX_W)
				foot = p + d * w
			outer[k] = foot
	var v := PackedVector3Array()
	var nrm := PackedVector3Array()
	var uv := PackedVector2Array()
	for e in edges:
		var a: Vector3 = e[0]
		var b: Vector3 = e[1]
		var fa: Vector3 = outer[a.snapped(Vector3(0.01, 1.0, 0.01))]
		var fb: Vector3 = outer[b.snapped(Vector3(0.01, 1.0, 0.01))]
		for tri in [[a, fa, fb], [a, fb, b]]:
			var up: Vector3 = (tri[0] - tri[2]).cross(tri[0] - tri[1])     # Godot's front side
			if up.y < 0.0:
				tri = [tri[0], tri[2], tri[1]]
				up = -up
			up = up.normalized() if up.length() > 1e-6 else Vector3.UP
			for p: Vector3 in tri:
				v.append(p)
				nrm.append(up)
				uv.append(Vector2(p.x, p.z) / 6.0)
	var bank := MeshInstance3D.new()
	bank.name = "bank"
	bank.top_level = true                                  # its vertices are in world space
	var mesh := ArrayMesh.new()
	var arr2 := []
	arr2.resize(Mesh.ARRAY_MAX)
	arr2[Mesh.ARRAY_VERTEX] = v
	arr2[Mesh.ARRAY_NORMAL] = nrm
	arr2[Mesh.ARRAY_TEX_UV] = uv
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr2)
	mesh.surface_set_material(0, grass)
	bank.mesh = mesh
	var body := StaticBody3D.new()
	body.name = "bank_solid"
	body.collision_layer = 1
	var cs := CollisionShape3D.new()
	var sh := ConcavePolygonShape3D.new()
	sh.set_faces(v)
	cs.shape = sh
	body.add_child(cs)
	bank.add_child(body)
	n.add_child(bank)
	banks[t] = bank
	stats["bank_" + t] = {"edges": edges.size(), "triangles": v.size() / 3}


func rim(t: String) -> Array:
	# the shown city's rim edges [a, b, outward] (the QA walks across them)
	var n: Node3D = streamer.nodes.get(t)
	var out := []
	if n == null:
		return out
	for c in n.get_children():
		if c is MeshInstance3D and c.name == "plate":
			for s in c.mesh.get_surface_count():
				var arr: Array = c.mesh.surface_get_arrays(s)
				var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
				if nn.is_empty() or absf(nn[0].y) > 0.5:
					continue
				var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
				for q in range(0, v.size(), 6):
					out.append([n.global_transform * v[q], n.global_transform * v[q + 2],
						(n.global_transform.basis * nn[q]).normalized()])
	return out
