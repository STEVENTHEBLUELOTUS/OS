extends Node3D
# V9.10.2 enterable interiors (Steven 12-19: "enterable buildings with floors, walls, stairs, doors, furniture,
# collision, lighting, and clean exterior-to-interior transitions with no clipping").
# An interior is a cell built when a character reaches a building's door (exterior_v2.gd puts one door on every
# building): a two-storey room at character scale (round 5's 0.25 hybrid scale: one unit is 4 m; storey 3 m), placed
# away from the map (no exterior geometry can reach into it), with a door gap, an upper floor reached by stairs
# (visual steps over a ramp collider at 32 degrees), furniture with collision and its own lights. The cell is a
# separate space the way game interiors are: its size follows the footprint's but is not its shell.
# InteriorPortal (below) fades to black, moves the character, swaps the camera's environment (the cell's own: no
# sky, no glow, low ambient) while the screen is black, and fades back; a portal ignores a character for a moment
# after it arrives so it cannot bounce back.
# Look: small procedural textures (planks, plaster, tiles) sampled NEAREST with mipmaps (the PS2 look; mipmaps are
# generated here, not left to an import default), lamps you can see, windows lit as daylight.

const STOREY := 0.75               # 3 m
const WALL := 0.05                 # 20 cm
const DOOR_W := 0.35               # 1.4 m
const DOOR_H := 0.55               # 2.2 m
const STEPS := 17                  # 17 risers of 17.6 cm
const RUN := 0.07                  # 28 cm treads
const STAIR_W := 0.32
const LAMP_ENERGY := 0.75          # V9.10.2 first run: 1.6 under the island's sky ambient and glow left 36% of the
                                   # upstairs render blown out to white

var size := Vector2(3.0, 2.5)      # x, z inside, units
var building := -1
var label := ""
var spawn_in := Transform3D()      # where a character arrives, inside the door, facing in (cell space)
var exit_at := Transform3D()       # the exit trigger, inside the door gap
var environment: Environment = null
var report := {}

static var _textures := {}


static func size_for(footprint_w: float, footprint_d: float) -> Vector2:
	# the footprint's own proportions, clamped to rooms a character can use (2.6..4.8 x 2.6..4.0 units)
	return Vector2(clampf(footprint_w, 2.6, 4.8), clampf(footprint_d, 2.6, 4.0))


static func texture(kind: String) -> ImageTexture:
	# 32 x 32 texels, deterministic, mipmapped
	if _textures.has(kind):
		return _textures[kind]
	var n := 32
	var img := Image.create(n, n, false, Image.FORMAT_RGB8)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(kind)
	for y in n:
		for x in n:
			var c := Color(1, 1, 1)
			match kind:
				"planks":
					var row := floori(y / 8.0)
					var off := (row % 2) * 12
					var plank := floori((x + off) / 16.0) + row * 7
					c = Color(0.50, 0.32, 0.19) * (0.86 + 0.12 * sin(plank * 1.7) + 0.05 * sin(x * 0.9 + plank * 3.0))
					if y % 8 == 0 or (x + off) % 16 == 0:
						c = Color(0.24, 0.14, 0.08)
				"plaster":
					c = Color(0.84, 0.77, 0.66) * (0.95 + rng.randf_range(-0.035, 0.035))
				"tiles":
					var chk := (floori(x / 8.0) + floori(y / 8.0)) % 2
					c = Color(0.78, 0.74, 0.68) if chk == 0 else Color(0.42, 0.30, 0.24)
					c = c * (0.96 + rng.randf_range(-0.03, 0.03))
					if x % 8 == 0 or y % 8 == 0:
						c = Color(0.30, 0.27, 0.24)
				"cloth":
					c = Color(0.30, 0.45, 0.62) * (0.92 + 0.08 * float((x + y) % 4 < 2))
			c.a = 1.0
			img.set_pixel(x, y, c)
	img.generate_mipmaps()
	var t := ImageTexture.create_from_image(img)
	_textures[kind] = t
	return t


func _mat(col: Color, tex := "", scale := 4.0, emit := 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = 0.9
	if tex != "":
		m.albedo_texture = texture(tex)
		m.uv1_triplanar = true
		m.uv1_scale = Vector3(scale, scale, scale)
		m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST_WITH_MIPMAPS
		report["textured_materials"] = int(report.get("textured_materials", 0)) + 1
	if emit > 0.0:
		m.emission_enabled = true
		m.emission = col
		m.emission_energy_multiplier = emit
	return m


func _box(p: Vector3, s: Vector3, look, collide := true, rot := Basis()) -> void:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = s
	bm.material = look if look is Material else _mat(look)
	mi.mesh = bm
	mi.transform = Transform3D(rot, p)
	add_child(mi)
	if collide:
		var body := StaticBody3D.new()
		body.transform = Transform3D(rot, p)
		var cs := CollisionShape3D.new()
		var sh := BoxShape3D.new()
		sh.size = s
		cs.shape = sh
		body.add_child(cs)
		add_child(body)
		report["colliders"] = int(report.get("colliders", 0)) + 1


func _light(p: Vector3, energy := LAMP_ENERGY, col := Color(1.0, 0.86, 0.66), ceiling := -1.0) -> void:
	var l := OmniLight3D.new()
	l.position = p
	l.light_color = col
	l.light_energy = energy
	l.omni_range = 2.4
	l.shadow_enabled = false
	add_child(l)
	report["lights"] = int(report.get("lights", 0)) + 1
	if ceiling > p.y:                                     # a pendant you see: a lit shade on a cord, no collision
		_box(p + Vector3(0, 0.03, 0), Vector3(0.09, 0.05, 0.09), _mat(Color(1.0, 0.9, 0.7), "", 4.0, 1.6), false)
		var top := p.y + 0.055
		_box(Vector3(p.x, (top + ceiling) / 2, p.z), Vector3(0.008, ceiling - top, 0.008), Color(0.12, 0.1, 0.09), false)


func _window(c: Vector3, nrm: Vector3, w: float, h: float, trim: Material, glass: Material) -> void:
	# a frame and a pane on the inside face of a wall (c on that face, nrm into the room); visual only
	var t := Vector3(nrm.z, 0, -nrm.x).abs()
	var d := 0.012
	_box(c + nrm * d * 0.5, t * (w + 0.05) + Vector3.UP * (h + 0.05) + nrm.abs() * d, trim, false)
	_box(c + nrm * d, t * w + Vector3.UP * h + nrm.abs() * d, glass, false)
	_box(c + nrm * d * 1.5, t * 0.015 + Vector3.UP * h + nrm.abs() * d, trim, false)          # mullion
	report["windows"] = int(report.get("windows", 0)) + 1


func make_environment() -> Environment:
	# the camera uses this while the character is inside: the island's sky, sun and glow do not reach a room
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = Color(0.06, 0.05, 0.045)
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = Color(0.66, 0.60, 0.54)
	e.ambient_light_energy = 0.42
	e.tonemap_mode = Environment.TONE_MAPPER_ACES
	e.tonemap_exposure = 1.0
	e.glow_enabled = false
	return e


func build() -> void:
	var W := size.x
	var D := size.y
	var H := STOREY
	var plaster := _mat(Color(1, 1, 1), "plaster", 4.0)
	var planks := _mat(Color(1, 1, 1), "planks", 3.0)
	var tiles := _mat(Color(1, 1, 1), "tiles", 3.0)
	var trim := _mat(Color(0.35, 0.22, 0.14))
	var wood := _mat(Color(0.55, 0.38, 0.24), "planks", 6.0)
	var glass := _mat(Color(0.62, 0.80, 0.95), "", 4.0, 0.9)
	# floor (tiles below), upper slab (planks, back part), ceiling
	_box(Vector3(0, -WALL / 2, 0), Vector3(W + 2 * WALL, WALL, D + 2 * WALL), tiles)
	var stair_len := STEPS * RUN
	var slab_front := -D / 2 + 0.4 + stair_len            # the stairs end where the upper floor begins
	var slab_d := D / 2 - slab_front
	_box(Vector3(0, H - WALL / 2, slab_front + slab_d / 2), Vector3(W, WALL, slab_d), planks)
	_box(Vector3(0, 2 * H + WALL / 2, 0), Vector3(W + 2 * WALL, WALL, D + 2 * WALL), plaster)
	# walls: back, sides, front with the door gap (front is -z)
	_box(Vector3(0, H, D / 2 + WALL / 2), Vector3(W + 2 * WALL, 2 * H, WALL), plaster)
	_box(Vector3(-W / 2 - WALL / 2, H, 0), Vector3(WALL, 2 * H, D), plaster)
	_box(Vector3(W / 2 + WALL / 2, H, 0), Vector3(WALL, 2 * H, D), plaster)
	var side := (W - DOOR_W) / 2
	_box(Vector3(-W / 2 + side / 2, H, -D / 2 - WALL / 2), Vector3(side, 2 * H, WALL), plaster)
	_box(Vector3(W / 2 - side / 2, H, -D / 2 - WALL / 2), Vector3(side, 2 * H, WALL), plaster)
	_box(Vector3(0, DOOR_H + (2 * H - DOOR_H) / 2, -D / 2 - WALL / 2), Vector3(DOOR_W, 2 * H - DOOR_H, WALL), plaster)
	_box(Vector3(0, DOOR_H / 2, -D / 2 - WALL * 1.5), Vector3(DOOR_W + 0.06, DOOR_H + 0.03, WALL * 0.2), trim, false)
	# baseboards (visual): ground floor all round, upper floor on the back part
	var bb := 0.035
	_box(Vector3(0, bb / 2, D / 2 - 0.004), Vector3(W, bb, 0.008), trim, false)
	_box(Vector3(0, H + bb / 2, D / 2 - 0.004), Vector3(W, bb, 0.008), trim, false)
	for k in [-1.0, 1.0]:
		_box(Vector3(k * (W / 2 - 0.004), bb / 2, 0), Vector3(0.008, bb, D), trim, false)
		_box(Vector3(k * (W / 2 - 0.004), H + bb / 2, slab_front + slab_d / 2), Vector3(0.008, bb, slab_d), trim, false)
		_box(Vector3(k * (DOOR_W / 2 + side / 2), bb / 2, -D / 2 + 0.004), Vector3(side, bb, 0.008), trim, false)
	# windows: back wall on both floors, left wall on both floors (daylight panes)
	for k in [-1.0, 1.0]:
		_window(Vector3(k * W / 4, H + 0.40, D / 2), Vector3(0, 0, -1), 0.42, 0.34, trim, glass)
	_window(Vector3(-W / 4, 0.38, D / 2), Vector3(0, 0, -1), 0.42, 0.30, trim, glass)
	_window(Vector3(-W / 2, 0.40, -D / 4), Vector3(1, 0, 0), 0.42, 0.32, trim, glass)
	_window(Vector3(-W / 2, H + 0.40, D / 4 + 0.1), Vector3(1, 0, 0), 0.42, 0.32, trim, glass)
	# stairs along the +x wall, rising toward the back: visual treads, one ramp collider under them
	var sx := W / 2 - STAIR_W / 2
	var z0 := slab_front - stair_len
	for k in STEPS:
		var top := (k + 1) * H / STEPS
		_box(Vector3(sx, top / 2, z0 + (k + 0.5) * RUN), Vector3(STAIR_W, top, RUN), wood if k % 2 == 0 else trim, false)
	var ang := atan2(H, stair_len)
	var ramp_len := sqrt(H * H + stair_len * stair_len)
	var rb := Basis(Vector3.RIGHT, -ang)
	_box(Vector3(sx, H / 2 - 0.012, z0 + stair_len / 2), Vector3(STAIR_W, 0.02, ramp_len), trim, true, rb)
	var mi: MeshInstance3D = get_child(get_child_count() - 2)
	mi.visible = false                                    # the ramp collides; the treads are what shows
	# a rail along the upper floor's open edge, except at the stair head, on posts
	var rail_w := W - STAIR_W
	_box(Vector3(-STAIR_W / 2, H + 0.2, slab_front + 0.02), Vector3(rail_w, 0.04, 0.03), trim)
	var posts := int(ceil(rail_w / 0.4))
	for k in posts + 1:
		var px := -W / 2 + 0.03 + (rail_w - 0.06) * k / posts
		_box(Vector3(px, H + 0.1, slab_front + 0.02), Vector3(0.025, 0.2, 0.025), trim, false)
	report["rail_posts"] = posts + 1
	# ground floor: counter with a top, a rug, a table on legs, two chairs with backs, a potted plant
	_box(Vector3(-W / 2 + 0.5, 0.24, 0.1), Vector3(0.9, 0.48, 0.25), wood)
	_box(Vector3(-W / 2 + 0.5, 0.49, 0.1), Vector3(0.96, 0.025, 0.3), _mat(Color(0.82, 0.80, 0.76)), false)
	_box(Vector3(-0.2, 0.0015, -D / 2 + 0.75), Vector3(0.9, 0.003, 0.6), _mat(Color(1, 1, 1), "cloth", 6.0), false)
	_box(Vector3(-0.2, 0.18, -D / 2 + 0.75), Vector3(0.35, 0.03, 0.35), wood)
	for lx in [-0.35, -0.05]:
		for lz in [-D / 2 + 0.6, -D / 2 + 0.9]:
			_box(Vector3(lx, 0.085, lz), Vector3(0.025, 0.17, 0.025), trim, false)
	for c in [Vector3(-0.45, 0.06, -D / 2 + 0.75), Vector3(0.05, 0.06, -D / 2 + 0.75)]:
		_box(c, Vector3(0.12, 0.12, 0.12), wood)
		var back_x := -0.055 if c.x < -0.2 else 0.055
		_box(c + Vector3(back_x, 0.11, 0), Vector3(0.015, 0.12, 0.12), trim, false)
	_box(Vector3(-W / 2 + 0.16, 0.06, D / 2 - 0.9), Vector3(0.12, 0.12, 0.12), _mat(Color(0.62, 0.32, 0.22)))
	_box(Vector3(-W / 2 + 0.16, 0.19, D / 2 - 0.9), Vector3(0.16, 0.16, 0.16), _mat(Color(0.22, 0.48, 0.24)), false)
	# upper floor: a bed (frame, mattress, pillow, blanket, headboard), a shelf of books
	var bx := -W / 2 + 0.45
	var bz := D / 2 - 0.4
	_box(Vector3(bx, H + 0.05, bz), Vector3(0.5, 0.1, 0.6), wood)
	_box(Vector3(bx, H + 0.12, bz), Vector3(0.46, 0.05, 0.56), _mat(Color(0.92, 0.90, 0.86)), false)
	_box(Vector3(bx, H + 0.155, bz + 0.2), Vector3(0.3, 0.03, 0.1), _mat(Color(0.96, 0.95, 0.92)), false)
	_box(Vector3(bx, H + 0.148, bz - 0.08), Vector3(0.47, 0.02, 0.36), _mat(Color(1, 1, 1), "cloth", 8.0), false)
	_box(Vector3(bx, H + 0.16, bz + 0.29), Vector3(0.5, 0.32, 0.03), wood, false)
	_box(Vector3(0.3, H + 0.3, D / 2 - 0.08), Vector3(0.8, 0.6, 0.12), wood)
	var book_cols := [Color(0.62, 0.18, 0.16), Color(0.16, 0.32, 0.58), Color(0.86, 0.72, 0.30), Color(0.20, 0.46, 0.30)]
	for shelf in 3:
		var y := H + 0.1 + shelf * 0.19
		_box(Vector3(0.3, y - 0.012, D / 2 - 0.15), Vector3(0.76, 0.012, 0.03), trim, false)
		for b in 9:
			var bh := 0.1 + 0.03 * ((b * 7 + shelf * 3) % 3)
			_box(Vector3(0.3 - 0.34 + b * 0.075, y + bh / 2, D / 2 - 0.155), Vector3(0.05, bh, 0.02),
				_mat(book_cols[(b + shelf) % 4]), false)
	# lights: front hall (double height), under the upper floor, upper floor; dim daylight by the windows
	# (pendants hang from the ceiling above them; the upper one is off the walkway so a follow camera never meets it)
	_light(Vector3(-W / 4, 1.15, -D / 4), LAMP_ENERGY, Color(1.0, 0.86, 0.66), 2 * H)
	_light(Vector3(W / 4 - 0.2, H - 0.16, D / 6 + 0.3), LAMP_ENERGY * 0.8, Color(1.0, 0.86, 0.66), H - WALL)
	_light(Vector3(-W / 4, 2 * H - 0.2, D / 2 - slab_d / 2), LAMP_ENERGY, Color(1.0, 0.86, 0.66), 2 * H)
	_light(Vector3(-W / 2 + 0.35, H + 0.4, D / 4 + 0.1), 0.35, Color(0.70, 0.84, 1.0))
	_light(Vector3(-W / 2 + 0.35, 0.4, -D / 4), 0.35, Color(0.70, 0.84, 1.0))
	environment = make_environment()
	spawn_in = Transform3D(Basis(), Vector3(0, 0.0, -D / 2 + 0.3))          # facing +z, into the room
	exit_at = Transform3D(Basis(), Vector3(0, DOOR_H / 2, -D / 2 - 0.02))
	report.merge({"size": [W, D], "storeys": 2, "storey": H, "steps": STEPS, "riser": H / STEPS, "tread": RUN,
		"stair_angle_deg": rad_to_deg(ang), "upper_floor_y": H, "stair_start_z": z0, "stair_end_z": slab_front,
		"door": [DOOR_W, DOOR_H], "textures_mipmapped": _all_mipmapped()})


func _all_mipmapped() -> bool:
	for k in _textures:
		var t: ImageTexture = _textures[k]
		if not t.get_image().has_mipmaps():
			return false
	return not _textures.is_empty()


class InteriorPortal extends Area3D:
	# a door trigger: a character (CharacterBody3D) entering it is faded out, moved to `target`, faded in; with
	# `camera` set, the camera's environment becomes `environment` (null: the world's) while the screen is black
	var target := Transform3D()
	var fade: ColorRect = null
	var camera: Camera3D = null
	var environment: Environment = null
	var cooldown_until := {}          # body -> msec before which this portal ignores it
	var moves: Array = []             # [frame, body name, alpha at the move, from, to, camera environment after]
	var busy := false

	func _init(size: Vector3) -> void:
		var cs := CollisionShape3D.new()
		var sh := BoxShape3D.new()
		sh.size = size
		cs.shape = sh
		add_child(cs)
		monitoring = true
		body_entered.connect(_on_body)

	func _on_body(b: Node3D) -> void:
		if busy or not (b is CharacterBody3D) or Time.get_ticks_msec() < int(cooldown_until.get(b, 0)):
			return
		busy = true
		await go(b)
		busy = false

	func go(b: CharacterBody3D) -> void:
		b.set_meta("in_transition", true)
		for k in 6:
			fade.color.a = (k + 1) / 6.0
			await get_tree().process_frame
		var from := b.global_position
		b.global_transform = target
		b.velocity = Vector3.ZERO
		if camera != null:
			camera.environment = environment
		moves.append([Engine.get_process_frames(), str(b.name), fade.color.a, from, target.origin,
			"none" if camera == null else ("interior" if camera.environment != null else "world")])
		for p in get_tree().get_nodes_in_group("interior_portals"):
			p.cooldown_until[b] = Time.get_ticks_msec() + 600
		await get_tree().physics_frame
		for k in 6:
			fade.color.a = 1.0 - (k + 1) / 6.0
			await get_tree().process_frame
		b.set_meta("in_transition", false)
