## Godot headless playback probe for Edon characters (V9.2.10).
##
## godot --headless --script acceptance/godot/playback.gd -- --inputs A.glb [B.glb ...] --out OUT.json
##     [--samples 5] [--bake-fps 30]   (Godot resamples clips at bake_fps on import; use 60 for 60 fps clips)
##
## Each file is loaded at runtime (GLTFDocument), added to the scene tree, and every animation is
## played: the skeleton is reset to rest, the clip is sought to `samples` of its own key times
## (first track, evenly spread), and every bone's world position is recorded. Scope: engine
## playback of the skeleton (no rendering, no device). Compare with Blender using
## acceptance/godot_blender_compare.py.
extends SceneTree

const SCHEMA := "edon.acceptance.godot_playback.1"


var _done := false


func _process(_delta: float) -> bool:
	# work on the first frame, once the scene tree is live (nodes added in _initialize are not yet
	# inside the tree, so global transforms and animation playback would not apply)
	if _done:
		return true
	_done = true
	_run()
	return true


func _run() -> void:
	var args := _parse_args(OS.get_cmdline_user_args())
	var report := {
		"schema": SCHEMA,
		"godot_version": Engine.get_version_info().get("string", "unknown"),
		"scope": "headless skeleton playback of every clip; no rendering, no device",
		"files": [],
		"all_passed": true,
	}
	for path in args["inputs"]:
		var rec := _play_file(path, int(args["samples"]), float(args["bake_fps"]))
		report["files"].append(rec)
		if not rec["passed"]:
			report["all_passed"] = false
	var f := FileAccess.open(args["out"], FileAccess.WRITE)
	if f == null:
		push_error("cannot write " + args["out"])
		quit(2)
		return
	f.store_string(JSON.stringify(report))
	f.close()
	print("GODOT_PLAYBACK files=", report["files"].size(), " all_passed=", report["all_passed"])
	quit(0 if report["all_passed"] else 1)


func _parse_args(argv: PackedStringArray) -> Dictionary:
	var out := {"inputs": [], "out": "godot_playback.json", "samples": 5, "bake_fps": 30.0}
	var i := 0
	while i < argv.size():
		var a := argv[i]
		if a == "--out" and i + 1 < argv.size():
			out["out"] = argv[i + 1]; i += 2; continue
		if a == "--samples" and i + 1 < argv.size():
			out["samples"] = int(argv[i + 1]); i += 2; continue
		if a == "--bake-fps" and i + 1 < argv.size():
			out["bake_fps"] = float(argv[i + 1]); i += 2; continue
		if a == "--inputs":
			i += 1
			while i < argv.size() and not argv[i].begins_with("--"):
				out["inputs"].append(argv[i]); i += 1
			continue
		i += 1
	return out


func _play_file(path: String, samples: int, bake_fps: float) -> Dictionary:
	var rec := {"path": path, "loaded": false, "error": "", "bones": [], "clips": {}, "passed": false,
		"non_finite": 0, "clips_played": 0, "bake_fps": bake_fps}
	var scene: Node = null
	if path.begins_with("res://"):
		# editor-imported asset (run `godot --headless --path PROJECT --import` first); import settings apply
		rec["import_path"] = "editor import"
		var packed = load(path)
		if packed == null or not (packed is PackedScene):
			rec["error"] = "editor-imported scene did not load"
			return rec
		scene = (packed as PackedScene).instantiate()
	else:
		rec["import_path"] = "runtime GLTFDocument"
		var state := GLTFState.new()
		state.bake_fps = bake_fps        # Godot resamples animation tracks at this rate on import (default 30)
		var doc := GLTFDocument.new()
		var err := doc.append_from_file(path, state)
		if err != OK:
			rec["error"] = "append_from_file failed: " + error_string(err)
			return rec
		scene = doc.generate_scene(state)
	if scene == null:
		rec["error"] = "generate_scene returned null"
		return rec
	root.add_child(scene)
	rec["loaded"] = true
	var players := scene.find_children("*", "AnimationPlayer", true, false)
	var skels := scene.find_children("*", "Skeleton3D", true, false)
	if players.is_empty() or skels.is_empty():
		rec["error"] = "no AnimationPlayer or Skeleton3D"
		scene.queue_free()
		return rec
	var ap: AnimationPlayer = players[0]
	var skel: Skeleton3D = skels[0]
	for b in range(skel.get_bone_count()):
		rec["bones"].append(skel.get_bone_name(b))
	for name in ap.get_animation_list():
		var anim: Animation = ap.get_animation(name)
		# Godot's glTF import resamples every track at bake_fps, so sample the densest track's (baked)
		# keys; which of these were keys in every ORIGINAL glTF track is decided from the file itself
		# (acceptance/godot_blender_compare.py)
		var dense_track := 0
		for tr in range(anim.get_track_count()):
			if anim.track_get_key_count(tr) > anim.track_get_key_count(dense_track):
				dense_track = tr
		var times := []
		if anim.get_track_count() > 0 and anim.track_get_key_count(dense_track) > 0:
			var n := anim.track_get_key_count(dense_track)
			for s in range(samples):
				var t := anim.track_get_key_time(dense_track, int(round(float(s) * float(n - 1) / float(max(samples - 1, 1)))))
				if not times.has(t):
					times.append(t)
		var frames := []
		var loop_mode := anim.loop_mode
		# sample the data, not the loop behaviour: Godot imports clips named *_Loop as looping, and seeking
		# a looping clip to its length wraps to t = 0
		anim.loop_mode = Animation.LOOP_NONE
		for t in times:
			skel.reset_bone_poses()
			ap.play(name)
			ap.seek(t, true)
			skel.force_update_all_bone_transforms()
			var pos := []
			for b in range(skel.get_bone_count()):
				var o: Vector3 = (skel.global_transform * skel.get_bone_global_pose(b)).origin
				if not (is_finite(o.x) and is_finite(o.y) and is_finite(o.z)):
					rec["non_finite"] += 1
				pos.append([o.x, o.y, o.z])
			frames.append({"t": t, "positions": pos})
		ap.stop()
		anim.loop_mode = loop_mode
		rec["clips"][str(name)] = {"length": anim.length, "imported_loop_mode": loop_mode, "samples": frames}
		rec["clips_played"] += 1
	rec["passed"] = rec["clips_played"] > 0 and rec["non_finite"] == 0
	scene.queue_free()
	return rec
