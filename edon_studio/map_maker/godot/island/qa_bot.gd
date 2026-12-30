# Edon island traversal QA (V9.11.1, loop 1): the whole island walked by a bot through the hero's own controller.
#  solids  what is drawn is what is solid: rays at SOLID_SAMPLES buildings, tree trunks, rocks and lamps from four sides
#          must meet them where they are drawn (within SOLID_TOL);
#  ground  a ray down through every terrain triangle (the sea floor included): solid ground where the terrain is drawn
#          (within GROUND_TOL), again round every city with the city shown (the streamer lowers that ground);
#  walk    --samples land cells spread over the island in grid order: the hero is set down on the ground there, lands,
#          and jogs WALK_S s in one of eight directions (turning by 135 degrees from cell to cell). Falls through the
#          ground, swimming on land and spots with no way on are defects; a slope over the hero's 46 degrees or a
#          building, tree or rock in the way is the island, counted apart;
#  edges   every shown city's rim, every EDGE_STEP m: walked in from the island and out from the city, across the
#          bank; a wall in the way, and a rim over the sea, are counted apart;
#  swim    points on the shoreline: jog into the sea (the hero must start to swim), turn, swim back and stand on land.
# Gates: ground 0 missing and 0 off; walk 0 fell, 0 swam on land, stuck <= STUCK_MAX; edges 0 fell and 0 stuck both
# ways; swim 0 fell, 0 stuck. REPORT.json holds every defect with its position.
extends Node

const GROUND_TOL := 0.05
const SETTLE_TICKS := 90
const WALK_S := 3.0
const EDGE_STEP := 25.0
const EDGE_OUT := 14.0
const EDGE_S := 9.0
const EDGE_PAST := 4.0              # metres past the rim that count as across
const STUCK_MAX := 0.002            # share of walk samples
const SWIM_POINTS := 80
const SOLID_SAMPLES := 1500
const SOLID_TOL := 0.1

var m: Node3D
var rep := {"format": "edon-island-qa/1", "godot": Engine.get_version_info().string, "gates": {}}
var fails: Array = []
var part := 0                       # this process walks samples part, part + parts, ...
var parts := 1


func run(main: Node3D, modes: PackedStringArray, samples: int, dir: String, shard := 0, shards := 1) -> void:
	m = main
	part = shard
	parts = maxi(1, shards)
	rep["shard"] = [part, parts]
	var t0 := Time.get_ticks_msec()
	if m.ground.error != "":
		_gate("ground_built", false, m.ground.error)
	else:
		rep["solids"] = m.ground.stats
		if "ground" in modes or "all" in modes:
			await _ground()
		if "solids" in modes or "all" in modes:
			await _solids()
		if "roads" in modes or ("all" in modes and has_method("_roads")):
			await call("_roads")
		if "walk" in modes or "all" in modes:
			await _walk(samples)
		if "edges" in modes or "all" in modes:
			await _edges()
		if "swim" in modes or "all" in modes:
			await _swim()
		if has_method("_extra"):
			await call("_extra", modes)
	rep["rescues"] = m.rescues
	_gate("no_rescues", m.rescues.is_empty(), m.rescues.size())
	rep["seconds"] = (Time.get_ticks_msec() - t0) / 1000.0
	rep["passed"] = fails.is_empty()
	rep["failed_gates"] = fails
	if dir != "":
		DirAccess.make_dir_recursive_absolute(dir)
		var f := FileAccess.open(dir.path_join("REPORT.json"), FileAccess.WRITE)
		f.store_string(JSON.stringify(_finite(rep), " "))
		f.close()
	print("ISLAND_QA %s gates failed: %s (%.0f s)" % ["PASS" if fails.is_empty() else "FAIL", str(fails), rep["seconds"]])
	get_tree().quit(0 if fails.is_empty() else 1)


static func _finite(v):
	# JSON has no infinity: such a number is written as a string
	match typeof(v):
		TYPE_FLOAT: return v if is_finite(v) else str(v)
		TYPE_ARRAY: return v.map(func(x): return _finite(x))
		TYPE_DICTIONARY:
			var out := {}
			for k in v:
				out[k] = _finite(v[k])
			return out
	return v


func _gate(name: String, ok: bool, value) -> void:
	rep["gates"][name] = {"ok": ok, "value": value}
	if not ok:
		fails.append(name)


func _space() -> PhysicsDirectSpaceState3D:
	return m.get_world_3d().direct_space_state


# ---------------------------------------------------------------------------- ground
func _ray_terrain(i: int, j: int, out: Dictionary, where: String) -> void:
	var g: Node = m.ground
	for c: Vector2 in [Vector2(1.0 / 3.0, 1.0 / 3.0), Vector2(2.0 / 3.0, 2.0 / 3.0)]:
		var a: Vector3 = g.at(i, j)
		var b: Vector3 = g.at(i + 1, j + 1)
		var x: float = lerpf(a.x, b.x, c.x)
		var z: float = lerpf(a.z, b.z, c.y)
		var q := PhysicsRayQueryParameters3D.create(Vector3(x, 900.0, z), Vector3(x, -60.0, z), g.TERRAIN_BIT)
		var hit := _space().intersect_ray(q)
		var h: float = g.height(x, z)
		out.rays += 1
		if not hit:
			out.missing += 1
			if out.where.size() < 200:
				out.where.append(["missing", where, snappedf(x, 0.1), snappedf(z, 0.1), snappedf(h, 0.01)])
		elif absf(hit["position"].y - h) > GROUND_TOL:
			out.off += 1
			out.max_off = maxf(out.max_off, absf(hit["position"].y - h))
			if out.where.size() < 200:
				out.where.append(["off", where, snappedf(x, 0.1), snappedf(z, 0.1), snappedf(hit["position"].y - h, 0.001)])


func _ground() -> void:
	var g: Node = m.ground
	var out := {"rays": 0, "missing": 0, "off": 0, "max_off": 0.0, "where": []}
	for k in 3:
		await get_tree().physics_frame
	for j in g.nz - 1:
		for i in g.nx - 1:
			_ray_terrain(i, j, out, "island")
		if j % 8 == 7:
			await get_tree().process_frame
	var land := out.duplicate(true)
	var near := {"rays": 0, "missing": 0, "off": 0, "max_off": 0.0, "where": []}
	for t in m.anchors.tiles:
		var an = m.anchors.tiles[t].anchor
		await m.settle_at(float(an[0]), float(an[1]))
		await get_tree().physics_frame
		m.ground.sync()
		await get_tree().physics_frame
		if m.streamer.state[t] != 2:
			near.where.append(["not shown", t])
			near.missing += 1
			continue
		var ci := int((float(an[0]) - g.x0) / g.dx)
		var cj := int((float(an[1]) - g.z0) / g.dz)
		for j in range(maxi(0, cj - 14), mini(g.nz - 1, cj + 14)):
			for i in range(maxi(0, ci - 14), mini(g.nx - 1, ci + 14)):
				_ray_terrain(i, j, near, t)
	rep["ground"] = {"island": land, "round_cities": near}
	_gate("ground_everywhere", land.missing == 0 and land.off == 0,
		"%d rays, %d missing, %d off by more than %.2f m (max %.3f)" % [land.rays, land.missing, land.off, GROUND_TOL, land.max_off])
	_gate("ground_round_cities", near.missing == 0 and near.off == 0,
		"%d rays, %d missing, %d off (max %.3f)" % [near.rays, near.missing, near.off, near.max_off])
	print("ISLAND_QA ground ", rep["gates"]["ground_everywhere"], " ", rep["gates"]["ground_round_cities"])


# ---------------------------------------------------------------------------- drawn = solid
static func _drawn_hit(kind: String, xf: Transform3D, mesh: Mesh, a: Vector3, dir: Vector3) -> float:
	# how far along dir (level) from a the drawn thing is met, INF when it is not
	if kind == "buildings":
		var inv := xf.affine_inverse()                         # the unit box, whatever the drawing did to it
		var o := inv * a
		var d := inv.basis * dir
		var t0 := -INF
		var t1 := INF
		for k in 3:
			if absf(d[k]) < 1e-9:
				if absf(o[k]) > 0.5:
					return INF
				continue
			var p := (-0.5 - o[k]) / d[k]
			var q := (0.5 - o[k]) / d[k]
			t0 = maxf(t0, minf(p, q))
			t1 = minf(t1, maxf(p, q))
		return t0 if t0 <= t1 and t0 > 0.0 else INF
	return INF


func _solids() -> void:
	# buildings against their drawn box; trunks, rocks and lamps: met at all, inside what is drawn, foot on the ground
	for k in 3:
		await get_tree().physics_frame
	var g: Node = m.ground
	var keys: Array = g.solids.keys()
	var out := {"solids": keys.size(), "tested": 0, "rays": 0, "agree": 0, "off": 0, "max_off": 0.0, "hidden_by_others": 0,
		"off_the_ground": 0, "defects": []}
	var n := mini(SOLID_SAMPLES, keys.size())
	for s in range(part, n, parts):
		var key: Vector2i = keys[int(floor((s + 0.5) * keys.size() / n))]
		var it = m.streamer.mms[key.x]
		var xf: Transform3D = it.mm.get_instance_transform(key.y)
		if xf.basis.get_scale().x < 0.01:
			continue
		out.tested += 1
		var sol: Array = g.solids[key]
		var size := xf.basis.get_scale()
		var gh: float = g.height(xf.origin.x, xf.origin.z)
		var foot: float = xf.origin.y - size.y * {"buildings": 0.5, "rocks": 1.0, "lamps": 8.5}.get(it.kind, 1.25)
		if not is_nan(gh) and foot > gh + 0.3:
			out.off_the_ground += 1
			out.defects.append(["off the ground", it.kind, xf.origin.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(foot - gh, 0.01)])
		var reach := Vector2(size.x, size.z).length() * (0.5 if it.kind == "buildings" else 1.0) + 1.0
		var y := xf.origin.y if it.kind == "buildings" or it.kind == "rocks" else gh + 1.0
		for q in 4:
			var ang := q * PI * 0.5 + 0.35
			var dir := Vector3(cos(ang), 0, sin(ang))
			var a := Vector3(xf.origin.x, y, xf.origin.z) - dir * reach
			var ray := PhysicsRayQueryParameters3D.create(a, a + dir * reach * 2.0, 1)
			ray.exclude = [m.player.get_rid()]
			var hit := _space().intersect_ray(ray)
			out.rays += 1
			if not hit or hit["rid"] != sol[0] or hit["shape"] != sol[1]:
				if not hit:
					out.off += 1
					if out.defects.size() < 200:
						out.defects.append(["walked through", it.kind, xf.origin.snapped(Vector3(0.1, 0.1, 0.1))])
				else:
					out.hidden_by_others += 1                   # the ground, or a neighbour, is met first
				continue
			var d := a.distance_to(hit["position"])
			if it.kind == "buildings":
				var e := absf(d - _drawn_hit(it.kind, xf, it.mm.mesh, a, dir))
				out.max_off = maxf(out.max_off, minf(e, 1000.0))
				if e > SOLID_TOL:
					out.off += 1
					if out.defects.size() < 200:
						out.defects.append(["drawn elsewhere", it.kind, xf.origin.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(e, 0.01)])
					continue
			out.agree += 1
	rep["solids_check"] = out
	_gate("solids_as_drawn", out.off == 0 and out.off_the_ground == 0 and out.agree > 0,
		{"tested": out.tested, "rays": out.rays, "agree": out.agree, "off": out.off, "max_off": snappedf(out.max_off, 0.001),
		"off_the_ground": out.off_the_ground})
	print("ISLAND_QA solids ", rep["gates"]["solids_as_drawn"])


# ---------------------------------------------------------------------------- walking
func _drive(dir: Vector3, gait: String, seconds: float, until := Callable()) -> Dictionary:
	# walk with the hero's controller, at most `seconds` or until `until` says it is there; the lowest it got under the
	# drawn ground is recorded every tick
	var p: CharacterBody3D = m.player
	p.gait = gait
	var a: Vector3 = p.global_position
	var trail := []
	var below := 0.0
	var deepest := 0.0
	var swam := 0
	for k in int(seconds * 60.0):
		p.move_input = dir
		await get_tree().physics_frame
		var h: float = m.ground.height(p.global_position.x, p.global_position.z)
		if not is_nan(h) and p.mode != "swim":
			below = maxf(below, h - p.global_position.y)
			deepest = maxf(deepest, m.water_level(p.global_position.x, p.global_position.z) - p.global_position.y)
		swam += int(p.mode == "swim")
		trail.append(p.global_position)
		if until.is_valid() and until.call(p):
			break
	p.move_input = Vector3.ZERO
	var b: Vector3 = p.global_position
	var c: Vector3 = trail[maxi(0, trail.size() - 61)] if trail.size() else b
	return {"moved": Vector2(b.x - a.x, b.z - a.z).length(), "last_second": Vector2(b.x - c.x, b.z - c.z).length(),
		"below": below, "swim_ticks": swam, "waded": deepest, "end": b}


func _land(at: Vector3) -> Dictionary:
	# set the hero down a metre over `at` and let it fall and land
	var p: CharacterBody3D = m.player
	p.global_position = at + Vector3(0, 1.0, 0)
	p.velocity = Vector3.ZERO
	p.mode = "ground"
	p.move_input = Vector3.ZERO
	p.set_physics_process(true)
	for k in SETTLE_TICKS:
		await get_tree().physics_frame
		if k > 5 and (p.is_on_floor() or p.mode == "swim"):
			break
	return {"floor": p.is_on_floor(), "swim": p.mode == "swim", "y": p.global_position.y}


func _slope_ahead(x: float, z: float, dir: Vector3, metres: float) -> float:
	# the steepest rise of the drawn ground over the next `metres` in 0.5 m steps, in degrees
	var worst := 0.0
	var h0: float = m.ground.height(x, z)
	for k in range(1, int(metres / 0.5) + 1):
		var h: float = m.ground.height(x + dir.x * k * 0.5, z + dir.z * k * 0.5)
		if is_nan(h) or is_nan(h0):
			continue
		worst = maxf(worst, rad_to_deg(atan((h - h0) / 0.5)))
		h0 = h
	return worst


func _slope_at(x: float, z: float) -> float:
	var g: Node = m.ground
	return rad_to_deg(atan(Vector2(g.height(x + 0.5, z) - g.height(x - 0.5, z), g.height(x, z + 0.5) - g.height(x, z - 0.5)).length()))


func _obstacle(from: Vector3, dir: Vector3, metres: float) -> bool:
	# something other than the terrain in the way at knee, waist or chest height
	for y in [0.45, 0.9, 1.4, 1.75]:
		var a := from + Vector3(0, y, 0)
		var q := PhysicsRayQueryParameters3D.create(a, a + dir * metres, m.player.collision_mask)
		q.exclude = [m.player.get_rid()]
		var hit := _space().intersect_ray(q)
		if hit and hit["normal"].y < 0.69 and not _on_terrain(hit["position"]):      # a walkable slope is no obstacle
			return true
	return false


func _touch(dir: Vector3) -> Array:
	# what holds a stuck hero: the bodies it slides on, and the first thing ahead at each height
	var p: CharacterBody3D = m.player
	var out := []
	for k in p.get_slide_collision_count():
		var c := p.get_slide_collision(k)
		out.append(["touches", str(c.get_collider()).get_slice(":", 0), c.get_position().snapped(Vector3(0.01, 0.01, 0.01)), c.get_normal().snapped(Vector3(0.01, 0.01, 0.01))])
	for y in [0.05, 0.2, 0.3, 0.4, 0.6, 1.0, 1.7]:
		var a := p.global_position + Vector3(0, y, 0)
		var q := PhysicsRayQueryParameters3D.create(a, a + dir * 2.0, p.collision_mask)
		q.exclude = [p.get_rid()]
		var hit := _space().intersect_ray(q)
		if hit:
			out.append(["ahead", y, snappedf(a.distance_to(hit.position), 0.01), str(hit.collider).get_slice(":", 0), hit.normal.snapped(Vector3(0.01, 0.01, 0.01))])
	return out


func _on_terrain(p: Vector3) -> bool:
	var h: float = m.ground.height(p.x, p.z)
	return not is_nan(h) and absf(p.y - h) < 0.06


func _start(x: float, z: float) -> Dictionary:
	return m.free_spot(x, z)


func _land_cells() -> Array:
	# the cells of the island above water, in grid order
	var g: Node = m.ground
	var land := []
	for j in g.nz - 1:
		for i in g.nx - 1:
			var x: float = g.x0 + (i + 0.5) * g.dx
			var z: float = g.z0 + (j + 0.5) * g.dz
			if g.height(x, z) > m.WATER_Y + 0.2:
				land.append(Vector2(x, z))
	return land


func _walk(samples: int) -> void:
	var land := _land_cells()
	var n := mini(samples, land.size())
	var out := {"land_cells": land.size(), "samples": 0, "ok": 0, "blocked": 0, "steep": 0, "covered": 0, "fell": 0,
		"swam_on_land": 0, "stuck": 0, "no_floor": 0, "swam_in_water": 0, "defects": []}
	for s in range(part, n, parts):
		var c: Vector2 = land[int(floor((s + 0.5) * land.size() / n))]
		await m.settle_at(c.x, c.y)
		var st := _start(c.x, c.y)
		out.samples += 1
		if not st.ok:
			out.covered += 1                                # a building or rock over the whole spot
			continue
		var at: Vector3 = st.at
		var l := await _land(at)
		if l.swim:
			out.swam_on_land += 1
			out.defects.append(["swam_on_land", at.snapped(Vector3(0.1, 0.1, 0.1)), l])
			continue
		if (not l.floor or l.y < at.y - 0.4) and _slope_at(at.x, at.z) > 44.0:
			out.steep += 1                                  # set down on a cliff: it slides
			continue
		if not l.floor or l.y < at.y - 0.4:
			out.no_floor += 1
			out.defects.append(["no_floor", at.snapped(Vector3(0.1, 0.1, 0.1)), l])
			continue
		var ang := deg_to_rad(135.0 * s)
		var dir := Vector3(cos(ang), 0, sin(ang))
		var d := await _drive(dir, "jog", WALK_S)
		if d.below > 0.6:
			out.fell += 1
			out.defects.append(["fell", at.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(d.below, 0.01)])
		elif d.swim_ticks > 0:
			out.swam_in_water += 1                          # walked off a shore into the sea: the swim test's ground
		elif d.moved >= 0.5 * m.player.speeds["jog"] * WALK_S or d.last_second > 1.0:      # still on its way
			out.ok += 1
		else:
			var e: Vector3 = d.end
			if _slope_ahead(e.x, e.z, dir, 3.0) > 44.0 or _slope_ahead(at.x, at.z, dir, 10.0) > 44.0:
				out.steep += 1
			elif _obstacle(e, dir, 2.0):
				out.blocked += 1
			else:
				out.stuck += 1
				out.defects.append(["stuck", at.snapped(Vector3(0.1, 0.1, 0.1)), e.snapped(Vector3(0.1, 0.1, 0.1)),
					snappedf(d.moved, 0.1), snappedf(ang, 0.01)])
		if (s + 1) % 200 == 0:
			print("ISLAND_QA walk %d / %d: ok %d blocked %d steep %d fell %d stuck %d" % [s + 1, n, out.ok, out.blocked, out.steep, out.fell, out.stuck])
	rep["walk"] = out
	_gate("walk_no_falls", out.fell == 0 and out.no_floor == 0 and out.swam_on_land == 0,
		{"fell": out.fell, "no_floor": out.no_floor, "swam_on_land": out.swam_on_land})
	_gate("walk_no_stuck", out.stuck <= STUCK_MAX * out.samples, {"stuck": out.stuck, "samples": out.samples})
	print("ISLAND_QA walk ", {"samples": out.samples, "ok": out.ok, "blocked": out.blocked, "steep": out.steep,
		"covered": out.covered, "fell": out.fell, "stuck": out.stuck, "no_floor": out.no_floor,
		"swam_on_land": out.swam_on_land, "swam_in_water": out.swam_in_water})


# ---------------------------------------------------------------------------- city edges
func _edges() -> void:
	var tot := {"in": {"ok": 0, "blocked": 0, "fell": 0, "stuck": 0}, "out": {"ok": 0, "blocked": 0, "fell": 0, "stuck": 0},
		"skipped": 0, "at_sea": 0, "not_shown": [], "defects": [], "blocked_by": []}
	var per := {}
	var names: Array = m.anchors.tiles.keys()
	for ti in range(part, names.size(), parts):
		var t: String = names[ti]
		var an = m.anchors.tiles[t].anchor
		await m.settle_at(float(an[0]), float(an[1]))
		if m.streamer.state[t] != 2:
			tot.not_shown.append(t)
			continue
		var pt := {"in": {"ok": 0, "blocked": 0, "fell": 0, "stuck": 0}, "out": {"ok": 0, "blocked": 0, "fell": 0, "stuck": 0},
			"skipped": 0, "at_sea": 0, "crossings": 0}
		var acc := EDGE_STEP
		for e in m.rim(t):
			acc += (e[0] as Vector3).distance_to(e[1])
			if acc < EDGE_STEP:
				continue
			acc = 0.0
			var mid: Vector3 = (e[0] + e[1]) * 0.5
			var o: Vector3 = e[2]
			for way in ["in", "out"]:
				pt.crossings += 1
				var dir := -o if way == "in" else o
				var from: Vector3 = mid + (o * EDGE_OUT if way == "in" else -o * 6.0)
				if way == "in" and m.ground.height(from.x, from.z) < m.water_level(from.x, from.z):
					pt.at_sea += 1                              # a city's sea wall: the way in is over the land
					continue
				var y: float = m.top(from.x, from.z)
				var ground_there: float = m.ground.height(from.x, from.z) if way == "in" else mid.y
				if y == -INF or is_nan(ground_there) or absf(y - ground_there) > 0.3 or _obstacle(Vector3(from.x, y, from.z), dir, 8.0 if way == "out" else 10.0):
					pt.skipped += 1
					continue
				var l := await _land(Vector3(from.x, y, from.z))
				if not l.floor:
					pt[way].fell += 1
					tot.defects.append([t, way, "no floor", from.snapped(Vector3(0.1, 0.1, 0.1)), l])
					continue
				var d := await _drive(dir, "jog", EDGE_S, func(p): return (p.global_position - mid).dot(dir) > EDGE_PAST)
				var past: float = (d.end - mid).dot(dir)
				if d.below > 0.8 and way == "in" or m.player.global_position.y < mid.y - 6.0:
					pt[way].fell += 1
					tot.defects.append([t, way, "fell", from.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(d.below, 0.01)])
				elif past > EDGE_PAST - 0.5:
					pt[way].ok += 1
				elif _obstacle(d.end, dir, 1.5):
					pt[way].blocked += 1
					tot.blocked_by.append([t, way, d.end.snapped(Vector3(0.1, 0.1, 0.1)), _touch(dir)])
				else:
					pt[way].stuck += 1
					tot.defects.append([t, way, "stuck", from.snapped(Vector3(0.1, 0.1, 0.1)), d.end.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(past, 0.1), _touch(dir)])
		per[t] = pt
		for way in ["in", "out"]:
			for k in pt[way]:
				tot[way][k] += pt[way][k]
		tot.skipped += pt.skipped
		tot.at_sea += pt.at_sea
		print("ISLAND_QA edges ", t, " ", pt)
	rep["edges"] = {"total": tot, "per_city": per}
	var bad: int = tot["in"].fell + tot["out"].fell + tot["in"].stuck + tot["out"].stuck + tot.not_shown.size()
	_gate("edges_crossed", bad == 0 and tot["in"].ok > 0 and tot["out"].ok > 0,
		{"in": tot["in"], "out": tot["out"], "skipped": tot.skipped, "at_sea": tot.at_sea, "not_shown": tot.not_shown})


# ---------------------------------------------------------------------------- the sea
func _shore() -> Array:
	# the shoreline: where a grid line of the terrain crosses the water, with the way up the beach and the water's level
	var g: Node = m.ground
	var shore := []
	for j in range(1, g.nz - 1):
		for i in range(1, g.nx - 1):
			for o: int in [1, 2]:
				var a: Vector3 = g.at(i, j)
				var b: Vector3 = g.at(i + 1, j) if o == 1 else g.at(i, j + 1)
				if (a.y - m.WATER_Y) * (b.y - m.WATER_Y) >= 0.0:
					continue
				var p := a.lerp(b, (m.WATER_Y - a.y) / (b.y - a.y))
				var up := Vector3(g.height(p.x + 1.0, p.z) - g.height(p.x - 1.0, p.z), 0, g.height(p.x, p.z + 1.0) - g.height(p.x, p.z - 1.0))
				if up.length() > 0.02:
					shore.append([p, up.normalized(), m.WATER_Y])
	return shore


func _swim() -> void:
	var shore := _shore()
	var n := mini(SWIM_POINTS, shore.size())
	var out := {"shore_crossings": shore.size(), "points": 0, "ok": 0, "waded": 0, "no_swim": 0, "not_back": 0, "fell": 0, "skipped": 0,
		"awash": 0, "defects": []}
	for s in range(part, n, parts):
		var c = shore[int(floor((s + 0.5) * shore.size() / n))]
		var up: Vector3 = c[1]
		var lv: float = c[2]
		var from: Vector3 = c[0] + up * 10.0
		var land := -INF
		for d in range(0, 26, 2):
			var h: float = m.ground.height(c[0].x + up.x * d, c[0].z + up.z * d)
			land = maxf(land, -INF if is_nan(h) else h)
		if land < lv + 0.1:
			out.awash += 1                                  # a bar level with the sea: no land there to come back to
			continue
		await m.settle_at(from.x, from.z)
		var st := _start(from.x, from.z)
		if not st.ok or _obstacle(st.at, -up, 12.0) or m.on_street(st.at.x, st.at.z, st.at.y):
			out.skipped += 1                                # no free beach here, or a city's plate over the shore
			continue
		out.points += 1
		await _land(st.at)
		var a := await _drive(-up, "jog", 12.0, func(q): return q.mode == "swim" and (st.at - q.global_position).dot(up) > 18.0)
		var swam: bool = a.swim_ticks > 0
		var b := await _drive(up, "jog", 30.0, func(q): return q.mode != "swim" and q.is_on_floor() and q.global_position.y > lv + 0.05)
		var p: CharacterBody3D = m.player
		if a.below > 0.8 or b.below > 0.8:
			out.fell += 1
			out.defects.append(["fell", st.at.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(maxf(a.below, b.below), 0.01)])
		elif not swam and a.waded < m.player.SWIM_IN_DEPTH + 0.05:
			out.waded += 1                                  # a flat: no water there is deep enough to swim
		elif not swam:
			out.no_swim += 1
			out.defects.append(["never swam", st.at.snapped(Vector3(0.1, 0.1, 0.1)), a.end.snapped(Vector3(0.1, 0.1, 0.1))])
		elif p.mode == "swim" or p.global_position.y < lv - 1.0:
			out.not_back += 1
			out.defects.append(["not back on land", st.at.snapped(Vector3(0.1, 0.1, 0.1)), p.global_position.snapped(Vector3(0.1, 0.1, 0.1)), p.mode, _touch(up)])
		else:
			out.ok += 1
	rep["swim"] = out
	_gate("swim_and_back", out.fell == 0 and out.not_back == 0 and out.ok > 0,
		{"points": out.points, "ok": out.ok, "waded": out.waded, "never_swam": out.no_swim, "not_back": out.not_back, "fell": out.fell, "skipped": out.skipped, "awash": out.awash})
	print("ISLAND_QA swim ", rep["gates"]["swim_and_back"])


# ---------------------------------------------------------------------------- one spot, in detail
func probe(main: Node3D, x: float, z: float, deg: float) -> void:
	# what stands around (x, z), and a 3 s jog from there toward deg (0 = east, 90 = south), traced twice a second
	m = main
	await m.settle_at(x, z)
	for k in 3:
		await get_tree().physics_frame
	var g: Node = m.ground
	print("PROBE ground %.2f, first thing under the sky %.2f, water %.1f, cities shown %s" % [g.height(x, z), m.top(x, z), m.WATER_Y, m.streamer.shown_tiles()])
	for key in g.solids:
		var s: Array = g.solids[key]
		var o: Transform3D = PhysicsServer3D.body_get_shape_transform(s[0], s[1])
		var d := Vector2(o.origin.x - x, o.origin.z - z).length()
		if d < 12.0:
			var xf: Transform3D = m.streamer.mms[key.x].mm.get_instance_transform(key.y)
			print("PROBE %s %s at %s (%.1f m away) drawn size %s" % [m.streamer.mms[key.x].kind, key, o.origin.snapped(Vector3(0.01, 0.01, 0.01)),
				d, xf.basis.get_scale().snapped(Vector3(0.01, 0.01, 0.01))])
	for n in g.props:
		if is_instance_valid(n) and Vector2(n.global_position.x - x, n.global_position.z - z).length() < 25.0:
			print("PROBE prop %s %s at %s" % [n.name, n.mesh.get_class(), n.global_position.snapped(Vector3(0.01, 0.01, 0.01))])
	await _land(Vector3(x, m.top(x, z), z))
	var dir := Vector3(cos(deg_to_rad(deg)), 0, sin(deg_to_rad(deg)))
	var p: CharacterBody3D = m.player
	p.gait = "jog"
	for k in 180:
		p.move_input = dir
		await get_tree().physics_frame
		if k % 15 == 14:
			var hits := []
			for c in p.get_slide_collision_count():
				var q := p.get_slide_collision(c)
				hits.append([q.get_position().snapped(Vector3(0.01, 0.01, 0.01)), q.get_normal().snapped(Vector3(0.01, 0.01, 0.01))])
			print("PROBE t %.2f at %s v %.2f %s floor %s touching %s" % [(k + 1) / 60.0, p.global_position.snapped(Vector3(0.01, 0.01, 0.01)),
				Vector2(p.velocity.x, p.velocity.z).length(), p.mode, p.is_on_floor(), hits])
	get_tree().quit()
