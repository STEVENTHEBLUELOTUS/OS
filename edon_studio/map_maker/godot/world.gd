extends Node3D
# V9.10 map maker candidate: Sigma's Boriken island (round 2, unchanged but for its res:// folder) with Sigma's four
# round-5 scan tiles streamed in at their island anchors (tile_streamer.gd, data/anchors.json).
#   godot --path PROJECT -- --stream-test   flies a camera over the four cities and asserts the swap at each stop;
#                                            exit 0 only if every check passes (STREAM_TEST PASS / FAIL lines)
#   godot --path PROJECT -- --shots          renders the island, each tile in place and the island without it
# Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP (public domain). No Google data.

const FLY_STEP := 90.0             # units per frame along the flight: the streamer sees every point on the way

var island: Node3D
var streamer
var cam: Camera3D
var anchors: Dictionary
var checks := 0
var fails: Array = []


func _ready() -> void:
	island = load("res://island/boriken_island.gd").new()
	island.name = "island"
	add_child(island)
	cam = Camera3D.new()
	cam.far = 30000.0
	add_child(cam)
	cam.current = true
	anchors = JSON.parse_string(FileAccess.get_file_as_string("res://data/anchors.json"))
	streamer = load("res://scripts/tile_streamer.gd").new()
	streamer.name = "streamer"
	add_child(streamer)
	streamer.setup(anchors, island, cam)
	var args := OS.get_cmdline_user_args()
	if "--stream-test" in args:
		await run_test()
	elif "--shots" in args:
		await run_shots()


func _process(_delta: float) -> void:
	# the near plane follows the height: street views and the whole-island view both keep their depth precision
	if cam != null:
		cam.near = clampf(cam.position.y * 0.008, 0.3, 20.0)


func check(ok: bool, what: String) -> void:
	checks += 1
	if not ok:
		fails.append(what)
		print("STREAM_TEST FAIL ", what)


func at(t: String, dx := 0.0, height := 220.0) -> Vector3:
	var a = anchors.tiles[t]
	return Vector3(float(a.anchor[0]) + dx, float(a.ground_y) + height, float(a.anchor[1]))


func aim(look: Vector3) -> void:
	var dir := look - cam.position
	if dir.length() > 0.01 and dir.normalized().cross(Vector3.UP).length() > 0.01:
		cam.look_at(look, Vector3.UP)


func settle() -> void:
	# wait until the streamer has had nothing to do for 6 frames
	var quiet := 0
	var n := 0
	while quiet < 6 and n < 600:
		var before: int = streamer.events.size()
		await get_tree().process_frame
		n += 1
		quiet = quiet + 1 if streamer.events.size() == before else 0


func fly_to(pos: Vector3, look: Vector3) -> void:
	var start := cam.position
	var steps := maxi(1, int(ceil(start.distance_to(pos) / FLY_STEP)))
	for s in range(1, steps + 1):
		cam.position = start.lerp(pos, float(s) / steps)
		aim(look)
		await get_tree().process_frame
	await settle()


func states() -> Dictionary:
	var out := {}
	for t in streamer.state:
		out[t] = ["unloaded", "loaded", "shown"][streamer.state[t]]
	return out


func expect(where: String, t: String, want: Dictionary) -> void:
	var got := states()
	for k in want:
		check(got[k] == want[k], "%s: %s is %s, expected %s" % [where, k, got[k], want[k]])
	if t == "":
		print("STREAM_TEST at ", where, " ", got)
		return
	var a = anchors.tiles[t]
	var ch: Dictionary = streamer.centre_hidden(t)
	for kind in a.island_instances_hidden:
		check(ch[kind] == int(a.island_instances_hidden[kind]), "%s: %d island %s centred over %s are hidden, anchors.json counts %d reaching above its floor" % [
			where, ch[kind], kind, t, int(a.island_instances_hidden[kind])])
	var pk: Dictionary = streamer.poke_through(t)
	check(pk.instances == 0 and pk.vertices == 0 and pk.nodes.is_empty(), "%s: island still above %s's floor: %s" % [where, t, str(pk)])
	var bc: Array = streamer.nodes[t].built_counts()
	check(bc == [int(a.scan_buildings), int(a.scan_roads)], "%s: tile built %s, scan file has [%d, %d]" % [
		where, str(bc), int(a.scan_buildings), int(a.scan_roads)])
	check(streamer.embed_visible() == (not a.hides_round11_embed), "%s: round-11 inset visible %s" % [where, streamer.embed_visible()])
	var n: Node3D = streamer.nodes[t]
	check(n.visible and n.position.is_equal_approx(Vector3(float(a.anchor[0]), float(a.tile_origin_y), float(a.anchor[1]))),
		"%s: tile node at %s" % [where, str(n.position)])
	print("STREAM_TEST at ", where, " ", got, " | tile built ", bc, " | island instances hidden ", streamer.hidden_instances(),
		" (centred over the tile ", ch, " of ", a.island_instances_over, " there) | merged-mesh vertices lowered ", streamer.lowered_vertices(),
		" | above the floor now ", pk, " | inset visible ", streamer.embed_visible())


func run_test() -> void:
	var T = anchors.tiles
	check(streamer.layout_error == "", "island layout: " + streamer.layout_error)
	var nverts := 0
	for it in streamer.lowerables:
		nverts += it.verts.size()
	var kinds := {}
	for item in streamer.mms:
		kinds[item.kind] = kinds.get(item.kind, 0) + item.mm.instance_count
	print("STREAM_TEST island: multimesh instances ", kinds, ", ", streamer.lowerables.size(), " merged meshes (", nverts,
		" vertices), ", streamer.props.size(), " other meshes, ", streamer.labels.size(), " labels, inset ",
		streamer.embed_nodes.size(), " nodes")
	var none := {"vsj": "unloaded", "santurce": "unloaded", "ponce": "unloaded", "mayaguez": "unloaded"}
	var home := Vector3(0, 2600, 2400)
	cam.position = home
	aim(Vector3.ZERO)
	await settle()
	expect("island centre", "", none)
	check(streamer.island_restored() and streamer.embed_visible(), "island as built at the start")
	await fly_to(at("mayaguez", float(T.mayaguez.r_load) - 60.0), at("mayaguez", 0.0, 0.0))
	expect("mayaguez, inside r_load, outside r_show", "", {"mayaguez": "loaded", "ponce": "unloaded", "vsj": "unloaded",
		"santurce": "unloaded"})
	check(streamer.island_restored(), "island untouched while mayaguez is only loaded")
	await fly_to(at("mayaguez"), at("mayaguez", 0.0, 0.0) + Vector3(0, 0, -60))
	expect("mayaguez", "mayaguez", {"mayaguez": "shown", "ponce": "unloaded", "vsj": "unloaded", "santurce": "unloaded"})
	await fly_to(at("ponce"), at("ponce", 0.0, 0.0) + Vector3(0, 0, -60))
	expect("ponce", "ponce", {"ponce": "shown", "mayaguez": "unloaded", "vsj": "unloaded", "santurce": "unloaded"})
	var left: Dictionary = streamer.centre_hidden("mayaguez")
	check(left.values().max() == 0, "ponce: mayaguez's island instances back after mayaguez was freed: %s" % str(left))
	await fly_to(at("vsj"), at("vsj", 0.0, 0.0) + Vector3(0, 0, -60))
	expect("viejo san juan", "vsj", {"vsj": "shown", "santurce": "loaded", "ponce": "unloaded", "mayaguez": "unloaded"})
	await fly_to(at("santurce"), at("santurce", 0.0, 0.0) + Vector3(0, 0, -60))
	expect("santurce", "santurce", {"santurce": "shown", "vsj": "loaded", "ponce": "unloaded", "mayaguez": "unloaded"})
	await fly_to(home, Vector3.ZERO)
	await get_tree().process_frame
	expect("island centre again", "", none)
	check(streamer.island_restored(), "island restored exactly after the flight (instance buffers, meshes, visibility)")
	check(streamer.embed_visible(), "round-11 inset visible again")
	check(streamer.get_child_count() == 0, "tile nodes left after leaving: %d" % streamer.get_child_count())
	check(streamer.max_shown_overlapping == 0, "overlapping tiles shown together: %d" % streamer.max_shown_overlapping)
	var loads := 0
	var frees := 0
	var vsj_hide := -1
	var santurce_show := -2
	for e in streamer.events:
		if e[2] == "load":
			loads += 1
		elif e[2] == "free":
			frees += 1
		elif e[1] == "vsj" and e[2] == "hide" and vsj_hide < 0:
			vsj_hide = e[0]
		elif e[1] == "santurce" and e[2] == "show" and santurce_show < 0:
			santurce_show = e[0]
	check(loads >= 4 and loads == frees, "tile loads %d, frees %d" % [loads, frees])
	check(vsj_hide == santurce_show, "vsj -> santurce swap in one frame (vsj hidden on frame %d, santurce shown on %d)" % [
		vsj_hide, santurce_show])
	for t in streamer.builds:
		print("STREAM_TEST build ms [tile, swap lists] ", t, " ", streamer.builds[t])
	print("STREAM_TEST events ", streamer.events)
	if fails.is_empty():
		print("STREAM_TEST PASS checks=%d frames=%d" % [checks, streamer.frame])
	else:
		print("STREAM_TEST FAIL %d of %d checks" % [fails.size(), checks])
	get_tree().quit(0 if fails.is_empty() else 1)


func shot(file: String) -> void:
	for i in 4:
		await get_tree().process_frame
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	img.save_png("res://renders/" + file)
	print("SHOT ", file, " ", img.get_size(), " shown ", streamer.shown_tiles())


func run_shots() -> void:
	DirAccess.make_dir_absolute("res://renders")
	cam.position = Vector3(0, 3400, 3800)
	aim(Vector3(0, 0, -200))
	await settle()
	await shot("w01_island_overview.png")
	var k := 2
	for t in ["vsj", "santurce", "ponce", "mayaguez"]:
		await fly_to(at(t, 0.0, 300.0) + Vector3(0, 0, 250), at(t, 0.0, 0.0))
		await shot("w%02d_%s_tile_in_place.png" % [k, t])
		streamer.enabled = false
		await settle()
		await shot("w%02d_%s_island_without_tile.png" % [k + 1, t])
		streamer.enabled = true
		await settle()
		k += 2
	var p := at("ponce", 0.0, 0.0)
	p.y = float(anchors.tiles.ponce.tile_origin_y)
	await fly_to(p + Vector3(-60, 16, 140), p + Vector3(20, 4, -60))
	await shot("w10_ponce_street.png")
	await fly_to(at("mayaguez", 300.0, 60.0), at("mayaguez", 0.0, 0.0))
	await shot("w11_mayaguez_edge_from_the_east.png")
	get_tree().quit()
