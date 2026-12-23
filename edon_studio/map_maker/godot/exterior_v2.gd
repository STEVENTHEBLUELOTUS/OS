extends RefCounted
# V9.10.2 exterior v2 (Steven 12-19: facades, roofs, doors/windows, signs, materials, collision). A post-pass over the
# tile Sigma's round-5 scan_tile() built (and the plate trim): Sigma's text and Sigma's files are not changed. Measured
# on round 5's own formulas (docs/evidence/v9102_map_maker): a wall quad faces n = (dz, 0, -dx), outward only when the
# footprint winds with a positive area, and Sigma's scan files wind 37-43% of the footprints the other way (VSJ, Ponce,
# Mayaguez), so those walls show their insides; u and v wrap inside one atlas cell per quad, so a wall crossing a cell
# edge is smeared into a one-column stripe (au1 = au0 + 0.002) and a wall taller than a cell is squeezed.
# This pass rebuilds the walls mesh (same building order, tint, atlas cell, base and height as Sigma's):
#  - each footprint walked with a positive area, so every wall faces out;
#  - each wall cut where its u or v crosses a whole cell, so every piece samples one cell, unwrapped and unsqueezed
#    (the facade repeats along the wall and up it, one cell = 2.4 x TILE_SCALE units each way, as Sigma's scale);
#  - roofs whose triangles face down are flipped (counted first);
#  - one door per building on the wall nearest a road (a wall long enough to hold it), 1.4 x 2.2 m as the interior
#    cell's door (the first V9.10.2 pass had 2.0 x 3.6 m), signs with the OSM name over the door of named buildings,
#    both with a visibility range;
#  - a parapet on every roof's edge (Sigma's scan tiles roof every footprint flat): a 1.0 m band drawn on both sides
#    and a 0.2 m cap, in the walls' material and the plain top strip of the wall's own atlas cell, no collision (nobody
#    walks the roofs);
#  - collision: walls, roofs and the plate as static concave shapes, in chunks so a sliced build can yield between them.
# The streamer default is Sigma's exterior (rollback); world.gd's default is v2 (--exterior sigma|v2).
# Data: (c) OpenStreetMap contributors (ODbL).

const CELL := 2.4                  # scan units (x TILE_SCALE) per atlas cell, along and up a wall (Sigma's 2.4 * S)
const DOOR_W := 0.35               # local units (round 5's 0.25 hybrid scale: one unit is 4 m): 1.4 m
const DOOR_H := 0.55               # 2.2 m, as the interior cell's door; the playtest hero is 0.45 (1.8 m). V9.10.2's first
                                   # pass had 0.5 x 0.9 (2.0 x 3.6 m), twice the hero's height
const PARAPET_H := 0.25            # 1.0 m band on every flat roof's edge (Sigma's scan tiles roof every footprint flat)
const PARAPET_T := 0.05            # 0.2 m: the cap's inner edge, mitred
const PLAIN_V := [0.02, 0.045]     # the parapet's v in its atlas cell, as a fraction of the cell from its top: plain wall
                                   # in all 10 cells of Sigma's facade_atlas.png (rows 10-24 of 512: standard deviation at
                                   # most 9.2 of 255, its stucco; the windows start at row 29 or lower); the walls map the
                                   # cell's top to 0.016
const DOOR_MIN_EDGE := 0.8
# V9.10.3 door ground (BLD-19, Steven's grade: the ground at the doors reads as blue water). In front of a door the
# ground is the plate's NAIP photo (5,227 of 7,474 doors, 1 m out) or one of Sigma's road ribbons (1,372; 996 of them
# the slate-blue (0.36, 0.40, 0.52) of residential, pedestrian and living streets): 57 of the 6,599 coloured samples
# are in the README's water colour as painted, but in the world's light (w10_ponce_street: linear gain (1.90, 2.36,
# 2.55)) 24% of the plate's rendered ground pixels are, and dark photo texels under the blue sky read as water. Every
# door gets a paved apron in a warm stone colour, on the plate, as wide as a doorway and its frame and 1.4 m deep.
const APRON_W := 0.6               # 2.4 m along the wall (the door's frame is 0.43)
const APRON_D := 0.35              # 1.4 m out from the wall
const APRON_LIFT := 0.01           # above the plate (scan_tile_node.gd PLATE_Y): drawn over the photo, under the ribbons
const PLATE_Y := 0.02              # scan_tile_node.gd PLATE_Y, round 5's ground quad height
const APRON_COLOUR := Color(0.62, 0.56, 0.48)
const SIGN_RANGE := 120.0          # visibility range end, local units
const DOOR_RANGE := 160.0
const ROAD_CELL := 8.0             # local units per cell of the road-point hash
const CHUNK_FACES := 2048          # faces per collision shape: each shape's tree is built in one call, so a sliced
                                   # build yields between shapes (V9.10.2 stream tests: whole-plate shapes gave 40 ms
                                   # frames, 4096-face shapes 6-8 ms slices)
const SURFACE_VERTS := 24576       # vertices per walls surface, each added in its own slice

var report := {}
var _parsed = null


func _poly_area(poly: Array) -> float:
	var a := 0.0
	for i in poly.size():
		var p: Array = poly[i]
		var q: Array = poly[(i + 1) % poly.size()]
		a += float(p[0]) * float(q[1]) - float(q[0]) * float(p[1])
	return a / 2.0


func _load_scan(path: String) -> Variant:
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func run(n) -> void:
	var t0 := Time.get_ticks_usec()
	var S: float = float(n.get("TILE_SCALE"))
	var kids: Array = n.get_children()
	var walls: MeshInstance3D = null
	var roofs: MeshInstance3D = null
	var roads: MeshInstance3D = null
	for c in kids:
		if c is MeshInstance3D and c.material_override is StandardMaterial3D:
			var m: StandardMaterial3D = c.material_override
			if m.albedo_texture != null and m.albedo_texture.resource_path.ends_with("facade_atlas.png"):
				walls = c
			elif m.albedo_texture != null and m.albedo_texture.resource_path.ends_with("roof_tile.png"):
				roofs = c
	var idx: int = kids.find(walls)
	if walls == null or roofs == null or idx < 0 or idx + 2 >= kids.size():
		report = {"error": "no round-5 walls/roofs meshes"}
		return
	roads = kids[idx + 2]
	# the scan file, parsed off the main thread (Sigma's scan_tile() parsed it already; this pass needs names and rings)
	var path: String = "res://data/" + n.tile_name + "_scan.json"
	_phase(n, "ext_parse")
	_parsed = null
	var task := WorkerThreadPool.add_task(func(): _parsed = _load_scan(path))
	while not WorkerThreadPool.is_task_completed(task):
		if n.slicer != null and n.slicer.budget_us > 0:
			await n.slicer.next()
		else:
			break
	WorkerThreadPool.wait_for_task_completion(task)
	var data = _parsed
	_parsed = null
	if typeof(data) != TYPE_DICTIONARY or not data.has("buildings"):
		report = {"error": "scan file not readable"}
		return
	var blds: Array = data["buildings"]
	# round 5's meshes as the trim read them back (one read per mesh); without a trim, read here, one per slice
	_phase(n, "ext_read")
	if n._over(): await n.slicer.next()
	var wa: Array = n.mesh_arrays[0] if n.mesh_arrays.has(0) else walls.mesh.surface_get_arrays(0)
	var wv: PackedVector3Array = wa[Mesh.ARRAY_VERTEX]
	var wc: PackedColorArray = wa[Mesh.ARRAY_COLOR]
	var edges := 0
	for b in blds:
		edges += b["poly"].size()
	if wv.size() != edges * 6:
		report = {"error": "walls mesh has %d vertices, the scan's %d edges need %d" % [wv.size(), edges, edges * 6]}
		return
	# road points (segment middles, local units) in a hash for the door's side
	var rhash := {}
	if n._over(): await n.slicer.next()
	var rv := PackedVector3Array()
	if n.mesh_arrays.has(2):
		rv = n.mesh_arrays[2][Mesh.ARRAY_VERTEX]
	elif roads.mesh.get_surface_count() == 1:
		rv = roads.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	for i in range(0, rv.size(), 6):
		if (i % 1536) == 0 and n._over(): await n.slicer.next()      # every 256 roads (end-to-end run: a 10.53 ms slice)
		var mid := (rv[i] + rv[i + 2]) * 0.5
		var key := Vector2i(floori(mid.x / ROAD_CELL), floori(mid.z / ROAD_CELL))
		if not rhash.has(key):
			rhash[key] = PackedVector2Array()
		rhash[key].append(Vector2(mid.x, mid.z))
	if n._over(): await n.slicer.next()
	_phase(n, "ext_buildings")
	var ov := PackedVector3Array()
	var on := PackedVector3Array()
	var oc := PackedColorArray()
	var ou := PackedVector2Array()
	var dv := PackedVector3Array()
	var dn := PackedVector3Array()
	var dc := PackedColorArray()
	var av := PackedVector3Array()        # V9.10.3: door aprons
	var an := PackedVector3Array()
	var ac := PackedColorArray()
	var faces := PackedVector3Array()
	var par_v := PackedVector3Array()     # parapets (not pv: the plate-collision loop below uses that name)
	var par_n := PackedVector3Array()
	var par_c := PackedColorArray()
	var par_u := PackedVector2Array()
	var flipped := 0
	var smeared := 0
	var squeezed := 0
	var doors := 0
	var doors_road := 0
	var signs := 0
	var off := 0
	var bidx := 0
	var sign_nodes: Array = []
	for b in blds:
		bidx += 1
		if (bidx & 7) == 0 and n._over(): await n.slicer.next()
		var poly: Array = b["poly"]
		var k: int = poly.size()
		var base: float = wv[off * 6].y
		var top: float = wv[off * 6 + 2].y
		var tint: Color = wc[off * 6]
		# Sigma's per-edge quads, to count what this pass changes
		var per0 := 0.0
		for i in k:
			var A := wv[(off + i) * 6]
			var B := wv[(off + i) * 6 + 1]
			var seg := Vector2(B.x - A.x, B.z - A.z).length()
			if fposmod((per0 + seg) / (CELL * S), 1.0) < fposmod(per0 / (CELL * S), 1.0):
				smeared += 1
			per0 += seg
		if (top - base) > CELL * S:
			squeezed += 1
		var pts: Array = []
		for i in k:
			pts.append(wv[(off + i) * 6])
		off += k
		var area := _poly_area(poly)
		if area < 0.0:
			pts.reverse()
			flipped += 1
		var cell := bidx % 10
		var col := float(cell % 5)
		var row := float(cell / 5)
		var per := 0.0
		var best := -1
		var best_d := INF
		var longest := -1
		var longest_l := 0.0
		for i in k:
			var A: Vector3 = pts[i]
			var B: Vector3 = pts[(i + 1) % k]
			var d2 := Vector2(B.x - A.x, B.z - A.z)
			var seg := d2.length()
			if seg <= 0.0:
				continue
			var nrm := Vector3(d2.y, 0.0, -d2.x) / seg
			# cut along the wall where u crosses a whole cell, and up it where v does
			var us: Array = [per / (CELL * S)]
			var u_end := (per + seg) / (CELL * S)
			var nxt := floorf(us[0]) + 1.0
			while nxt < u_end - 1e-6:
				us.append(nxt)
				nxt += 1.0
			us.append(u_end)
			var vs: Array = [base / (CELL * S)]
			var v_end := top / (CELL * S)
			var vn := floorf(vs[0]) + 1.0
			while vn < v_end - 1e-6:
				vs.append(vn)
				vn += 1.0
			vs.append(v_end)
			for a in us.size() - 1:
				var ua: float = us[a]
				var ub: float = us[a + 1]
				var ku := floorf(ua + 1e-9)
				var fa := ua - ku
				var fb := ub - ku
				var Pa := A.lerp(B, (ua * CELL * S - per) / seg)
				var Pb := A.lerp(B, (ub * CELL * S - per) / seg)
				for c in vs.size() - 1:
					var va: float = vs[c]
					var vb: float = vs[c + 1]
					var kv := floorf(va + 1e-9)
					var ga := va - kv
					var gb := vb - kv
					var ya := va * CELL * S
					var yb := vb * CELL * S
					var au0 := (col + 0.016 + 0.968 * fa) / 5.0
					var au1 := (col + 0.016 + 0.968 * fb) / 5.0
					var av0 := (row + 0.016 + 0.968 * (1.0 - ga)) / 2.0
					var av1 := (row + 0.016 + 0.968 * (1.0 - gb)) / 2.0
					var q := [[Vector3(Pa.x, ya, Pa.z), Vector2(au0, av0)], [Vector3(Pb.x, ya, Pb.z), Vector2(au1, av0)],
						[Vector3(Pb.x, yb, Pb.z), Vector2(au1, av1)], [Vector3(Pa.x, ya, Pa.z), Vector2(au0, av0)],
						[Vector3(Pb.x, yb, Pb.z), Vector2(au1, av1)], [Vector3(Pa.x, yb, Pa.z), Vector2(au0, av1)]]
					for e in q:
						ov.append(e[0])
						on.append(nrm)
						oc.append(tint)
						ou.append(e[1])
						faces.append(e[0])
			per += seg
			if seg > longest_l:
				longest_l = seg
				longest = i
			if seg >= DOOR_MIN_EDGE:
				var m := (A + B) * 0.5 + nrm * 0.5
				var key := Vector2i(floori(m.x / ROAD_CELL), floori(m.z / ROAD_CELL))
				for dz in range(-2, 3):
					for dx in range(-2, 3):
						var cellp: PackedVector2Array = rhash.get(key + Vector2i(dx, dz), PackedVector2Array())
						for r in cellp:
							var dd := r.distance_to(Vector2(m.x, m.z))
							if dd < best_d:
								best_d = dd
								best = i
		_parapet(par_v, par_n, par_c, par_u, pts, top, tint, col, row)
		var door_i := best if best >= 0 else (longest if longest_l >= DOOR_MIN_EDGE else -1)
		if door_i >= 0:
			var A: Vector3 = pts[door_i]
			var B: Vector3 = pts[(door_i + 1) % k]
			var d2 := Vector2(B.x - A.x, B.z - A.z)
			var seg := d2.length()
			var nrm := Vector3(d2.y, 0.0, -d2.x) / seg
			var tang := Vector3(d2.x, 0.0, d2.y) / seg
			var c0 := (A + B) * 0.5 + nrm * 0.012
			c0.y = base
			var h := minf(DOOR_H, (top - base) * 0.8)
			_door(dv, dn, dc, c0, tang, nrm, h)
			_apron(av, an, ac, c0, tang, nrm)
			doors += 1
			var mn := Vector2(INF, INF)
			var mx := Vector2(-INF, -INF)
			for q in pts:
				mn = Vector2(minf(mn.x, q.x), minf(mn.y, q.z))
				mx = Vector2(maxf(mx.x, q.x), maxf(mx.y, q.z))
			n.doors.append({"building": bidx, "name": str(b.get("name", "")), "at": c0, "out": nrm, "along": tang,
				"h": h, "w": DOOR_W, "footprint": mx - mn, "wall": seg})
			if best >= 0:
				doors_road += 1
			var nm: String = str(b.get("name", ""))
			if nm != "":
				var l := Label3D.new()
				l.text = nm
				l.font_size = 28
				l.pixel_size = 0.0035
				l.outline_size = 6
				l.modulate = Color(1.0, 0.95, 0.82)
				l.outline_modulate = Color(0.1, 0.08, 0.06)
				l.double_sided = false
				l.visibility_range_end = SIGN_RANGE
				l.position = c0 + nrm * 0.01 + Vector3(0, h + 0.18, 0)
				l.basis = Basis(-tang, Vector3.UP, nrm)              # right-handed: the text reads left to right from outside
				l.name = "sign_%d" % bidx
				sign_nodes.append(l)
				signs += 1
	# roofs: count (and flip) triangles that face down
	if n._over(): await n.slicer.next()
	_phase(n, "ext_roofs")
	var ra: Array = n.mesh_arrays[1] if n.mesh_arrays.has(1) else roofs.mesh.surface_get_arrays(0)
	var rvv: PackedVector3Array = ra[Mesh.ARRAY_VERTEX]
	var rn: PackedVector3Array = ra[Mesh.ARRAY_NORMAL] if ra[Mesh.ARRAY_NORMAL] != null else PackedVector3Array()
	var rc: PackedColorArray = ra[Mesh.ARRAY_COLOR] if ra[Mesh.ARRAY_COLOR] != null else PackedColorArray()
	var ru: PackedVector2Array = ra[Mesh.ARRAY_TEX_UV] if ra[Mesh.ARRAY_TEX_UV] != null else PackedVector2Array()
	var down := 0
	for i in range(0, rvv.size(), 3):
		var fn := (rvv[i + 2] - rvv[i]).cross(rvv[i + 1] - rvv[i])     # Godot's front face: clockwise seen from the front
		if fn.y < 0.0:
			down += 1
			var tv := rvv[i + 1]
			rvv[i + 1] = rvv[i + 2]
			rvv[i + 2] = tv
			if rn.size() == rvv.size():
				var tn := rn[i + 1]
				rn[i + 1] = rn[i + 2]
				rn[i + 2] = tn
			if rc.size() == rvv.size():
				var tc := rc[i + 1]
				rc[i + 1] = rc[i + 2]
				rc[i + 2] = tc
			if ru.size() == rvv.size():
				var tu := ru[i + 1]
				ru[i + 1] = ru[i + 2]
				ru[i + 2] = tu
		if (i & 4095) == 0 and n._over(): await n.slicer.next()
	if down > 0:
		ra[Mesh.ARRAY_VERTEX] = rvv
		if rn.size() == rvv.size():
			ra[Mesh.ARRAY_NORMAL] = rn
		if rc.size() == rvv.size():
			ra[Mesh.ARRAY_COLOR] = rc
		if ru.size() == rvv.size():
			ra[Mesh.ARRAY_TEX_UV] = ru
		var rm := ArrayMesh.new()
		rm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, ra)
		roofs.mesh = rm
	faces.append_array(rvv)
	if n._over(): await n.slicer.next()
	# the new walls, same material, in surfaces of SURFACE_VERTS (whole triangles), one per slice
	_phase(n, "ext_walls_mesh")
	var wm := ArrayMesh.new()
	for s0 in range(0, ov.size(), SURFACE_VERTS):
		if n._over(): await n.slicer.next()
		var s1 := mini(s0 + SURFACE_VERTS, ov.size())
		var arr := []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = ov.slice(s0, s1)
		arr[Mesh.ARRAY_NORMAL] = on.slice(s0, s1)
		arr[Mesh.ARRAY_COLOR] = oc.slice(s0, s1)
		arr[Mesh.ARRAY_TEX_UV] = ou.slice(s0, s1)
		wm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	walls.mesh = wm
	# parapets: one mesh, both sides drawn (the band is seen from the roof too), surfaces of SURFACE_VERTS per slice
	_phase(n, "ext_parapets")
	if par_v.size() > 0:
		var pm := ArrayMesh.new()
		for s0 in range(0, par_v.size(), SURFACE_VERTS):
			if n._over(): await n.slicer.next()
			var s1 := mini(s0 + SURFACE_VERTS, par_v.size())
			var arr := []
			arr.resize(Mesh.ARRAY_MAX)
			arr[Mesh.ARRAY_VERTEX] = par_v.slice(s0, s1)
			arr[Mesh.ARRAY_NORMAL] = par_n.slice(s0, s1)
			arr[Mesh.ARRAY_COLOR] = par_c.slice(s0, s1)
			arr[Mesh.ARRAY_TEX_UV] = par_u.slice(s0, s1)
			pm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		var pmi := MeshInstance3D.new()
		pmi.name = "parapets_v2"
		pmi.mesh = pm
		# the walls' own material (Sigma's atlas x the tint), drawn on both sides
		var pmat: StandardMaterial3D = walls.material_override.duplicate()
		pmat.cull_mode = BaseMaterial3D.CULL_DISABLED
		pmi.material_override = pmat
		n.add_child(pmi)
	if n._over(): await n.slicer.next()
	_phase(n, "ext_doors_signs")
	if dv.size() > 0:
		var da := []
		da.resize(Mesh.ARRAY_MAX)
		da[Mesh.ARRAY_VERTEX] = dv
		da[Mesh.ARRAY_NORMAL] = dn
		da[Mesh.ARRAY_COLOR] = dc
		var dm := ArrayMesh.new()
		dm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, da)
		var di := MeshInstance3D.new()
		di.name = "doors_v2"
		di.mesh = dm
		var dmat := StandardMaterial3D.new()
		dmat.vertex_color_use_as_albedo = true
		dmat.roughness = 0.8
		di.material_override = dmat
		di.visibility_range_end = DOOR_RANGE
		n.add_child(di)
	if av.size() > 0:
		var aa := []
		aa.resize(Mesh.ARRAY_MAX)
		aa[Mesh.ARRAY_VERTEX] = av
		aa[Mesh.ARRAY_NORMAL] = an
		aa[Mesh.ARRAY_COLOR] = ac
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, aa)
		var ai := MeshInstance3D.new()
		ai.name = "door_aprons_v2"
		ai.mesh = am
		var amat := StandardMaterial3D.new()
		amat.vertex_color_use_as_albedo = true
		amat.roughness = 0.9
		ai.material_override = amat
		ai.visibility_range_end = DOOR_RANGE
		n.add_child(ai)
	_phase(n, "ext_signs")
	for l in sign_nodes:
		if n._over(): await n.slicer.next()
		n.add_child(l)
	# collision: walls (+ roofs in the last chunk) and the plate's top
	_phase(n, "ext_collision")
	var body := StaticBody3D.new()
	body.name = "collision_v2"
	body.set_meta("layer", 1)                          # V9.11.1: solid only while the city is shown (tile_streamer._solid)
	body.collision_layer = 0
	n.add_child(body)
	var nf := 0
	for f0 in range(0, faces.size(), CHUNK_FACES * 3):
		if n._over(): await n.slicer.next()
		_shape(body, faces.slice(f0, mini(f0 + CHUNK_FACES * 3, faces.size())))
	nf = faces.size() / 3
	var plate_tris := 0
	var tops: Array = n.plate_flat                    # the plate's walkable triangles as the trim built them
	if tops.is_empty():                               # (no trim: read the plate mesh, one surface per slice)
		for c in n.get_children():
			if c is MeshInstance3D and c.name == "plate":
				for s in c.mesh.get_surface_count():
					if n._over(): await n.slicer.next()
					tops.append(c.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX])
	for pv: PackedVector3Array in tops:
		if n._over(): await n.slicer.next()
		var flat := pv.size() > 0
		for v in pv:
			if v.y != pv[0].y:
				flat = false                                 # the skirt runs down the edge: not walked on
				break
		if not flat:
			continue
		for f0 in range(0, pv.size(), CHUNK_FACES * 3):
			if n._over(): await n.slicer.next()
			_shape(body, pv.slice(f0, mini(f0 + CHUNK_FACES * 3, pv.size())))
		plate_tris += pv.size() / 3
	report = {"buildings": blds.size(), "footprints_rewound": flipped, "wall_quads_sigma": edges,
		"sigma_quads_smeared": smeared, "sigma_buildings_squeezed": squeezed, "wall_quads_v2": ov.size() / 6,
		"roof_triangles_facing_down": down, "parapet_triangles": par_v.size() / 3, "door_w_h": [DOOR_W, DOOR_H], "doors": doors, "door_aprons": av.size() / 6,
		"doors_on_the_wall_nearest_a_road": doors_road, "signs": signs,
		"collision_faces": nf, "collision_plate_faces": plate_tris, "collision_shapes": body.get_child_count(),
		"ms_wall_clock": int((Time.get_ticks_usec() - t0) / 1000)}


func _shape(body: StaticBody3D, f: PackedVector3Array) -> void:
	var sh := ConcavePolygonShape3D.new()
	sh.backface_collision = true
	sh.set_faces(f)
	var cs := CollisionShape3D.new()
	cs.shape = sh
	body.add_child(cs)


func _parapet(pv: PackedVector3Array, pn: PackedVector3Array, pc: PackedColorArray, pu: PackedVector2Array, pts: Array,
		top: float, tint: Color, col: float, row: float) -> void:
	# an outer band continuing the wall up PARAPET_H (front faces out, as the walls; drawn on both sides) and a cap
	# from the band's top to an inner edge PARAPET_T inside, mitred at the corners (at most 3 x PARAPET_T)
	var k := pts.size()
	if k < 3:
		return
	var y1 := top + PARAPET_H
	var nrms: Array = []
	for i in k:
		var A: Vector3 = pts[i]
		var B: Vector3 = pts[(i + 1) % k]
		var d2 := Vector2(B.x - A.x, B.z - A.z)
		var seg := d2.length()
		nrms.append(Vector3(d2.y, 0.0, -d2.x) / seg if seg > 0.0 else Vector3.ZERO)
	var inner: Array = []
	for i in k:
		var n0: Vector3 = nrms[(i - 1 + k) % k]
		var n1: Vector3 = nrms[i]
		var m := -(n0 + n1)
		if m.length() < 1e-6:
			m = -n1
		m = m.normalized()
		var c := maxf(m.dot(-n1), 1.0 / 3.0)
		var P: Vector3 = pts[i]
		inner.append(Vector3(P.x, y1, P.z) + m * (PARAPET_T / c))
	# the wall continued: the walls show the tint x their atlas cell, so the band takes the cell's plain top strip and the
	# tint (a band in the tint alone read as a pale rim on every roof, lighter or darkened: close-out renders, w10); the
	# cap is the same wall colour darkened, a coping line
	var band := tint
	var cap := tint.darkened(0.3)
	var u0 := (col + 0.1) / 5.0
	var u1 := (col + 0.9) / 5.0
	var v_top := (row + float(PLAIN_V[0])) / 2.0
	var v_foot := (row + float(PLAIN_V[1])) / 2.0
	var uv_cap := Vector2((u0 + u1) * 0.5, (v_top + v_foot) * 0.5)
	for i in k:
		var nrm: Vector3 = nrms[i]
		if nrm == Vector3.ZERO:
			continue
		var A: Vector3 = pts[i]
		var B: Vector3 = pts[(i + 1) % k]
		var a0 := Vector3(A.x, top, A.z)
		var b0 := Vector3(B.x, top, B.z)
		var a1 := Vector3(A.x, y1, A.z)
		var b1 := Vector3(B.x, y1, B.z)
		for v in [a0, b0, b1, a0, b1, a1]:
			pv.append(v)
			pn.append(nrm)
			pc.append(band)
		for uv in [Vector2(u0, v_foot), Vector2(u1, v_foot), Vector2(u1, v_top), Vector2(u0, v_foot), Vector2(u1, v_top),
				Vector2(u0, v_top)]:
			pu.append(uv)
		var qa: Vector3 = inner[i]
		var qb: Vector3 = inner[(i + 1) % k]
		for tri in [[a1, b1, qb], [a1, qb, qa]]:
			var t0: Vector3 = tri[0]
			var t1: Vector3 = tri[1]
			var t2: Vector3 = tri[2]
			if (t2 - t0).cross(t1 - t0).y < 0.0:            # Godot's front: clockwise seen from above
				var tt := t1
				t1 = t2
				t2 = tt
			pv.append(t0)
			pv.append(t1)
			pv.append(t2)
			for j in 3:
				pn.append(Vector3.UP)
				pc.append(cap)
				pu.append(uv_cap)


func _door(dv: PackedVector3Array, dn: PackedVector3Array, dc: PackedColorArray, c0: Vector3, tang: Vector3,
		nrm: Vector3, h: float) -> void:
	# a door panel with a frame, facing nrm (Godot's front: clockwise seen from the front)
	var parts := [[DOOR_W + 0.08, h + 0.06, Color(0.86, 0.82, 0.74), 0.0], [DOOR_W, h, Color(0.30, 0.18, 0.10), 0.004]]
	for p in parts:
		var w: float = p[0]
		var hh: float = p[1]
		var o: Vector3 = c0 + nrm * float(p[3])
		var a := o - tang * w * 0.5
		var b := o + tang * w * 0.5
		var up := Vector3(0, hh, 0)
		for v in [a, b, b + up, a, b + up, a + up]:           # as Sigma's wall quad A->B: front faces nrm
			dv.append(v)
			dn.append(nrm)
			dc.append(p[2])


func _apron(av: PackedVector3Array, an: PackedVector3Array, ac: PackedColorArray, c0: Vector3, tang: Vector3,
		nrm: Vector3) -> void:
	# V9.10.3: a paved apron in front of the door, from the door's foot out APRON_D, APRON_W along the wall, on the
	# plate (the door's foot c0 is at the building's base, which can lie under the plate's 0.02), facing up
	var y := maxf(c0.y, PLATE_Y) + APRON_LIFT
	var o := Vector3(c0.x, y, c0.z)
	var a := o - tang * APRON_W * 0.5
	var b := o + tang * APRON_W * 0.5
	var c := b + nrm * APRON_D
	var d := a + nrm * APRON_D
	for tri in [[a, b, c], [a, c, d]]:
		var t0: Vector3 = tri[0]
		var t1: Vector3 = tri[1]
		var t2: Vector3 = tri[2]
		if (t2 - t0).cross(t1 - t0).y < 0.0:            # Godot's front: clockwise seen from above (as the parapet cap)
			var tt := t1
			t1 = t2
			t2 = tt
		for v in [t0, t1, t2]:
			av.append(v)
			an.append(Vector3.UP)
			ac.append(APRON_COLOUR)


func _phase(n, p: String) -> void:
	# V9.10.2: names the step for the slicer's longest-slice report
	if n.slicer != null:
		n.slicer.phase = p
