extends SceneTree
# Mesh LOD probe (V9.10.2, Steven 12-19: "characters in the map: measure hero LOD").
# 1. Loads one scene (for example a GLB that the project imported with meshes/generate_lods=true).
# 2. Lists the LOD levels Godot built for every mesh surface: triangles and edge length, read from the mesh's
#    saved surfaces (ArrayMesh._surfaces).
# 3. Renders the scene alone, with no lights, from a row of camera distances. Two viewports, both at the same vertical
#    field of view: desktop 1920x1080 and phone 390x844 by default. Each frame's drawn triangle count shows which LOD
#    Godot chose.
# 4. Writes the switch distances next to the ones the engine's rule predicts. The rule picks the coarsest LOD whose
#    edge_length x scale / (distance x 2 tan(horizontal fov / 2)) is no more than threshold / viewport width.
#    "distance" is from the camera to the support point of the instance's box along the view axis; the threshold is
#    Viewport.mesh_lod_threshold (1 pixel by default).
#   godot --path PROJECT --script res://lod_probe.gd -- --scene res://assets/hero.glb --out res://lod_probe.json
#        [--fov 55] [--sizes 1920x1080,390x844] [--distances 1,2,3] [--target-y 0.9] [--frames 3]
# Needs a display (xvfb-run is enough). Prints LOD_PROBE PASS when every rendered count equals the rule's
# prediction, LOD_PROBE FAIL otherwise; exit code 0 / 1 (2 usage).

var opt := {"fov": 55.0, "sizes": "1920x1080,390x844", "target-y": 0.9, "frames": 3,
	"distances": "0.5,1,1.5,2,2.5,3,4,5,6,7,8,10,12,14,16,18,20,23,26,30,35,40,45,50,60,70,80,90,100,120,140,160,180,200,250,300"}


func _initialize() -> void:
	var a := OS.get_cmdline_user_args()
	var i := 0
	while i < a.size():
		var k: String = a[i]
		if not k.begins_with("--") or i + 1 >= a.size():
			print("LOD_PROBE usage: --scene RES --out RES [--fov F] [--sizes WxH,...] [--distances d,...] [--target-y Y]")
			quit(2)
			return
		opt[k.substr(2)] = a[i + 1]
		i += 2
	if not opt.has("scene") or not opt.has("out"):
		print("LOD_PROBE usage: --scene and --out are required")
		quit(2)
		return
	_run.call_deferred()


func _meshes(n: Node, out: Array) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		out.append(n)
	for c in n.get_children():
		_meshes(c, out)


func _surface_info(mesh: Mesh) -> Array:
	# ArrayMesh._surfaces (what a saved mesh holds): per surface "lods" = [edge_length, index bytes, ...]. Godot
	# 4.4.1's RenderingServer.mesh_get_surface returns a broken "lods" array (each entry is the array itself).
	var out := []
	var surfs: Array = mesh.get("_surfaces") if mesh is ArrayMesh else []
	for s in mesh.get_surface_count():
		var d: Dictionary = surfs[s] if s < surfs.size() else {}
		var ic: int = int(d.get("index_count", 0))
		var ib: PackedByteArray = d.get("index_data", PackedByteArray())
		var stride := (ib.size() / ic) if ic > 0 else 0
		var flat: Array = d.get("lods", [])
		var lods := []
		for li in range(0, flat.size() - 1, 2):
			var bytes: PackedByteArray = flat[li + 1]
			lods.append({"edge_length": float(flat[li]), "triangles": (bytes.size() / stride / 3) if stride > 0 else -1})
		out.append({"surface": s, "vertices": int(d.get("vertex_count", 0)), "triangles": ic / 3,
			"index_bytes": stride, "lods": lods, "keys": d.keys()})
	return out


func _support_distance(cam: Camera3D, box: AABB) -> float:
	# Godot's rule (forward renderers and Compatibility): 0 inside the box, else the distance to the box's support
	# point along the camera's +Z axis.
	var o := cam.global_transform.origin
	if box.has_point(o):
		return 0.0
	var z := cam.global_transform.basis.z
	return o.distance_to(box.get_support(z))


func _run() -> void:
	var ps: PackedScene = load(String(opt["scene"]))
	if ps == null:
		print("LOD_PROBE FAIL: cannot load ", opt["scene"])
		quit(1)
		return
	var inst: Node = ps.instantiate()
	root.add_child(inst)
	var mis := []
	_meshes(inst, mis)
	if mis.is_empty():
		print("LOD_PROBE FAIL: no mesh in ", opt["scene"])
		quit(1)
		return
	var meshes := []
	for mi in mis:
		var m: MeshInstance3D = mi
		var sc := m.global_transform.basis.get_scale()
		meshes.append({"node": String(m.get_path()), "mesh_class": m.mesh.get_class(), "scale": [sc.x, sc.y, sc.z],
			"lod_bias": m.lod_bias, "surfaces": _surface_info(m.mesh)})
	var views := []
	for spec in String(opt["sizes"]).split(","):
		var wh := spec.split("x")
		var sv := SubViewport.new()
		sv.size = Vector2i(int(wh[0]), int(wh[1]))
		sv.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		var cam := Camera3D.new()
		cam.fov = float(opt["fov"])
		sv.add_child(cam)
		root.add_child(sv)
		cam.current = true
		views.append({"size": spec, "vp": sv, "cam": cam, "rows": []})
	var ty := float(opt["target-y"])
	var dists := []
	for d in String(opt["distances"]).split(","):
		dists.append(float(d))
	var all_ok := true
	for d in dists:
		for v in views:
			var cam: Camera3D = v["cam"]
			cam.global_transform = Transform3D(Basis(), Vector3(0, ty, d))
		for f in int(opt["frames"]):
			await RenderingServer.frame_post_draw
		for v in views:
			var sv: SubViewport = v["vp"]
			var cam: Camera3D = v["cam"]
			var drawn := sv.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_PRIMITIVES_IN_FRAME)
			var w := float(sv.size.x)
			var h := float(sv.size.y)
			var tan_x := tan(deg_to_rad(cam.fov) / 2.0) * w / h       # keep_aspect = KEEP_HEIGHT (the default)
			var thr := sv.mesh_lod_threshold / w
			var pred := 0
			var levels := []
			for mi in mis:
				var m: MeshInstance3D = mi
				var box: AABB = m.global_transform * m.get_aabb()
				var dist := _support_distance(cam, box)
				var sc := m.global_transform.basis.get_scale()
				var ms: float = max(sc.x, max(sc.y, sc.z)) * m.lod_bias
				for s in m.mesh.get_surface_count():
					var info: Dictionary = _surface_info(m.mesh)[s]
					var level := 0
					var tris: int = info["triangles"]
					for li in info["lods"].size():
						var el: float = info["lods"][li]["edge_length"]
						var screen := el * ms / (dist * 2.0 * tan_x) if dist > 0.0 else INF
						if screen > thr:
							break
						level = li + 1
						tris = info["lods"][li]["triangles"]
					pred += tris
					levels.append(level)
			var ok := drawn == pred
			all_ok = all_ok and ok
			v["rows"].append({"camera_distance": d, "drawn_triangles": drawn, "predicted_triangles": pred,
				"predicted_levels": levels, "match": ok})
	var out := {"scene": opt["scene"], "fov_v_deg": float(opt["fov"]), "target_y": ty, "meshes": meshes,
		"renderer": ProjectSettings.get_setting("rendering/renderer/rendering_method"), "views": []}
	for v in views:
		var rows: Array = v["rows"]
		var switches := []
		for k in range(1, rows.size()):
			if rows[k]["drawn_triangles"] != rows[k - 1]["drawn_triangles"]:
				switches.append({"between_m": [rows[k - 1]["camera_distance"], rows[k]["camera_distance"]],
					"from_triangles": rows[k - 1]["drawn_triangles"], "to_triangles": rows[k]["drawn_triangles"]})
		out["views"].append({"size": v["size"], "mesh_lod_threshold": (v["vp"] as SubViewport).mesh_lod_threshold,
			"rows": rows, "switches": switches})
		print("LOD_PROBE ", v["size"], " switches ", JSON.stringify(switches))
	var fa := FileAccess.open(String(opt["out"]), FileAccess.WRITE)
	fa.store_string(JSON.stringify(out, " "))
	fa.close()
	for m in meshes:
		for s in m["surfaces"]:
			var lv := []
			for l in s["lods"]:
				lv.append([snappedf(l["edge_length"], 0.000001), l["triangles"]])
			print("LOD_PROBE mesh ", m["node"], " surface ", s["surface"], ": ", s["triangles"], " triangles, ",
				s["lods"].size(), " LODs [edge length, triangles] ", JSON.stringify(lv), " keys ", s["keys"])
	print("LOD_PROBE ", "PASS" if all_ok else "FAIL", " (every rendered count equals the rule)" if all_ok else " (a rendered count differs from the rule)")
	quit(0 if all_ok else 1)
