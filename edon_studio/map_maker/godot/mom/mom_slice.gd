# Edon Mom slice (V9.10.3): a playable slice of Sigma's Mom map ("Los mandados de Mami").
# Sigma's map_loader.gd builds the Mom city unchanged; this script adds the hero, Mami and tio, the errands
# (trolley -> colmado -> lifeguard -> buoy), the moving trolley with a ride socket, a chase camera and a HUD.
# --mom-play-test: a bot plays the slice through the same controller, checks every gate, takes shots and writes
# REPORT.json to --out=DIR. Rendering needs a display (xvfb-run); run with --fixed-fps 60 for a deterministic run.
extends Node3D

const PlayerScript := preload("res://slice/mom_player.gd")
const PARADA_X := 14.0
const RIDE_TO_X := -30.0
const RAIL_Z := 192.0
const TROLLEY_MAX_V := 6.0
const TROLLEY_ACCEL := 1.5
const PAN_POS := Vector3(-33.0, 1.40, 183.3)
const TIO_POS := Vector3(-20.6, 0.06, 214.4)
const BUOY_POS := Vector3(-21.0, 0.08, 236.5)
const MAMI_POS := Vector3(49.0, 0.10, 196.4)
const SPAWN := Vector3(47.0, 0.25, 195.6)

var loader: Node3D
var data: Dictionary
var elems: Array = []
var player: PlayerScript
var cam: Camera3D
var arm: SpringArm3D
var cam_yaw := -PI * 0.5
var cam_pitch := -0.32
var trolley: Node3D
var trolley_x := 0.0
var trolley_v := 0.0
var trolley_target := PARADA_X
var trolley_state := "to_parada"
var trolley_moved := 0.0
var socket: Node3D
var pan_node: Node3D
var pan_hand: Node3D
var buoy: MeshInstance3D
var mami: Node3D
var tio: Node3D
var hud: Label
var prompt: Label
var errands := [
	{"id": "trolley", "text": "Toma el trolley en la parada (ride the trolley)", "done": false},
	{"id": "pan", "text": "Compra el pan en el colmado (get bread at the colmado)", "done": false},
	{"id": "tio", "text": "Llevale el pan a tio, el salvavidas (bring it to the lifeguard)", "done": false},
	{"id": "boya", "text": "Nada hasta la boya (swim to the buoy)", "done": false},
]
var inventory := {}
var test_mode := false
var out_dir := ""
var checks: Array = []
var shots: Array = []
var bot_steps: Array = []
var bot_i := 0
var bot_t := 0.0
var bot_hold := 0.0
var stuck_t := 0.0
var stuck_events: Array = []
var last_pos := Vector3.ZERO
var slide := {}
var slide_prev := {}
var slide_air := 0               # ticks moving on the ground with no planted point (both feet up)
var frame_ms: Array = []
var frame_t0 := 0
var t := 0.0
var ride_max_err := 0.0
var ride_ticks := 0
var counter_pen := 0.0
var notes: Array = []
var finished := false
var ready_ok := false                 # _ready ran to its end (a script error there must fail the run, not hang it)
var wall_limit_s := 1200.0            # --wall-limit-s=N: the run ends as a failure after N s of wall time
var next_progress := 0.0
var last_step := -1


func _ready() -> void:
	for a in OS.get_cmdline_user_args():
		if a == "--mom-play-test":
			test_mode = true
		elif a.begins_with("--out="):
			out_dir = a.trim_prefix("--out=")
		elif a.begins_with("--wall-limit-s="):
			wall_limit_s = float(a.trim_prefix("--wall-limit-s="))
	print("MOM_SLICE start test=%s out=%s" % [test_mode, out_dir])
	loader = Node3D.new()
	loader.set_script(load("res://scripts/map_loader.gd"))
	add_child(loader)                                   # Sigma's loader builds the city in its _ready
	data = loader.get("data")
	_check("map_built", int(loader.get("built")) >= 12773 and int(loader.get("colliders")) >= 1692,
		{"elements": loader.get("built"), "colliders": loader.get("colliders")}, ">= 12773 / 1692 (Sigma's counts)")
	elems = _index_elements()
	_seabed()
	_make_trolley()
	_make_player()
	_make_npcs()
	_make_props()
	_make_camera()
	_make_hud()
	if test_mode:
		_bot_plan()
	frame_t0 = Time.get_ticks_usec()
	# a script error inside a helper returns from that helper only, so check what _ready had to make
	ready_ok = player != null and player.visual != null and player.anim != null and player.skel != null \
		and trolley != null and socket != null and cam != null and hud != null and not elems.is_empty()
	print("MOM_SLICE ready elements=%s wall_ms=%d" % [str(loader.get("built")), Time.get_ticks_msec()])


# ---------------------------------------------------------------- the map, as Sigma's loader built it
func _index_elements() -> Array:
	# Sigma's loader adds an environment, a sun and a camera, then per element one MeshInstance3D and, for
	# collision elements, one StaticBody3D right after it. Walk the children in that order and check positions.
	var kids := loader.get_children()
	var i := 0
	while i < kids.size() and not (kids[i] is MeshInstance3D):
		i += 1
	var out := []
	var bad := 0
	for e in data["elements"]:
		var mi: MeshInstance3D = kids[i] as MeshInstance3D
		i += 1
		var body: StaticBody3D = null
		if e.get("collision", false):
			body = kids[i] as StaticBody3D
			i += 1
		var p: Array = e["pos"]
		if mi == null or not mi.position.is_equal_approx(Vector3(p[0], p[1], p[2])):
			bad += 1
		out.append([mi, body, e])
	_check("element_index", bad == 0, bad, "every element's node found in Sigma's build order")
	return out


func _find_tag(tag: String) -> Array:
	var r := []
	for x in elems:
		if x[2]["tag"] == tag:
			r.append(x)
	return r


func _seabed() -> void:
	# Sigma's ground sits 2 cm under the water surface, too shallow to swim. In this slice only, the ground ends at
	# the water's edge and a beach slope runs down to a seabed 1.5 m deep. Sigma's data and loader are unchanged.
	var g := _find_tag("mom_ground")
	if g.is_empty():
		notes.append("mom_ground not found: no seabed")
		return
	var mi: MeshInstance3D = g[0][0]
	var body: StaticBody3D = g[0][1]
	var e: Dictionary = g[0][2]
	var z0: float = e["pos"][2] - e["size"][2] * 0.5
	var z_edge := 220.0
	var top: float = e["pos"][1] + e["size"][1] * 0.5
	var len := z_edge - z0
	mi.scale.z = len
	mi.position.z = z0 + len * 0.5
	var bs := (body.get_child(0) as CollisionShape3D).shape as BoxShape3D
	bs.size.z = len
	body.position.z = mi.position.z
	var mat := mi.material_override
	var deep := 1.5
	var slope_len := 6.0
	var ang := atan2(deep, slope_len)
	var w: float = e["size"][0]
	_box(Vector3(e["pos"][0], top - deep * 0.5 - 0.1 * cos(ang), z_edge + slope_len * 0.5),
		Vector3(w, 0.2, sqrt(deep * deep + slope_len * slope_len) + 0.1), mat, Vector3(ang, 0, 0))
	_box(Vector3(e["pos"][0], top - deep - 0.1, (z_edge + slope_len + z0 + e["size"][2]) * 0.5),
		Vector3(w, 0.2, z0 + e["size"][2] - z_edge - slope_len), mat, Vector3.ZERO)
	notes.append("seabed: ground cut at z=220, slope to -1.5 m over 6 m (slice only)")


func _box(pos: Vector3, size: Vector3, mat: Material, rot: Vector3) -> void:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = size
	mi.mesh = bm
	mi.material_override = mat
	mi.position = pos
	mi.rotation = rot
	add_child(mi)
	var sb := StaticBody3D.new()
	var cs := CollisionShape3D.new()
	var sh := BoxShape3D.new()
	sh.size = size
	cs.shape = sh
	sb.add_child(cs)
	sb.position = pos
	sb.rotation = rot
	add_child(sb)


func _make_trolley() -> void:
	# every trolley part that rides on the rails moves as one; rails, ties, wire and poles stay
	trolley = Node3D.new()
	trolley.name = "Trolley"
	add_child(trolley)
	var still := ["trolley_tie", "trolley_rail", "trolley_wire", "trolley_wire_pole", "trolley_cross_arm", "trolley_hanger"]
	var n := 0
	for x in elems:
		var tag: String = x[2]["tag"]
		if tag.begins_with("trolley") and not still.has(tag):
			x[0].reparent(trolley, true)
			if x[1] != null:
				x[1].reparent(trolley, true)
			n += 1
	socket = Node3D.new()
	socket.name = "RideSocket"
	socket.position = Vector3(6.02, 1.10, RAIL_Z)        # on the rear bumper (the body is solid: no inside)
	socket.rotation.y = -PI * 0.5                        # facing the trolley's back, travelling west
	trolley.add_child(socket)
	_check("trolley_parts", n >= 20, n, "moving trolley parts regrouped")


func _load_glb(path: String) -> Node3D:
	var doc := GLTFDocument.new()
	var st := GLTFState.new()
	st.bake_fps = 60
	if doc.append_from_file(path, st) != OK:
		return null
	return doc.generate_scene(st)


func _make_player() -> void:
	player = PlayerScript.new()
	player.name = "Hero"
	add_child(player)
	player.global_position = SPAWN
	var hero := _load_glb(ProjectSettings.globalize_path("res://slice/assets/hero.glb"))
	_check("hero_loaded", hero != null, null, "the hero GLB loads")
	player.setup(hero)
	player.visual.rotation.y = -PI * 0.5
	var need := ["Idle_Loop", "Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop", "Jump_Start", "Jump_Loop", "Jump_Land",
		"Swim_Fwd_Loop", "Swim_Idle_Loop", "PickUp_Table", "Interact"]
	var have := []
	for c in need:
		if player.anim != null and player.anim.has_animation(c):
			have.append(c)
	_check("hero_clips", have.size() == need.size() and player.skel.get_bone_count() == 65,
		{"clips": have.size(), "bones": player.skel.get_bone_count(), "all_clips": player.anim.get_animation_list().size()},
		"65 bones and every clip the slice plays")
	var cal: Dictionary = player.calibrate(["Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop"])
	_check("clip_speeds", cal.get("Walk_Loop", 0.0) > 0.3 and cal.get("Sprint_Loop", 0.0) > cal.get("Walk_Loop", 0.0),
		cal, "stance-foot speed measured per clip (m/s)")
	var w: Dictionary = data["stats"]["mom_locations"]
	for x in _find_tag("playa_water"):
		var e: Dictionary = x[2]
		player.water_y = e["pos"][1] + e["size"][1] * 0.5
		player.water_rect = Rect2(e["pos"][0] - e["size"][0] * 0.5, e["pos"][2] - e["size"][2] * 0.5, e["size"][0], e["size"][2])
	notes.append("water top y=%.3f rect=%s; Mom locations %s" % [player.water_y, str(player.water_rect), str(w.keys().size())])


func _make_npcs() -> void:
	mami = _npc("res://slice/assets/mami.glb", MAMI_POS, PI * 0.5, 1.665, "Idle_Talking_Loop", Color(0.62, 0.43, 0.31))
	tio = _npc("res://slice/assets/tio.glb", TIO_POS, PI * 0.15, 1.80, "Idle_Loop", Color(0.55, 0.38, 0.27))


func _npc(path: String, pos: Vector3, yaw: float, height: float, clip: String, skin: Color) -> Node3D:
	var p := ProjectSettings.globalize_path(path)
	if not FileAccess.file_exists(p):
		notes.append("npc missing: " + path)
		return null
	var n := _load_glb(p)
	if n == null:
		return null
	add_child(n)
	var ap := PlayerScript._find(n, "AnimationPlayer") as AnimationPlayer
	var sk := PlayerScript._find(n, "Skeleton3D") as Skeleton3D
	# scale to the character's height from its own rest pose (head bone over the feet)
	var hb := sk.find_bone("head") if sk != null else -1
	if hb >= 0:
		var hy := (sk.global_transform * sk.get_bone_global_rest(hb).origin).y - n.global_position.y
		if hy > 0.5:
			n.scale = Vector3.ONE * (height * 0.93 / hy)
	n.global_position = pos
	n.rotation.y = yaw
	if ap != null and ap.has_animation(clip):
		ap.get_animation(clip).loop_mode = Animation.LOOP_LINEAR
		ap.play(clip)
	var painted := _paint_bare(n, skin)
	notes.append("%s: %d surface(s) with no material in the GLB (Godot's white default) painted skin %s (slice only; the mannequin body has none)" % [path.get_file(), painted, skin.to_html(false)])
	return n


func _paint_bare(n: Node, skin: Color) -> int:
	var count := 0
	if n is MeshInstance3D:
		var mi := n as MeshInstance3D
		for i in range(mi.mesh.get_surface_count() if mi.mesh != null else 0):
			# a glTF primitive without a material gets Godot's importer default: an unnamed white StandardMaterial3D
			# with no texture (the mannequin body here); named or textured materials are the garments: left alone
			var am := mi.get_active_material(i)
			var bare := am == null or (am is BaseMaterial3D and am.resource_name == ""
				and (am as BaseMaterial3D).albedo_texture == null and (am as BaseMaterial3D).albedo_color == Color(1, 1, 1, 1))
			if bare and mi.get_surface_override_material(i) == null:
				var m := StandardMaterial3D.new()
				m.albedo_color = skin
				m.roughness = 0.8
				mi.set_surface_override_material(i, m)
				count += 1
	for c in n.get_children():
		count += _paint_bare(c, skin)
	return count


func _make_props() -> void:
	pan_node = _loaf()
	pan_node.position = PAN_POS
	add_child(pan_node)
	buoy = MeshInstance3D.new()
	var sm := SphereMesh.new()
	sm.radius = 0.45
	sm.height = 0.9
	buoy.mesh = sm
	var m := StandardMaterial3D.new()
	m.albedo_color = Color(0.95, 0.35, 0.12)
	buoy.material_override = m
	buoy.position = BUOY_POS + Vector3(0, 0.15, 0)
	add_child(buoy)


func _loaf() -> Node3D:
	var mi := MeshInstance3D.new()
	var cm := CapsuleMesh.new()
	cm.radius = 0.07
	cm.height = 0.36
	mi.mesh = cm
	mi.rotation.z = PI * 0.5
	var m := StandardMaterial3D.new()
	m.albedo_color = Color(0.86, 0.62, 0.30)
	mi.material_override = m
	return mi


func _make_camera() -> void:
	arm = SpringArm3D.new()
	arm.spring_length = 4.2
	arm.margin = 0.2
	var sph := SphereShape3D.new()
	sph.radius = 0.25
	arm.shape = sph
	add_child(arm)
	cam = Camera3D.new()
	cam.fov = 62.0
	cam.near = 0.08
	cam.far = 3000.0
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
	hud.position = Vector2(14, 10)
	hud.add_theme_font_size_override("font_size", 18)
	hud.add_theme_color_override("font_outline_color", Color(0, 0, 0))
	hud.add_theme_constant_override("outline_size", 6)
	layer.add_child(hud)
	prompt = Label.new()
	prompt.add_theme_font_size_override("font_size", 20)
	prompt.add_theme_color_override("font_outline_color", Color(0, 0, 0))
	prompt.add_theme_constant_override("outline_size", 6)
	layer.add_child(prompt)
	_hud()


func _hud() -> void:
	var s := "LOS MANDADOS DE MAMI\n"
	for e in errands:
		s += ("[x] " if e["done"] else "[ ] ") + e["text"] + "\n"
	if inventory.has("pan"):
		s += "Llevas: pan"
	hud.text = s
	var vs := get_viewport().get_visible_rect().size
	prompt.position = Vector2(vs.x * 0.5 - 170, vs.y - 60)


# ---------------------------------------------------------------- play
func _errand() -> String:
	for e in errands:
		if not e["done"]:
			return e["id"]
	return ""


func _done(id: String) -> void:
	for e in errands:
		if e["id"] == id and not e["done"]:
			e["done"] = true
			player._event("errand_done", id)
	_hud()


func interact() -> String:
	var p := player.global_position
	var e := _errand()
	if e == "trolley" and player.mode != "ride" and trolley_state == "wait" and Vector2(p.x - trolley_x, p.z - RAIL_Z).length() < 7.5:
		player.start_ride(socket)
		trolley_state = "ride"
		trolley_target = RIDE_TO_X
		return "board"
	if e == "pan" and Vector2(p.x - PAN_POS.x, p.z - PAN_POS.z).length() < 1.4:
		inventory["pan"] = 1
		player.play_once("PickUp_Table", 0.15)
		pan_node.get_parent().remove_child(pan_node)
		var hb := player.skel.find_bone("hand_r")
		if hb >= 0:
			var att := BoneAttachment3D.new()
			att.bone_name = "hand_r"
			player.skel.add_child(att)
			pan_hand = _loaf()
			att.add_child(pan_hand)
		_done("pan")
		return "pickup"
	if e == "tio" and inventory.has("pan") and p.distance_to(TIO_POS) < 2.2:
		inventory.erase("pan")
		if pan_hand != null:
			pan_hand.queue_free()
		player.play_once("Interact", 0.15)
		_done("tio")
		return "deliver"
	return ""


func _physics_process(dt: float) -> void:
	if finished:
		return
	if not ready_ok:
		if test_mode:
			_check("ready", false, null, "the slice set itself up (a script error stopped _ready)")
			_finish()
		return
	if test_mode and Time.get_ticks_msec() > wall_limit_s * 1000.0:
		_check("wall_time", false, {"limit_s": wall_limit_s, "sim_s": snappedf(t, 0.01), "step": bot_i}, "the run ends within the wall-time limit")
		_finish()
		return
	if player.mode == "ride":
		# the hero snapped to the socket in its own tick (after ours); measure that before the trolley moves again
		ride_ticks += 1
		ride_max_err = max(ride_max_err, player.global_position.distance_to(socket.global_position))
	t += dt
	if test_mode and (t >= next_progress or bot_i != last_step):
		if t >= next_progress:
			next_progress = t + 10.0
		last_step = bot_i
		var p := player.global_position
		print("MOM t=%.1f step=%d %s pos=(%.2f, %.2f, %.2f) mode=%s trolley=%s x=%.2f wall_ms=%d" % [t, bot_i,
			str(bot_steps[bot_i][0]) if bot_i < bot_steps.size() else "-", p.x, p.y, p.z, player.mode, trolley_state,
			trolley_x, Time.get_ticks_msec()])
	_trolley(dt)
	if _errand() == "boya" and player.mode == "swim" and Vector2(player.global_position.x - BUOY_POS.x, player.global_position.z - BUOY_POS.z).length() < 2.0:
		_done("boya")
	if test_mode:
		_bot(dt)
	else:
		_keys()
	_follow(dt)
	_measure_slide()
	_update_prompt()


func _trolley(dt: float) -> void:
	if trolley_state in ["to_parada", "ride"]:
		var d := trolley_target - trolley_x
		var dir := signf(d)
		var stop_d := trolley_v * trolley_v / (2.0 * TROLLEY_ACCEL)
		if abs(d) <= stop_d + 0.01:
			trolley_v = max(0.0, trolley_v - TROLLEY_ACCEL * dt)
		else:
			trolley_v = min(TROLLEY_MAX_V, trolley_v + TROLLEY_ACCEL * dt)
		var step: float = min(abs(d), trolley_v * dt)
		if trolley_v < 0.05 and abs(d) < 0.05:
			step = abs(d)
		trolley_x += dir * step
		trolley_moved += step if trolley_state == "ride" else 0.0
		trolley.position.x = trolley_x
		if abs(trolley_target - trolley_x) < 0.001:
			trolley_v = 0.0
			if trolley_state == "to_parada":
				trolley_state = "wait"
				player._event("trolley_at_parada", snappedf(trolley_x, 0.001))
			else:
				trolley_state = "arrived"
				player._event("trolley_arrived", snappedf(trolley_x, 0.001))
				player.end_ride(Vector3(trolley_x + 7.4, 0.3, RAIL_Z + 3.4), PI)
				_done("trolley")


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
	player.move_input = v.normalized() if v.length() > 0 else Vector3.ZERO
	player.gait = "sprint" if Input.is_physical_key_pressed(KEY_SHIFT) else ("walk" if Input.is_physical_key_pressed(KEY_CTRL) else "jog")
	if Input.is_physical_key_pressed(KEY_SPACE):
		player.want_jump = true
	if Input.is_physical_key_pressed(KEY_Q):
		cam_yaw += 0.03
	if Input.is_physical_key_pressed(KEY_E) and not get_meta("e_down", false):
		interact()
	set_meta("e_down", Input.is_physical_key_pressed(KEY_E))


func _unhandled_input(ev: InputEvent) -> void:
	if ev is InputEventMouseMotion and Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT):
		cam_yaw -= ev.relative.x * 0.005
		cam_pitch = clamp(cam_pitch - ev.relative.y * 0.004, -1.2, 0.3)


func _follow(dt: float) -> void:
	if test_mode:
		var hv := Vector2(player.velocity.x, player.velocity.z)
		if player.mode == "ride":
			cam_yaw = lerp_angle(cam_yaw, PI * 0.5 - 0.6, min(1.0, 2.0 * dt))   # the arm's +Z points east-south
		elif hv.length() > 0.3:
			cam_yaw = lerp_angle(cam_yaw, atan2(-hv.x, -hv.y), min(1.0, 2.5 * dt))
	arm.global_position = player.global_position + Vector3(0, 1.55, 0)
	arm.rotation = Vector3(cam_pitch, cam_yaw, 0)


func _update_prompt() -> void:
	var p := player.global_position
	var s := ""
	match _errand():
		"trolley":
			if trolley_state == "wait" and Vector2(p.x - trolley_x, p.z - RAIL_Z).length() < 7.5 and player.mode != "ride":
				s = "E - Subir al trolley"
		"pan":
			if Vector2(p.x - PAN_POS.x, p.z - PAN_POS.z).length() < 1.4:
				s = "E - Comprar pan"
		"tio":
			if p.distance_to(TIO_POS) < 2.2:
				s = "E - Darle el pan a tio"
		"":
			s = "Gracias, mijo! Mandados completos."
	prompt.text = s


func _measure_slide() -> void:
	# The planted point's horizontal travel over the body's, per clip, on the ground and moving. The planted point is
	# picked with the calibration's own rule (PlayerScript.pick_contact: each foot's ankle and ball, the one nearest its
	# lowest height in the clip, within CONTACT_H); ticks with no planted point (both feet up, as in the jog's flight)
	# are not slide. Ticks in which the body turned more than 0.5 degrees are kept apart ("|turning": a planted foot
	# pivots with the body); the gate is on straight ticks.
	if player.mode != "ground" or not player.is_on_floor() or player.one_shot_left > 0.0:
		slide_prev = {}
		return
	var bv := Vector2(player.velocity.x, player.velocity.z).length()
	if bv < 0.5:
		slide_prev = {}
		return
	var cp: Dictionary = player.contact_points()
	var k := PlayerScript.pick_contact(cp, player.global_position.y, player.clip_ymin.get(player.cur_clip, {}), player.CONTACT_H)
	var yaw := player.visual.global_rotation.y
	if k == "":
		slide_air += 1
		slide_prev = {}
		return
	if slide_prev.get("k", "") == k and slide_prev.get("clip", "") == player.cur_clip:
		var d: Vector3 = cp[k] - slide_prev["p"]
		var turning := absf(angle_difference(slide_prev["yaw"], yaw)) > deg_to_rad(0.5)
		var key: String = player.cur_clip + ("" if player.speed_match else "|unmatched") + ("|turning" if turning else "")
		var s: Dictionary = slide.get(key, {"foot": 0.0, "body": 0.0, "n": 0})
		s["foot"] += Vector2(d.x, d.z).length()
		s["body"] += bv / Engine.physics_ticks_per_second
		s["n"] += 1
		slide[key] = s
	slide_prev = {"k": k, "p": cp[k], "yaw": yaw, "clip": player.cur_clip}


func _process(_dt: float) -> void:
	var now := Time.get_ticks_usec()
	frame_ms.append((now - frame_t0) / 1000.0)
	frame_t0 = now


# ---------------------------------------------------------------- the playthrough bot
func _bot_plan() -> void:
	bot_steps = [
		["shot", "01_start_mami"],
		["wait", 0.6],
		["jump"],
		["wait", 1.6],
		["goto", Vector3(16.5, 0, 195.6), "sprint"],
		["until_trolley"],
		["shot", "02_parada_trolley"],
		["interact", "board"],
		["wait", 3.5],
		["shot", "03_trolley_ride"],
		["until_errand", "pan"],
		["wait", 0.6],
		["goto", Vector3(-21.6, 0, 195.4), "jog"],
		["goto", Vector3(-21.6, 0, 188.6), "jog"],
		["goto", Vector3(-36.0, 0, 188.6), "jog"],
		["goto", Vector3(-36.0, 0, 184.6), "walk"],
		["goto", Vector3(-33.0, 0, 184.25), "walk"],
		["interact", "pickup"],
		["shot", "04_colmado_pan"],
		["wait", 1.8],
		["push", Vector3(0, 0, -1), 1.0],
		["goto", Vector3(-36.0, 0, 184.6), "walk"],
		["goto", Vector3(-36.0, 0, 188.6), "jog"],
		["goto", Vector3(-21.6, 0, 188.6), "jog"],
		["control", Vector3(-21.6, 0, 199.0), 1.45],
		["goto", Vector3(-21.6, 0, 207.0), "jog"],
		["goto", TIO_POS + Vector3(-0.2, 0, -0.9), "walk"],
		["interact", "deliver"],
		["shot", "05_tio_delivery"],
		["wait", 1.8],
		["goto", Vector3(-21.0, 0, 221.5), "walk"],
		["goto", BUOY_POS + Vector3(0, 0, -1.2), "jog"],
		["shot", "06_swim_buoy"],
		["wait", 1.0],
		["end"],
	]


func _bot(dt: float) -> void:
	if finished:
		return
	bot_t += dt
	if bot_t > 300.0:
		_check("bot_finished_in_time", false, bot_i, "playthrough within 300 s")
		_finish()
		return
	player.move_input = Vector3.ZERO
	if bot_i >= bot_steps.size():
		return
	var s: Array = bot_steps[bot_i]
	match s[0]:
		"shot":
			_shot(s[1])
			bot_i += 1
		"wait":
			bot_hold += dt
			if bot_hold >= s[1]:
				bot_hold = 0.0
				bot_i += 1
		"jump":
			player.want_jump = true
			bot_i += 1
		"until_trolley":
			if trolley_state == "wait":
				bot_i += 1
		"until_errand":
			if _errand() == s[1]:
				bot_i += 1
		"interact":
			var r := interact()
			_check("interact_" + s[1], r == s[1], r, "the interaction happens where the errand says")
			bot_i += 1
		"push":
			player.gait = "walk"
			player.move_input = s[1]
			bot_hold += dt
			counter_pen = max(counter_pen, (183.3 + 0.475 + player.CAP_R) - player.global_position.z)
			if bot_hold >= s[2]:
				bot_hold = 0.0
				bot_i += 1
		"goto", "control":
			var target: Vector3 = s[1]
			var d := Vector3(target.x - player.global_position.x, 0, target.z - player.global_position.z)
			if s[0] == "control":
				player.speed_match = false
				player.gait = "walk"
				player.speeds["walk_saved"] = player.speeds.get("walk_saved", player.speeds["walk"])
				player.speeds["walk"] = player.speeds["walk_saved"] * float(s[2])
			else:
				player.gait = s[2]
			if d.length() < 0.35:
				if s[0] == "control":
					player.speed_match = true
					player.speeds["walk"] = player.speeds["walk_saved"]
				bot_i += 1
				stuck_t = 0.0
				return
			player.move_input = d.normalized() * (min(1.0, d.length() / 0.8) if d.length() < 0.8 else 1.0)
			var moved := Vector2(player.global_position.x - last_pos.x, player.global_position.z - last_pos.z).length()
			stuck_t = stuck_t + dt if moved < 0.01 else 0.0
			if stuck_t > 1.5:
				stuck_events.append({"step": bot_i, "pos": [snappedf(player.global_position.x, 0.01), snappedf(player.global_position.z, 0.01)]})
				stuck_t = 0.0
				bot_i += 1
		"end":
			_finish()
	last_pos = player.global_position


func _shot(name: String) -> void:
	if out_dir == "" or DisplayServer.get_name() == "headless":
		return
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	var vs := get_viewport().get_visible_rect().size
	var f := "%s/%s_%dx%d.png" % [out_dir, name, int(vs.x), int(vs.y)]
	img.save_png(f)
	shots.append(f.get_file())


func _check(name: String, ok: bool, value, rule: String) -> void:
	checks.append({"name": name, "pass": ok, "value": value, "rule": rule})


func _finish() -> void:
	finished = true
	if player == null or player.get_script() == null:
		_check("player", false, null, "the hero was made")
		_write_report({"format": "edon-mom-slice/1", "pass": false, "checks": checks, "fails": checks.size(), "sim_s": t})
		get_tree().quit(3)
		return
	var ev: Array = player.events
	var land := {}
	var jumped := false
	for e in ev:
		if e[1] == "jump":
			jumped = true
		elif e[1] == "land" and jumped and land.is_empty():
			land = e[2]
	_check("jump", not land.is_empty() and land["apex_m"] >= 0.45 and land["air_s"] <= 1.6, land, "apex >= 0.45 m, back down within 1.6 s")
	_check("trolley_at_parada", ev.any(func(e): return e[1] == "trolley_at_parada"), null, "the trolley pulls in and stops at the parada")
	_check("ride", trolley_moved >= 40.0 and ride_max_err <= 0.02 and ride_ticks > 120,
		{"moved_m": snappedf(trolley_moved, 0.01), "max_socket_err_m": snappedf(ride_max_err, 0.0001), "ticks": ride_ticks},
		"the hero rides the socket the whole way (>= 40 m)")
	_check("counter_blocks", counter_pen <= 0.03, snappedf(counter_pen, 0.001), "walking into the counter: through it by <= 3 cm")
	_check("no_stuck", stuck_events.is_empty(), stuck_events, "the bot never stalls on a route step")
	_check("step_ups", player.step_ups >= 1, player.step_ups, "curbs and shop steps climbed")
	_check("swim", player.swim_ticks > 60 and player.swim_err_max <= 0.03 and player.clips_played.has("Swim_Fwd_Loop"),
		{"ticks": player.swim_ticks, "waterline_err_max_m": snappedf(player.swim_err_max, 0.0001)}, "swims at the waterline within 3 cm")
	var all_done := true
	for e in errands:
		all_done = all_done and e["done"]
	_check("errands_complete", all_done, errands.map(func(e): return [e["id"], e["done"]]), "all four errands")
	var sl := {}
	for k in slide:
		var s: Dictionary = slide[k]
		sl[k] = {"ratio": snappedf(s["foot"] / max(0.001, s["body"]), 0.0001), "samples": s["n"]}
	var matched_ok := true
	var bounds := {}
	for c in ["Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop"]:
		var fl: float = player.clip_floor.get(c, 1.0)
		var bound: float = maxf(0.15, fl + 0.10)
		bounds[c] = {"bound": snappedf(bound, 0.0001), "clip_floor": fl}
		if sl.has(c):
			matched_ok = matched_ok and sl[c]["ratio"] <= bound and sl[c]["samples"] >= 30
		else:
			matched_ok = false
	sl["bounds"] = bounds
	sl["ticks_no_planted_point"] = slide_air
	_check("foot_slide", matched_ok, sl, "walking straight, speed-matched: the planted point slides <= max(15%, the clip's own floor + 10 points) of the body")
	var ctl: Dictionary = sl.get("Walk_Loop|unmatched", {})
	_check("foot_slide_control", not ctl.is_empty() and ctl["samples"] >= 30 and sl.has("Walk_Loop") and ctl["ratio"] > sl["Walk_Loop"]["ratio"] * 2.0,
		ctl, "the same walk at 1.45x without speed matching slides more (the fix is what keeps the foot planted)")
	var floors := {}
	var plantable := true
	for c in ["Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop"]:
		floors[c] = player.clip_floor.get(c, 1.0)
		plantable = plantable and float(floors[c]) <= 0.15
	_check("clip_floors", plantable, floors, "each locomotion clip can be planted by speed alone: its own slide at the matched speed <= 15% (else the clip needs foot-lock IK or a better clip)")
	var fm := frame_ms.duplicate()
	fm.sort()
	var fails := checks.filter(func(c): return not c["pass"]).size()
	var rep := {"format": "edon-mom-slice/1", "pass": fails == 0, "checks": checks, "fails": fails,
		"sim_s": snappedf(t, 0.01), "shots": shots, "events": ev, "clip_speed": player.clip_speed,
		"speeds": player.speeds, "clip_floor": player.clip_floor, "clip_contact": player.clip_contact,
		"fwd_yaw_deg": snappedf(rad_to_deg(player.fwd_yaw), 0.01), "clips_played": player.clips_played,
		"step_ups": player.step_ups, "notes": notes,
		"viewport": [int(get_viewport().get_visible_rect().size.x), int(get_viewport().get_visible_rect().size.y)],
		"frame_ms": {"n": fm.size(), "p50": fm[fm.size() / 2] if fm.size() > 0 else null,
			"p95": fm[int(fm.size() * 0.95)] if fm.size() > 0 else null,
			"note": "wall time per frame under xvfb software GL: not a device measurement"}}
	_write_report(rep)
	print("MOM_SLICE %s checks=%d fails=%d sim=%.1fs" % ["PASS" if fails == 0 else "FAIL", checks.size(), fails, t])
	for c in checks:
		if not c["pass"]:
			print("  FAIL ", c["name"], " ", JSON.stringify(c["value"]))
	get_tree().quit(0 if fails == 0 else 3)


func _write_report(rep: Dictionary) -> void:
	if out_dir == "":
		return
	var f := FileAccess.open(out_dir + "/REPORT.json", FileAccess.WRITE)
	if f == null:
		print("MOM_SLICE cannot write ", out_dir, "/REPORT.json")
		return
	f.store_string(JSON.stringify(rep, " "))
	f.close()
