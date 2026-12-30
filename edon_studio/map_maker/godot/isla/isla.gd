# Edon island (V9.12, loop 2): Puerto Rico on its real ground. The Mom slice's hero, camera and controls and the
# traversal bot are island_play.gd's; the world under them is new: terrain.gd (USGS heights, solid everywhere), water.gd,
# and the scan cities standing on level pads the ground already has, so nothing gives way when one appears.
#   the same arguments as island_play.gd
extends "res://play/island_play.gd"

const DIR := "res://isla/ter"
const CASAS := preload("res://isla/casas.gd")
const FOG := Color(0.70, 0.82, 0.92)
const FOG_DENSITY := 0.00020

var water: Node3D
var plants: Node3D
var roads: Node3D
var sun: DirectionalLight3D
var env: Environment


func _make_world() -> void:
	var draw := not ("--qa" in args and not "--qa-draw" in args)
	data = JSON.parse_string(FileAccess.get_file_as_string("res://isla/places.json"))
	anchors = JSON.parse_string(FileAccess.get_file_as_string("res://data/anchors_isla.json"))
	ground = load("res://isla/terrain.gd").new()
	ground.name = "ground"
	add_child(ground)
	ground.setup(get_world_3d(), DIR, draw)
	print("ISLA ground ", ground.stats)
	water = load("res://isla/water.gd").new()
	water.name = "water"
	add_child(water)
	water.setup(ground, draw)
	print("ISLA water ", water.stats)
	plants = load("res://isla/plants.gd").new()
	plants.name = "plants"
	add_child(plants)
	plants.setup(ground, DIR, draw)
	if plants.error != "":
		push_error("ISLA plants: " + plants.error)
	print("ISLA plants ", plants.stats)
	if FileAccess.file_exists(DIR.path_join("isla_roads.json")):
		roads = load("res://isla/roads.gd").new()
		roads.name = "roads"
		add_child(roads)
		roads.setup(ground, DIR, draw)
		if roads.error != "":
			push_error("ISLA roads: " + roads.error)
		print("ISLA roads ", roads.stats)
	if draw:
		_sky()
	_make_player()
	player.collision_mask |= plants.PLANT_BIT
	plants.hero = player
	if roads != null:
		roads.hero = player
	island = Node3D.new()                       # what the streamer would swap out: nothing
	island.name = "island"
	add_child(island)
	streamer = load("res://scripts/tile_streamer.gd").new()
	streamer.name = "streamer"
	add_child(streamer)
	streamer.setup(anchors, island, player)
	streamer.slice_ms = 4.0
	# V9.14: the cities at a person's scale where they are baked (casas.gd); EDON_EXTERIOR=v2 is the old one
	streamer.exterior = "v2" if OS.get_environment("EDON_EXTERIOR") == "v2" or not CASAS.prepare(ground, roads, DIR, plants) else "v3"
	streamer.dist_mode = "plate"


func _exit_tree() -> void:
	CASAS.drop()


func _sky() -> void:
	sun = DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-48, -38, 0)
	sun.light_color = Color(1.0, 0.95, 0.86)
	sun.light_energy = 1.25
	add_child(sun)
	env = Environment.new()
	env.background_mode = Environment.BG_SKY
	var ps := ShaderMaterial.new()
	ps.shader = load("res://isla/sky.gdshader")
	ps.set_shader_parameter("haze", FOG)        # also below the horizon: past the sea's far edge the haze, no line
	var sky := Sky.new()
	sky.radiance_size = Sky.RADIANCE_SIZE_32    # the light comes from the ambient colour
	sky.process_mode = Sky.PROCESS_MODE_INCREMENTAL
	sky.sky_material = ps
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.66, 0.76, 0.88)
	env.ambient_light_energy = 0.62
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	env.fog_enabled = true
	env.fog_light_color = FOG
	env.fog_density = FOG_DENSITY
	env.fog_sky_affect = 0.0
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)


func _bounds() -> Rect2:
	return Rect2(ground.x0, ground.z0, ground.cell * (ground.nx - 1), ground.cell * (ground.nz - 1))


func _qa_script() -> String:
	return "res://isla/qa.gd"


func water_level(x: float, z: float) -> float:
	return water.level(x, z)


func _shots_script() -> String:
	return "res://isla/shots.gd"


func on_street(x: float, z: float, y: float) -> bool:
	for t in streamer.shown_tiles():
		if streamer._over(t, x, z) and absf(y - float(anchors.tiles[t].tile_origin_y)) < 0.05:
			return true
	return roads != null and absf(top(x, z, roads.ROAD_BIT) - y) < 0.02


func settle_at(x: float, z: float) -> void:
	await super(x, z)
	plants.solid_round(Vector3(x, 0, z), true)
	if roads != null:
		roads.follow(Vector3(x, 0, z), true)
	if not plants.near_mm.is_empty():
		plants.show_round(Vector3(x, 0, z), true)
	await get_tree().physics_frame


func _physics_process(dt: float) -> void:
	plants.solid_round(player.global_position)
	player.water_y = water.level(player.global_position.x, player.global_position.z)
	super(dt)
