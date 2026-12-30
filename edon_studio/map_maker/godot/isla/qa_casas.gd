# The entrances (V9.14, island loop 4, criterion A8): the hero goes up to a city's doors and away again (`--qa casas`).
#   doors   every door of every city with baked buildings. From the room there is before it the hero jogs at the door: it
#           must end against it, before its leaf, and not in the wall; then away. In none of these walks may a tick move it
#           further to a side than a walk can (`thrown`);
#   along   from before the door along the wall, both ways: where nothing solid higher than the hero can step stands in the way
#           of its middle or sides it must get on, over the steps and kerbs there. A walk that ends early is looked at once
#           more, with rays closer together than a lamp's pole is wide: only a thing they meet where it ended excuses it (`met`),
#           not one farther on; nothing excuses a fall;
#   walls   rays at WALL_Y over the door's foot meet the wall where it is drawn;
#   trees   every tree the city brought is met from four sides where its trunk is drawn, and stands on the city's ground.
# Written by the author of the buildings, not by the independent checker: island_casas_check.py reads the same files without
# this code.
extends RefCounted

const FAR := 1.3                   # metres before the door the hero starts at, where there is room
const LOOK := [0.385, 0.9, 1.4, 1.75]      # metres over its feet a thing in the way is looked for: the lowest just over what it can step up
const TOUCH := 0.06                # how much more than its radius from the wall still counts as against the door
const ASIDE := 0.10                # it walks straight at the door: further to a side something has moved it
const THROWN := 0.10               # metres to a side in one tick: sliding along something gives at most 0.05
const ALONG_S := 0.6
const WALL_Y := [0.5, 1.0, 1.6]
const WALL_TOL := 0.02
const TREE_TOL := 0.05

var bot: Node
var m: Node3D
var out := {"doors": 0, "reached": 0, "left": 0, "short": 0, "inside": 0, "fell": 0, "no_floor": 0, "held": 0, "tight": 0,
	"thrown": 0, "max_aside_in_a_tick": 0.0, "along": {"walks": 0, "on": 0, "jammed": 0, "fell": 0, "in_the_way": 0, "met": 0}, "walls": {"rays": 0, "agree": 0, "off": 0, "max_off": 0.0},
	"trees": {"trees": 0, "rays": 0, "agree": 0, "hidden": 0, "off": 0, "off_the_ground": 0},
	"cities": {}, "not_shown": [], "defects": []}


func run(b: Node) -> void:
	bot = b
	m = b.m
	var t0 := Time.get_ticks_msec()
	for t in m.anchors.tiles:
		if FileAccess.file_exists("res://isla/ter/isla_casas_%s.json" % t):
			await _city(t)
	bot.rep["casas"] = out
	_gates()
	print("ISLAND_QA casas ", bot.rep["gates"]["casas_doors"], " ", bot.rep["gates"]["casas_along"], " ", bot.rep["gates"]["casas_walls"], " ",
		bot.rep["gates"]["casas_trees"], " in ", Time.get_ticks_msec() - t0, " ms")


func _gates() -> void:
	var a: Dictionary = out.along
	bot._gate("casas_doors", out.doors > 0 and out.reached == out.doors and out.left == out.doors and out.thrown == 0 and out.not_shown.is_empty(),
		{"doors": out.doors, "reached": out.reached, "left": out.left, "thrown": out.thrown, "short": out.short, "inside": out.inside, "fell": out.fell, "no_floor": out.no_floor, "held": out.held, "tight": out.tight})
	bot._gate("casas_along", a.on > 0 and a.jammed == 0 and a.fell == 0 and a.walks == a.on + a.in_the_way + a.met, a)
	bot._gate("casas_walls", out.walls.agree > 0 and out.walls.off == 0, out.walls)
	bot._gate("casas_trees", out.trees.agree > 0 and out.trees.off == 0 and out.trees.off_the_ground == 0, out.trees)


func _city(t: String) -> void:
	var an = m.anchors.tiles[t].anchor
	await m.settle_at(float(an[0]), float(an[1]))
	if not m.streamer.builds[t].is_empty():
		out.cities["%s_%d" % [t, bot.part]] = {"build": m.streamer.builds[t].back()}
	if m.streamer.state[t] != 2 or m.streamer.nodes[t].ext.get("exterior", "") != "v3":
		out.not_shown.append([t, m.streamer.nodes[t].ext if m.streamer.nodes.get(t) != null else "no tile"])
		return
	var n: Node3D = m.streamer.nodes[t]
	var list: Array = n.doors
	var c: Dictionary = out.cities["%s_%d" % [t, bot.part]]
	c.merge({"doors": n.doors.size(), "tested": 0})
	for k in range(bot.part, list.size(), bot.parts):
		c.tested += 1
		await _door(t, n, list[k])
	await _trees(t, n)


func _say(what: String, t: String, d: Dictionary, at: Vector3, more = null) -> void:
	if out.defects.size() < 200:
		out.defects.append([what, t, int(d.get("building", 0)), at.snapped(Vector3.ONE * 0.01), more])


func _ray(a: Vector3, way: Vector3, far: float, mask: int) -> float:
	var q := PhysicsRayQueryParameters3D.create(a, a + way * far, mask)
	q.exclude = [m.player.get_rid()]
	var hit: Dictionary = bot._space().intersect_ray(q)
	return a.distance_to(hit.position) if hit else INF


func _put(at: Vector3) -> Dictionary:
	# set down where it is to stand: the bot's own metre of fall would start in the balcony over the door
	return await bot._land(at - Vector3(0, 0.95, 0))


func _go(t: String, d: Dictionary, way: Vector3, seconds: float, until: Callable) -> Dictionary:
	# the bot's walk, watched tick by tick: how far one moved the hero to a side (a step up goes over the edge it faces)
	var p: CharacterBody3D = m.player
	var seen := [p.global_position, p.step_ups, 0.0, p.global_position]
	var r: Dictionary = await bot._drive(way, "jog", seconds, func(q):
		var side := absf((q.global_position - seen[0]).cross(way).y)
		if q.step_ups == seen[1] and side > seen[2]:
			seen[2] = side
			seen[3] = seen[0]
		seen[0] = q.global_position
		seen[1] = q.step_ups
		return until.call(q))
	out.max_aside_in_a_tick = maxf(out.max_aside_in_a_tick, snappedf(seen[2], 0.001))
	if seen[2] > THROWN:
		out.thrown += 1
		_say("thrown", t, d, seen[3], snappedf(seen[2], 0.001))
	return r


func _free(at: Vector3, way: Vector3, far: float, rays := 3) -> bool:
	# nothing in the way of the capsule: its middle and sides, or `rays` of them across it
	var side: Vector3 = Vector3(-way.z, 0, way.x) * (m.player.CAP_R - 0.01)
	for y in LOOK:
		for i in rays:
			if _ray(at + side * (2.0 * i / (rays - 1) - 1.0) + Vector3(0, y, 0), way, far, m.player.collision_mask) < INF:
				return false
	return true


func _door(t: String, n: Node3D, d: Dictionary) -> void:
	var p: CharacterBody3D = m.player
	var at: Vector3 = n.to_global(d.at)
	var o: Vector3 = d.out
	var w: Vector3 = d.along
	out.doors += 1
	if at.distance_to(p.global_position) > 60.0:
		await m.settle_at(at.x, at.z)
	else:
		m.plants.solid_round(at, true)
	# the room before it
	var room: float = FAR + p.CAP_R + 0.05
	for y in LOOK:
		for s in [-1.0, 0.0, 1.0]:
			room = minf(room, _ray(at + Vector3(0, y, 0) + o * 0.03 + w * (s * (p.CAP_R - 0.01)), o, FAR + 0.4, p.collision_mask) + 0.03)
	var off: float = room - p.CAP_R - 0.05
	if off < p.CAP_R + 0.1:
		out.tight += 1
		off = p.CAP_R + 0.1
	# the wall where it is drawn
	for y in WALL_Y:
		var hit := _ray(at + Vector3(0, y, 0) + o * (off - 0.02), -o, off + 0.5, 1)
		out.walls.rays += 1
		var e := absf(hit - (off - 0.02))
		if e <= WALL_TOL:
			out.walls.agree += 1
			out.walls.max_off = maxf(out.walls.max_off, e)
		else:
			out.walls.off += 1
			_say("wall", t, d, at + Vector3(0, y, 0), snappedf(e, 0.001))
	# up to it
	var f := at + o * off
	f.y = m.top(f.x, f.z) if absf(m.top(f.x, f.z) - at.y) < 0.5 else at.y - float(d.step)
	if not (await _put(f)).floor:
		out.no_floor += 1
		_say("no floor", t, d, f)
		return
	var near: Callable = func(q): return (q.global_position - at).dot(o) < p.CAP_R + 0.02
	var go: Dictionary = await _go(t, d, -o, 1.2, near)
	for k in 6:                                         # and pressing on: the wall holds
		p.move_input = -o
		await bot.get_tree().physics_frame
	p.move_input = Vector3.ZERO
	var end: Vector3 = p.global_position
	var gap: float = (end - at).dot(o)
	if go.below > 0.8 or end.y < at.y - 0.6:
		out.fell += 1
		_say("fell", t, d, end)
	elif gap < p.CAP_R - 0.05:
		out.inside += 1
		_say("inside", t, d, end, snappedf(gap, 0.001))
	elif gap > p.CAP_R + TOUCH or absf((end - at).dot(w)) > ASIDE or end.y > at.y + 0.08:
		out.short += 1
		_say("short", t, d, end, [snappedf(gap, 0.001), snappedf((end - at).dot(w), 0.001), snappedf(end.y - at.y, 0.001), bot._touch(-o)])
	else:
		out.reached += 1
	# and away
	var want := maxf(0.1, minf(0.6, off - p.CAP_R - 0.05))
	await _go(t, d, o, 0.8, func(q): return (q.global_position - end).dot(o) > want)
	if (p.global_position - end).dot(o) > want - 0.03:
		out.left += 1
	else:
		out.held += 1
		_say("held", t, d, p.global_position, bot._touch(o))
	# along the wall
	for s in [-1.0, 1.0]:
		if not (await _put(f)).floor:
			continue
		var from: Vector3 = p.global_position
		out.along.walks += 1
		if not _free(from, w * s, 1.4):
			out.along.in_the_way += 1
			continue
		var a: Dictionary = await _go(t, d, w * s, ALONG_S, func(q): return (q.global_position - from).dot(w * s) > 1.1)
		var got: float = (a.end - from).dot(w * s)
		if a.end.y < from.y - 0.6:
			out.along.fell += 1
			_say("fell along", t, d, a.end, [snappedf(got, 0.01), s])
		elif got > 0.9:
			out.along.on += 1
		elif not _free(from, w * s, got + p.CAP_R + 0.1, 9):   # 5 cm apart: a pole of 8 cm stood between the three
			out.along.met += 1
		else:
			out.along.jammed += 1
			_say("along", t, d, a.end, [snappedf(got, 0.01), s, bot._touch(w * s)])


func _trees(t: String, n: Node3D) -> void:
	var pl: Node = m.plants
	var k := -1
	for c in pl.city.get(t, {}):
		for q in pl.city[t][c]:
			k += 1
			var r: float = float(pl.kinds[q[0]].trunk) * float(q[3])
			if k % bot.parts != bot.part or r <= 0.0:
				continue
			var p: Vector3 = q[1]
			r = maxf(0.08, r)
			pl.solid_round(p, true)
			await bot.get_tree().physics_frame
			out.trees.trees += 1
			var under: float = m.top(p.x + r + 0.12, p.z)            # beside the trunk
			if absf(p.y - (n.position.y + 0.02)) > 0.011 or (absf(under - p.y) > 0.2 and absf(under - p.y) < 0.5):
				out.trees.off_the_ground += 1
				_say("off the ground", t, {}, p, snappedf(under - p.y, 0.01))
			for y in [0.5, 1.2]:
				for a in 4:
					var dir := Vector3.FORWARD.rotated(Vector3.UP, a * PI * 0.5 + 0.35)
					var hit := _ray(p + Vector3(0, y, 0) - dir * (r + 0.6), dir, 2.0 * r + 1.2, 1 | pl.PLANT_BIT)
					out.trees.rays += 1
					if hit < 0.6 - TREE_TOL:
						out.trees.hidden += 1                         # a wall or a neighbour stands in the way
					elif hit <= 0.6 + TREE_TOL:
						out.trees.agree += 1
					else:
						out.trees.off += 1
						_say("tree", t, {}, p, [pl.kinds[q[0]].name, y, snappedf(hit, 0.01) if hit < INF else "through"])
