# Edon V9.10.3 Round 2: front / back / side shots of a body GLB with garment GLBs on it (Godot 4.4.1, run under
# xvfb: godot --path EMPTY_PROJECT --resolution 480x720 -s garment_preview.gd -- OUT_PREFIX BODY.glb [GARMENT.glb ..]
# [--clip NAME --time S]). The GLBs are loaded at run time (GLTFDocument), nothing is imported. Orthographic cameras
# frame the body's bounds; one PNG per view: OUT_PREFIX_front.png, _back.png, _side.png.
extends SceneTree

var out := ""
var files: Array = []
var clip := ""
var at := 0.0


func _load(path: String) -> Node3D:
	var doc := GLTFDocument.new()
	var st := GLTFState.new()
	if doc.append_from_file(path, st) != OK:
		print("PREVIEW cannot load ", path)
		return null
	return doc.generate_scene(st)


func _bounds(n: Node, acc: Array) -> void:
	if n is MeshInstance3D:
		var mi := n as MeshInstance3D
		var a := mi.global_transform * mi.get_aabb()
		acc.append(a)
	for c in n.get_children():
		_bounds(c, acc)


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var i := 0
	while i < args.size():
		if args[i] == "--clip":
			clip = args[i + 1]
			i += 2
		elif args[i] == "--time":
			at = float(args[i + 1])
			i += 2
		else:
			if out == "":
				out = args[i]
			else:
				files.append(args[i])
			i += 1
	var world := Node3D.new()
	root.add_child(world)
	var env := WorldEnvironment.new()
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = Color(0.82, 0.84, 0.88)
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = Color(0.55, 0.55, 0.58)
	env.environment = e
	world.add_child(env)
	var sun := DirectionalLight3D.new()
	sun.rotation = Vector3(-0.7, 0.5, 0.0)
	world.add_child(sun)
	var nodes := []
	for f in files:
		var n := _load(f)
		if n != null:
			world.add_child(n)
			nodes.append(n)
	if clip != "" and nodes.size() > 0:
		var ap := nodes[0].find_child("AnimationPlayer", true, false) as AnimationPlayer
		if ap != null and ap.has_animation(clip):
			ap.play(clip)
			ap.seek(at, true)
			ap.pause()
	await process_frame
	var acc: Array = []
	for n in nodes:
		_bounds(n, acc)
	if acc.is_empty():
		print("PREVIEW nothing to show")
		quit(3)
		return
	var box: AABB = acc[0]
	for a in acc:
		box = box.merge(a)
	var c := box.get_center()
	var cam := Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.size = maxf(box.size.y, box.size.x) * 1.08
	world.add_child(cam)
	for view in [["front", Vector3(0, 0, 1)], ["back", Vector3(0, 0, -1)], ["side", Vector3(1, 0, 0)]]:
		var d: Vector3 = view[1]
		cam.look_at_from_position(c + d * 6.0, c, Vector3.UP)
		cam.make_current()
		await RenderingServer.frame_post_draw
		await RenderingServer.frame_post_draw
		var img := root.get_texture().get_image()
		img.save_png("%s_%s.png" % [out, view[0]])
		print("PREVIEW wrote %s_%s.png" % [out, view[0]])
	quit(0)
