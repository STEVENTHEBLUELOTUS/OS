# Edon island (V9.11.1, loop 1): the whole island, playable: Sigma's round-2 island and the scan-tile cities streamed
# in, as they are drawn, with collision made from what is drawn (ground.gd) and the Mom slice's hero, camera and
# controls. The hero starts in Ponce; the streamer follows the hero.
#   -- [--spawn X,Z] [--qa ground,walk,edges,swim] [--samples N] [--shard K/N] [--shots] [--out DIR] [--touch]
# --qa runs the traversal bot (qa_bot.gd) with nothing drawn, writes DIR/REPORT.json and quits 0 only when no gate
# failed. It needs a real renderer (xvfb is enough): headless Godot keeps no instance data, so the island cannot be read.
extends Node3D

const PlayerScript := preload("res://slice/mom_player.gd")
const TouchScript := preload("res://slice/mom_touch.gd")
const WATER_Y := 3.5
const SPAWN := Vector2(-1040.0, 1370.0)
const SEA_EDGE := 60.0                 # the hero turns back this far inside the terrain's edge (open sea)
const FALL_BELOW := 2.5                # further than this under the drawn ground: put back on top (and counted)
const SETTLE_MS := 60000              # the longest settle_at waits for the cities round a place

var data: Dictionary
var anchors: Dictionary
var island: Node3D
var streamer: Node
var ground: Node
var player: CharacterBody3D
var cam: Camera3D
var arm: SpringArm3D
var cam_yaw := 0.0
var cam_pitch := -0.30
var hud: Label
var hint: Label
var touch: Control = null
var jump_buf := 0.0
var rescues: Array = []
var edge_hits := 0
var driving := false                   # the QA bot drives
var args: PackedStringArray
var bounds := Rect2()
var place_t := 0.0
var floors := {}                       # city -> its floor height


func _ready() -> void:
	args = OS.get_cmdline_user_args()
	_make_world()
	if ground.error != "":
		push_error("ISLAND_PLAY ground: " + ground.error)
	bounds = _bounds()
	print("ISLAND_PLAY ground ", ground.stats)
	_make_camera()
	_make_hud()
	var i := args.find("--spawn")
	var at := SPAWN
	if i >= 0 and i + 1 < args.size():
		var p: PackedStringArray = args[i + 1].split(",")
		at = Vector2(float(p[0]), float(p[1]))
	if "--probe" in args:                          # X,Z,DEG: what stands there and a jog from it (qa_bot.gd probe)
		driving = true
		RenderingServer.render_loop_enabled = false
		var pr: PackedStringArray = args[args.find("--probe") + 1].split(",")
		var b = load(_qa_script()).new()
		add_child(b)
		await b.probe(self, float(pr[0]), float(pr[1]), float(pr[2]) if pr.size() > 2 else 0.0)
		return
	if "--qa" in args:
		driving = true
		RenderingServer.render_loop_enabled = false
		var q = load(_qa_script()).new()
		q.name = "qa"
		add_child(q)
		var a := args.find("--qa")
		var modes: PackedStringArray = args[a + 1].split(",") if a + 1 < args.size() else PackedStringArray(["ground"])
		var n := args.find("--samples")
		var o := args.find("--out")
		var h := args.find("--shard")
		var kn: PackedStringArray = args[h + 1].split("/") if h >= 0 and h + 1 < args.size() else PackedStringArray(["0", "1"])
		await q.run(self, modes, int(args[n + 1]) if n >= 0 and n + 1 < args.size() else 400,
			args[o + 1] if o >= 0 and o + 1 < args.size() else "", int(kn[0]), int(kn[1]))
		return
	if "--shots" in args:
		RenderingServer.render_loop_enabled = false            # software rendering: only the saved frames are drawn
	await place(at.x, at.y)
	if "--shots" in args:
		var o2 := args.find("--out")
		await load(_shots_script()).new().run(self, args[o2 + 1] if o2 >= 0 and o2 + 1 < args.size() else "")


func _make_world() -> void:
	# round 2's island and what is solid of it; isla/isla.gd (V9.12) makes the new one here
	data = JSON.parse_string(FileAccess.get_file_as_string("res://island/data/boriken_real.json"))
	anchors = JSON.parse_string(FileAccess.get_file_as_string("res://data/anchors.json"))
	island = load("res://island/boriken_island.gd").new()
	island.name = "island"
	add_child(island)
	var w = load("res://scripts/world.gd").new()       # its photo registration (V9.10.2), the same drawing
	w.island = island
	print("ISLAND_PHOTO ", w.island_photo("export"))
	w.free()
	print("ISLAND_PLAY squared up ", square_buildings(island), " buildings")
	_make_player()
	streamer = load("res://scripts/tile_streamer.gd").new()
	streamer.name = "streamer"
	add_child(streamer)
	streamer.setup(anchors, island, player)
	streamer.slice_ms = 4.0
	streamer.exterior = "v2"
	streamer.dist_mode = "plate"
	ground = load("res://play/ground.gd").new()
	ground.name = "ground"
	add_child(ground)
	ground.setup(get_world_3d(), streamer, _skip_prop)


static func square_buildings(isl: Node3D) -> int:
	# Round 2 turns a building's unit box and then sizes it along the world's axes, which shears it: 5,607 of 7,917 are
	# drawn with corners 0.3-7.4 m off a true rectangle. Sized first, then turned: walls square to each other, and the
	# box that is solid is the box that is drawn. Before the streamer reads the buffers.
	var n := 0
	for c in isl.get_children():
		if not (c is MultiMeshInstance3D and c.multimesh != null and c.multimesh.mesh is BoxMesh):
			continue
		var mm: MultiMesh = c.multimesh
		for i in mm.instance_count:
			var t := mm.get_instance_transform(i)
			var row_x := Vector3(t.basis.x.x, t.basis.y.x, t.basis.z.x)       # size x along the turned x axis
			var row_z := Vector3(t.basis.x.z, t.basis.y.z, t.basis.z.z)
			var ry := atan2(row_x.z, row_x.x)
			mm.set_instance_transform(i, Transform3D(Basis(Vector3.UP, ry) * Basis.from_scale(
				Vector3(row_x.length(), t.basis.y.y, row_z.length())), t.origin))
			n += 1
	return n


func _bounds() -> Rect2:
	return Rect2(ground.x0, ground.z0, ground.dx * (ground.nx - 1), ground.dz * (ground.nz - 1))


func _skip_prop(n: Node3D) -> bool:
	# water drawn as boxes and discs: walked through (lakes get their depth in loop 4)
	for lk in data.lakes:
		if n.position.distance_to(Vector3(lk.pos[0], lk.pos[1], lk.pos[2])) < 0.05:
			return true
	for f in data.falls:
		var p := Vector3(f.pos[0], f.pos[1], f.pos[2])
		if n.position.distance_to(p + Vector3(0, -42, 26)) < 0.05 or n.position.distance_to(p + Vector3(0, -88, 40)) < 0.05:
			return true
	return false


func _load_glb(path: String) -> Node3D:
	var doc := GLTFDocument.new()
	var st := GLTFState.new()
	st.bake_fps = 60
	if doc.append_from_file(ProjectSettings.globalize_path(path), st) != OK:
		return null
	return doc.generate_scene(st)


func _qa_script() -> String:
	return "res://play/qa_bot.gd"


func water_level(_x: float, _z: float) -> float:
	return WATER_Y


func _shots_script() -> String:
	return "res://play/shots.gd"


func _make_player() -> void:
	player = PlayerScript.new()
	player.name = "Hero"
	add_child(player)
	player.global_position = Vector3(SPAWN.x, 400.0, SPAWN.y)
	player.set_physics_process(false)
	var hero := _load_glb("res://slice/assets/hero.glb")
	if hero == null:
		push_error("ISLAND_PLAY hero.glb did not load")
		return
	player.setup(hero)
	print("ISLAND_PLAY clip speeds ", player.calibrate(["Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop"]))
	player.water_y = WATER_Y
	player.water_rect = Rect2(-20000, -20000, 40000, 40000)     # the sea is wherever the ground is under WATER_Y


func _make_camera() -> void:
	arm = SpringArm3D.new()
	arm.spring_length = 4.4
	arm.margin = 0.2
	var sph := SphereShape3D.new()
	sph.radius = 0.25
	arm.shape = sph
	add_child(arm)
	cam = Camera3D.new()
	cam.fov = 62.0
	cam.near = 0.25
	cam.far = 16000.0
	var vs := get_viewport().get_visible_rect().size
	if vs.y > vs.x:
		cam.keep_aspect = Camera3D.KEEP_WIDTH
		cam.fov = 70.0
	arm.add_child(cam)
	cam.make_current()
	arm.add_excluded_object(player.get_rid())


func _make_hud() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	hud = Label.new()
	hud.position = Vector2(12, 10)
	hud.add_theme_font_size_override("font_size", 18)
	hud.add_theme_color_override("font_color", Color.WHITE)
	hud.add_theme_color_override("font_outline_color", Color.BLACK)
	hud.add_theme_constant_override("outline_size", 6)
	layer.add_child(hud)
	hint = Label.new()
	hint.add_theme_font_size_override("font_size", 15)
	hint.add_theme_color_override("font_outline_color", Color.BLACK)
	hint.add_theme_constant_override("outline_size", 6)
	hint.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_LEFT, Control.PRESET_MODE_MINSIZE, 12)
	layer.add_child(hint)
	var touch_on := "--touch" in args or DisplayServer.is_touchscreen_available()
	hint.text = "" if touch_on else "WASD mover · Shift correr · Ctrl caminar · Espacio saltar · ratón derecho / Q cámara"
	if touch_on:
		touch = TouchScript.new()
		layer.add_child(touch)


func place(x: float, z: float) -> void:
	# stand the hero on open ground or a city's street as near (x, z) as there is, once every city near it is up
	await settle_at(x, z)
	var s := free_spot(x, z, 60)
	var at: Vector3 = s.at if s.ok else Vector3(x, maxf(top(x, z), ground.height(x, z)), z)
	player.global_position = at + Vector3(0, 0.05, 0)
	player.velocity = Vector3.ZERO
	player.mode = "ground"
	player.set_physics_process(true)


func settle_at(x: float, z: float) -> void:
	player.set_physics_process(false)
	player.velocity = Vector3.ZERO
	player.global_position = Vector3(x, 500.0, z)
	var until := Time.get_ticks_msec() + SETTLE_MS             # by the clock: with nothing to draw 6,000 frames can pass in a second
	while not (streamer.building == "" and near_shown()) and Time.get_ticks_msec() < until:
		await get_tree().process_frame
	ground.sync()
	await get_tree().physics_frame


func near_shown() -> bool:
	# every city whose show distance the hero is in is shown (or gives way to a nearer one)
	var d := {}
	for t in anchors.tiles:
		d[t] = streamer._dist(t)
	for t in anchors.tiles:
		if d[t] < streamer._r_show(t) and streamer.state[t] != 2 and not streamer._gives_way(t, d):
			return false
	return true


func free_spot(x: float, z: float, tries := 9) -> Dictionary:
	# the nearest spot (in a widening spiral) where the first thing under the sky is the ground or a city's floor, with
	# room for the hero around it
	for k in tries:
		var a := k * 2.399963                                  # golden angle
		var r := 0.0 if k == 0 else 1.2 * sqrt(float(k)) + 1.0
		var px := x + cos(a) * r
		var pz := z + sin(a) * r
		var g := top(px, pz, ground.TERRAIN_BIT)
		var t := top(px, pz, 1)
		if g == -INF or not (t - g < 0.05 or on_street(px, pz, t)):
			continue
		var room := true
		for q in 4:
			var d := Vector2.from_angle(q * PI * 0.5 + 0.4) * 0.5
			if top(px + d.x, pz + d.y, 1) - t > 0.5:
				room = false
		if room:
			return {"ok": true, "at": Vector3(px, t, pz)}
	return {"ok": false}


func rim(t: String) -> Array:
	# the shown city's rim edges [a, b, outward] (the QA walks across them)
	var n: Node3D = streamer.nodes.get(t)
	var out := []
	if n == null:
		return out
	for c in n.get_children():
		if c is MeshInstance3D and c.name == "plate":
			for s in c.mesh.get_surface_count():
				var arr: Array = c.mesh.surface_get_arrays(s)
				var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
				if nn.is_empty() or absf(nn[0].y) > 0.5:
					continue
				var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
				for q in range(0, v.size(), 6):
					out.append([n.global_transform * v[q], n.global_transform * v[q + 2],
						(n.global_transform.basis * nn[q]).normalized()])
	return out


func on_street(x: float, z: float, y: float) -> bool:
	# y is a shown city's floor there
	for t in streamer.shown_tiles():
		if streamer._over(t, x, z):
			if not floors.has(t):
				var r: Array = rim(t)
				floors[t] = r[0][0].y if r.size() else INF
			return absf(y - floors[t]) < 0.05
	return false


func top(x: float, z: float, mask := 1) -> float:
	var q := PhysicsRayQueryParameters3D.create(Vector3(x, 900.0, z), Vector3(x, -60.0, z), mask)
	q.exclude = [player.get_rid()]
	var hit := get_world_3d().direct_space_state.intersect_ray(q)
	return hit["position"].y if hit else -INF


func _physics_process(dt: float) -> void:
	if not driving:
		_keys()
	_keep_on_island()
	arm.global_position = player.drawn_position() + Vector3(0, 1.55, 0)
	arm.rotation = Vector3(cam_pitch, cam_yaw, 0)
	place_t -= dt
	if place_t <= 0.0 and hud != null:
		place_t = 0.5
		hud.text = _where()


func _keep_on_island() -> void:
	var p := player.global_position
	var g: float = ground.height(p.x, p.z)
	if not is_nan(g) and p.y < g - FALL_BELOW and player.is_physics_processing():
		rescues.append([snappedf(p.x, 0.1), snappedf(p.y, 0.1), snappedf(p.z, 0.1), snappedf(g, 0.1)])
		print("ISLAND_PLAY rescue: the hero was %.1f m under the ground at (%.0f, %.0f)" % [g - p.y, p.x, p.z])
		var y := top(p.x, p.z)
		player.global_position.y = maxf(y, g) + 0.05
		player.velocity = Vector3.ZERO
		player.mode = "ground"
	var x := clampf(p.x, bounds.position.x + SEA_EDGE, bounds.end.x - SEA_EDGE)
	var z := clampf(p.z, bounds.position.y + SEA_EDGE, bounds.end.y - SEA_EDGE)
	if x != p.x or z != p.z:
		edge_hits += 1
		player.global_position.x = x
		player.global_position.z = z


func _where() -> String:
	var p := Vector2(player.global_position.x, player.global_position.z)
	var best := ""
	var bd := INF
	for c in data.cities:
		var d := p.distance_to(Vector2(c.pos[0], c.pos[1]))
		if d < bd:
			bd = d
			best = c.name
	var here := ""
	for lm in data.landmarks:
		if p.distance_to(Vector2(lm.pos[0], lm.pos[2])) < 260.0:
			here = "  ·  " + str(lm.name)
	return "%s%s  (%.0f m)%s\n%s" % ["" if bd < 400.0 else "camino a ", best, bd, here,
		{"swim": "nadando", "air": "en el aire", "ride": "a bordo"}.get(player.mode, "")]


func _keys() -> void:
	var f := -arm.global_transform.basis.z
	f.y = 0
	f = f.normalized()
	var r := arm.global_transform.basis.x
	var v := Vector3.ZERO
	if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP):
		v += f
	if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN):
		v -= f
	if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):
		v += r
	if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):
		v -= r
	var g := "sprint" if Input.is_physical_key_pressed(KEY_SHIFT) else ("walk" if Input.is_physical_key_pressed(KEY_CTRL) else "jog")
	if player.mode == "air" and player.velocity.y > 1.0:
		jump_buf = 0.0
	if touch != null and touch.visible:
		var st: Vector2 = touch.stick()
		var m := st.length()
		if v.length() == 0.0 and m > touch.DEAD:
			v = f * st.y + r * st.x
			g = "walk" if m <= touch.WALK_MAX else "jog"
		if touch.held("sprint"):
			g = "sprint"
		if touch.take("jump"):
			jump_buf = 0.15
		var cd: Vector2 = touch.take_cam()
		cam_yaw -= cd.x * 0.005
		cam_pitch = clamp(cam_pitch - cd.y * 0.004, -1.2, 0.3)
	player.move_input = v.normalized() if v.length() > 0 else Vector3.ZERO
	player.gait = g
	if Input.is_physical_key_pressed(KEY_SPACE) or jump_buf > 0.0:
		player.want_jump = true
	jump_buf = maxf(0.0, jump_buf - get_physics_process_delta_time())
	if Input.is_physical_key_pressed(KEY_Q):
		cam_yaw += 0.03


func _unhandled_input(ev: InputEvent) -> void:
	if ev is InputEventMouseMotion and Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT):
		cam_yaw -= ev.relative.x * 0.005
		cam_pitch = clamp(cam_pitch - ev.relative.y * 0.004, -1.2, 0.3)
