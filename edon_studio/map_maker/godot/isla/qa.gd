# The traversal QA on the new ground (V9.12): qa_bot.gd's gates, asked of this world.
#   ground  every triangle of the land and of the shallows within SHELF of a shore, every 4th cell of the open sea; again
#           round every city with it shown;
#   solids  PLANTS_TESTED trees and stones over the whole island: rays from four sides at the hero's knee and chest meet
#           each trunk where it is drawn (within SOLID_TOL), and it stands on the ground;
#   roads   rays at every station of the island's roads, on the middle, the lanes, the edges and the gravel (in a
#           crossing: all but the gravel), with the
#           cities near it shown: the first thing under the sky there is the road, at the height it was laid at;
#   walk, edges, swim  as before; the lakes' and rivers' own water counts as water, and lakes are swum too.
extends "res://play/qa_bot.gd"

const PLANTS_TESTED := 1500
const SHELF := 3.0                     # metres of water: shallower than this counts as shore
const LAKE_POINTS := 24
const ROAD_TOL := 0.08                 # metres between a road as laid and what a ray meets: its mesh rounds its bends ...
const ROAD_LEAN := 0.1                 # ... and as many more for each metre it climbs a metre along the line asked about


func _extra(modes: PackedStringArray) -> void:
	# gates in files of their own: each a RefCounted with run(bot), using the bot's _gate, _land, _drive, rep, part, parts
	for e in [["kerb", "res://isla/qa_kerb.gd"], ["casas", "res://isla/qa_casas.gd"]]:
		if e[0] in modes:
			if ResourceLoader.exists(e[1]):
				await load(e[1]).new().run(self)
			else:
				_gate(e[0] + "_ran", false, "no " + e[1])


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


func _roads() -> void:
	var r: Node = m.roads
	var out := {"roads": 0, "stations": 0, "rays": 0, "missing": 0, "covered": 0, "off": 0, "slipped": 0, "max_off": 0.0, "where": []}
	if r == null:
		_gate("roads_as_laid", false, "no roads")
		return
	var order := range(r.edges.size())
	order.sort_custom(func(a, b): return _square(r, a) < _square(r, b))         # neighbours after one another
	var t0 := Time.get_ticks_msec()
	for q in range(order.size() * part / parts, order.size() * (part + 1) / parts):
		var e: Array = r.edges[order[q]]
		var a := int(e[3])
		var n := int(e[4])
		var hw: float = r.width[int(e[2])] * 0.5
		out.roads += 1
		var last := Vector3(INF, 0, 0)
		var s := 0.0
		var whole := 0.0
		for k in range(a, a + n - 1):
			whole += Vector2(r.at[k + 1].x - r.at[k].x, r.at[k + 1].z - r.at[k].z).length()
		for k in range(a, a + n):
			var p: Vector3 = r.at[k]
			if k > a:
				s += Vector2(p.x - r.at[k - 1].x, p.z - r.at[k - 1].z).length()
			if p.distance_to(last) > 90.0:
				await m.settle_at(p.x, p.z)
				last = p
			var t: Vector3 = r.at[mini(k + 1, a + n - 1)] - r.at[maxi(k - 1, a)]
			var right := Vector3(-t.z, 0, t.x).normalized()
			var open: bool = s > float(e[8]) + 0.5 and s < whole - float(e[9]) - 0.5      # past the crossings' own ground
			var strip: bool = s > float(e[8]) - 1.0 and s < whole - float(e[9]) + 1.0       # where a motorway's middle stands
			var end: bool = k == a or k == a + n - 1                                  # there the ground is the crossing's
			out.stations += 1
			for o in ([0.07] if end else [0.07, -0.5 * hw, 0.5 * hw, 0.25 - hw, hw - 0.25] + ([-0.6 - hw, 0.6 + hw] if open else [])):
				if (int(e[2]) == 0 and absf(o) < 0.8 and strip) or (absf(o) > hw and r.on_bridge(e, k)):
					continue                                  # the motorway's middle strip, a bridge's parapet stand there
				var tol := ROAD_TOL + ROAD_LEAN * _climb(r, k, a, n, o)
				_ray_road(r, p + right * o, -0.025 if absf(o) > hw else 0.0, absf(o) > hw, tol, out, [order[q], k - a, snappedf(o, 0.1), int(open)])
	rep["roads"] = out
	_gate("roads_as_laid", out.missing == 0 and out.covered == 0 and out.off == 0 and out.rays > 0,
		{"roads": out.roads, "stations": out.stations, "rays": out.rays, "missing": out.missing, "covered": out.covered, "off": out.off,
		"slipped": out.slipped, "max_off": snappedf(out.max_off, 0.001)})
	print("ISLAND_QA roads ", rep["gates"]["roads_as_laid"], " in ", Time.get_ticks_msec() - t0, " ms")


static func _square(r: Node, e: int) -> int:
	var p: Vector3 = r.at[int(r.edges[e][3])]
	var c := Vector2i(floori(p.x / 500.0) + 64, floori(p.z / 500.0) + 64)
	return c.y * 256 + (c.x if c.y % 2 == 0 else 255 - c.x)


static func _climb(r: Node, k: int, a: int, n: int, o: float) -> float:
	# how steeply the line o metres right of the middle climbs at station k: on the inside of a hairpin far more than the road
	var q: Array[Vector3] = []
	for i in [maxi(k - 1, a), mini(k + 1, a + n - 1)]:
		var t: Vector3 = r.at[mini(i + 1, a + n - 1)] - r.at[maxi(i - 1, a)]
		q.append(r.at[i] + Vector3(-t.z, 0, t.x).normalized() * o)
	return minf(absf(q[1].y - q[0].y) / maxf(Vector2(q[1].x - q[0].x, q[1].z - q[0].z).length(), 0.1), 1.0)


func _ray_road(r: Node, p: Vector3, dy: float, gravel: bool, tol: float, out: Dictionary, who: Array) -> void:
	var got := _road_under(r, p, dy, gravel, tol)
	out.rays += 1
	if got[0] == "":
		return
	var round_it := 0
	for o: Vector2 in [Vector2(0.04, 0.03), Vector2(-0.03, 0.04), Vector2(-0.04, -0.03), Vector2(0.03, -0.04)]:
		round_it += int(_road_under(r, p + Vector3(o.x, 0, o.y), dy, gravel, tol)[0] == "")
	if round_it == 4:                                                 # the ray went between two triangles, not through a hole
		out.slipped += 1
		return
	out[got[0]] += 1
	if got[0] == "off":
		out.max_off = maxf(out.max_off, absf(got[1]))
	if out.where.size() < 2000:
		out.where.append([got[0], p.snapped(Vector3(0.1, 0.1, 0.1)), snappedf(got[1], 0.01), got[2], who, got[3]])


func _road_under(r: Node, p: Vector3, dy: float, gravel: bool, tol: float) -> Array:
	# what a ray meets there: ["" when it is the road at its height, or what is wrong, how far off, the layer, whose it is]
	var q := PhysicsRayQueryParameters3D.create(p + Vector3(0, 2.3, 0), p - Vector3(0, 1.5, 0), 1 | m.plants.PLANT_BIT)
	q.exclude = [m.player.get_rid()]
	var hit := _space().intersect_ray(q)
	if not hit:
		return ["missing", 0.0, 0, ""]
	var d: float = hit["position"].y - p.y - dy
	var layer: int = PhysicsServer3D.body_get_collision_layer(hit["rid"])
	var whose := str(m.get_path_to(hit["collider"])) if hit["collider"] != null else ""
	if layer & (r.ROAD_BIT | r.RAIL_BIT) == 0:
		return ["covered", d, layer, whose]
	if absf(d) > tol and not (gravel and d > 0.0):              # a bridge's parapet stands where the gravel would be
		return ["off", d, layer, whose]
	return ["", d, layer, whose]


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
