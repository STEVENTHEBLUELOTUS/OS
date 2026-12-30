# The island's plants (V9.12): isla_plants.u8 holds one byte per 4 m cell (island_plants.py); a plant's place, turn and
# size come from its cell's number, so the same half million plants stand here every time and nothing else is stored.
#   drawn  the eye's surroundings in chunks of 16 x 16 cells: trees as models to NEAR and as pictures to FAR, shrubs and
#          stones to SHRUB, one MultiMesh a kind; grass tufts are placed by their shader (tufts.gdshader)
#   solid  trunks (cylinders) and stones (their own points) in the chunks round whatever solid_round() is told of
# V9.14: a city brings its own trees while it is shown (city_plants(), island_casas.py), drawn and solid like the rest.
extends Node3D

const CH := 16
const NEAR := 95.0
const FAR := 440.0
const SHRUB := 125.0
const SOLID := 80.0
const PLANT_BIT := 4                   # their own layer: the hero meets them, the camera's arm does not
const SLICE_US := 2500                 # growing chunks, this much a frame
const TRUNK_H := 3.2
const TUFTS := 56

var ground: Node
var map: PackedByteArray
var kinds: Array = []
var size_m := 64.0
var grown := {}                        # Vector2i chunk -> {kind: 12 floats a plant}
var solid := {}                        # Vector2i chunk -> body RID
var cyl := {}                          # radius in cm -> shape
var hull := {}                         # kind -> shape
var city := {}                         # tile -> {Vector2i chunk: [[kind, place, turn, size], ...]}
var near_mm := {}
var far_mm := {}
var mats: Array = []
var eye_chunk := Vector2i(1 << 30, 0)
var solid_chunk := Vector2i(1 << 30, 0)
var filled := false                    # every chunk in range is grown and shown
var stats := {}
var error := ""
var hero: Node3D                       # the player: leaves between the camera and them open up


func setup(g: Node3D, dir: String, draw := true) -> void:
	ground = g
	map = FileAccess.get_file_as_bytes(dir.path_join("isla_plants.u8"))
	var meta = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("isla_plants.json")))
	if meta == null or map.size() != g.nx * g.nz:
		error = "no plants for this terrain in " + dir
		return
	kinds = meta.kinds
	size_m = CH * g.cell
	var blob := FileAccess.get_file_as_bytes(dir.path_join("isla_plants.bin"))
	for k in kinds.size():
		if String(kinds[k].name) in ["piedra", "pena"]:
			var v := _floats(blob, k)
			var pts := PackedVector3Array()
			for q in range(0, v.size(), 10):
				pts.append(Vector3(v[q], v[q + 1], v[q + 2]))
			hull[k] = PhysicsServer3D.convex_polygon_shape_create()
			PhysicsServer3D.shape_set_data(hull[k], _unique(pts))
	if draw:
		_drawing(meta, dir, blob)
	stats = {"kinds": kinds.size(), "cells": map.size() - map.count(0)}


func _exit_tree() -> void:
	for c in solid:
		PhysicsServer3D.free_rid(solid[c])
	for r in cyl:
		PhysicsServer3D.free_rid(cyl[r])
	for k in hull:
		PhysicsServer3D.free_rid(hull[k])


# ---------------------------------------------------------------------------------------------- one plant
static func mix(i: int, j: int) -> int:
	# the cell's own number, 32 bits: the same in island_plants.py
	var h := (i * 374761393 + j * 668265263) & 0xffffffff
	h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
	return h ^ (h >> 16)


func stand(i: int, j: int) -> Array:
	# [where the plant of cell (i, j) stands, its turn, its size]
	var h := mix(i, j)
	var x: float = ground.x0 + (i + 0.15 + 0.7 * (h & 255) / 255.0) * ground.cell
	var z: float = ground.z0 + (j + 0.15 + 0.7 * (h >> 8 & 255) / 255.0) * ground.cell
	return [Vector3(x, ground.height(x, z), z), (h >> 16 & 255) / 255.0 * TAU, 0.78 + 0.5 * (h >> 24 & 255) / 255.0]


func city_plants(tile: String, list: Array) -> int:
	# a city's own trees and bushes, [kind's name, place, turn, size] each, from now on; an empty list: they are gone
	var touched := {}
	for c in city.get(tile, {}):
		touched[c] = true
	city.erase(tile)
	var by := {}
	var n := 0
	for q in list:
		for k in kinds.size():
			if kinds[k].name == q[0]:
				var c := chunk_of(q[1])
				if not by.has(c):
					by[c] = []
				by[c].append([k, q[1], float(q[2]), float(q[3])])
				touched[c] = true
				n += 1
				break
	if n > 0:
		city[tile] = by
	for c in touched:                                             # grown and hardened again when next looked at
		grown.erase(c)
		if solid.has(c):
			PhysicsServer3D.free_rid(solid[c])
			solid.erase(c)
	if not touched.is_empty():
		filled = false
		eye_chunk = Vector2i(1 << 30, 0)
		solid_chunk = Vector2i(1 << 30, 0)
	return n


func _own(c: Vector2i) -> Array:
	var out := []
	for t in city:
		out.append_array(city[t].get(c, []))
	return out


static func _row(out: Dictionary, k: int, p: Vector3, turn: float, s: float) -> void:
	var a := cos(turn) * s
	var b := sin(turn) * s
	if not out.has(k):
		out[k] = PackedFloat32Array()
	out[k].append_array([a, 0.0, b, p.x, 0.0, s, 0.0, p.y, -b, 0.0, a, p.z])


func _grow(c: Vector2i) -> Dictionary:
	var out := {}
	for q in _own(c):
		_row(out, q[0], q[1], q[2], q[3])
	var nx: int = ground.nx
	for j in range(maxi(0, c.y * CH), mini(ground.nz - 1, (c.y + 1) * CH)):
		for i in range(maxi(0, c.x * CH), mini(nx - 1, (c.x + 1) * CH)):
			var k := map[j * nx + i]
			if k == 0:
				continue
			var s := stand(i, j)
			_row(out, k - 1, s[0], s[1], s[2])
	return out


func chunk_of(p: Vector3) -> Vector2i:
	return Vector2i(int(floor((p.x - ground.x0) / size_m)), int(floor((p.z - ground.z0) / size_m)))


func _within(p: Vector3, reach: float) -> Array:
	# the chunks with any ground nearer than reach, nearest first
	var out := []
	var c := chunk_of(p)
	var n := int(ceil(reach / size_m))
	for dz in range(-n, n + 1):
		for dx in range(-n, n + 1):
			var q := c + Vector2i(dx, dz)
			if q.x < 0 or q.y < 0 or q.x * CH >= ground.nx - 1 or q.y * CH >= ground.nz - 1:
				continue
			var d := _gap(q, p)
			if d < reach:
				out.append([d, q])
	out.sort_custom(func(a, b): return a[0] < b[0])
	return out


func _gap(q: Vector2i, p: Vector3) -> float:
	var ax: float = ground.x0 + q.x * size_m
	var az: float = ground.z0 + q.y * size_m
	return Vector2(maxf(maxf(ax - p.x, p.x - ax - size_m), 0.0), maxf(maxf(az - p.z, p.z - az - size_m), 0.0)).length()


# ---------------------------------------------------------------------------------------------- solid
func solid_round(p: Vector3, all := false) -> void:
	# trunks and stones solid within SOLID of p (one chunk a call, or all of them now)
	var c := chunk_of(p)
	if c == solid_chunk and not all:
		return
	for w in _within(p, SOLID):
		if not solid.has(w[1]):
			solid[w[1]] = _harden(w[1])
			if not all:
				return
	for q in solid.keys():
		if _gap(q, p) > SOLID + size_m:
			PhysicsServer3D.free_rid(solid[q])
			solid.erase(q)
	solid_chunk = c


func _harden(c: Vector2i) -> RID:
	var ps := PhysicsServer3D
	var b := ps.body_create()
	ps.body_set_mode(b, PhysicsServer3D.BODY_MODE_STATIC)
	ps.body_set_collision_layer(b, PLANT_BIT)
	ps.body_set_collision_mask(b, 0)
	var o := Vector3(ground.x0 + c.x * size_m, 0, ground.z0 + c.y * size_m)
	for q in _own(c):
		if float(kinds[q[0]].trunk) > 0.0:
			ps.body_add_shape(b, trunk_shape(q[0], q[3]), Transform3D(Basis(), q[1] - o + Vector3(0, TRUNK_H * 0.5 - 0.6, 0)))
	var nx: int = ground.nx
	for j in range(maxi(0, c.y * CH), mini(ground.nz - 1, (c.y + 1) * CH)):
		for i in range(maxi(0, c.x * CH), mini(nx - 1, (c.x + 1) * CH)):
			var k := map[j * nx + i] - 1
			if k < 0 or (float(kinds[k].trunk) <= 0.0):
				continue
			var s := stand(i, j)
			if hull.has(k):
				ps.body_add_shape(b, hull[k], Transform3D(Basis(Vector3.UP, s[1]) * Basis.from_scale(Vector3.ONE * s[2]), s[0] - o))
				continue
			ps.body_add_shape(b, trunk_shape(k, s[2]), Transform3D(Basis(), s[0] - o + Vector3(0, TRUNK_H * 0.5 - 0.6, 0)))
	ps.body_set_state(b, PhysicsServer3D.BODY_STATE_TRANSFORM, Transform3D(Basis(), o))
	ps.body_set_space(b, get_world_3d().space)
	return b


func trunk_shape(k: int, s: float) -> RID:
	var cm := maxi(8, int(round(float(kinds[k].trunk) * s * 100.0)))
	if not cyl.has(cm):
		cyl[cm] = PhysicsServer3D.cylinder_shape_create()
		PhysicsServer3D.shape_set_data(cyl[cm], {"radius": cm / 100.0, "height": TRUNK_H})
	return cyl[cm]


static func _unique(v: PackedVector3Array) -> PackedVector3Array:
	var seen := {}
	for p in v:
		seen[p.snapped(Vector3(0.001, 0.001, 0.001))] = true
	return PackedVector3Array(seen.keys())


# ---------------------------------------------------------------------------------------------- drawn
func _floats(blob: PackedByteArray, k: int) -> PackedFloat32Array:
	var a := int(kinds[k].at)
	return blob.slice(a, a + int(kinds[k].vertices) * 40).to_float32_array()


func _drawing(meta: Dictionary, dir: String, blob: PackedByteArray) -> void:
	var w := int(meta.atlas.width)
	var h := int(meta.atlas.height)
	var im := Image.create_from_data(w, h, true, Image.FORMAT_RGBA8, FileAccess.get_file_as_bytes(dir.path_join("isla_plants.rgba8")))
	var atlas := ImageTexture.create_from_image(im)
	var cu := 1.0 / float(meta.atlas.cols)
	var cv := 1.0 / float(meta.atlas.rows)
	var sh: Shader = load("res://isla/plants.gdshader")
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	for k in kinds.size():
		var v := _floats(blob, k)
		var n := int(kinds[k].vertices)
		var pos := PackedVector3Array()
		var nrm := PackedVector3Array()
		var uv := PackedVector2Array()
		var col := PackedColorArray()
		for q in n:
			var o := q * 10
			pos.append(Vector3(v[o], v[o + 1], v[o + 2]))
			nrm.append(Vector3(v[o + 3], v[o + 4], v[o + 5]))
			uv.append(Vector2(v[o + 6], v[o + 7]))
			col.append(Color(clampf(v[o + 8], 0, 1), clampf(v[o + 9] / 1.25, 0, 1), 0))
		var a := []
		a.resize(Mesh.ARRAY_MAX)
		a[Mesh.ARRAY_VERTEX] = pos
		a[Mesh.ARRAY_NORMAL] = nrm
		a[Mesh.ARRAY_TEX_UV] = uv
		a[Mesh.ARRAY_COLOR] = col
		var i0 := int(kinds[k].at) + n * 40
		a[Mesh.ARRAY_INDEX] = blob.slice(i0, i0 + int(kinds[k].triangles) * 12).to_int32_array()
		var mesh := ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
		var tree := int(kinds[k].layer) == 0
		var m := ShaderMaterial.new()
		m.shader = sh
		m.set_shader_parameter("atlas", atlas)
		m.set_shader_parameter("to", NEAR if tree else SHRUB)
		mats.append(m)
		near_mm[k] = _multi(String(kinds[k].name), mesh, m)
		if tree:
			var f := ShaderMaterial.new()
			f.shader = sh
			f.set_shader_parameter("atlas", atlas)
			f.set_shader_parameter("from", NEAR)
			f.set_shader_parameter("to", float(kinds[k].far))
			f.set_shader_parameter("band", 16.0)
			f.set_shader_parameter("side", float(kinds[k].size))
			var c := int(kinds[k].cell)
			f.set_shader_parameter("cell", Vector4((c % int(meta.atlas.cols)) * cu, (c / int(meta.atlas.cols)) * cv, cu, cv))
			far_mm[k] = _multi(String(kinds[k].name) + "_far", quad, f)
	_tufts(meta, atlas, cu, cv)


func _multi(label: String, mesh: Mesh, m: Material) -> MultiMesh:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	var n := MultiMeshInstance3D.new()
	n.name = label
	n.multimesh = mm
	n.material_override = m
	n.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	n.custom_aabb = AABB(Vector3(-30000, -100, -30000), Vector3(60000, 1000, 60000))     # its shader draws only what is near
	add_child(n)
	return mm


func _tufts(meta: Dictionary, atlas: Texture2D, cu: float, cv: float) -> void:
	var g := int(meta.grass_cells[0])
	var d := int(meta.grass_cells[1])
	var fern := int(meta.grass_cells[2])
	# by surface (island_terrain.py): grass, dry grass, forest, scrub, crop, urban, dirt, sand, rock, mud, seabed, riverbed
	var chance := PackedFloat32Array([0.95, 0.85, 0.42, 0.42, 0.10, 0.05, 0.14, 0.0, 0.05, 0.40, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
	var tall := PackedFloat32Array([0.42, 0.55, 0.40, 0.50, 0.30, 0.26, 0.32, 0.0, 0.28, 0.60, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
	var pic := [g, d, g, d, g, g, g, g, d, g, g, g, g, g, g, g]
	var look := []
	for c in pic:
		look.append(Vector4((c % int(meta.atlas.cols)) * cu, (c / int(meta.atlas.cols)) * cv, cu, cv))
	var v := PackedVector3Array()
	var uv := PackedVector2Array()
	var idx := PackedInt32Array()
	for q in 2:
		var dir := Vector3(0.5, 0, 0) if q == 0 else Vector3(0, 0, 0.5)
		var o := v.size()
		v.append_array([-dir, dir, dir + Vector3.UP, -dir + Vector3.UP])
		uv.append_array([Vector2(0, 1), Vector2(1, 1), Vector2(1, 0), Vector2(0, 0)])
		idx.append_array([o, o + 1, o + 2, o, o + 2, o + 3])
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX] = v
	a[Mesh.ARRAY_TEX_UV] = uv
	a[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	var m := ShaderMaterial.new()
	m.shader = load("res://isla/tufts.gdshader")
	for p in ["height_tex", "surface_tex", "shade_tex", "road_tex", "grid", "size"]:
		var val = ground.mat.get_shader_parameter(p)
		if val != null:
			m.set_shader_parameter(p, val)
	m.set_shader_parameter("atlas", atlas)
	m.set_shader_parameter("n", float(TUFTS))
	m.set_shader_parameter("chance", chance)
	m.set_shader_parameter("tall", tall)
	m.set_shader_parameter("look", look)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = TUFTS * TUFTS
	var buf := PackedFloat32Array()
	for j in TUFTS:
		for i in TUFTS:
			buf.append_array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, i, j, 0, 0])
	mm.buffer = buf
	var n := MultiMeshInstance3D.new()
	n.name = "tufts"
	n.multimesh = mm
	n.material_override = m
	n.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	n.custom_aabb = AABB(Vector3(-30000, -100, -30000), Vector3(60000, 1000, 60000))
	add_child(n)


func _process(_dt: float) -> void:
	if near_mm.is_empty():
		return
	var cam := get_viewport().get_camera_3d()
	if cam != null:
		show_round(cam.global_position)
	if hero != null:
		for m in mats:
			m.set_shader_parameter("hero", hero.global_position + Vector3(0, 1.0, 0))


func show_round(p: Vector3, now := false) -> void:
	# grow the chunks in range of the eye (SLICE_US a frame, or all of them now) and hand them to the MultiMeshes
	var c := chunk_of(p)
	if c == eye_chunk and filled and not now:
		return
	var t0 := Time.get_ticks_usec()
	var want := _within(p, FAR + 8.0)
	var added := false
	filled = true
	for w in want:
		if not grown.has(w[1]):
			if not now and Time.get_ticks_usec() - t0 > SLICE_US:
				filled = false
				break
			grown[w[1]] = _grow(w[1])
			added = true
	if c == eye_chunk and not added:
		return
	if filled:
		eye_chunk = c
		for q in grown.keys():
			if _gap(q, p) > FAR + 3.0 * size_m:
				grown.erase(q)
	elif Engine.get_process_frames() % 6 != 0:
		return                                                  # still growing: hand over what there is now and then
	_hand_over(want, p)


func _hand_over(want: Array, p: Vector3) -> void:
	var near := {}
	var far := {}
	for k in near_mm:
		near[k] = PackedFloat32Array()
	for k in far_mm:
		far[k] = PackedFloat32Array()
	for w in want:
		if not grown.has(w[1]):
			continue
		var g: Dictionary = grown[w[1]]
		for k in g:
			if w[0] < (NEAR if far.has(k) else SHRUB) + size_m:
				near[k].append_array(g[k])
			if far.has(k) and w[0] < float(kinds[k].far):
				far[k].append_array(g[k])
	var n := 0
	for k in near:
		n += _fill(near_mm[k], near[k])
	for k in far:
		n += _fill(far_mm[k], far[k])
	stats["drawn"] = n


func _fill(mm: MultiMesh, b: PackedFloat32Array) -> int:
	var n := b.size() / 12
	if n > mm.instance_count:
		mm.instance_count = int(n * 1.3) + 16
	if mm.instance_count > 0 and n > 0:
		b.resize(mm.instance_count * 12)
		mm.buffer = b
	mm.visible_instance_count = n
	return n
