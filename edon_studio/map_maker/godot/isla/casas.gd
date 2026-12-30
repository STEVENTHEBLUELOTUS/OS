# A city's buildings at a person's scale (V9.14, island loop 4): island_casas.py's squares stood up under the tile's node,
# a mesh or a shape a slice. Walls and roofs are always drawn, what stands out of them within near_m, railings with a
# cut-out picture; the hero meets the solids. It takes the place of exterior_v2.gd for a tile that has the files; the plate
# stays, Sigma's street life (trees of 2 m, cars of 1.2 m, lamps of 1.5 m) makes room for the island's own trees and for
# lamps at the new scale. streamer.exterior = "v2" is the old city.
extends RefCounted

const DIR := "res://isla/ter"
const SIGN_RANGE := 90.0
const INK := {"pale": Color(0.98, 0.96, 0.88), "dark": Color(0.16, 0.14, 0.13)}

static var solid_mat: ShaderMaterial            # one of each for all cities
static var cut_mat: ShaderMaterial
static var ground_mat: ShaderMaterial           # the terrain's, and the roads' tiles: the city's ground is made of them
static var street_tiles: Texture2DArray
static var plants: Node3D                       # the island's plants: a city's trees are given to it while it is shown

var report := {}


static func prepare(ground: Node, roads: Node, dir := DIR, green: Node3D = null) -> bool:
	# once, at the start: the tiles every city shares. False: no baked cities here
	plants = green
	if not FileAccess.file_exists(dir.path_join("isla_casas_tiles.json")):
		return false
	if solid_mat != null:
		return true
	var tj: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("isla_casas_tiles.json")))
	var s := int(tj.size)
	var n: int = tj.names.size()
	var arrays := []
	for q in [["isla_casas_tiles.rgba8", 4, Image.FORMAT_RGBA8], ["isla_casas_mask.rg8", 2, Image.FORMAT_RG8]]:
		var raw := FileAccess.get_file_as_bytes(dir.path_join(q[0]))
		var ims: Array[Image] = []
		for k in n:
			var im := Image.create_from_data(s, s, false, q[2], raw.slice(k * s * s * q[1], (k + 1) * s * s * q[1]))
			im.generate_mipmaps()
			ims.append(im)
		var arr := Texture2DArray.new()
		arr.create_from_images(ims)
		arrays.append(arr)
	solid_mat = ShaderMaterial.new()
	solid_mat.shader = load("res://isla/casas.gdshader")
	cut_mat = ShaderMaterial.new()
	cut_mat.shader = load("res://isla/casas_corte.gdshader")
	for m: ShaderMaterial in [solid_mat, cut_mat]:
		m.set_shader_parameter("tiles", arrays[0])
		m.set_shader_parameter("mask", arrays[1])
	ground_mat = ground.mat
	if roads != null and roads.mat != null:
		street_tiles = roads.mat.get_shader_parameter("tiles")
	return true


static func drop() -> void:
	solid_mat = null
	cut_mat = null
	ground_mat = null
	street_tiles = null
	plants = null


static func _load(base: String, box: Dictionary) -> void:
	# on a worker: the city's files read, its squares inflated, its ground's picture made ready
	var j = JSON.parse_string(FileAccess.get_file_as_string(base + ".json"))
	if j == null or j.get("format", "") != "edon-island-casas/1":
		box["error"] = "no baked city in " + base
		return
	var f := FileAccess.open(base + ".bin", FileAccess.READ)
	if f == null:
		box["error"] = base + ".bin does not open"
		return
	var out := []
	for part in ["far", "near", "cut", "solid"]:
		for k in j.parts[part]:
			var e: Array = j.parts[part][k]
			f.seek(int(e[0]))
			var raw := f.get_buffer(int(e[1])).decompress(int(e[2]), FileAccess.COMPRESSION_DEFLATE)
			if raw.size() != int(e[2]):
				box["error"] = "%s %s does not inflate" % [part, k]
				return
			var name: String = k.replace(",", "_")
			if part == "solid":
				out.append([part, name, _v3(raw)])
				continue
			var nv := int(e[3])
			var a := []
			a.resize(Mesh.ARRAY_MAX)
			a[Mesh.ARRAY_VERTEX] = _v3(raw.slice(0, nv * 12))
			a[Mesh.ARRAY_TEX_UV] = _v2(raw.slice(nv * 12, nv * 20))
			a[Mesh.ARRAY_TEX_UV2] = _v2(raw.slice(nv * 20, nv * 28))
			a[Mesh.ARRAY_INDEX] = raw.slice(nv * 28, nv * 28 + int(e[4]) * 4).to_int32_array()
			out.append([part, name, a])
	var g: Dictionary = j.ground
	var im := Image.create_from_data(int(g.nx), int(g.nz), false, Image.FORMAT_RGBA8, FileAccess.get_file_as_bytes(DIR.path_join(g.file)))
	im.generate_mipmaps()
	box["ground"] = im
	var l: Dictionary = g.light
	box["light"] = Image.create_from_data(int(l.nx), int(l.nz), false, Image.FORMAT_RGH, FileAccess.get_file_as_bytes(DIR.path_join(l.file)))
	box["squares"] = out
	box["json"] = j


static func _v3(b: PackedByteArray) -> PackedVector3Array:
	var head := PackedInt32Array([TYPE_PACKED_VECTOR3_ARRAY, b.size() / 12]).to_byte_array()
	head.append_array(b)
	return bytes_to_var(head)


static func _v2(b: PackedByteArray) -> PackedVector2Array:
	var head := PackedInt32Array([TYPE_PACKED_VECTOR2_ARRAY, b.size() / 8]).to_byte_array()
	head.append_array(b)
	return bytes_to_var(head)


func run(n) -> void:
	var t0 := Time.get_ticks_usec()
	_phase(n, "casas_read")
	var box := {}
	var task := WorkerThreadPool.add_task(_load.bind(DIR.path_join("isla_casas_" + n.tile_name), box))
	while not WorkerThreadPool.is_task_completed(task):
		if n.slicer != null and n.slicer.budget_us > 0:
			await n.slicer.next()
		else:
			break
	WorkerThreadPool.wait_for_task_completion(task)
	if box.has("error"):
		report = {"error": box.error}
		push_error("casas: " + str(box.error))
		return
	var j: Dictionary = box.json
	if n._over(): await n.slicer.next()
	# Sigma's walls and roofs go, the road ribbons (they face down, nobody ever saw them; the streets are painted) and the
	# street life: walls, roofs, roads, trees, cars, lamps stand in this order (scan_tile_node.gd STREET)
	_phase(n, "casas_clear")
	var gone := 0
	var kids: Array = n.get_children()
	for k in kids.size():
		var c = kids[k]
		if c is MeshInstance3D and c.material_override is StandardMaterial3D and c.material_override.albedo_texture != null \
				and c.material_override.albedo_texture.resource_path.ends_with("facade_atlas.png"):
			for q in kids.slice(k, k + 6):
				if q is MeshInstance3D and q.name != "plate":
					n.remove_child(q)
					q.queue_free()
					gone += 1
			break
	var colours := PackedVector3Array()
	for c in j.paint:
		colours.append(Vector3(c[0], c[1], c[2]) / 255.0)
	while colours.size() < 64:
		colours.append(Vector3.ONE)
	if n._over(): await n.slicer.next()
	_phase(n, "casas_ground")
	var plan := ImageTexture.create_from_image(box.ground)
	if n._over(): await n.slicer.next()
	var shadow := ImageTexture.create_from_image(box.light)
	box.erase("ground")
	box.erase("light")
	if n._over(): await n.slicer.next()
	var g: Dictionary = j.ground
	var floor_mat := ShaderMaterial.new()
	floor_mat.shader = load("res://isla/suelo.gdshader")
	var walls: ShaderMaterial = solid_mat.duplicate()      # this city's own: its paints and its light
	var rails: ShaderMaterial = cut_mat.duplicate()
	for m: ShaderMaterial in [walls, rails, floor_mat]:
		m.set_shader_parameter("plan", plan)
		m.set_shader_parameter("shadow", shadow)
		m.set_shader_parameter("frame", _frame(g, j.origin))
		m.set_shader_parameter("frame_s", _frame(g.light, j.origin))
		m.set_shader_parameter("floor_y", float(j.origin[1]) + float(j.plate_y))
		if m != floor_mat:
			m.set_shader_parameter("paint", colours)
	_floor(n, floor_mat)
	# the squares
	var body := StaticBody3D.new()
	body.name = "collision_v3"
	body.set_meta("layer", 1)                          # solid only while the city is shown (tile_streamer._solid)
	body.collision_layer = 0
	n.add_child(body)
	var count := {"far": [0, 0], "near": [0, 0], "cut": [0, 0], "solid": [0, 0]}
	var near_m := float(j.near_m)
	for q in box.squares:
		if n._over(): await n.slicer.next()
		_phase(n, "casas_" + q[0])
		count[q[0]][0] += 1
		if q[0] == "solid":
			_shape(body, q[2])
			count.solid[1] += q[2].size() / 3
			continue
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, q[2])
		count[q[0]][1] += q[2][Mesh.ARRAY_INDEX].size() / 3
		var mi := MeshInstance3D.new()
		mi.name = "casas_%s_%s" % [q[0], q[1]]
		mi.mesh = am
		mi.material_override = rails if q[0] == "cut" else walls
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if q[0] != "far":
			mi.visibility_range_end = near_m
		n.add_child(mi)
		q[2] = null
	# the plate one walks on
	_phase(n, "casas_plate")
	var plate := 0
	for pv: PackedVector3Array in n.plate_flat:
		for f0 in range(0, pv.size(), 6144):
			if n._over(): await n.slicer.next()
			_shape(body, pv.slice(f0, mini(f0 + 6144, pv.size())))
		plate += pv.size() / 3
	# doors as v2 lists them, and the names on the walls
	_phase(n, "casas_signs")
	for d in j.doors:
		if n._over(): await n.slicer.next()
		var out := Vector3(d.out[0], 0, d.out[1])
		n.doors.append({"building": int(d.b), "name": d.name, "at": Vector3(d.at[0], d.at[1], d.at[2]), "out": out, "along": Vector3(-out.z, 0, out.x),
			"h": float(d.h), "w": float(d.w), "kind": d.kind, "step": float(d.step)})
	for s in j.signs:
		if n._over(): await n.slicer.next()
		_sign(n, s)
	n.held.clear()                                     # the old facades' pictures are no longer needed
	var green := []
	for q in j.get("plants", []):
		if n._over(): await n.slicer.next()
		green.append([q[0], n.position + Vector3(float(q[1]), float(j.plate_y), float(q[2])), float(q[3]), float(q[4])])
	if plants != null and not green.is_empty():
		var tile: String = n.tile_name
		n.visibility_changed.connect(func():
			if plants != null:
				plants.city_plants(tile, green if n.visible else []))
		n.tree_exiting.connect(func():
			if plants != null:
				plants.city_plants(tile, []))
		if n.visible:
			plants.city_plants(tile, green)
	report = {"exterior": "v3", "buildings": int(j.counts.buildings), "squares_triangles": count, "plate_triangles": plate, "meshes_replaced": gone,
		"doors": j.doors.size(), "signs": j.signs.size(), "plants": green.size(), "collision_shapes": body.get_child_count(), "ms_wall_clock": int((Time.get_ticks_usec() - t0) / 1000)}


static func _frame(g: Dictionary, origin: Array) -> Vector4:
	return Vector4(float(origin[0]) + float(g.x0), float(origin[2]) + float(g.z0), float(g.nx) * float(g.cell), float(g.nz) * float(g.cell))


func _floor(n, m: ShaderMaterial) -> void:
	m.set_shader_parameter("cobbles", n.tile_name == "vsj")
	if ground_mat != null:
		for p in ["surface_tex", "tint_tex", "shade_tex", "tiles", "tiles_soft", "tile_m", "grid", "size", "height_tex"]:
			m.set_shader_parameter(p, ground_mat.get_shader_parameter(p))
	m.set_shader_parameter("street_tiles", street_tiles)
	for c in n.get_children():
		if c is MeshInstance3D and c.name == "plate":
			for s in c.mesh.get_surface_count():
				c.mesh.surface_set_material(s, m)


func _shape(body: StaticBody3D, f: PackedVector3Array) -> void:
	var sh := ConcavePolygonShape3D.new()
	sh.backface_collision = true
	sh.set_faces(f)
	var cs := CollisionShape3D.new()
	cs.shape = sh
	body.add_child(cs)


func _sign(n, s: Dictionary) -> void:
	var l := Label3D.new()
	l.name = "sign_%d" % int(s.b)
	l.text = "\n".join(s.lines) if s.has("lines") else s.text	# a long name on a small wall: two lines
	l.font_size = 40
	l.outline_size = 0
	l.modulate = INK.get(s.get("ink", "pale"), INK.pale)
	var size: Vector2 = ThemeDB.fallback_font.get_multiline_string_size(l.text, HORIZONTAL_ALIGNMENT_LEFT, -1, l.font_size)
	l.pixel_size = minf(float(s.w) / maxf(size.x, 1.0), float(s.get("h", 0.3)) / maxf(size.y, 1.0) * 1.15)
	l.position = Vector3(s.at[0], s.at[1], s.at[2])
	var out := Vector3(s.out[0], 0, s.out[1])
	l.basis = Basis(Vector3.UP.cross(out), Vector3.UP, out)
	l.shaded = false
	l.double_sided = false
	l.visibility_range_end = SIGN_RANGE
	n.add_child(l)


func _phase(n, p: String) -> void:
	if n.slicer != null:
		n.slicer.phase = p
