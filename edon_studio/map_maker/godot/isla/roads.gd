# The island's roads (V9.13, island loop 3): pavement, crossings, bridges, rails, made by island_road_mesh.py in squares of
# 128 m. What lies within NEAR of the hero (or the eye, when it is elsewhere) is drawn, within SOLID it is solid; bridges
# are drawn from DECK; farther off the ground's shader paints the roads (isla_road.u8). The network itself (isla_roadnet) is for the map, signs and drivers.
extends Node3D

const NEAR := 320.0
const KEEP := 370.0
const SOLID := 160.0
const SOFT := 220.0
const DECK := 900.0
const DECK_KEEP := 960.0
const ROAD_BIT := 8
const RAIL_BIT := 16                    # guard rails (also solid to everyone; a person can jump one)

var error := ""
var stats := {}
var ground: Node
var hero: Node3D                        # whoever needs solid roads: they follow it, or the eye when that is elsewhere
var chunk := 128.0
var index := {}                         # Vector2i -> {near: [...], deck: [...]}
var file: FileAccess
var mat: ShaderMaterial
var draw := true
var near := {}                          # Vector2i -> {mesh, body, shapes}
var deck := {}
var last := Vector3(INF, 0, 0)
var above := 0.0                         # metres the eye is over the ground, past a hill's worth
var busy := {}                          # squares a worker is reading: key -> [task, holder]
var width := PackedFloat32Array()
var nodes := PackedVector2Array()
var edges: Array = []                   # a, b, kind, first station, stations, ref, name, ring, mouth a, mouth b, bridges [first, last]
var at := PackedVector3Array()          # every road's stations, x y z
var build_ms := 0.0


func setup(g: Node, dir: String, draw_ := true) -> void:
	ground = g
	draw = draw_
	var j = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("isla_roads.json")))
	if j == null or j.get("format", "") != "edon-island-roads/1":
		error = "no roads in " + dir
		return
	chunk = float(j.chunk)
	for w in j.width:
		width.append(float(w))
	for k in j.chunks:
		var p: PackedStringArray = k.split(",")
		index[Vector2i(int(p[0]), int(p[1]))] = j.chunks[k]
	file = FileAccess.open(dir.path_join("isla_roads.bin"), FileAccess.READ)
	if file == null:
		error = "isla_roads.bin does not open"
		return
	var n = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("isla_roadnet.json")))
	for q in n.nodes:
		nodes.append(Vector2(q[0], q[1]))
	edges = n.edges
	at = _v3(FileAccess.get_file_as_bytes(dir.path_join("isla_roadnet.bin")))
	if draw:
		_material(dir)
	stats = {"squares": index.size(), "roads": edges.size(), "junctions": nodes.size(), "stations": at.size()}


func _exit_tree() -> void:
	for k in busy:
		WorkerThreadPool.wait_for_task_completion(busy[k][0])
	for d in [near, deck]:
		for k in d:
			_free(d[k])


static func _v3(b: PackedByteArray) -> PackedVector3Array:
	var head := PackedInt32Array([TYPE_PACKED_VECTOR3_ARRAY, b.size() / 12]).to_byte_array()
	head.append_array(b)
	return bytes_to_var(head)


static func _v2(b: PackedByteArray) -> PackedVector2Array:
	var head := PackedInt32Array([TYPE_PACKED_VECTOR2_ARRAY, b.size() / 8]).to_byte_array()
	head.append_array(b)
	return bytes_to_var(head)


func _material(dir: String) -> void:
	mat = ShaderMaterial.new()
	mat.shader = load("res://isla/road.gdshader")
	var tj: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("isla_road_tiles.json")))
	var rgb := FileAccess.get_file_as_bytes(dir.path_join("isla_road_tiles.rgb8"))
	var s := int(tj.size)
	var ims: Array[Image] = []
	var m := PackedVector2Array()
	for k in tj.tiles.size():
		var im := Image.create_from_data(s, s, false, Image.FORMAT_RGB8, rgb.slice(k * s * s * 3, (k + 1) * s * s * 3))
		im.generate_mipmaps()
		ims.append(im)
		m.append(Vector2(tj.tiles[k].metres[0], tj.tiles[k].metres[1]))
	var arr := Texture2DArray.new()
	arr.create_from_images(ims)
	mat.set_shader_parameter("tiles", arr)
	while m.size() < 12:
		m.append(Vector2(3, 3))
	mat.set_shader_parameter("tile_m", m)
	mat.set_shader_parameter("width", Vector4(width[0], width[1], width[2], width[3]))
	for p in ["shade_tex", "grid", "size"]:
		if ground.mat != null and ground.mat.get_shader_parameter(p) != null:
			mat.set_shader_parameter(p, ground.mat.get_shader_parameter(p))


# ---------------------------------------------------------------------------------------------------- squares
func _read(e: Array) -> Dictionary:
	# e: offset, bytes, raw bytes, vertices, indices, solid indices
	file.seek(int(e[0]))
	return _open(file.get_buffer(int(e[1])), e)


static func _open(z: PackedByteArray, e: Array) -> Dictionary:
	var raw := z.decompress(int(e[2]), FileAccess.COMPRESSION_DEFLATE)
	var nv := int(e[3])
	var ni := int(e[4])
	var o := nv * 12
	var out := {"p": _v3(raw.slice(0, o)), "uv": _v2(raw.slice(o, o + nv * 8)), "uv2": _v2(raw.slice(o + nv * 8, o + nv * 16)),
		"i": raw.slice(o + nv * 16, o + nv * 16 + ni * 4).to_int32_array()}
	var ns := int(e[5])
	var f := PackedVector3Array()
	var r := PackedVector3Array()
	f.resize(ns)
	r.resize(ni - ns)
	var p: PackedVector3Array = out.p
	var ix: PackedInt32Array = out.i
	for k in ns:
		f[k] = p[ix[k]]
	for k in ni - ns:
		r[k] = p[ix[ns + k]]
	out["solid"] = f
	out["rail"] = r
	return out


func _place(d: Dictionary, part: String) -> Dictionary:
	var t := Time.get_ticks_usec()
	var out := {"mesh": null, "bodies": [], "shapes": []}
	if draw:
		var a := []
		a.resize(Mesh.ARRAY_MAX)
		a[Mesh.ARRAY_VERTEX] = d.p
		a[Mesh.ARRAY_TEX_UV] = d.uv
		a[Mesh.ARRAY_TEX_UV2] = d.uv2                    # not custom arrays: this renderer reads one byte of their four
		a[Mesh.ARRAY_INDEX] = d.i
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
		var mi := MeshInstance3D.new()
		mi.mesh = am
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.name = part
		add_child(mi)
		out.mesh = mi
	out["faces"] = d.solid
	out["rails"] = d.rail
	build_ms = maxf(build_ms, (Time.get_ticks_usec() - t) / 1000.0)
	return out


func _solid(c: Dictionary) -> void:
	# its triangles as bodies: roads and bridges, and rails
	if not c.bodies.is_empty():
		return
	var ps := PhysicsServer3D
	for q in [[c.faces, 1 | ROAD_BIT], [c.rails, 1 | RAIL_BIT]]:
		if q[0].is_empty():
			continue
		var s := ps.concave_polygon_shape_create()
		ps.shape_set_data(s, {"faces": q[0], "backface_collision": false})
		var b := ps.body_create()
		ps.body_set_mode(b, PhysicsServer3D.BODY_MODE_STATIC)
		ps.body_set_collision_layer(b, q[1])
		ps.body_set_collision_mask(b, 0)
		ps.body_add_shape(b, s)
		ps.body_set_space(b, get_world_3d().space)
		c.shapes.append(s)
		c.bodies.append(b)


func _soft(c: Dictionary) -> void:
	for b in c.bodies:
		PhysicsServer3D.free_rid(b)
	for s in c.shapes:
		PhysicsServer3D.free_rid(s)
	c.bodies = []
	c.shapes = []


func _free(c: Dictionary) -> void:
	_soft(c)
	if c.mesh != null:
		c.mesh.queue_free()


func _far(k: Vector2i, p: Vector3) -> float:
	var dx := maxf(maxf(k.x * chunk - p.x, p.x - (k.x + 1) * chunk), 0.0)
	var dz := maxf(maxf(k.y * chunk - p.z, p.z - (k.y + 1) * chunk), 0.0)
	return sqrt(dx * dx + dz * dz + above * above)


func follow(p: Vector3, all := false, fly := false) -> void:
	# what is round p: one square a frame, or all of it now. fly: an eye in the air, for which height is distance too
	if not all and busy.is_empty() and p.distance_squared_to(last) < 16.0:
		return
	last = p
	var g: float = ground.height(p.x, p.z)
	above = maxf(p.y - g - 40.0, 0.0) if fly and not is_nan(g) else 0.0
	var todo := []
	for q in [["near", near, NEAR, KEEP], ["deck", deck, DECK, DECK_KEEP]]:
		if not draw:
			q[2] = SOLID
			q[3] = SOFT
		for k in q[1].keys():
			var f := _far(k, p)
			if f > q[3]:
				_free(q[1][k])
				q[1].erase(k)
			elif f <= SOLID:
				_solid(q[1][k])
			elif f > SOFT:
				_soft(q[1][k])
		var r := int(ceil(float(q[2]) / chunk))
		var c := Vector2i(floori(p.x / chunk), floori(p.z / chunk))
		for j in range(-r, r + 1):
			for i in range(-r, r + 1):
				var k := c + Vector2i(i, j)
				if index.has(k) and index[k].has(q[0]) and not q[1].has(k):
					var f := _far(k, p)
					if f <= q[2]:
						todo.append([f, k, q[0]])
	todo.sort_custom(func(a, b): return a[0] < b[0])
	for t in todo:
		var name: Array = [t[1], t[2]]
		if all:
			if busy.has(name):
				WorkerThreadPool.wait_for_task_completion(busy[name][0])
				_done(name)
			else:
				_take(t[1], t[2], _read(index[t[1]][t[2]]))
		elif not busy.has(name) and busy.size() < 3:
			var e: Array = index[t[1]][t[2]]
			file.seek(int(e[0]))
			var z := file.get_buffer(int(e[1]))
			var hold := {}
			busy[name] = [WorkerThreadPool.add_task(func(): hold["d"] = _open(z, e)), hold]
	if not all:
		for name in busy.keys():
			if WorkerThreadPool.is_task_completed(busy[name][0]):
				WorkerThreadPool.wait_for_task_completion(busy[name][0])
				_done(name)
				break


func _done(name: Array) -> void:
	var d: Dictionary = busy[name][1].d
	busy.erase(name)
	_take(name[0], name[1], d)


func _take(k: Vector2i, part: String, d: Dictionary) -> void:
	var into: Dictionary = near if part == "near" else deck
	if into.has(k):
		return
	var c := _place(d, part)
	into[k] = c
	if _far(k, last) <= SOLID:
		_solid(c)


func ready_at(p: Vector3, r := 60.0) -> bool:
	# whether everything within r of p is there to stand on
	var c := Vector2i(floori(p.x / chunk), floori(p.z / chunk))
	for j in range(-1, 2):
		for i in range(-1, 2):
			var k := c + Vector2i(i, j)
			if index.has(k) and _far(k, p) <= r:
				if index[k].has("near") and (not near.has(k) or near[k].bodies.is_empty()):
					return false
				if index[k].has("deck") and (not deck.has(k) or deck[k].bodies.is_empty()):
					return false
	return true


func _process(_dt: float) -> void:
	var cam := get_viewport().get_camera_3d() if draw else null
	if cam != null and (hero == null or hero.global_position.distance_to(cam.global_position) > 60.0):
		follow(cam.global_position, false, true)
	elif hero != null:
		follow(hero.global_position)


# ---------------------------------------------------------------------------------------------------- the network
func on_bridge(e: Array, k: int) -> bool:
	for d in e[10]:
		if k - int(e[3]) >= int(d[0]) and k - int(e[3]) <= int(d[1]):
			return true
	return false


func road_at(p: Vector3, most := 12.0) -> Dictionary:
	# the road whose middle is nearest p: {edge, station, off (metres from the middle), y}; {} if none within `most`
	_grid()
	var best := {}
	var bd := most
	var c := Vector2i(floori(p.x / 32.0), floori(p.z / 32.0))
	for j in range(-1, 2):
		for i in range(-1, 2):
			for k in cells.get(c + Vector2i(i, j), PackedInt32Array()):
				var a := at[k]
				var b := at[k + 1]
				var u := Vector2(b.x - a.x, b.z - a.z)
				var w := Vector2(p.x - a.x, p.z - a.z)
				var t := clampf(w.dot(u) / maxf(u.length_squared(), 1e-6), 0.0, 1.0)
				var d := (w - u * t).length()
				if d < bd:
					bd = d
					best = {"edge": of[k], "station": k, "t": t, "off": d, "y": lerpf(a.y, b.y, t)}
	return best


var cells := {}
var of := PackedInt32Array()


func _grid() -> void:
	if not cells.is_empty():
		return
	of.resize(at.size())
	for e in edges.size():
		var a := int(edges[e][3])
		var n := int(edges[e][4])
		for k in range(a, a + n):
			of[k] = e
			if k < a + n - 1:
				var m := (at[k] + at[k + 1]) * 0.5
				var c := Vector2i(floori(m.x / 32.0), floori(m.z / 32.0))
				if not cells.has(c):
					cells[c] = PackedInt32Array()
				cells[c].append(k)
