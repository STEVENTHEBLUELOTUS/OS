extends Node3D
# V9.10 map maker candidate: Sigma's Boriken island (round 2, unchanged but for its res:// folder) with Sigma's four
# round-5 scan tiles streamed in at their island anchors (tile_streamer.gd, data/anchors.json).
#   godot --path PROJECT -- --stream-test   flies a camera over the four cities and asserts the swap at each stop;
#                                            exit 0 only if every check passes (STREAM_TEST PASS / FAIL lines)
#   godot --path PROJECT -- --shots          renders the island, each tile in place and the island without it
#   godot --path PROJECT -- --slice-check    V9.10.1: each tile built sliced (yielding at every slice point) and in one
#                                            call compared exactly (meshes, materials, nodes, counts, trim, swap lists)
#   godot --path PROJECT -- --street-dump DIR   V9.10.2: round 5's street life as built (no trim): every road segment,
#                                            tree, car and lamp vertex (x, z, 32-bit) per tile, for boriken_anchors.py --street
#   godot --path PROJECT -- --interior-test TILE [--shots]   V9.10.2: a character walks into a named building's
#                                            interior, up its stairs and out again (interior_test.gd); exit 0 = PASS
#   --exterior sigma|v2 (with any mode, V9.10.2): v2 (default) runs exterior_v2.gd after each tile's build and trim
#   --slice-ms N (with any mode): tile builds spread over frames, N ms of work per frame (default 4); 0: one-frame
#                                 builds, as V9.10
#   --island-texture export|as-built (with any mode, V9.10.2): export (default) draws the island's photo over the
#                                 latitude the USGS export covers (map_maker/island_texture.py); as-built = round 2's uvs
# Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP (public domain). No Google data.

const FLY_STEP := 90.0             # units per frame along the flight: the streamer sees every point on the way
const SLICE_MS := 4.0              # default work per frame for a tile build (V9.10.1); --slice-ms 0 = V9.10
const EXTERIOR := "v2"             # V9.10.2 default exterior pass; --exterior sigma = round 5's exterior as built
const SETTLE_FRAMES := 4000
const ISLAND_TEXTURE := "export"   # V9.10.2: the island's photo where the export put it; --island-texture as-built = round 2
const PHOTO_LAT_ASKED := [18.54, 17.86]           # build_boriken_real.py's box, north and south: round 2's uvs span it
const PHOTO_LAT_EXPORT := [18.65, 17.75]          # the export's square pixels at 2048 x 1024 widen it (island_texture.py)

var island: Node3D
var streamer
var cam: Camera3D
var anchors: Dictionary
var checks := 0
var fails: Array = []
var frame_ms := {}                 # process frame -> its wall time in ms, clock to clock (delta is smoothed): process + render
var last_us := 0
var test_frames := {}              # frames in which the test itself ran checks (left out of the frame-time figures)
var tag := "STREAM_TEST"           # the prefix of check lines (SLICE_CHECK in --slice-check)
var retention := {}                # V9.10.2: tile -> {kind: [kept, built, left off over water]} street life after the trim
var frame_parts := {}              # V9.10.2: frame -> [process ms, render CPU ms, render GPU ms] (Godot's own timers)
var photo := ""                    # V9.10.2: how the island's photo is drawn (the ISLAND_PHOTO line)


func _ready() -> void:
	island = load("res://island/boriken_island.gd").new()
	island.name = "island"
	add_child(island)
	var args := OS.get_cmdline_user_args()
	var ph := args.find("--island-texture")
	photo = island_photo(args[ph + 1] if ph >= 0 and ph + 1 < args.size() else ISLAND_TEXTURE)
	print("ISLAND_PHOTO ", photo)
	cam = Camera3D.new()
	cam.far = 30000.0
	add_child(cam)
	cam.current = true
	anchors = JSON.parse_string(FileAccess.get_file_as_string("res://data/anchors.json"))
	streamer = load("res://scripts/tile_streamer.gd").new()
	streamer.name = "streamer"
	add_child(streamer)
	streamer.setup(anchors, island, cam)
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
	streamer.slice_ms = SLICE_MS
	var k := args.find("--slice-ms")
	if k >= 0 and k + 1 < args.size():
		streamer.slice_ms = float(args[k + 1])
	streamer.exterior = EXTERIOR
	var e := args.find("--exterior")
	if e >= 0 and e + 1 < args.size():
		streamer.exterior = args[e + 1]
	if "--interior-test" in args:
		var it := args.find("--interior-test")
		tag = "INTERIOR_TEST"
		var tester = load("res://scripts/interior_test.gd").new()
		add_child(tester)
		await tester.run(self, args[it + 1] if it + 1 < args.size() else "ponce", "--shots" in args)
		if fails.is_empty():
			print("INTERIOR_TEST PASS checks=%d" % checks)
		else:
			print("INTERIOR_TEST FAIL %d of %d checks" % [fails.size(), checks])
		get_tree().quit(0 if fails.is_empty() else 1)
	elif "--stream-test" in args:
		await run_test()
	elif "--shots" in args:
		await run_shots()
	elif "--slice-check" in args:
		var c := args.find("--check-us")
		await run_slice_check(int(args[c + 1]) if c >= 0 and c + 1 < args.size() else 1)
	elif "--street-dump" in args:
		var d := args.find("--street-dump")
		await run_street_dump(args[d + 1] if d + 1 < args.size() else "")


func island_photo(mode: String) -> String:
	# Round 2's terrain uvs span the box Sigma's builder asked the USGS export for; the photo covers the export's wider
	# latitude (square pixels). uv1 draws it there: v_photo = v * asked span / export span + (export north - asked north)
	# / export span; u is unchanged (the export kept the asked longitude).
	if mode == "as-built":
		return "as-built"
	var found := []
	for c in island.get_children():
		if c is MeshInstance3D and c.material_override is StandardMaterial3D:
			var t = c.material_override.albedo_texture
			if t != null and t.resource_path.get_file() == "naip_island.png":
				found.append(c)
	if mode != "export" or found.size() != 1:
		return "error: --island-texture %s, %d terrain materials carry naip_island.png" % [mode, found.size()]
	var m: StandardMaterial3D = found[0].material_override
	var span: float = PHOTO_LAT_EXPORT[0] - PHOTO_LAT_EXPORT[1]          # 64-bit floats, not Vector2
	m.uv1_scale = Vector3(1.0, (PHOTO_LAT_ASKED[0] - PHOTO_LAT_ASKED[1]) / span, 1.0)
	m.uv1_offset = Vector3(0.0, (PHOTO_LAT_EXPORT[0] - PHOTO_LAT_ASKED[0]) / span, 0.0)
	return "export uv1_scale (%.6f, %.6f) uv1_offset (%.6f, %.6f)" % [m.uv1_scale.x, m.uv1_scale.y, m.uv1_offset.x,
		m.uv1_offset.y]


func _process(_delta: float) -> void:
	# the near plane follows the height: street views and the whole-island view both keep their depth precision
	if cam != null:
		cam.near = clampf(cam.position.y * 0.008, 0.3, 20.0)
	var now := Time.get_ticks_usec()
	if last_us > 0:
		frame_ms[Engine.get_process_frames() - 1] = (now - last_us) / 1000.0
		var vp := get_viewport().get_viewport_rid()
		frame_parts[Engine.get_process_frames() - 1] = [Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0,
			RenderingServer.viewport_get_measured_render_time_cpu(vp) + RenderingServer.get_frame_setup_time_cpu(),
			RenderingServer.viewport_get_measured_render_time_gpu(vp)]
	last_us = now


func check(ok: bool, what: String) -> void:
	test_frames[Engine.get_process_frames()] = true
	checks += 1
	if not ok:
		fails.append(what)
		print(tag, " FAIL ", what)


func at(t: String, dx := 0.0, height := 220.0) -> Vector3:
	var a = anchors.tiles[t]
	return Vector3(float(a.anchor[0]) + dx, float(a.ground_y) + height, float(a.anchor[1]))


func aim(look: Vector3) -> void:
	var dir := look - cam.position
	if dir.length() > 0.01 and dir.normalized().cross(Vector3.UP).length() > 0.01:
		cam.look_at(look, Vector3.UP)


func settle() -> void:
	# wait until the streamer has finished any build and had nothing to do for 6 frames
	var quiet := 0
	var n := 0
	while (quiet < 6 or streamer.building != "") and n < SETTLE_FRAMES:
		var before: int = streamer.events.size()
		await get_tree().process_frame
		n += 1
		quiet = quiet + 1 if streamer.events.size() == before else 0
	check(n < SETTLE_FRAMES, "the streamer was still busy after %d frames" % n)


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
		out[t] = ["unloaded", "loaded", "shown", "building"][streamer.state[t]]
	return out


func expect(where: String, t: String, want: Dictionary) -> void:
	test_frames[Engine.get_process_frames()] = true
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
	check(pk.instances == 0 and pk.vertices == 0 and pk.triangles == 0 and pk.nodes.is_empty(),
		"%s: island still above %s's floor: %s" % [where, t, str(pk)])
	if a.has("plate"):
		expect_plate(where, t)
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


func expect_plate(where: String, t: String) -> void:
	# V9.10.1: the tile stands on its trimmed plate, built in Godot from the same f grid as plate_trim.py
	var p = anchors.tiles[t].plate
	var n = streamer.nodes[t]
	var tr: Dictionary = n.trim
	check(not tr.has("error") and tr.has("plate_triangles_fan"), "%s: %s not trimmed: %s" % [where, t, str(tr.get("error", "no plate"))])
	if tr.has("error") or not tr.has("plate_triangles_fan"):
		return
	check(int(tr.plate_triangles_fan) == int(p.triangles_fan) and int(tr.plate_cells) == int(p.cells_with_plate),
		"%s: %s plate %d triangles in %d cells, plate_trim.py %d in %d" % [where, t, tr.plate_triangles_fan, tr.plate_cells,
		int(p.triangles_fan), int(p.cells_with_plate)])
	check(absf(float(tr.plate_area_scan) - float(p.area_scan)) <= 1e-6 * float(p.area_scan) + 1e-3
		and absf(float(tr.plate_boundary_scan) - float(p.boundary_length_scan)) <= 1e-6 * float(p.boundary_length_scan) + 1e-3,
		"%s: %s plate area %f / outline %f, plate_trim.py %f / %f" % [where, t, tr.plate_area_scan, tr.plate_boundary_scan,
		float(p.area_scan), float(p.boundary_length_scan)])
	check(int(tr.building_vertices_outside) == 0, "%s: %d of %s's building vertices are off its plate" % [where, tr.building_vertices_outside, t])
	var left := 0
	for c in n.get_children():
		if c is MeshInstance3D and (c.mesh is QuadMesh or c.mesh is BoxMesh):
			left += 1
	check(left == 0, "%s: %s still has %d of round 5's ground quad / slab" % [where, t, left])
	check(streamer.swap[t].get("warnings", []).is_empty(), "%s: %s give-way: %s" % [where, t, str(streamer.swap[t].get("warnings", []))])
	# V9.10.2: street life kept whole after the trim; a street-aware plate (anchors --street) may drop none of it, and
	# with the water clip (Steven 12-19, the road strips) exactly the items the anchors list as left off over water
	var rt := {}
	for what in ["roads", "trees", "cars", "lamps"]:
		var kb: Array = tr.get(what, [0, 0])
		var got: PackedInt32Array = n.trim_dropped.get(what, PackedInt32Array())
		var want := PackedInt32Array()
		if p.has("street") and p.street.has("water_clip"):
			for i in p.street.water_clip.dropped[what]:
				want.append(int(i))
		var wet := 0
		for i in got:
			if want.has(i):
				wet += 1
		rt[what] = [int(kb[0]), int(kb[1]), wet]
		check(got.size() == int(kb[1]) - int(kb[0]), "%s: %s dropped %d %s, kept %d of %d" % [where, t, got.size(), what,
			int(kb[0]), int(kb[1])])
		if p.has("street"):
			check(int(kb[1]) == int(p.street.items[what]) and got == want,
				"%s: %s keeps %d of %d %s (street dump %d); dropped %d, the anchors' water list %d: %d lost (dropped, not listed), %d listed but kept" % [
				where, t, int(kb[0]), int(kb[1]), what, int(p.street.items[what]), got.size(), want.size(), got.size() - wet,
				want.size() - wet])
	retention[t] = rt
	var drops := 0
	for e in streamer.swap[t].get("drop", []):
		drops += e[1].size()
	print("STREAM_TEST plate ", t, ": ", tr, " | bands ", streamer.bands[t], " | island instances moved down ", drops,
		", other meshes moved down ", streamer.swap[t].get("pdrop", []).size())


func run_test() -> void:
	var T = anchors.tiles
	check(streamer.layout_error == "", "island layout: " + streamer.layout_error)
	check(not photo.begins_with("error"), "island photo: " + photo)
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
	var sliced: bool = streamer.slice_ms > 0.0
	if sliced:
		check(streamer.slice_copy_ok, "the sliced build is Sigma's scan_tile() plus yield lines: " + streamer.slice_note)
	for t in streamer.builds:
		for b in streamer.builds[t]:
			check(not sliced or int(b[2]) > 1, "%s: a sliced build ran in one frame %s" % [t, str(b)])
		print("STREAM_TEST build [tile ms, swap lists ms, frames, slices, longest slice ms, longest slices [ms, from step, to step]] ", t, " ", streamer.builds[t])
	report_frames()
	# V9.10.2 (AgentGPT 12-19): permanently missing = built by round 5 but trimmed off the plate (never shown) and not
	# on the anchors' water list; left off over water = the road-strip clip (Steven 12-19), item by item as the anchors
	# list them; streamed out = a tile not shown at a stop (all its items come back when it is shown again)
	var gone := {"roads": 0, "trees": 0, "cars": 0, "lamps": 0}
	var wet := {"roads": 0, "trees": 0, "cars": 0, "lamps": 0}
	var built := {"roads": 0, "trees": 0, "cars": 0, "lamps": 0}
	for t in retention:
		for what in gone:
			gone[what] += retention[t][what][1] - retention[t][what][0] - retention[t][what][2]
			wet[what] += retention[t][what][2]
			built[what] += retention[t][what][1]
	check(retention.size() == anchors.tiles.size(), "street retention measured on %d of %d tiles" % [retention.size(), anchors.tiles.size()])
	print("STREAM_TEST retention: permanently missing (trimmed, never shown, not on the anchors' water list) ", gone,
		" | left off over water (the anchors' list) ", wet, " | of built ", built, " over ", retention.size(),
		" tiles; per tile [kept, built, left off over water] ", retention,
		"; streamed out = the tiles not shown at a stop, whole (see the 'at' lines), back when shown")
	print("STREAM_TEST events ", streamer.events)
	if fails.is_empty():
		print("STREAM_TEST PASS checks=%d frames=%d" % [checks, streamer.frame])
	else:
		print("STREAM_TEST FAIL %d of %d checks" % [fails.size(), checks])
	get_tree().quit(0 if fails.is_empty() else 1)


func report_frames() -> void:
	# the streamer's own work per frame (its _process plus resumed build slices) and the engine's process time per frame
	var fw: Dictionary = streamer.frame_work
	var top: Array = fw.keys()
	top.sort_custom(func(a, b): return fw[a] > fw[b])
	var worst: Array = []
	for f in top.slice(0, 5):
		worst.append([f, snappedf(fw[f] / 1000.0, 0.01)])
	var over := 0
	for f in fw:
		if fw[f] > streamer.slice_ms * 1000.0 * 2.0:
			over += 1
	# whole frames (process + render), leaving out the first 10 frames and the frames in which the test ran checks
	var ft: Array = []
	var slow: Array = []
	for f in frame_ms:
		if f > 10 and not test_frames.has(f):
			ft.append(frame_ms[f])
			slow.append([f, snappedf(frame_ms[f], 0.1)])
	ft.sort()
	slow.sort_custom(func(a, b): return a[1] > b[1])
	var n := ft.size()
	print("STREAM_TEST frame work: slice_ms %.1f, sliced copy ok %s %s, frames %d, streamer work max %.2f ms (worst %s), frames over 2x slice_ms %d" % [
		streamer.slice_ms, streamer.slice_copy_ok, streamer.slice_note, fw.size(), (fw[top[0]] / 1000.0) if top.size() > 0 else 0.0,
		str(worst), over])
	if n > 0:
		print("STREAM_TEST frame time (whole frames, %d without test checks): median %.1f ms, 99th percentile %.1f ms, max %.1f ms, slowest %s" % [
			n, ft[n / 2], ft[mini(n - 1, int(n * 0.99))], ft[n - 1], str(slow.slice(0, 5))])
	# V9.10.2 (AgentGPT 12-19: streamer work is not the whole frame): Godot's own timers per frame, same frames
	var parts := [[], [], []]
	for f in frame_parts:
		if f > 10 and not test_frames.has(f):
			for i in 3:
				parts[i].append(float(frame_parts[f][i]))
	var names := ["process (scripts, streamer included)", "render CPU (culling, draw calls)", "render GPU (llvmpipe here: software)"]
	for i in 3:
		var a: Array = parts[i]
		a.sort()
		if a.size() > 0:
			print("STREAM_TEST frame part %s: median %.2f ms, 99th percentile %.2f ms, max %.2f ms over %d frames" % [
				names[i], a[a.size() / 2], a[mini(a.size() - 1, int(a.size() * 0.99))], a[a.size() - 1], a.size()])


func same(a, b, path: String, diffs: Array) -> void:
	# exact and recursive: nodes by class, storage properties (not names or script variables) and children in order;
	# resources with a path by path, others by their storage properties; ArrayMesh surfaces by their arrays
	if diffs.size() >= 12:
		return
	if typeof(a) != typeof(b):
		diffs.append("%s: %s vs %s" % [path, type_string(typeof(a)), type_string(typeof(b))])
		return
	if typeof(a) == TYPE_OBJECT:
		if a == b:
			return
		if a == null or b == null or a.get_class() != b.get_class() or a.get_script() != b.get_script():
			diffs.append("%s: %s vs %s" % [path, str(a), str(b)])
			return
		if a is Resource and (a.resource_path != "" or b.resource_path != ""):
			if a.resource_path != b.resource_path:
				diffs.append("%s: %s vs %s" % [path, a.resource_path, b.resource_path])
			return
		for p in a.get_property_list():
			if not (p.usage & PROPERTY_USAGE_STORAGE) or (p.usage & PROPERTY_USAGE_SCRIPT_VARIABLE) or p.name == "name":
				continue
			same(a.get(p.name), b.get(p.name), path + "." + p.name, diffs)
		if a is ArrayMesh:
			if a.get_surface_count() != b.get_surface_count():
				diffs.append("%s: %d vs %d surfaces" % [path, a.get_surface_count(), b.get_surface_count()])
				return
			for i in a.get_surface_count():
				var sp := "%s.surface%d" % [path, i]
				same([a.surface_get_format(i), a.surface_get_primitive_type(i)], [b.surface_get_format(i), b.surface_get_primitive_type(i)], sp, diffs)
				same(a.surface_get_arrays(i), b.surface_get_arrays(i), sp, diffs)
				same(a.surface_get_material(i), b.surface_get_material(i), sp + ".material", diffs)
		if a is Node:
			if a.get_child_count() != b.get_child_count():
				diffs.append("%s: %d vs %d children" % [path, a.get_child_count(), b.get_child_count()])
				return
			for i in a.get_child_count():
				same(a.get_child(i), b.get_child(i), "%s/%d:%s" % [path, i, a.get_child(i).get_class()], diffs)
		return
	if typeof(a) == TYPE_ARRAY:
		if a.size() != b.size():
			diffs.append("%s: %d vs %d items" % [path, a.size(), b.size()])
			return
		for i in a.size():
			same(a[i], b[i], "%s[%d]" % [path, i], diffs)
		return
	if typeof(a) == TYPE_DICTIONARY:
		if a.keys() != b.keys():
			diffs.append("%s: keys %s vs %s" % [path, str(a.keys()), str(b.keys())])
			return
		for key in a:
			same(a[key], b[key], "%s.%s" % [path, str(key)], diffs)
		return
	if a != b:
		diffs.append("%s: %s vs %s" % [path, str(a).left(60), str(b).left(60)])


func run_slice_check(us: int) -> void:
	# V9.10.1: a tile built in slices (us of work per slice; 1 = a yield at every slice point) is exactly the tile
	# built in one call, and so are its swap lists
	tag = "SLICE_CHECK"
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	island.visible = false
	cam.position = Vector3(0, 30000, 0)
	cam.rotation = Vector3(PI / 2.0, 0, 0)          # nothing in view: cheap frames
	check(streamer.layout_error == "", "island layout: " + streamer.layout_error)
	check(streamer.slice_copy_ok, "scan_tile_sliced() is Sigma's scan_tile() plus yield lines: " + streamer.slice_note)
	var Slicer = load("res://scripts/scan_tile_node.gd").Slicer
	for t in anchors.tiles:
		var t0 := Time.get_ticks_msec()
		var mono: Node3D = streamer.make_tile(t, null)
		add_child(mono)                                  # Sigma's scan_tile() and the trim, in this call
		var sl = Slicer.new(us)
		var cut: Node3D = streamer.make_tile(t, sl)
		cut.sliced_copy = true
		add_child(cut)
		await cut.build()
		var build_slices: int = sl.slices.size() + 1
		var diffs: Array = []
		same(mono, cut, t, diffs)
		same(mono.tile_counts, cut.tile_counts, t + ".tile_counts", diffs)
		same(mono.counts, cut.counts, t + ".counts", diffs)
		var tm: Dictionary = mono.trim.duplicate()
		var tc: Dictionary = cut.trim.duplicate()
		tm.erase("ms")
		tc.erase("ms")
		same(tm, tc, t + ".trim", diffs)
		same(mono.trim_dropped, cut.trim_dropped, t + ".trim_dropped", diffs)
		var em: Dictionary = mono.ext.duplicate()
		var ec: Dictionary = cut.ext.duplicate()
		for key in ["ms", "ms_wall_clock"]:
			em.erase(key)
			ec.erase(key)
		same(em, ec, t + ".ext", diffs)
		var s0: Dictionary = await streamer._swap_lists(t, Slicer.new(0))
		var b0: Dictionary = streamer.bands.get(t, {}).duplicate(true)
		var sl2 = Slicer.new(us)
		var s1: Dictionary = await streamer._swap_lists(t, sl2)
		var b1: Dictionary = streamer.bands.get(t, {}).duplicate(true)
		same(s0, s1, t + ".swap", diffs)
		same(b0, b1, t + ".bands", diffs)
		var swap_slices: int = sl2.slices.size() + 1
		check(diffs.is_empty(), "%s: the sliced build differs from the one-call build: %s" % [t, str(diffs)])
		check(build_slices > 1 and (swap_slices > 1 or not anchors.tiles[t].has("plate")),
			"%s: the check did not slice (%d build slices, %d swap list slices)" % [t, build_slices, swap_slices])
		var kids := 0
		for c in cut.get_children():
			kids += 1
		print("SLICE_CHECK ", t, ": ", "identical" if diffs.is_empty() else "DIFFERENT", " (", kids, " children, meshes, materials, counts ", cut.tile_counts.get(t),
			", trim, ", s1.get("inst", []).size(), " instance lists, ", s1.get("low", []).size(), " lowered meshes) | build slices ",
			build_slices, ", swap list slices ", swap_slices, " | ", Time.get_ticks_msec() - t0, " ms | exterior ", cut.ext)
		mono.queue_free()
		cut.queue_free()
		await get_tree().process_frame
	if fails.is_empty():
		print("SLICE_CHECK PASS checks=%d us=%d" % [checks, us])
	else:
		print("SLICE_CHECK FAIL %d of %d checks" % [fails.size(), checks])
	get_tree().quit(0 if fails.is_empty() else 1)


func run_street_dump(dir: String) -> void:
	# V9.10.2: the street life Sigma's scan_tile() builds, untrimmed (plate_trim.load_street reads it)
	tag = "STREET_DUMP"
	check(dir != "", "--street-dump needs a folder")
	check(streamer.slice_copy_ok, "scan_tile_sliced() is Sigma's scan_tile() plus yield lines: " + streamer.slice_note)
	if not fails.is_empty():
		get_tree().quit(1)
		return
	island.visible = false
	cam.position = Vector3(0, 30000, 0)
	DirAccess.make_dir_recursive_absolute(dir)
	var script: Script = load("res://scripts/scan_tile_node.gd")
	var consts: Dictionary = script.get_script_constant_map()
	var street: Array = consts["STREET"]
	var out := {"format": "edon-street-dump/1", "scan_tile_sha256": consts["SCAN_TILE_SHA256"],
		"godot": Engine.get_version_info().string, "tiles": {}}
	for t in anchors.tiles:
		var n: Node3D = streamer.make_tile(t, null)
		n.plate = {}                                     # Sigma's tile as built: nothing trimmed
		n.exterior = "sigma"
		add_child(n)
		var kids := n.get_children()
		check(kids.size() == 9, "%s: %d children, round 5 builds 9" % [t, kids.size()])
		var rec := {}
		for k in range(2, street.size()):
			var mi: MeshInstance3D = kids[3 + k]
			var what: String = street[k][0]
			var per := int(street[k][1])
			var xz := PackedFloat32Array()
			if mi.mesh.get_surface_count() == 1:
				var v: PackedVector3Array = mi.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
				xz.resize(v.size() * 2)
				for i in v.size():
					xz[2 * i] = v[i].x
					xz[2 * i + 1] = v[i].z
			var file := "%s_%s.f32" % [t, what]
			var fa := FileAccess.open(dir.path_join(file), FileAccess.WRITE)
			fa.store_buffer(xz.to_byte_array())
			fa.close()
			check(xz.size() / 2 % per == 0, "%s %s: %d vertices are not whole items of %d" % [t, what, xz.size() / 2, per])
			rec[what] = {"per_item": per, "vertices": xz.size() / 2, "items": xz.size() / 2 / per, "file": file,
				"sha256": FileAccess.get_sha256(dir.path_join(file))}
		var ts = n.get("TILE_SCALE")                    # round 5's constant, from Sigma's main.gd (inherited)
		check(ts != null, "%s: no TILE_SCALE on the tile node" % t)
		out.tiles[t] = {"street": rec, "tile_scale": float(ts) if ts != null else -1.0, "built_counts": n.built_counts(),
			"ground_scan_units": anchors.tiles[t].ground_scan_units}
		print("STREET_DUMP ", t, ": ", rec.keys().map(func(w): return "%s %d" % [w, rec[w].items]))
		n.queue_free()
		await get_tree().process_frame
	var f := FileAccess.open(dir.path_join("street_dump.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(out, " ", true, true))
	f.close()
	if fails.is_empty():
		print("STREET_DUMP PASS checks=%d dir=%s" % [checks, dir])
	else:
		print("STREET_DUMP FAIL %d of %d checks" % [fails.size(), checks])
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
