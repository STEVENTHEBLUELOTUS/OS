# The island's ground (V9.12, island loop 2): one 4 m height grid (island_terrain.py) drawn and solid everywhere.
#
# Drawn: square patches of 16 x 16 cells that double in size with distance (Strugar's CDLOD): a patch's odd points slide
# onto its even ones as it nears its range's end, so levels meet without cracks or pops. One mesh, one draw call; the
# vertex shader reads the heights. Within 200 m the triangles drawn are the grid's own.
# Solid: Godot height-map shapes of 64 x 64 cells over the whole grid at load (0.5 ms each), cut into the same
# triangles; nothing streams, so there is no place without ground.
extends Node3D

const TERRAIN_BIT := 2
const PATCH := 16
const LEVELS := 6
const R0 := 200.0                      # patches of level L reach to R0 * 2^L (over 181 m: levels never skip one)
const CHUNK := 64

var error := ""
var stats := {}
var meta := {}
var h: PackedFloat32Array
var surf: PackedByteArray
var dry: PackedByteArray               # 0 wet .. 255 dry
var nx := 0
var nz := 0
var x0 := 0.0
var z0 := 0.0
var cell := 4.0
var sea_y := 3.5
var lakes: Array = []
var rivers: Array = []
var height_tex: ImageTexture
var surface_tex: ImageTexture
var normal_tex: ImageTexture
var waves_tex: ImageTexture            # where the sea's waves reach: 0 a lagoon .. 1 the open coast
var mat: ShaderMaterial
var mm: MultiMesh
var mmi: MultiMeshInstance3D
var bodies: Array = []
var shapes: Array = []
var lo: Array = []                     # level -> lowest point of each patch
var hi: Array = []
var wide: Array = []                   # level -> patches in x
var deep: Array = []                   # level -> patches in z
var picked: PackedFloat32Array
var count := 0
var eye := Vector3(INF, 0, 0)
var look := Vector3.ZERO
var pick_us := 0


func setup(world: World3D, dir: String, draw := true) -> void:
	var t0 := Time.get_ticks_msec()
	meta = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("terrain.json")))
	if meta == null or meta.get("format", "") != "edon-island-terrain/1":
		error = "no terrain in " + dir
		return
	nx = int(meta.nx)
	nz = int(meta.nz)
	x0 = meta.x0
	z0 = meta.z0
	cell = meta.cell
	sea_y = meta.sea_y
	var raw := FileAccess.get_file_as_bytes(dir.path_join("height.f32"))
	h = raw.to_float32_array()
	surf = FileAccess.get_file_as_bytes(dir.path_join("surface.u8"))
	dry = FileAccess.get_file_as_bytes(dir.path_join("dry.u8"))
	if h.size() != nx * nz or surf.size() != nx * nz:
		error = "terrain files do not hold %d x %d points" % [nx, nz]
		return
	var water: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("water.json")))
	lakes = water.lakes
	rivers = water.rivers
	_bounds(FileAccess.get_file_as_bytes(dir.path_join("bounds.f32")).to_float32_array())
	_solid(world)
	var t1 := Time.get_ticks_msec()
	if draw:
		_material(dir, raw)
		_mesh()
	stats = {"points": h.size(), "chunks": bodies.size(), "solid_ms": t1 - t0, "draw_ms": Time.get_ticks_msec() - t1}


func _exit_tree() -> void:
	for b in bodies:
		PhysicsServer3D.free_rid(b)
	for s in shapes:
		PhysicsServer3D.free_rid(s)


# ---------------------------------------------------------------------------------------------------------- the grid
func height(x: float, z: float) -> float:
	# the ground's height, on the triangles drawn and solid; NAN off the grid
	var u := (x - x0) / cell
	var w := (z - z0) / cell
	if u < 0.0 or w < 0.0 or u > nx - 1 or w > nz - 1:
		return NAN
	var i := mini(int(u), nx - 2)
	var j := mini(int(w), nz - 2)
	u -= i
	w -= j
	var k := j * nx + i
	var b := h[k + 1]
	var c := h[k + nx]
	if u + w <= 1.0:
		return h[k] + u * (b - h[k]) + w * (c - h[k])
	return h[k + nx + 1] + (1.0 - u) * (c - h[k + nx + 1]) + (1.0 - w) * (b - h[k + nx + 1])


func normal(x: float, z: float) -> Vector3:
	var e := cell
	return Vector3(height(x - e, z) - height(x + e, z), 2.0 * e, height(x, z - e) - height(x, z + e)).normalized()


func surface(x: float, z: float) -> int:
	var i := clampi(int(round((x - x0) / cell)), 0, nx - 1)
	var j := clampi(int(round((z - z0) / cell)), 0, nz - 1)
	return surf[j * nx + i]


func dryness(x: float, z: float) -> float:
	var i := clampi(int(round((x - x0) / cell)), 0, nx - 1)
	var j := clampi(int(round((z - z0) / cell)), 0, nz - 1)
	return dry[j * nx + i] / 255.0


func _solid(world: World3D) -> void:
	var ps := PhysicsServer3D
	var l := 0
	while PATCH << l < CHUNK:
		l += 1                                                   # the level whose patches are the chunks: their bounds
	for cz in range(0, nz - 1, CHUNK):
		for cx in range(0, nx - 1, CHUNK):
			var n := CHUNK + 1
			var d := PackedFloat32Array()
			for j in n:
				var a := (cz + j) * nx + cx
				d.append_array(h.slice(a, a + n))
			var q: int = (cz / CHUNK) * wide[l] + cx / CHUNK
			var s := ps.heightmap_shape_create()
			ps.shape_set_data(s, {"width": n, "depth": n, "heights": d, "min_height": lo[l][q], "max_height": hi[l][q]})
			var b := ps.body_create()
			ps.body_set_mode(b, PhysicsServer3D.BODY_MODE_STATIC)
			ps.body_set_collision_layer(b, 1 | TERRAIN_BIT)
			ps.body_set_collision_mask(b, 0)
			ps.body_add_shape(b, s)
			ps.body_set_state(b, PhysicsServer3D.BODY_STATE_TRANSFORM, Transform3D(Basis.from_scale(Vector3(cell, 1, cell)),
				Vector3(x0 + (cx + CHUNK / 2) * cell, 0, z0 + (cz + CHUNK / 2) * cell)))
			ps.body_set_space(b, world.space)
			shapes.append(s)
			bodies.append(b)


# ---------------------------------------------------------------------------------------------------------- drawing
func _bounds(b: PackedFloat32Array) -> void:
	var w := (nx - 1) / PATCH
	var d := (nz - 1) / PATCH
	var l0 := PackedFloat32Array()
	var h0 := PackedFloat32Array()
	l0.resize(w * d)
	h0.resize(w * d)
	for k in w * d:
		l0[k] = b[2 * k]
		h0[k] = b[2 * k + 1]
	lo = [l0]
	hi = [h0]
	wide = [w]
	deep = [d]
	for l in range(1, LEVELS):
		var w2 := (w + 1) / 2
		var d2 := (d + 1) / 2
		var l1 := PackedFloat32Array()
		var h1 := PackedFloat32Array()
		l1.resize(w2 * d2)
		h1.resize(w2 * d2)
		l1.fill(INF)
		h1.fill(-INF)
		for j in d:
			for i in w:
				var q := (j / 2) * w2 + i / 2
				l1[q] = minf(l1[q], lo[l - 1][j * w + i])
				h1[q] = maxf(h1[q], hi[l - 1][j * w + i])
		lo.append(l1)
		hi.append(h1)
		wide.append(w2)
		deep.append(d2)
		w = w2
		d = d2


func _material(dir: String, raw: PackedByteArray) -> void:
	mat = ShaderMaterial.new()
	mat.shader = load("res://isla/terrain.gdshader")
	height_tex = ImageTexture.create_from_image(Image.create_from_data(nx, nz, false, Image.FORMAT_RF, raw))
	surface_tex = ImageTexture.create_from_image(Image.create_from_data(nx, nz, false, Image.FORMAT_R8, surf))
	var n := Image.create_from_data(nx, nz, false, Image.FORMAT_RG8, FileAccess.get_file_as_bytes(dir.path_join("normal.rg8")))
	n.generate_mipmaps()
	mat.set_shader_parameter("height_tex", height_tex)
	mat.set_shader_parameter("surface_tex", surface_tex)
	normal_tex = ImageTexture.create_from_image(n)
	mat.set_shader_parameter("normal_tex", normal_tex)
	var ww := int(meta.waves[0])
	waves_tex = ImageTexture.create_from_image(Image.create_from_data(ww, int(meta.waves[1]), false, Image.FORMAT_R8,
		FileAccess.get_file_as_bytes(dir.path_join("waves.u8"))))
	if FileAccess.file_exists(dir.path_join("tint.rgb8")):
		var ti := Image.create_from_data(nx, nz, false, Image.FORMAT_RGB8, FileAccess.get_file_as_bytes(dir.path_join("tint.rgb8")))
		ti.resize(nx / 2, nz / 2, Image.INTERPOLATE_BILINEAR)
		ti.generate_mipmaps()
		mat.set_shader_parameter("tint_tex", ImageTexture.create_from_image(ti))
	if FileAccess.file_exists(dir.path_join("isla_shade.u8")):
		var sh := Image.create_from_data(nx, nz, false, Image.FORMAT_R8, FileAccess.get_file_as_bytes(dir.path_join("isla_shade.u8")))
		sh.generate_mipmaps()
		mat.set_shader_parameter("shade_tex", ImageTexture.create_from_image(sh))
	if FileAccess.file_exists(dir.path_join("isla_road.u8")):               # metres past a pavement's edge, + 8, of 16
		var ro := Image.create_from_data(nx, nz, false, Image.FORMAT_R8, FileAccess.get_file_as_bytes(dir.path_join("isla_road.u8")))
		ro.generate_mipmaps()
		mat.set_shader_parameter("road_tex", ImageTexture.create_from_image(ro))
	var tj: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("tiles.json")))
	var rgb := FileAccess.get_file_as_bytes(dir.path_join("tiles.rgb8"))
	var s := int(tj.size)
	var ims: Array[Image] = []
	var metres := PackedFloat32Array()
	for k in tj.tiles.size():
		var im := Image.create_from_data(s, s, false, Image.FORMAT_RGB8, rgb.slice(k * s * s * 3, (k + 1) * s * s * 3))
		im.generate_mipmaps()
		ims.append(im)
		metres.append(float(tj.tiles[k].metres))
	var arr := Texture2DArray.new()
	arr.create_from_images(ims)
	mat.set_shader_parameter("tiles", arr)
	# the soft copy is a texture of its own: the Compatibility renderer keeps one filter per texture
	var half: Array[Image] = []
	for im in ims:
		var small: Image = im.duplicate()
		small.clear_mipmaps()
		small.resize(s / 2, s / 2, Image.INTERPOLATE_BILINEAR)
		small.generate_mipmaps()
		half.append(small)
	var soft := Texture2DArray.new()
	soft.create_from_images(half)
	mat.set_shader_parameter("tiles_soft", soft)
	while metres.size() < 16:
		metres.append(4.0)
	mat.set_shader_parameter("tile_m", metres)
	mat.set_shader_parameter("grid", Vector4(x0, z0, cell, sea_y))
	mat.set_shader_parameter("size", Vector2i(nx, nz))
	mat.set_shader_parameter("r0", R0)


func _mesh() -> void:
	var v := PackedVector3Array()
	var idx := PackedInt32Array()
	for j in PATCH + 1:
		for i in PATCH + 1:
			v.append(Vector3(float(i) / PATCH, 0, float(j) / PATCH))
	for j in PATCH:
		for i in PATCH:
			var k := j * (PATCH + 1) + i
			idx.append_array([k, k + 1, k + PATCH + 1, k + 1, k + PATCH + 2, k + PATCH + 1])
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX] = v
	a[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	mm = MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = 1024
	mm.visible_instance_count = 0
	mmi = MultiMeshInstance3D.new()
	mmi.name = "ground"
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.custom_aabb = AABB(Vector3(x0, -60, z0), Vector3((nx - 1) * cell, 700, (nz - 1) * cell))
	add_child(mmi)
	picked.resize(1024 * 16)


func _process(_dt: float) -> void:
	var cam := get_viewport().get_camera_3d()
	if cam != null and mm != null:
		follow(cam)


func follow(cam: Camera3D) -> void:
	# the patches the camera sees; again only once it has moved or turned
	var p := cam.global_position
	var d := -cam.global_basis.z
	mat.set_shader_parameter("eye", p)
	if p.distance_squared_to(eye) < 1.0 and d.dot(look) > 0.9995:
		return
	eye = p
	look = d
	var t := Time.get_ticks_usec()
	var pl := cam.get_frustum()
	var slack := 12.0 + cam.far * 0.0                          # turned or moved a little since: patches just outside stay
	count = 0
	var l := LEVELS - 1
	for j in deep[l]:
		for i in wide[l]:
			_pick(l, i, j, pl, slack, false)
	mm.buffer = picked
	mm.visible_instance_count = count
	pick_us = Time.get_ticks_usec() - t


func _pick(l: int, i: int, j: int, pl: Array[Plane], slack: float, inside: bool) -> void:
	var w: int = wide[l]
	if i >= w or j >= deep[l]:
		return
	var s := PATCH * cell * (1 << l)
	var q := j * w + i
	var ax := x0 + i * s
	var az := z0 + j * s
	var ay: float = lo[l][q]
	var by: float = hi[l][q]
	if by == -INF:
		return
	if not inside:
		inside = true
		var c := Vector3(ax + s * 0.5, (ay + by) * 0.5, az + s * 0.5)
		var e := Vector3(s * 0.5, (by - ay) * 0.5, s * 0.5)
		for k in [2, 3, 4, 5]:                                   # left, top, right, bottom; near and far never cut the ground
			var n: Vector3 = pl[k].normal
			var r := absf(n.x) * e.x + absf(n.y) * e.y + absf(n.z) * e.z
			var g := pl[k].distance_to(c)
			if g > r + slack:
				return
			if g > -r - slack:
				inside = false
	if l > 0:
		var gx := maxf(maxf(ax - eye.x, eye.x - ax - s), 0.0)
		var gz := maxf(maxf(az - eye.z, eye.z - az - s), 0.0)
		var gy := maxf(maxf(ay - eye.y, eye.y - by), 0.0)
		var r := R0 * (1 << (l - 1))
		if gx * gx + gy * gy + gz * gz < r * r:
			_pick(l - 1, 2 * i, 2 * j, pl, slack, inside)
			_pick(l - 1, 2 * i + 1, 2 * j, pl, slack, inside)
			_pick(l - 1, 2 * i, 2 * j + 1, pl, slack, inside)
			_pick(l - 1, 2 * i + 1, 2 * j + 1, pl, slack, inside)
			return
	if count >= 1024:
		return
	var o := count * 16
	picked[o] = s
	picked[o + 1] = 0.0
	picked[o + 2] = 0.0
	picked[o + 3] = ax
	picked[o + 4] = 0.0
	picked[o + 5] = 1.0
	picked[o + 6] = 0.0
	picked[o + 7] = 0.0
	picked[o + 8] = 0.0
	picked[o + 9] = 0.0
	picked[o + 10] = s
	picked[o + 11] = az
	picked[o + 12] = float(l)
	count += 1


# ---------------------------------------------------------------------------------------------------------- what the QA asks
var dx: float:
	get: return cell
var dz: float:
	get: return cell
var solids := {}
var props: Array = []


func at(i: int, j: int) -> Vector3:
	return Vector3(x0 + i * cell, h[j * nx + i], z0 + j * cell)


func sync() -> void:
	pass                                                         # nothing here moves
