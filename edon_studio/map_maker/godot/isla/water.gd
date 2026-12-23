# The island's water (V9.12): the sea to the horizon, the lakes at their own levels, the rivers down their valleys. One
# shader: how deep the water is comes from the ground's own height grid, so shallows, foam and shores follow the land.
extends Node3D

const SEA_SIZE := 36000.0

var ground: Node
var sea: MeshInstance3D
var rects := {}                        # Vector2i(256 m cell) -> [[x0, z0, x1, z1, level], ...] of the lakes
var runs := {}                         # Vector2i(16 m cell) -> [x, z, half its width, level, ...] of the rivers' points
var stats := {}


func setup(g: Node3D, draw := true) -> void:
	ground = g
	var n := 0
	for lk in g.lakes:
		for r in lk.rects:
			var b := [g.x0 + r[0] * g.cell, g.z0 + r[1] * g.cell, g.x0 + r[2] * g.cell, g.z0 + r[3] * g.cell, float(lk.level)]
			for cx in range(int(floor(b[0] / 256.0)), int(floor(b[2] / 256.0)) + 1):
				for cz in range(int(floor(b[1] / 256.0)), int(floor(b[3] / 256.0)) + 1):
					rects.get_or_add(Vector2i(cx, cz), []).append(b)
			n += 1
	for r in g.rivers.size():
		var rv: Dictionary = g.rivers[r]
		for k in rv.x.size():
			var half: float = maxf(rv.l[k], rv.r[k])
			for cx in range(int(floor((rv.x[k] - half) / 16.0)), int(floor((rv.x[k] + half) / 16.0)) + 1):
				for cz in range(int(floor((rv.z[k] - half) / 16.0)), int(floor((rv.z[k] + half) / 16.0)) + 1):
					var key := Vector2i(cx, cz)
					if not runs.has(key):
						runs[key] = PackedFloat32Array()
					runs[key].append_array([rv.x[k], rv.z[k], half, rv.y[k]])
	stats = {"lakes": g.lakes.size(), "lake_rects": n, "rivers": g.rivers.size()}
	if not draw:
		return
	sea = MeshInstance3D.new()
	sea.name = "sea"
	var pm := PlaneMesh.new()
	pm.size = Vector2(SEA_SIZE, SEA_SIZE)
	sea.mesh = pm
	sea.position = Vector3(0, g.sea_y, 0)
	sea.material_override = _mat(false)
	sea.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(sea)
	var lm := _mat(false)
	lm.set_shader_parameter("calm", 1.0)
	for lk in g.lakes:
		var v := PackedVector3Array()
		for r in lk.rects:
			var a := Vector3(g.x0 + r[0] * g.cell, 0, g.z0 + r[1] * g.cell)
			var b := Vector3(g.x0 + r[2] * g.cell, 0, g.z0 + r[3] * g.cell)
			v.append_array([a, Vector3(b.x, 0, a.z), Vector3(a.x, 0, b.z), Vector3(b.x, 0, a.z), b, Vector3(a.x, 0, b.z)])
		_surface(v, PackedVector2Array(), Vector3(0, float(lk.level), 0), lm, 2500.0)
	var rm := _mat(true)
	for rv in g.rivers:
		var v := PackedVector3Array()
		var uv := PackedVector2Array()
		var m: int = rv.x.size()
		var run := 0.0
		var last_a := Vector3.ZERO
		var last_b := Vector3.ZERO
		for k in m:
			var p := Vector3(rv.x[k], rv.y[k], rv.z[k])
			var q := Vector3(rv.x[mini(k + 1, m - 1)], 0, rv.z[mini(k + 1, m - 1)])
			var o := Vector3(rv.x[maxi(k - 1, 0)], 0, rv.z[maxi(k - 1, 0)])
			var dir := (q - o).normalized()
			var side := Vector3(-dir.z, 0, dir.x)
			var a := p - side * float(rv.l[k])                   # each side ends just inside its bank
			var b := p + side * float(rv.r[k])
			if k > 0:
				var step := Vector2(p.x - rv.x[k - 1], p.z - rv.z[k - 1]).length()
				v.append_array([last_a, last_b, a, last_b, b, a])
				uv.append_array([Vector2(-1, run), Vector2(1, run), Vector2(-1, run + step), Vector2(1, run), Vector2(1, run + step), Vector2(-1, run + step)])
				run += step
			last_a = a
			last_b = b
		_surface(v, uv, Vector3.ZERO, rm, 1800.0)


func _surface(v: PackedVector3Array, uv: PackedVector2Array, at: Vector3, m: Material, far: float) -> void:
	if v.is_empty():
		return
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX] = v
	if not uv.is_empty():
		a[Mesh.ARRAY_TEX_UV] = uv
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	var mi := MeshInstance3D.new()
	mi.mesh = am
	mi.position = at
	mi.material_override = m
	mi.visibility_range_end = far
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)


func _mat(river: bool) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://isla/water.gdshader")
	m.set_shader_parameter("height_tex", ground.height_tex)
	m.set_shader_parameter("normal_tex", ground.normal_tex)
	m.set_shader_parameter("waves_tex", ground.waves_tex)
	m.set_shader_parameter("grid", Vector4(ground.x0, ground.z0, ground.cell, ground.sea_y))
	m.set_shader_parameter("size", Vector2i(ground.nx, ground.nz))
	m.set_shader_parameter("river", 1.0 if river else 0.0)
	return m


func level(x: float, z: float) -> float:
	# the water's surface at (x, z): a lake's own, a river's at its nearest point, else the sea's
	for b in rects.get(Vector2i(int(floor(x / 256.0)), int(floor(z / 256.0))), []):
		if x >= b[0] and x <= b[2] and z >= b[1] and z <= b[3] and ground.height(x, z) < b[4]:
			return b[4]
	var r: PackedFloat32Array = runs.get(Vector2i(int(floor(x / 16.0)), int(floor(z / 16.0))), PackedFloat32Array())
	var best := INF
	var y: float = ground.sea_y
	for k in range(0, r.size(), 4):
		var d := Vector2(r[k] - x, r[k + 1] - z).length()
		if d < best and d <= r[k + 2]:
			best = d
			y = maxf(r[k + 3], ground.sea_y)
	return y


func _process(_dt: float) -> void:
	var cam := get_viewport().get_camera_3d()
	if cam != null and sea != null:
		sea.position = Vector3(cam.global_position.x, ground.sea_y, cam.global_position.z)
