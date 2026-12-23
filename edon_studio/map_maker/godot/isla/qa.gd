# The traversal QA on the new ground (V9.12): qa_bot.gd's gates, asked of this world.
#   ground  every triangle of the land and of the shallows within SHELF of a shore, every 4th cell of the open sea; again
#           round every city with it shown;
#   solids  PLANTS_TESTED trees and stones over the whole island: rays from four sides at the hero's knee and chest meet
#           each trunk where it is drawn (within SOLID_TOL), and it stands on the ground;
#   walk, edges, swim  as before; the lakes' and rivers' own water counts as water, and lakes are swum too.
extends "res://play/qa_bot.gd"

const PLANTS_TESTED := 1500
const SHELF := 3.0                     # metres of water: shallower than this counts as shore
const LAKE_POINTS := 24


func _ground() -> void:
	var g: Node = m.ground
	var out := {"rays": 0, "missing": 0, "off": 0, "max_off": 0.0, "where": []}
	for k in 3:
		await get_tree().physics_frame
	var t0 := Time.get_ticks_msec()
	for j in range(part, g.nz - 1, parts):
		var row: PackedFloat32Array = g.h.slice(j * g.nx, (j + 1) * g.nx)
		for i in g.nx - 1:
			if row[i] > g.sea_y - SHELF or (i % 4 == 0 and (j / parts) % 4 == 0):
				_ray_terrain(i, j, out, "island")
		if j % 64 < parts:
			await get_tree().process_frame
	var near := {"rays": 0, "missing": 0, "off": 0, "max_off": 0.0, "where": []}
	var names: Array = m.anchors.tiles.keys()
	for q in range(part, names.size(), parts):
		var t: String = names[q]
		var an = m.anchors.tiles[t].anchor
		await m.settle_at(float(an[0]), float(an[1]))
		await get_tree().physics_frame
		if m.streamer.state[t] != 2:
			near.where.append(["not shown", t])
			near.missing += 1
			continue
		var ci := int((float(an[0]) - g.x0) / g.cell)
		var cj := int((float(an[1]) - g.z0) / g.cell)
		for j in range(maxi(0, cj - 150), mini(g.nz - 1, cj + 150), 2):
			for i in range(maxi(0, ci - 150), mini(g.nx - 1, ci + 150), 2):
				_ray_terrain(i, j, near, t)
	rep["ground"] = {"island": out, "round_cities": near}
	_gate("ground_everywhere", out.missing == 0 and out.off == 0 and out.rays > 0,
		{"rays": out.rays, "missing": out.missing, "off": out.off, "max_off": snappedf(out.max_off, 0.0001)})
	_gate("ground_round_cities", near.missing == 0 and near.off == 0,
		{"rays": near.rays, "missing": near.missing, "off": near.off, "max_off": snappedf(near.max_off, 0.0001)})
	print("ISLAND_QA ground ", rep["gates"]["ground_everywhere"], " ", rep["gates"]["ground_round_cities"], " in ", Time.get_ticks_msec() - t0, " ms")


func _solids() -> void:
	var g: Node = m.ground
	var pl: Node = m.plants
	var cells := []
	var step := 7919                                             # through the whole map, a prime at a time
	var k: int = (part * 104729) % pl.map.size()
	var want := int(ceil(float(PLANTS_TESTED) / parts))
	while cells.size() < want:
		k = (k + step) % pl.map.size()
		var kind: int = pl.map[k] - 1
		if kind >= 0 and float(pl.kinds[kind].trunk) > 0.0:
			cells.append(k)
	var out := {"solids": 0, "tested": 0, "rays": 0, "agree": 0, "off": 0, "max_off": 0.0, "hidden_by_others": 0,
		"off_the_ground": 0, "kinds": {}, "defects": []}
	for c in cells:
		var i: int = c % g.nx
		var j: int = c / g.nx
		var kind: int = pl.map[c] - 1
		var s: Array = pl.stand(i, j)
		var p: Vector3 = s[0]
		var name: String = pl.kinds[kind].name
		var stone: bool = pl.hull.has(kind)
		pl.solid_round(p, true)
		await get_tree().physics_frame
		out.tested += 1
		out.kinds[name] = out.kinds.get(name, 0) + 1
		if absf(p.y - g.height(p.x, p.z)) > 0.01:
			out.off_the_ground += 1
		var r: float = maxf(0.08, float(pl.kinds[kind].trunk) * float(s[2]))
		for y in ([0.12] if stone else [0.5, 1.3]):
			for q in 4:
				var dir := Vector3.FORWARD.rotated(Vector3.UP, q * PI * 0.5 + 0.35)
				var a: Vector3 = p + Vector3(0, y, 0) - dir * (r + 1.2)
				var ray := PhysicsRayQueryParameters3D.create(a, a + dir * (2.0 * r + 2.4), 1 | pl.PLANT_BIT)
				ray.exclude = [m.player.get_rid()]
				var hit := _space().intersect_ray(ray)
				out.rays += 1
				if not hit:
					out.off += 1
					if out.defects.size() < 200:
						out.defects.append(["walked through", name, p.snapped(Vector3(0.1, 0.1, 0.1)), y])
					continue
				var d := a.distance_to(hit["position"])
				if _on_terrain(hit["position"]) or (stone and d <= 2.0 * r + 1.2):
					out.hidden_by_others += int(not stone)
					out.agree += int(stone)
					continue
				var e := absf(d - 1.2)
				if d < 1.2 - SOLID_TOL:
					out.hidden_by_others += 1                    # a neighbour stands in the way
				elif e > SOLID_TOL:
					out.off += 1
					out.max_off = maxf(out.max_off, e)
					if out.defects.size() < 200:
						out.defects.append(["drawn elsewhere", name, p.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(e, 0.01)])
				else:
					out.agree += 1
					out.max_off = maxf(out.max_off, e)
	out.solids = pl.stats.cells
	rep["solids_check"] = out
	_gate("solids_as_drawn", out.off == 0 and out.off_the_ground == 0 and out.agree > 0,
		{"tested": out.tested, "rays": out.rays, "agree": out.agree, "off": out.off, "max_off": snappedf(out.max_off, 0.001),
		"off_the_ground": out.off_the_ground})
	print("ISLAND_QA solids ", rep["gates"]["solids_as_drawn"])


func _land_cells() -> Array:
	var g: Node = m.ground
	var land := []
	for j in range(2, g.nz - 1, 5):                              # a point every 20 m
		for i in range(2, g.nx - 1, 5):
			var y: float = g.h[j * g.nx + i]
			if y > g.sea_y + 0.2:
				var p: Vector3 = g.at(i, j)
				if y > m.water_level(p.x, p.z) + 0.2 or m.water_level(p.x, p.z) == g.sea_y:
					land.append(Vector2(p.x, p.z))
	return land


func _shore() -> Array:
	# the sea's, a point on every third grid line, and one on each of the larger lakes
	var g: Node = m.ground
	var shore := []
	for j in range(1, g.nz - 1, 3):
		var row: PackedFloat32Array = g.h.slice(j * g.nx, (j + 1) * g.nx)
		for i in range(1, g.nx - 2):
			if (row[i] - g.sea_y) * (row[i + 1] - g.sea_y) < 0.0:
				var x: float = g.x0 + (i + (g.sea_y - row[i]) / (row[i + 1] - row[i])) * g.cell
				var z: float = g.z0 + j * g.cell
				var up := _uphill(x, z)
				if up.length() > 0.02:
					shore.append([Vector3(x, g.sea_y, z), up.normalized(), g.sea_y])
	var some := []
	var n := mini(SWIM_POINTS - LAKE_POINTS, shore.size())
	for s in n:
		some.append(shore[int(floor((s + 0.5) * shore.size() / n))])
	var big: Array = g.lakes.filter(func(l): return l.cells > 60)
	big.sort_custom(func(a, b): return a.cells > b.cells)
	for lk in big.slice(0, LAKE_POINTS):
		var c := Vector2.ZERO
		var area := 0.0
		for r in lk.rects:
			var w: float = (r[2] - r[0]) * (r[3] - r[1])
			c += Vector2(g.x0 + (r[0] + r[2]) * 0.5 * g.cell, g.z0 + (r[1] + r[3]) * 0.5 * g.cell) * w
			area += w
		c /= area
		for a in 12:
			var d := Vector2.from_angle(a * TAU / 12.0 + 0.3)
			var got := false
			for k in range(1, 400):
				var q := c + d * k
				if g.height(q.x, q.y) > lk.level and g.height(q.x - d.x * 9.0, q.y - d.y * 9.0) < lk.level - 0.5:
					var up := _uphill(q.x, q.y)
					if up.length() > 0.02 and up.normalized().dot(Vector3(d.x, 0, d.y)) > 0.5:
						some.append([Vector3(q.x, lk.level, q.y), up.normalized(), float(lk.level)])
						got = true
						break
			if got:
				break
	return some


func _uphill(x: float, z: float) -> Vector3:
	var g: Node = m.ground
	return Vector3(g.height(x + 1.0, z) - g.height(x - 1.0, z), 0, g.height(x, z + 1.0) - g.height(x, z - 1.0))
