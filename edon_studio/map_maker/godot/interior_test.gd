extends Node3D
# V9.10.2 interior walk test (world.gd --interior-test TILE [--shots]): one scan tile built with exterior v2, a named
# building's door, its interior cell, and a character (capsule at round 5's scale: 1.76 m tall, 0.36 m wide) walked by
# waypoints: up to the door (fade, into the cell), to the stair foot, up the stairs to the upper floor, back down,
# out through the door gap (fade, back outside). Every physics frame: a capsule 5 mm smaller than the character's must
# touch nothing static (no clipping), and the follow camera must not be inside anything. At each move the screen must
# be fully black, and the camera must take the cell's own environment going in and the world's coming out. With
# --shots: renders at the door, downstairs, upstairs (an overview camera, and the follow camera) and back outside at
# 1920x1080 and 390x844; an interior render may not be blown out (near-white texels at most WHITE_MAX of the frame).

const R := 0.09
const HGT := 0.44
const SPEED := 0.5                 # units/s (2 m/s)
const G := 2.45                    # 9.8 m/s2 at one unit = 4 m
const WAYPOINT_S := 20.0
const WHITE_MAX := 0.02            # V9.10.2 first run: 0.36 of the upstairs render was near white

var world
var tile: Node3D
var cell
var body: CharacterBody3D
var fade: ColorRect
var cam: Camera3D
var probe := CapsuleShape3D.new()
var overlaps := 0
var overlap_first: Array = []
var cam_inside := 0
var frames := 0
var max_up := -INF
var wps: Array = []
var wi := 0
var t_wp := 0.0
var timeouts: Array = []
var phase := "outside"
var door: Dictionary = {}
var portals: Array = []
var done := false
var paused := false
var shot_cam := false
var shot_cam_inside := 0
var shot_white := {}               # file -> [near-white fraction, phase]
var suns: Array = []               # V9.10.3 door ground: the island's directional lights, copied out of the hidden island


func run(w, tname: String, do_shots: bool) -> void:
	world = w
	w.set_meta("interior_shots", do_shots)
	if do_shots:
		DirAccess.make_dir_absolute("res://renders")
	w.island.visible = false
	# V9.10.3 door ground (BLD-19): Sigma's island adds the world's only sun as its own child, so hiding the island
	# left the street lit by the blue sky alone. Measured on i01_door (the plate's photo under 64,220 sampled ground
	# pixels, luminance correlation 0.95): linear gain rendered / photo (0.073, 0.757, 1.837), 81% of the ground pixels
	# in the README's water colour, 0% of the photo under them; with the sun (w10_ponce_street) the gain is (1.90, 2.36,
	# 2.55). The sun is kept as a copy outside the hidden island, lit outside and dark in the cell (the cell has its own
	# lights and environment).
	for c in w.island.get_children():
		if c is DirectionalLight3D:
			var sun: DirectionalLight3D = c.duplicate()
			sun.name = "world_sun_%d" % suns.size()
			add_child(sun)
			sun.global_transform = c.global_transform
			suns.append(sun)
	w.streamer.enabled = false
	tile = w.streamer.make_tile(tname, null)
	tile.exterior = "v2"
	tile.visible = true
	add_child(tile)                                 # Sigma's scan_tile(), the trim, exterior v2: one call
	for b in tile.find_children("*", "StaticBody3D", true, false):
		if b.has_meta("layer"):                    # V9.11.1: a city is solid only when shown; this one is shown here
			b.collision_layer = int(b.get_meta("layer"))
	probe.radius = R - 0.005
	probe.height = HGT - 0.01
	await get_tree().physics_frame
	await get_tree().physics_frame
	var space := get_world_3d().direct_space_state
	for d in tile.doors:
		if d.name == "" and door.is_empty() == false:
			continue
		var at: Vector3 = tile.to_global(d.at)
		var front: Vector3 = at + d.out * 1.6
		if _blocked(space, front + Vector3(0, 0.03, 0)) or _blocked(space, at + d.out * 0.5 + Vector3(0, 0.03, 0)):
			continue
		var down := PhysicsRayQueryParameters3D.create(front + Vector3(0, 0.3, 0), front - Vector3(0, 0.3, 0))
		if space.intersect_ray(down).is_empty():
			continue                                  # no ground (plate) in front of this door
		door = d
		if d.name != "":
			break
	world.check(not door.is_empty(), "%s: no door with free ground in front" % tname)
	if door.is_empty():
		return
	var at: Vector3 = tile.to_global(door.at)
	var out: Vector3 = door.out
	# the cell, away from the map
	cell = load("res://scripts/interior_cell.gd").new()
	cell.size = cell.get_script().size_for(float(door.footprint.x), float(door.footprint.y))
	cell.building = int(door.building)
	cell.label = str(door.name)
	add_child(cell)
	cell.global_position = Vector3(at.x, at.y - 200.0, at.z)
	cell.build()
	# fade overlay
	var cl := CanvasLayer.new()
	cl.layer = 10
	add_child(cl)
	fade = ColorRect.new()
	fade.color = Color(0, 0, 0, 0)
	fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fade.set_anchors_preset(Control.PRESET_FULL_RECT)
	cl.add_child(fade)
	# the character
	body = CharacterBody3D.new()
	body.name = "walker"
	var cs := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = R
	cap.height = HGT
	cs.shape = cap
	cs.position = Vector3(0, HGT / 2, 0)
	body.add_child(cs)
	var vis := MeshInstance3D.new()
	var cm := CapsuleMesh.new()
	cm.radius = R
	cm.height = HGT
	var vm := StandardMaterial3D.new()
	vm.albedo_color = Color(0.85, 0.25, 0.2)
	cm.material = vm
	vis.mesh = cm
	vis.position = Vector3(0, HGT / 2, 0)
	body.add_child(vis)
	body.floor_max_angle = deg_to_rad(46.0)
	body.floor_snap_length = 0.06
	body.safe_margin = 0.002
	add_child(body)
	body.global_position = at + out * 1.6 + Vector3(0, 0.05, 0)
	cam = Camera3D.new()
	cam.near = 0.02
	cam.far = 3000.0
	add_child(cam)
	cam.current = true
	# portals: the door outside, the gap inside
	var C = cell.get_script()
	var Portal = C.InteriorPortal
	var pin = Portal.new(Vector3(float(door.w), float(door.h), 0.3))      # the door's own size (V9.10.2 first pass: 0.5 x 0.9)
	pin.add_to_group("interior_portals")
	pin.fade = fade
	add_child(pin)
	pin.global_transform = Transform3D(Basis.looking_at(-out), at + out * 0.15 + Vector3(0, float(door.h) / 2.0, 0))
	pin.target = cell.global_transform * cell.spawn_in
	pin.camera = cam
	pin.environment = cell.environment
	var pout = Portal.new(Vector3(C.DOOR_W, C.DOOR_H, 0.12))
	pout.add_to_group("interior_portals")
	pout.fade = fade
	add_child(pout)
	pout.global_transform = cell.global_transform * cell.exit_at
	pout.target = Transform3D(Basis.looking_at(out), at + out * 0.6 + Vector3(0, 0.03, 0))
	pout.camera = cam
	pout.environment = null
	portals = [pin, pout]
	# waypoints: outside, then (after the move in) the cell's, then outside again
	wps = [at + out * 0.05]
	await _settle(20)
	if do_shots:
		await _shots("i01_door")
	set_physics_process(true)
	while not done:
		await get_tree().physics_frame
	await _settle(10)
	if do_shots:
		await _shots("i04_back_outside")
	_report(tname)


func _blocked(space, foot: Vector3) -> bool:
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = probe
	q.transform = Transform3D(Basis(), foot + Vector3(0, HGT / 2, 0))
	return not space.intersect_shape(q, 4).is_empty()


func _world_light(on: bool) -> void:
	# the island's sun (copied out of the hidden island): on outside, off in the cell, which is lit by its own lights
	for s in suns:
		s.visible = on


func _settle(n: int) -> void:
	for k in n:
		await get_tree().physics_frame


func _cell_waypoints() -> Array:
	var W: float = cell.size.x
	var D: float = cell.size.y
	var C = cell.get_script()
	var H: float = C.STOREY
	var sx: float = W / 2 - C.STAIR_W / 2
	var z0: float = cell.report.stair_start_z
	var z1: float = cell.report.stair_end_z
	var c: Transform3D = cell.global_transform
	return [c * Vector3(sx - 0.02, 0, z0 - 0.12), c * Vector3(sx - 0.02, H, z1 + 0.22), c * Vector3(0.0, H, D / 2 - 0.45),
		c * Vector3(sx - 0.02, H, z1 + 0.22), c * Vector3(sx - 0.02, 0, z0 - 0.12), c * Vector3(0, 0, -D / 2 + 0.3),
		c * Vector3(0, 0, -D / 2 - 0.3)]


func _physics_process(delta: float) -> void:
	if body == null or done:
		return
	frames += 1
	var space := get_world_3d().direct_space_state
	# no clipping: a slightly smaller capsule at the character touches nothing
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = probe
	q.transform = body.global_transform * Transform3D(Basis(), Vector3(0, HGT / 2, 0))
	q.exclude = [body.get_rid()]
	var hits := space.intersect_shape(q, 4)
	if not hits.is_empty():
		overlaps += 1
		if overlap_first.size() < 5:
			overlap_first.append([frames, phase, body.global_position, str(hits[0].collider)])
	# camera: behind and above, pulled in front of anything between it and the head (not while a shot camera holds)
	if not shot_cam:
		var head := body.global_position + Vector3(0, HGT * 0.9, 0)
		var fwd := -body.global_transform.basis.z
		var want := head - fwd * 0.9 + Vector3(0, 0.3, 0)
		var ray := PhysicsRayQueryParameters3D.create(head, want)
		ray.exclude = [body.get_rid()]
		var hit := space.intersect_ray(ray)
		cam.global_position = want if hit.is_empty() else hit.position + (head - hit.position).normalized() * 0.04
		if cam.global_position.distance_to(head) > 0.01:
			cam.look_at(head, Vector3.UP)
		var pq := PhysicsPointQueryParameters3D.new()
		pq.position = cam.global_position
		if not space.intersect_point(pq, 1).is_empty():
			cam_inside += 1
	# where the character is
	var in_cell: bool = body.global_position.y < cell.global_position.y + 10.0
	if in_cell:
		max_up = maxf(max_up, body.global_position.y - cell.global_position.y)
	if phase == "outside" and in_cell:
		phase = "inside"
		_world_light(false)
		wps = _cell_waypoints()
		wi = 0
		t_wp = 0.0
	elif phase == "inside" and not in_cell:
		phase = "back"
		_world_light(true)
		wps = [body.global_position + Vector3(door.out.x, 0, door.out.z) * 0.6]
		wi = 0
		t_wp = 0.0
	if body.get_meta("in_transition", false) or paused:
		body.velocity = Vector3.ZERO
		return
	# walk to the next waypoint
	var v := body.velocity
	v.y -= G * delta
	if wi < wps.size():
		var to: Vector3 = wps[wi] - body.global_position
		to.y = 0.0
		t_wp += delta
		if to.length() < 0.04:
			wi += 1
			t_wp = 0.0
			if wi >= wps.size() and phase == "back":
				done = true
			elif phase == "inside" and wi == 1:
				paused = true                       # at the stair foot: hold for the render
				var C = cell.get_script()
				var Wc: float = cell.size.x
				var Dc: float = cell.size.y
				_hold("i02_downstairs", Vector3(-Wc / 2 + 0.2, 1.2, -Dc / 2 + 0.2),
					Vector3(Wc / 2 - C.STAIR_W / 2, 0.35, (float(cell.report.stair_start_z) + float(cell.report.stair_end_z)) / 2), false)
			elif phase == "inside" and wi == 3:
				paused = true                       # upstairs: hold for the render
				var C = cell.get_script()
				var Wc: float = cell.size.x
				var Dc: float = cell.size.y
				var H: float = C.STOREY
				_hold("i03_upstairs", Vector3(Wc / 2 - 0.5, H + 0.6, float(cell.report.stair_end_z) + 0.15),
					Vector3(-0.4, H + 0.15, Dc / 2 - 0.35), true)
		elif t_wp > WAYPOINT_S:
			timeouts.append([phase, wi, body.global_position])
			wi += 1
			t_wp = 0.0
			if wi >= wps.size() and phase != "outside":
				done = true
		else:
			var d := to.normalized()
			v.x = d.x * SPEED
			v.z = d.z * SPEED
			body.look_at(body.global_position + d, Vector3.UP)
	else:
		v.x = 0.0
		v.z = 0.0
	if frames > 60 * 120:
		timeouts.append(["total", wi, body.global_position])
		done = true
	body.velocity = v
	body.move_and_slide()


var _shot_queue: Array = []


func _hold(stem: String, eye: Vector3, at: Vector3, also_follow: bool) -> void:
	# an overview from a fixed point in the cell (cell space), which must not be inside anything
	await _settle(15)
	if world.get_meta("interior_shots", false):
		if also_follow:
			await _shots(stem + "_follow")
		shot_cam = true
		var c: Transform3D = cell.global_transform
		cam.global_position = c * eye
		cam.look_at(c * at, Vector3.UP)
		var pq := PhysicsPointQueryParameters3D.new()
		pq.position = cam.global_position
		if not get_world_3d().direct_space_state.intersect_point(pq, 1).is_empty():
			shot_cam_inside += 1
		await _shots(stem)
		shot_cam = false
	paused = false


func _white_fraction(img: Image) -> float:
	# texels whose darkest channel is at least 247/255, on a 160-wide copy
	var small: Image = img.duplicate()
	small.resize(160, maxi(1, int(160.0 * img.get_height() / img.get_width())), Image.INTERPOLATE_BILINEAR)
	var w := 0
	for y in small.get_height():
		for x in small.get_width():
			var c := small.get_pixel(x, y)
			if minf(c.r, minf(c.g, c.b)) >= 247.0 / 255.0:
				w += 1
	return float(w) / float(small.get_width() * small.get_height())


func _shots(stem: String) -> void:
	for size in [Vector2i(1920, 1080), Vector2i(390, 844)]:
		get_window().size = size
		for k in 6:
			await get_tree().process_frame
		await RenderingServer.frame_post_draw
		var img := get_viewport().get_texture().get_image()
		var file := "%s_%dx%d.png" % [stem, size.x, size.y]
		img.save_png("res://renders/" + file)
		var wf := _white_fraction(img)
		shot_white[file] = [snappedf(wf, 0.0001), phase]
		print("INTERIOR_TEST shot ", file, " ", img.get_size(), " phase ", phase, " near-white ", snappedf(wf, 0.0001))
	get_window().size = Vector2i(1920, 1080)


func _report(tname: String) -> void:
	var moves: Array = []
	for p in portals:
		moves.append_array(p.moves)
	var H: float = cell.get_script().STOREY
	world.check(overlaps == 0, "%s: the character overlapped static geometry in %d of %d physics frames, first %s" % [
		tname, overlaps, frames, str(overlap_first)])
	world.check(cam_inside == 0, "%s: the camera was inside geometry in %d frames" % [tname, cam_inside])
	world.check(moves.size() == 2, "%s: %d door moves, expected in and out: %s" % [tname, moves.size(), str(moves)])
	for m in moves:
		world.check(is_equal_approx(float(m[2]), 1.0), "%s: a move happened at fade alpha %.2f, not fully black" % [tname, m[2]])
	world.check(max_up >= H - 0.02, "%s: highest point in the cell %.3f, upper floor at %.3f" % [tname, max_up, H])
	world.check(phase == "back" and done, "%s: walk ended in phase %s" % [tname, phase])
	world.check(timeouts.is_empty(), "%s: waypoints not reached: %s" % [tname, str(timeouts)])
	world.check(int(cell.report.get("lights", 0)) >= 3, "%s: interior lights %d" % [tname, int(cell.report.get("lights", 0))])
	world.check(moves.size() == 2 and moves[0][5] == "interior" and moves[1][5] == "world",
		"%s: camera environment at the moves %s, expected interior then world" % [tname, str(moves.map(func(m): return m[5]))])
	world.check(bool(cell.report.get("textures_mipmapped", false)), "%s: an interior texture has no mipmaps" % tname)
	world.check(shot_cam_inside == 0, "%s: an overview camera was inside geometry" % tname)
	for f in shot_white:
		if shot_white[f][1] == "inside":
			world.check(float(shot_white[f][0]) <= WHITE_MAX, "%s: %s is blown out: %.4f of it near white (at most %.2f)" % [
				tname, f, float(shot_white[f][0]), WHITE_MAX])
	print("INTERIOR_TEST ", tname, ": door of building ", door.building, " '", door.name, "' wall ", snappedf(float(door.wall), 0.01),
		" | cell ", cell.report, " | frames ", frames, ", overlaps ", overlaps, ", camera inside ", cam_inside,
		", highest ", snappedf(max_up, 0.001), " | moves ", moves, " | shots near-white ", shot_white, " | exterior ", tile.ext)
