extends SceneTree
# Headless Godot acceptance: loads each GLB through GLTFDocument at runtime (no editor import
# needed), counts meshes, skeletons, bones and animations, and writes a JSON report.
#
# Run from the project folder via acceptance/run_godot_acceptance.sh, which calls:
#   godot --headless --path <project> --script res://acceptance.gd -- --inputs A.glb B.glb --out report.json
#
# Inputs are absolute filesystem paths. Errors are recorded per file, never silently skipped.

const SCHEMA := "edon.acceptance.godot.1"


func _init() -> void:
	var args := _parse_args(OS.get_cmdline_user_args())
	if args["inputs"].is_empty():
		push_error("no input files")
		quit(2)
		return
	var report := {
		"schema": SCHEMA,
		"godot_version": Engine.get_version_info().get("string", "unknown"),
		"files": [],
		"all_passed": true,
		"scope": "runtime GLTFDocument load and inventory only; not animation playback or visual acceptance",
	}
	for path in args["inputs"]:
		var rec := _check_file(path)
		if rec["error"] != "" or rec["errors"].size() > 0:
			report["all_passed"] = false
		report["files"].append(rec)
		print("%s loaded=%s meshes=%d skeletons=%d bones=%d animations=%d errors=%d" % [
			path.get_file(), rec["loaded"], rec["meshes"], rec["skeletons"],
			rec["bones"], rec["animations"], rec["errors"].size() + (1 if rec["error"] != "" else 0)])

	var f := FileAccess.open(args["out"], FileAccess.WRITE)
	if f == null:
		push_error("cannot write report: " + args["out"])
		quit(2)
		return
	f.store_string(JSON.stringify(report, "  "))
	f.close()
	print("wrote ", args["out"], " all_passed ", report["all_passed"])
	quit(0 if report["all_passed"] else 1)


func _parse_args(argv: PackedStringArray) -> Dictionary:
	var out := {"inputs": [], "out": "godot_acceptance.json"}
	var i := 0
	while i < argv.size():
		var a := argv[i]
		if a == "--inputs":
			i += 1
			while i < argv.size() and not argv[i].begins_with("--"):
				out["inputs"].append(argv[i])
				i += 1
			continue
		if a == "--out" and i + 1 < argv.size():
			out["out"] = argv[i + 1]
			i += 2
			continue
		i += 1
	return out


func _check_file(path: String) -> Dictionary:
	var rec := {
		"path": path,
		"bytes": 0,
		"loaded": false,
		"error": "",
		"meshes": 0,
		"skeletons": 0,
		"bones": 0,
		"animations": 0,
		"animation_names": [],
		"errors": [],
	}
	if not FileAccess.file_exists(path):
		rec["error"] = "file not found"
		return rec
	var fa := FileAccess.open(path, FileAccess.READ)
	rec["bytes"] = fa.get_length()
	fa.close()

	var state := GLTFState.new()
	var doc := GLTFDocument.new()
	var err := doc.append_from_file(path, state)
	if err != OK:
		rec["error"] = "append_from_file failed: " + error_string(err)
		return rec
	var root: Node = doc.generate_scene(state)
	if root == null:
		rec["error"] = "generate_scene returned null"
		return rec
	rec["loaded"] = true

	var names := {}
	_walk(root, rec, names)
	for n in names.keys():
		rec["animation_names"].append(n)
	rec["animation_names"].sort()
	rec["animations"] = rec["animation_names"].size()
	root.free()
	return rec


func _walk(node: Node, rec: Dictionary, names: Dictionary) -> void:
	if node is MeshInstance3D:
		rec["meshes"] += 1
		if (node as MeshInstance3D).mesh == null:
			rec["errors"].append("MeshInstance3D without mesh: " + str(node.name))
	if node is Skeleton3D:
		rec["skeletons"] += 1
		rec["bones"] += (node as Skeleton3D).get_bone_count()
	if node is AnimationPlayer:
		for n in (node as AnimationPlayer).get_animation_list():
			names[str(n)] = true
	for child in node.get_children():
		_walk(child, rec, names)
