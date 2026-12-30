# The kerb gate (V9.14, island loop 4, criterion A1): the hero crosses every kerb it is set before (`--qa kerb`).
#   known   KNOWN starts on a 1 cm grid at Mayaguez's south rim, where 3 of 9 edge runs jammed in V9.13;
#   high    in every city the HIGH highest kerbs the hero can still step up: walked at, and from RESTS, already resting
#           against the edge with the capsule that far over it, which is how that jam leaves the hero (of its 20 jams in
#           36,000 starts round the four rims, 16 stood at the 0.20 m kerbs);
#   tight   in every city up to TIGHT of the kerbs where a hero standing against them has room to rise, and from STEP_BACK
#           further back has not: a road's shoulder, or the plate itself, is there. 25 of the 5,952 kerbs of the four rims.
#           A step-up tried only from further back jams here (6ca413b: 49 of 36,000 starts round the rims), and an edge run,
#           a walk every 25 m, does not see it.
# At each place PHASES walks spread over what a jog covers in one tick: whether a walk jams depends on where in the tick the
# body meets the edge. Crossed: PAST the edge within DRIVE_S. Anything else fails the gate (a jam, a fall, no floor to start
# on), and so does a city that is not shown or gives fewer than HIGH kerbs, and an island without one tight kerb.
extends RefCounted

const KNOWN := 300
const KNOWN_AT := Vector2(-4392.2, 277.5)
const KNOWN_WAY := Vector3(-0.98, 0, -0.17)
const KNOWN_PAST := 2.0            # metres on its way that count as across there
const HIGH := 4
const HIGH_APART := 60.0
const TIGHT := 6
const TIGHT_APART := 5.0
const LOW := 0.07                  # a lower kerb is a slope to the capsule's round foot: it walks up it
const PHASES := 12
const PHASE := 0.005               # metres between two walks' starts
const RUN_UP := 0.56               # metres from the edge to the nearest start
const RESTS := [0.008, 0.010, 0.012]     # from 6 to 7.5 mm on the kerb itself read as a ceiling
const BEHIND := 0.03               # metres: mom_player.gd's STEP_BACK
const PAST := 0.4                  # metres past the edge that count as across
const DRIVE_S := 1.0
const SQUARE := 64.0               # the rim is read a square at a time, its roads and plants made solid first

var bot: Node
var m: Node3D
var out := {"starts": 0, "crossed": 0, "jammed": 0, "fell": 0, "no_floor": 0, "known": {"starts": 0, "crossed": 0}, "high": {"starts": 0, "crossed": 0},
	"rests": {"starts": 0, "crossed": 0}, "tight": {"starts": 0, "crossed": 0}, "cities": {}, "max_kerb": 0.0, "not_shown": [], "few": [], "defects": []}


func run(b: Node) -> void:
	bot = b
	m = b.m
	var t0 := Time.get_ticks_msec()
	await _known()
	for t in m.anchors.tiles:
		await _rim(t)
	bot.rep["kerb"] = out
	bot._gate("kerb_crossed", out.known.starts == KNOWN and out.tight.starts > 0 and out.crossed == out.starts
		and out.not_shown.is_empty() and out.few.is_empty(),
		{"starts": out.starts, "crossed": out.crossed, "jammed": out.jammed, "fell": out.fell, "no_floor": out.no_floor, "known": out.known,
		"high": out.high, "rests": out.rests, "tight": out.tight, "not_shown": out.not_shown, "few": out.few})
	print("ISLAND_QA kerb ", bot.rep["gates"]["kerb_crossed"], " in ", Time.get_ticks_msec() - t0, " ms")


func _known() -> void:
	await m.settle_at(KNOWN_AT.x, KNOWN_AT.y)
	for k in 3:
		await bot.get_tree().physics_frame
	var way := KNOWN_WAY.normalized()
	for r in KNOWN:
		var f := Vector3(KNOWN_AT.x + 0.01 * (r % 15), 0, KNOWN_AT.y - 0.1 + 0.01 * (r / 15))
		await _start("known", "mayaguez", f, way, f + way * KNOWN_PAST, 0.0)


func _rim(t: String) -> void:
	var an = m.anchors.tiles[t].anchor
	await m.settle_at(float(an[0]), float(an[1]))
	if m.streamer.state[t] != 2:
		out.not_shown.append(t)
		return
	var squares := {}
	for e in m.rim(t):
		var mid: Vector3 = (e[0] + e[1]) * 0.5
		var q := Vector2i(floori(mid.x / SQUARE), floori(mid.z / SQUARE))
		if not squares.has(q):
			squares[q] = []
		squares[q].append([mid, e[2]])
	var high := []
	var tight := []
	for q in squares:
		await m.settle_at((q.x + 0.5) * SQUARE, (q.y + 0.5) * SQUARE)
		for e in squares[q]:
			var k := _kerb(e[0], e[1])
			if not k.is_empty():
				(tight if _tight(k) else high).append(k)
	high.sort_custom(func(a, b): return a.h > b.h or (a.h == b.h and (a.mid.x < b.mid.x or (a.mid.x == b.mid.x and a.mid.z < b.mid.z))))
	tight.sort_custom(func(a, b): return a.mid.x < b.mid.x or (a.mid.x == b.mid.x and a.mid.z < b.mid.z))
	var ways := {"high": _spread(high, HIGH, HIGH_APART), "tight": _spread(tight, TIGHT, TIGHT_APART)}
	out.cities[t] = {"kerbs": high.size() + tight.size(), "tight_kerbs": tight.size(), "high": ways.high.map(func(k): return k.h), "tight": ways.tight.map(func(k): return k.h)}
	if ways.high.size() < HIGH:
		out.few.append(t)
	for kind in ways:
		for k in ways[kind]:
			out.max_kerb = maxf(out.max_kerb, k.h)
			await m.settle_at(k.mid.x, k.mid.z)
			for n in PHASES:
				await _start(kind, t, k.mid + k.o * (RUN_UP + PHASE * n), -k.o, k.mid - k.o * PAST, k.h)
			if kind == "high":
				for deep: float in RESTS:
					await _start("rests", t, _against(k, deep), -k.o, k.mid - k.o * PAST, k.h, false)


func _kerb(mid: Vector3, o: Vector3) -> Dictionary:
	# the kerb there, if it is one the hero has to step up and nothing stands in the way or on the way to it
	var h: float = mid.y - m.top(mid.x + o.x * 0.2, mid.z + o.z * 0.2)
	if not (h > LOW and h <= m.player.STEP_H):
		return {}
	var far := mid + o * (RUN_UP + PHASE * PHASES)
	far.y = m.top(far.x, far.z)
	if absf(far.y - mid.y) > m.player.STEP_H or bot._obstacle(far, -o, far.distance_to(mid) + PAST + 0.4):
		return {}
	return {"mid": mid, "o": o, "h": snappedf(h, 0.001)}


func _against(k: Dictionary, deep: float) -> Vector3:
	# where the hero stands against the edge with the capsule `deep` metres over it
	var r: float = m.player.CAP_R - deep
	var under: float = maxf(0.0, m.player.CAP_R - k.h)               # how far the edge is under the middle of the round part
	var at: Vector3 = k.mid + k.o * sqrt(r * r - under * under)
	return Vector3(at.x, k.mid.y - k.h, at.z)


func _tight(k: Dictionary) -> bool:
	# standing against it, as high as what is behind makes it stand, there is room to rise; from BEHIND further back there is not
	var p: CharacterBody3D = m.player
	var up := Vector3(0, p.STEP_H + 0.01, 0)
	for n in 5:
		var at := Transform3D(Basis(), _against(k, 0.0) + Vector3(0, 0.005 + 0.01 * n, 0))
		if not p.test_move(at, up):
			return p.test_move(at.translated(k.o * BEHIND), up)
	return false


static func _spread(kerbs: Array, n: int, apart: float) -> Array:
	var got := []
	for k in kerbs:
		if got.size() < n and not got.any(func(q): return q.mid.distance_to(k.mid) < apart):
			got.append(k)
	return got


func _start(kind: String, t: String, f: Vector3, way: Vector3, goal: Vector3, h: float, drop := true) -> void:
	# one start: dropped onto the ground at f, or set down there as it is; then a jog that way
	out.starts += 1
	out[kind].starts += 1
	if drop:
		f.y = m.top(f.x, f.z)
		if not (await bot._land(f)).floor:
			out.no_floor += 1
			out.defects.append([kind, t, "no_floor", f.snapped(Vector3.ONE * 0.001)])
			return
	else:
		m.player.global_position = f
		m.player.velocity = Vector3.ZERO
		m.player.mode = "ground"
		m.player.set_physics_process(true)
	var d: Dictionary = await bot._drive(way, "jog", DRIVE_S, func(p): return (p.global_position - goal).dot(way) > 0.0)
	if (d.end - goal).dot(way) > 0.0 and absf(d.end.y - f.y) < 1.0:
		out.crossed += 1
		out[kind].crossed += 1
		return
	var how := "fell" if d.below > 0.6 or absf(d.end.y - f.y) >= 1.0 else "jammed"
	out[how] += 1
	if out.defects.size() < 200:
		out.defects.append([kind, t, how, f.snapped(Vector3.ONE * 0.001), d.end.snapped(Vector3.ONE * 0.001), h, bot._touch(way)])
