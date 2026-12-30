extends "res://scripts/main.gd"
# One round-5 scan tile as its own node, for the V9.10 streaming swap.
# Extends Sigma's round-5 main.gd unchanged, so the tile is built by Sigma's own scan_tile() and helpers; this
# _ready replaces main.gd's (no street, plaza, cameras or renders): it builds only this tile, around the node's own
# origin, at round 5's 0.25 hybrid scale. The streamer places the node at the tile's island anchor and scales it.
#
# V9.10.1 (Steven 12-16, "Base plates: trim them to the buildings"): when the anchors give the tile a plate
# (boriken_anchors.py --plate trim, plate_trim.py), trim_to_plate() runs after scan_tile(): round 5's NAIP ground quad
# and its water/grass slab are replaced by the plate (marching squares on the anchors' f grid, the same polygons as
# plate_trim.py: NAIP photo inside the quad with the quad's own UVs, grass past it, and a skirt down its edge), and
# the roads, trees, cars and lamps that do not lie wholly on the plate are dropped (whole road segments and objects,
# never cut). Sigma's buildings are not touched (every building vertex is on the plate: the stream test checks it).
# Without a plate the tile is round 5's, as V9.10 showed it.
#
# V9.10.1 sliced build (Steven 12-16, "spread tile building over several frames"): when the streamer gives the node a
# Slicer with a budget, _ready builds nothing and the streamer awaits build(): the tile's textures are loaded on loader
# threads first (preload_textures(): Sigma's load() calls then find them cached; decoding them was most of the hitch
# left after slicing), then scan_tile_sliced() (Sigma's round-5 scan_tile() text with whole "if _over(): await
# slicer.next()" lines added and nothing else changed; the streamer checks that at setup and uses Sigma's own
# scan_tile() in one slice if the two ever differ), then trim_to_plate(), which also yields. A yield ends the frame's slice once the budget of work has run; nothing the build reads changes
# between frames, so the meshes are the ones the one-call build makes (world.gd --slice-check compares them).
# Without a Slicer (or budget 0) the tile is built in one call in _ready, as V9.10 did.
# Data: (c) OpenStreetMap contributors (ODbL); USGS NAIP (public domain).

const GRASS_REPEAT := 25.0          # local units per grass texture repeat on the plate past the NAIP quad
const PLATE_Y := 0.02               # round 5's ground quad height
const PLATE_SURFACE_VERTS := 24576  # V9.10.2: the plate mesh in surfaces of at most this many vertices, one per slice
const TEST_STEP := 256               # V9.10.2: plate tests between slice checks (a test on the plate's edge walks the cell)
# the merged street-life meshes scan_tile() adds, after its ground quad, slab and label: [name, vertices per item]
const STREET := [["walls", 0], ["roofs", 0], ["roads", 6], ["trees", 60], ["cars", 30], ["lamps", 6]]
# the round-5 scan_tile() that scan_tile_sliced() copies: SHA-256 of its text in Sigma's main.gd, from "func scan_tile("
# up to the next "func" line (main.gd f6678250667bfebc9aad9aadb96f6119f8dc6264f8cc25372e2deb1ec81ebc99, round 5)
const SCAN_TILE_SHA256 := "a098c7c9ae68b0c139cbfb33067aa0475557cd17da35621e5ba34229bd8fe0f9"
const SLICE_LINE := "if _over(): await slicer.next()"

var tile_name := ""
var gw0 := 0.0
var gh0 := 0.0
var label_text := ""
var build_ms := -1
var plate: Dictionary = {}           # anchors.tiles[tile].plate; empty: round 5's ground quad and slab, as V9.10
var trim: Dictionary = {}            # what trim_to_plate() did; trim.error when it refused (the tile is left as built)
var trim_dropped: Dictionary = {}    # V9.10.2 water clip: kind -> the item indices (round 5's build order) the trim dropped
var slicer = null                    # a Slicer from the streamer; null or budget 0: built in one call in _ready (V9.10)
var sliced_copy := true              # false: Sigma's scan_tile() runs in one slice (the streamer found the copy stale)
var held: Array = []                 # textures loaded off the main thread before a sliced build (kept while the node lives)
var preload_ms := -1                 # work for that, on the main thread
var exterior := "sigma"              # V9.10.2: "v2" runs exterior_v2.gd after the trim (outward walls, unwrapped facades,
                                     # doors, signs, collision); "sigma": round 5's exterior as built (rollback)
var ext: Dictionary = {}             # what the exterior pass did (ext.error when it refused: the tile is left as built)
var doors: Array = []                # exterior v2's doors: {building, name, at (local, door foot), out, along, h}
var mesh_arrays := {}                # V9.10.2: round 5's six merged meshes (STREET order) read back once, one per slice
var plate_flat: Array = []           # V9.10.2: the plate's walkable triangles (NAIP and past-the-quad), for collision

var _xs := PackedFloat64Array()      # the plate grid in scan units, computed as plate_trim.grid_axes() does
var _zs := PackedFloat64Array()
var _f := PackedFloat64Array()
var _nx := 0
var _nz := 0
var _cx := 0.0
var _cz := 0.0


class Slicer extends RefCounted:
	# Spreads work over frames. over(): budget_us of work has run in this frame's slice; next() ends the slice and
	# resumes on the next frame. Budget 0: never over, so the work runs in one call (V9.10).
	var budget_us := 0
	var t0 := 0                      # usec: when the current slice started
	var resumed := false             # the current slice runs from the frame signal, not inside the caller's _process
	var slices: Array = []           # [process frame, usec of work, resumed, phase at its start, phase at its end]
	var phase := ""                  # V9.10.2: what the build is doing (set by the build's own steps, not Sigma's)
	var phase0 := ""

	func _init(us: int = 0) -> void:
		budget_us = us
		t0 = Time.get_ticks_usec()

	func over() -> bool:
		return budget_us > 0 and Time.get_ticks_usec() - t0 >= budget_us

	func next() -> void:
		slices.append([Engine.get_process_frames(), Time.get_ticks_usec() - t0, resumed, phase0, phase])
		phase0 = phase
		await (Engine.get_main_loop() as SceneTree).process_frame
		resumed = true
		t0 = Time.get_ticks_usec()

	func finish() -> void:
		slices.append([Engine.get_process_frames(), Time.get_ticks_usec() - t0, resumed, phase0, phase])
		phase0 = phase
		t0 = Time.get_ticks_usec()

	func work_us() -> int:
		var w := Time.get_ticks_usec() - t0
		for s in slices:
			w += int(s[1])
		return w


func _ready() -> void:
	if slicer != null and slicer.budget_us > 0:
		return                        # sliced: the streamer awaits build()
	var t0 := Time.get_ticks_msec()
	scan_tile(tile_name, 0.0, 0.0, gw0, gh0, label_text)
	build_ms = Time.get_ticks_msec() - t0
	if not plate.is_empty():
		var t1 := Time.get_ticks_msec()
		trim_to_plate()                # no slicer: runs to the end in this call
		trim["ms"] = Time.get_ticks_msec() - t1
	if exterior in ["v2", "v3"]:
		var t2 := Time.get_ticks_msec()
		exterior_pass()                # no slicer: runs to the end in this call
		ext["ms"] = Time.get_ticks_msec() - t2


func tile_textures() -> PackedStringArray:
	# the textures round 5's scan_tile() (and the trim's grass) load for this tile
	var out := PackedStringArray(["res://textures/naip_" + tile_name + ".png"])
	if tile_name in ["vsj", "santurce"]:
		out.append_array(["res://textures/water.png", "res://textures/water_normal.png"])
	if not tile_name in ["vsj", "santurce"] or not plate.is_empty():
		out.append_array(["res://textures/grass.png", "res://textures/grass_normal.png"])
	out.append_array(["res://textures/facade_atlas.png", "res://textures/facade_atlas_normal.png", "res://textures/roof_tile.png"])
	return out


func preload_textures() -> void:
	# loads the tile's textures on loader threads, a frame at a time, and holds them, so the load() calls in Sigma's
	# code find them cached instead of decoding them on the main thread; a texture that fails is left to Sigma's load()
	var w0: int = slicer.work_us()
	var pending: Array = []
	for p in tile_textures():
		if ResourceLoader.has_cached(p):
			held.append(load(p))
		elif ResourceLoader.load_threaded_request(p) == OK:
			pending.append(p)
	while not pending.is_empty():
		for p in pending.duplicate():
			var st := ResourceLoader.load_threaded_get_status(p)
			if st == ResourceLoader.THREAD_LOAD_LOADED:
				held.append(ResourceLoader.load_threaded_get(p))
				pending.erase(p)
			elif st != ResourceLoader.THREAD_LOAD_IN_PROGRESS:
				pending.erase(p)
		if not pending.is_empty():
			await slicer.next()
	preload_ms = int(round((slicer.work_us() - w0) / 1000.0))


func build() -> void:
	# the sliced build (a coroutine: the streamer awaits it); build_ms and trim.ms are work, not wall time
	slicer.phase = "preload"
	await preload_textures()
	await slicer.next()                # V9.10.2: Sigma's scan_tile() parses the scan file in one call: a slice of its own
	var w0: int = slicer.work_us()
	slicer.phase = "scan_tile"
	if sliced_copy:
		await scan_tile_sliced(tile_name, 0.0, 0.0, gw0, gh0, label_text)
	else:
		scan_tile(tile_name, 0.0, 0.0, gw0, gh0, label_text)
	var w1: int = slicer.work_us()
	build_ms = int(round((w1 - w0) / 1000.0))
	if not plate.is_empty():
		if _over(): await slicer.next()
		var w2: int = slicer.work_us()
		slicer.phase = "trim"
		await trim_to_plate()
		trim["ms"] = int(round((slicer.work_us() - w2) / 1000.0))
	if exterior in ["v2", "v3"]:
		if _over(): await slicer.next()
		var w3: int = slicer.work_us()
		slicer.phase = "exterior"
		await exterior_pass()
		ext["ms"] = int(round((slicer.work_us() - w3) / 1000.0))


func exterior_pass() -> void:
	# V9.10.2: exterior_v2.gd over the built (and trimmed) tile; V9.14: the island's baked city (isla/casas.gd) where the
	# tile has one and "v3" is asked for
	var script := "res://scripts/exterior_v2.gd"
	if exterior == "v3" and FileAccess.file_exists("res://isla/ter/isla_casas_" + tile_name + ".json"):
		script = "res://isla/casas.gd"
	var e = load(script).new()
	await e.run(self)
	ext = e.report


func built_counts() -> Array:
	# [buildings, roads] as scan_tile() counted them while building
	return tile_counts.get(tile_name, [-1, -1])


# ---- Sigma's round-5 scan_tile(), sliced: the text below is Sigma's but for the function's name and the yield lines ----

func scan_tile_sliced(tile:String,OX:float,OZ:float,gw0:float,gh0:float,label:String) -> void:
	# Real scan tile: OSM footprints/heights (ODbL) + USGS NAIP ground
	# (public domain). Round 5: TILE_SCALE 2.5x round-4 (0.25 hybrid scale,
	# vertical x2.2 retained), per-city palettes, trees/cars/lamps/AO skirts.
	var S:=TILE_SCALE; var gw:=gw0*S; var gh:=gh0*S
	var data=JSON.parse_string(FileAccess.get_file_as_string("res://data/"+tile+"_scan.json"))
	if _over(): await slicer.next()
	var gmat=tex_mat("res://textures/naip_"+tile+".png",Vector3.ONE,0.95)
	var ground=quad(Vector3(OX,0.02,OZ),Vector2(gw,gh),gmat,Vector3(-PI/2,0,0))
	if tile in ["vsj","santurce"]:
		box(Vector3(OX,-0.35,OZ),Vector3(gw+62*S,0.1,gh+58*S),tex_mat("res://textures/water.png",Vector3(18,16,1),0.14,"res://textures/water_normal.png"))
	else:
		box(Vector3(OX,-0.35,OZ),Vector3(gw+62*S,0.1,gh+58*S),tex_mat("res://textures/grass.png",Vector3(20,18,1),0.96,"res://textures/grass_normal.png"))
	var lbl:=Label3D.new(); lbl.text=label; lbl.font_size=96; lbl.pixel_size=0.055*S
	lbl.position=Vector3(OX,20*S,OZ+gh*0.58); lbl.modulate=Color(1,0.95,0.85)
	lbl.outline_size=12; lbl.outline_modulate=Color(0.12,0.10,0.08); lbl.billboard=BaseMaterial3D.BILLBOARD_ENABLED
	add_child(lbl)
	if _over(): await slicer.next()
	var tb=0; var tr=0
	var epqs=data.get("epqs",null)
	var palettes={
		"vsj":[Color(1.0,0.97,0.92),Color(0.94,1.0,0.97),Color(1.0,0.94,0.95),Color(1.0,0.99,0.90),Color(0.94,0.96,1.0),Color(1.0,0.96,0.92)],
		"santurce":[Color(1.0,0.90,0.82),Color(0.88,0.98,1.0),Color(1.0,0.88,0.94),Color(0.94,1.0,0.88),Color(1.0,0.96,0.84),Color(0.92,0.90,1.0)],
		"ponce":[Color(1.0,0.96,0.90),Color(0.98,0.92,0.86),Color(1.0,0.98,0.94),Color(0.96,0.90,0.84),Color(1.0,0.94,0.92)],
		"mayaguez":[Color(0.97,0.95,0.90),Color(0.93,0.97,0.94),Color(0.98,0.94,0.90),Color(0.94,0.95,0.99),Color(0.99,0.97,0.92)]}
	var pastel:Array=palettes.get(tile,palettes["vsj"])
	var rng3:=RandomNumberGenerator.new(); rng3.seed=777+tile.hash()%1000
	var bboxes:Array=[]
	var st:=SurfaceTool.new(); st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_roof:=SurfaceTool.new(); st_roof.begin(Mesh.PRIMITIVE_TRIANGLES)
	var bidx=0
	for b in data["buildings"]:
		if _over(): await slicer.next()
		bidx+=1
		var poly:Array=b["poly"]; var h=float(b["h"])*0.22*S
		var tint=pastel[rng3.randi()%pastel.size()]
		if b.get("name","")!="": tint=Color(1.0,0.96,0.88)
		# base elevation from EPQS grid (scaled)
		var base=0.0
		if epqs!=null:
			var cx=0.0; var cz=0.0
			for pt in poly: cx+=float(pt[0]); cz+=float(pt[1])
			cx/=poly.size(); cz/=poly.size()
			var fx=clampf((cx/148.1+0.5)*16.0,0,16); var fy=clampf((cz/132.7+0.5)*12.0,0,12)
			var ix=int(fx); var iy=int(fy)
			base=float(epqs["values"][iy*17+ix])*0.045*S
		var per=0.0
		for i in range(poly.size()):
			var a=poly[i]; var c=poly[(i+1)%poly.size()]
			var ax=OX+float(a[0])*S; var az=OZ+float(a[1])*S; var bx=OX+float(c[0])*S; var bz=OZ+float(c[1])*S
			var seg=Vector2(bx-ax,bz-az).length()
			var n=Vector3(bz-az,0,-(bx-ax)).normalized()
			var u0=per/(2.4*S); var u1=(per+seg)/(2.4*S); per+=seg
			var v0=base/(2.4*S); var v1=(base+h)/(2.4*S)
			var cell=bidx%10; var col=float(cell%5); var row=float(cell/5)
			var au0=(col+0.016+0.968*fposmod(u0,1.0))/5.0; var au1=(col+0.016+0.968*fposmod(u1,1.0))/5.0
			if au1<au0: au1=au0+0.002
			var av0=(row+0.016+0.968*(1.0-fposmod(v0,1.0)))/2.0; var av1=(row+0.016+0.968*(1.0-fposmod(v1,1.0)))/2.0
			var quad_pts=[[Vector3(ax,base,az),Vector2(au0,av0)],[Vector3(bx,base,bz),Vector2(au1,av0)],[Vector3(bx,base+h,bz),Vector2(au1,av1)],[Vector3(ax,base,az),Vector2(au0,av0)],[Vector3(bx,base+h,bz),Vector2(au1,av1)],[Vector3(ax,base+h,az),Vector2(au0,av1)]]
			for qp in quad_pts:
				st.set_normal(n); st.set_color(tint); st.set_uv(qp[1]); st.add_vertex(qp[0])
		# roof: triangulate footprint
		var p2:=PackedVector2Array()
		for pt in poly: p2.append(Vector2(OX+float(pt[0])*S,OZ+float(pt[1])*S))
		var tris=Geometry2D.triangulate_polygon(p2)
		var roof_c=Color(1.0,0.88,0.82) if rng3.randf()<0.35 else (Color(0.62,0.60,0.58) if rng3.randf()<0.6 else Color(0.85,0.80,0.74))
		for ti in tris:
			st_roof.set_normal(Vector3.UP); st_roof.set_color(roof_c)
			st_roof.set_uv(Vector2(p2[ti].x/(1.4*S),p2[ti].y/(1.4*S)))
			st_roof.add_vertex(Vector3(p2[ti].x,base+h,p2[ti].y))
		var bb:=Rect2(p2[0],Vector2.ZERO)
		for pp in p2: bb=bb.expand(pp)
		bboxes.append(bb.grow(1.2*S))
		counts.scan_buildings+=1; tb+=1
	if _over(): await slicer.next()
	var wall_mat:=StandardMaterial3D.new()
	wall_mat.albedo_texture=load("res://textures/facade_atlas.png")
	wall_mat.normal_enabled=true; wall_mat.normal_texture=load("res://textures/facade_atlas_normal.png"); wall_mat.normal_scale=0.6
	wall_mat.vertex_color_use_as_albedo=true; wall_mat.roughness=0.85
	wall_mat.texture_filter=BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	var walls:=MeshInstance3D.new(); walls.mesh=st.commit(); walls.material_override=wall_mat; add_child(walls)
	if _over(): await slicer.next()
	var roof_mat:=StandardMaterial3D.new(); roof_mat.albedo_texture=load("res://textures/roof_tile.png"); roof_mat.vertex_color_use_as_albedo=true; roof_mat.roughness=0.92; roof_mat.texture_filter=BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	var roofs:=MeshInstance3D.new(); roofs.mesh=st_roof.commit(); roofs.material_override=roof_mat; add_child(roofs)
	if _over(): await slicer.next()
	# roads ribbons
	var st_r:=SurfaceTool.new(); st_r.begin(Mesh.PRIMITIVE_TRIANGLES)
	var widths={"motorway":1.6,"trunk":1.4,"primary":1.2,"secondary":1.0,"tertiary":0.85,"residential":0.65,"service":0.45,"footway":0.3,"path":0.25,"steps":0.3,"pedestrian":0.6,"living_street":0.6,"unclassified":0.6}
	for r in data["roads"]:
		if _over(): await slicer.next()
		var pts:Array=r["pts"]; var w=float(widths.get(r["kind"],0.55))*S
		var rc=Color(0.36,0.40,0.52) if r["kind"] in ["residential","living_street","pedestrian"] else Color(0.22,0.22,0.24)
		for i in range(pts.size()-1):
			var a=Vector2(OX+float(pts[i][0])*S,OZ+float(pts[i][1])*S); var c=Vector2(OX+float(pts[i+1][0])*S,OZ+float(pts[i+1][1])*S)
			var dir=(c-a).normalized(); var perp=Vector2(-dir.y,dir.x)*w*0.5
			var corners=[a-perp,a+perp,c+perp,a-perp,c+perp,c-perp]
			for cp in corners:
				st_r.set_normal(Vector3.UP); st_r.set_color(rc); st_r.set_uv(cp/(3.0*S))
				st_r.add_vertex(Vector3(cp.x,0.09*S,cp.y))
		counts.scan_roads+=1; tr+=1
	var road_mat:=StandardMaterial3D.new(); road_mat.vertex_color_use_as_albedo=true; road_mat.roughness=0.94
	var roads_mi:=MeshInstance3D.new(); roads_mi.mesh=st_r.commit(); roads_mi.material_override=road_mat; add_child(roads_mi)
	if _over(): await slicer.next()
	# --- scan street life: merged trees (flamboyan/palm-green), parked cars, lamps ---
	var st_t:=SurfaceTool.new(); st_t.begin(Mesh.PRIMITIVE_TRIANGLES)
	var road_pts:Array=[]
	for r3 in data["roads"]:
		for pt3 in r3["pts"]: road_pts.append(Vector2(OX+float(pt3[0])*S,OZ+float(pt3[1])*S))
	var placed_trees:=0; var tries:=0
	while placed_trees<240 and tries<4000:
		if _over(): await slicer.next()
		tries+=1
		var tx=OX+rng3.randf_range(-gw*0.48,gw*0.48); var tz=OZ+rng3.randf_range(-gh*0.48,gh*0.48)
		var blocked:=false
		for bb2 in bboxes:
			if bb2.has_point(Vector2(tx,tz)): blocked=true; break
		if blocked: continue
		var near_land:=false
		for rp in road_pts:
			if rp.distance_squared_to(Vector2(tx,tz))<900.0: near_land=true; break
		if not near_land: continue
		var th=rng3.randf_range(1.7,2.7); var cr=rng3.randf_range(0.75,1.25)
		var canopy=Color(0.85,0.32,0.14) if rng3.randf()<0.16 else Color.from_hsv(rng3.randf_range(0.24,0.38),0.55,rng3.randf_range(0.32,0.52))
		# trunk (tapered quad prism, 4 sides) + octahedron canopy
		for k in range(4):
			var a0=float(k)*PI/2.0+0.4; var a1=float(k+1)*PI/2.0+0.4
			var b0=Vector3(tx+cos(a0)*0.07,0,tz+sin(a0)*0.07); var b1=Vector3(tx+cos(a1)*0.07,0,tz+sin(a1)*0.07)
			var t0v=Vector3(tx+cos(a0)*0.045,th*0.62,tz+sin(a0)*0.045); var t1v=Vector3(tx+cos(a1)*0.045,th*0.62,tz+sin(a1)*0.045)
			for v in [b0,b1,t1v,b0,t1v,t0v]:
				st_t.set_normal(Vector3(cos(a0),0,sin(a0))); st_t.set_color(Color(0.36,0.26,0.18)); st_t.set_uv(Vector2.ZERO); st_t.add_vertex(v)
		var cy=th*0.62+cr*0.55
		var ring:Array=[]
		for k in range(6):
			var aa=float(k)/6.0*TAU; ring.append(Vector3(tx+cos(aa)*cr,cy,tz+sin(aa)*cr))
		var topv=Vector3(tx,cy+cr*0.48,tz); var botv=Vector3(tx,cy-cr*0.38,tz)
		for k in range(6):
			var r0:Vector3=ring[k]; var r1:Vector3=ring[(k+1)%6]
			for v in [r0,r1,topv,r1,r0,botv]:
				st_t.set_normal((v-Vector3(tx,cy,tz)).normalized()); st_t.set_color(canopy); st_t.set_uv(Vector2.ZERO); st_t.add_vertex(v)
		placed_trees+=1; counts.scan_trees+=1
	var tree_mat:=StandardMaterial3D.new(); tree_mat.vertex_color_use_as_albedo=true; tree_mat.roughness=0.95
	var trees_mi:=MeshInstance3D.new(); trees_mi.mesh=st_t.commit(); trees_mi.material_override=tree_mat; add_child(trees_mi)
	if _over(): await slicer.next()
	# parked/driving cars + lamp heads sampled along real road polylines
	var st_c:=SurfaceTool.new(); st_c.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_l:=SurfaceTool.new(); st_l.begin(Mesh.PRIMITIVE_TRIANGLES)
	var car_cols=[Color(0.85,0.20,0.18),Color(0.15,0.35,0.75),Color(0.92,0.92,0.94),Color(0.12,0.12,0.14),Color(0.95,0.72,0.20),Color(0.20,0.65,0.55),Color(0.75,0.30,0.55)]
	var car_n:=0; var lamp_n:=0
	for r2 in data["roads"]:
		if _over(): await slicer.next()
		var pts2:Array=r2["pts"]
		for i in range(pts2.size()-1):
			var a2=Vector2(OX+float(pts2[i][0])*S,OZ+float(pts2[i][1])*S); var c2=Vector2(OX+float(pts2[i+1][0])*S,OZ+float(pts2[i+1][1])*S)
			var seglen=a2.distance_to(c2)
			if seglen<6.0*S: continue
			var dir2=(c2-a2)/seglen; var perp2=Vector2(-dir2.y,dir2.x)
			if car_n<190 and rng3.randf()<0.30:
				var mid=a2.lerp(c2,rng3.randf_range(0.25,0.75))+perp2*0.38
				var cc=car_cols[rng3.randi()%car_cols.size()]
				var hl=0.58; var hw=0.24; var hh=0.20
				var corners2=[mid-dir2*hl-perp2*hw,mid+dir2*hl-perp2*hw,mid+dir2*hl+perp2*hw,mid-dir2*hl+perp2*hw]
				for k in range(4):
					var q0:Vector2=corners2[k]; var q1:Vector2=corners2[(k+1)%4]
					for v in [Vector3(q0.x,0.06,q0.y),Vector3(q1.x,0.06,q1.y),Vector3(q1.x,hh,q1.y),Vector3(q0.x,0.06,q0.y),Vector3(q1.x,hh,q1.y),Vector3(q0.x,hh,q0.y)]:
						st_c.set_normal(Vector3.UP); st_c.set_color(cc); st_c.set_uv(Vector2.ZERO); st_c.add_vertex(v)
				for v in [Vector3(corners2[0].x,hh,corners2[0].y),Vector3(corners2[1].x,hh,corners2[1].y),Vector3(corners2[2].x,hh,corners2[2].y),Vector3(corners2[0].x,hh,corners2[0].y),Vector3(corners2[2].x,hh,corners2[2].y),Vector3(corners2[3].x,hh,corners2[3].y)]:
					st_c.set_normal(Vector3.UP); st_c.set_color(cc.lightened(0.18)); st_c.set_uv(Vector2.ZERO); st_c.add_vertex(v)
				car_n+=1; counts.scan_cars+=1
			if lamp_n<160 and rng3.randf()<0.22:
				var lp=a2+perp2*0.55; var lh=1.55
				for v in [Vector3(lp.x-0.03,0,lp.y),Vector3(lp.x+0.03,0,lp.y),Vector3(lp.x+0.03,lh,lp.y),Vector3(lp.x-0.03,0,lp.y),Vector3(lp.x+0.03,lh,lp.y),Vector3(lp.x-0.03,lh,lp.y)]:
					st_l.set_normal(Vector3.FORWARD); st_l.set_color(Color(1.0,0.78,0.45)); st_l.set_uv(Vector2.ZERO); st_l.add_vertex(v)
				lamp_n+=1; counts.scan_lamps+=1
	var car_mat:=StandardMaterial3D.new(); car_mat.vertex_color_use_as_albedo=true; car_mat.metallic=0.35; car_mat.roughness=0.35; car_mat.clearcoat_enabled=true; car_mat.clearcoat=0.7
	var cars_mi:=MeshInstance3D.new(); cars_mi.mesh=st_c.commit(); cars_mi.material_override=car_mat; add_child(cars_mi)
	if _over(): await slicer.next()
	var lamp_mat:=StandardMaterial3D.new(); lamp_mat.vertex_color_use_as_albedo=true; lamp_mat.emission_enabled=true; lamp_mat.emission=Color(1,0.72,0.42); lamp_mat.emission_energy_multiplier=0.7; lamp_mat.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
	var lamps_mi:=MeshInstance3D.new(); lamps_mi.mesh=st_l.commit(); lamps_mi.material_override=lamp_mat; add_child(lamps_mi)
	tile_counts[tile]=[tb,tr]

func _over() -> bool:
	# (this func also ends scan_tile_sliced()'s text, as main.gd's next func ends scan_tile()'s: the copy check reads up to it)
	return slicer != null and slicer.over()


# ---- the plate grid (plate_trim.py) ----

func load_plate_grid() -> void:
	var g: Array = plate.ground
	var n: Array = plate.n
	var m: Array = plate.m
	_nx = int(plate.nx)
	_nz = int(plate.nz)
	var cxs := float(g[0]) / float(n[0])
	var czs := float(g[1]) / float(n[1])
	_xs.resize(_nx)
	_zs.resize(_nz)
	for i in _nx:
		_xs[i] = -float(g[0]) / 2.0 + float(i - int(m[0])) * cxs
	for j in _nz:
		_zs[j] = -float(g[1]) / 2.0 + float(j - int(m[1])) * czs
	_cx = _xs[1] - _xs[0]
	_cz = _zs[1] - _zs[0]
	# V9.10.2: a street-aware plate's grid can hold 175k samples; copied in parts so a sliced build can yield
	var src: Array = plate.f
	_f.resize(src.size())
	for k0 in range(0, src.size(), 16384):
		if _over(): await slicer.next()
		for k in range(k0, mini(k0 + 16384, src.size())):
			_f[k] = src[k]


func naip_cell(i: int, j: int) -> bool:
	var n: Array = plate.n
	var m: Array = plate.m
	return i >= int(m[0]) and i < int(m[0]) + int(n[0]) and j >= int(m[1]) and j < int(m[1]) + int(n[1])


func cell_poly(i: int, j: int, px: Array, pz: Array, seg: Array) -> void:
	# plate_trim.cell_polygon(): corners c0 (i, j), c1 (i+1, j), c2 (i+1, j+1), c3 (i, j+1); inside when f >= 0. Fills
	# px/pz with the polygon (walk order) and seg with its boundary edges as [ax, az, bx, bz] (walk order: the plate
	# is on the edge's left in x-right, z-up axes, so (bz - az, ax - bx) points out of it).
	var cx := [_xs[i], _xs[i + 1], _xs[i + 1], _xs[i]]
	var cz := [_zs[j], _zs[j], _zs[j + 1], _zs[j + 1]]
	var fv := [_f[j * _nx + i], _f[j * _nx + i + 1], _f[(j + 1) * _nx + i + 1], _f[(j + 1) * _nx + i]]
	var crossing: Array[bool] = []
	for k in 4:
		var b := (k + 1) % 4
		var ina: bool = fv[k] >= 0.0
		if ina:
			px.append(cx[k])
			pz.append(cz[k])
			crossing.append(false)
		if ina != (fv[b] >= 0.0):
			var t: float = fv[k] / (fv[k] - fv[b])
			px.append(cx[k] + t * (cx[b] - cx[k]))
			pz.append(cz[k] + t * (cz[b] - cz[k]))
			crossing.append(true)
	var np := px.size()
	for k in np:
		if crossing[k] and crossing[(k + 1) % np]:
			seg.append([px[k], pz[k], px[(k + 1) % np], pz[(k + 1) % np]])


func plate_inside(x: float, z: float) -> bool:
	# scan units; exact against the cell's polygon (plate_trim.Plate.inside)
	var i := int(floor((x - _xs[0]) / _cx))
	var j := int(floor((z - _zs[0]) / _cz))
	if i < 0 or j < 0 or i >= _nx - 1 or j >= _nz - 1:
		return false
	var a := _f[j * _nx + i] >= 0.0
	var b := _f[j * _nx + i + 1] >= 0.0
	var c := _f[(j + 1) * _nx + i + 1] >= 0.0
	var d := _f[(j + 1) * _nx + i] >= 0.0
	if a and b and c and d:
		return true
	if not (a or b or c or d):
		return false
	var px: Array = []
	var pz: Array = []
	cell_poly(i, j, px, pz, [])
	if px.size() < 3:
		return false
	var sgn := 0
	for k in px.size():
		var x0: float = px[k]
		var z0: float = pz[k]
		var x1: float = px[(k + 1) % px.size()]
		var z1: float = pz[(k + 1) % px.size()]
		var cr := (x1 - x0) * (z - z0) - (z1 - z0) * (x - x0)
		if absf(cr) < 1e-12:
			continue
		var s := 1 if cr > 0.0 else -1
		if sgn == 0:
			sgn = s
		elif s != sgn:
			return false
	return true


# ---- the trim ----

func _refuse(why: String) -> void:
	trim["error"] = why
	push_warning("tile %s not trimmed: %s" % [tile_name, why])


func trim_to_plate() -> void:
	var S := TILE_SCALE
	var gw := gw0 * S
	var gh := gh0 * S
	var kids := get_children()
	# scan_tile() adds: ground quad, slab, label, then walls, roofs, roads, trees, cars, lamps (round 5, 12-16)
	if kids.size() != 9 or not (kids[0] is MeshInstance3D and kids[0].mesh is QuadMesh) \
			or not (kids[1] is MeshInstance3D and kids[1].mesh is BoxMesh) or not (kids[2] is Label3D):
		_refuse("children are not round 5's quad, slab, label + 6 meshes (%d children)" % kids.size())
		return
	var q: QuadMesh = kids[0].mesh
	var slab: BoxMesh = kids[1].mesh
	if not q.size.is_equal_approx(Vector2(gw, gh)) or not slab.size.is_equal_approx(Vector3(gw + 62 * S, 0.1, gh + 58 * S)):
		_refuse("ground quad %s / slab %s are not round 5's sizes" % [str(q.size), str(slab.size)])
		return
	for k in STREET.size():
		var mi = kids[3 + k]
		if not (mi is MeshInstance3D and mi.mesh is ArrayMesh) or mi.mesh.get_surface_count() > 1:
			_refuse("child %d is not one merged mesh (%s)" % [3 + k, STREET[k][0]])
			return
		if mi.mesh.get_surface_count() == 1:
			# V9.10.2: a read-back from the renderer per slice, kept for the steps below and the exterior pass
			if slicer != null:
				slicer.phase = "trim_read"
			if _over(): await slicer.next()
			var arr: Array = mi.mesh.surface_get_arrays(0)
			mesh_arrays[k] = arr
			var indexed: bool = arr[Mesh.ARRAY_INDEX] != null and arr[Mesh.ARRAY_INDEX].size() > 0
			if indexed or (int(STREET[k][1]) > 0 and arr[Mesh.ARRAY_VERTEX].size() % int(STREET[k][1]) != 0):
				_refuse("%s mesh is indexed or not whole items" % STREET[k][0])
				return
	if float(plate.ground[0]) != gw0 or float(plate.ground[1]) != gh0:
		_refuse("plate ground %s is not this tile's %s" % [str(plate.ground), str([gw0, gh0])])
		return
	if slicer != null:
		slicer.phase = "trim_plate"
	await load_plate_grid()
	var naip_mat: Material = q.material
	var out_mat := tex_mat("res://textures/grass.png", Vector3.ONE, 0.96, "res://textures/grass_normal.png")
	var skirt_mat := col_mat(Color(0.30, 0.26, 0.21), 0.95)
	var sk := float(plate.skirt_bottom_local)
	# plate surfaces: 0 NAIP (inside the quad), 1 past the quad, 2 skirt
	var pv := [PackedVector3Array(), PackedVector3Array(), PackedVector3Array()]
	var pn := [PackedVector3Array(), PackedVector3Array(), PackedVector3Array()]
	var pu := [PackedVector2Array(), PackedVector2Array(), PackedVector2Array()]
	var fan := 0
	var cells := 0
	var area := 0.0
	var length := 0.0
	for j in _nz - 1:
		if _over(): await slicer.next()
		for i in _nx - 1:
			if (i & 127) == 127 and _over(): await slicer.next()
			if _f[j * _nx + i] < 0.0 and _f[j * _nx + i + 1] < 0.0 and _f[(j + 1) * _nx + i + 1] < 0.0 and _f[(j + 1) * _nx + i] < 0.0:
				continue
			var px: Array = []
			var pz: Array = []
			var seg: Array = []
			if _f[j * _nx + i] >= 0.0 and _f[j * _nx + i + 1] >= 0.0 and _f[(j + 1) * _nx + i + 1] >= 0.0 and _f[(j + 1) * _nx + i] >= 0.0:
				px = [_xs[i], _xs[i + 1], _xs[i + 1], _xs[i]]      # a whole cell: cell_poly() would walk the same square
				pz = [_zs[j], _zs[j], _zs[j + 1], _zs[j + 1]]
			else:
				cell_poly(i, j, px, pz, seg)
			cells += 1
			var s := 0 if naip_cell(i, j) else 1
			var a2 := 0.0
			for k in px.size():
				a2 += float(px[k]) * float(pz[(k + 1) % px.size()]) - float(px[(k + 1) % px.size()]) * float(pz[k])
			area += absf(a2) / 2.0
			for k in range(1, px.size() - 1):
				fan += 1
				for v in [0, k, k + 1]:          # walk order: clockwise seen from above, Godot's front face
					var x: float = float(px[v]) * S
					var z: float = float(pz[v]) * S
					pv[s].append(Vector3(x, PLATE_Y, z))
					pn[s].append(Vector3.UP)
					if s == 0:
						pu[s].append(Vector2((x + gw / 2.0) / gw, (z + gh / 2.0) / gh))
					else:
						pu[s].append(Vector2(x / GRASS_REPEAT, z / GRASS_REPEAT))
			for e in seg:
				var dx: float = float(e[2]) - float(e[0])
				var dz: float = float(e[3]) - float(e[1])
				length += sqrt(dx * dx + dz * dz)
				var ax: float = float(e[0]) * S
				var az: float = float(e[1]) * S
				var bx: float = float(e[2]) * S
				var bz: float = float(e[3]) * S
				var nrm := Vector3(bz - az, 0.0, ax - bx).normalized()
				var at := Vector3(ax, PLATE_Y, az)
				var bt := Vector3(bx, PLATE_Y, bz)
				var ab := Vector3(ax, sk, az)
				var bb := Vector3(bx, sk, bz)
				for v in [at, bb, bt, at, ab, bb]:    # clockwise seen from outside the plate
					pv[2].append(v)
					pn[2].append(nrm)
					pu[2].append(Vector2(0, 0))
	if _over(): await slicer.next()
	var mesh := ArrayMesh.new()
	var mats := [naip_mat, out_mat, skirt_mat]
	var surf := 0
	for s in 3:
		for s0 in range(0, pv[s].size(), PLATE_SURFACE_VERTS):
			if _over(): await slicer.next()       # V9.10.2: surfaces of at most PLATE_SURFACE_VERTS, one per slice
			var s1 := mini(s0 + PLATE_SURFACE_VERTS, pv[s].size())
			var arr := []
			arr.resize(Mesh.ARRAY_MAX)
			arr[Mesh.ARRAY_VERTEX] = pv[s].slice(s0, s1)
			arr[Mesh.ARRAY_NORMAL] = pn[s].slice(s0, s1)
			arr[Mesh.ARRAY_TEX_UV] = pu[s].slice(s0, s1)
			mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			mesh.surface_set_material(surf, mats[s])
			surf += 1
	plate_flat = [pv[0], pv[1]]
	var pm := MeshInstance3D.new()
	pm.name = "plate"
	pm.mesh = mesh
	kids[0].queue_free()
	kids[1].queue_free()
	remove_child(kids[0])
	remove_child(kids[1])
	add_child(pm)
	move_child(pm, 0)
	trim["plate_triangles_fan"] = fan
	trim["plate_cells"] = cells
	trim["plate_area_scan"] = area
	trim["plate_boundary_scan"] = length
	trim["skirt_triangles"] = pv[2].size() / 3
	trim["naip_triangles"] = pv[0].size() / 3
	trim["past_quad_triangles"] = pv[1].size() / 3
	# Sigma's buildings must stand wholly on the plate
	if slicer != null:
		slicer.phase = "trim_buildings"
	var outside := 0
	for k in 2:
		if mesh_arrays.has(k):
			if _over(): await slicer.next()
			var bv: PackedVector3Array = mesh_arrays[k][Mesh.ARRAY_VERTEX]
			for i0 in range(0, bv.size(), TEST_STEP):
				if _over(): await slicer.next()
				for i in range(i0, mini(i0 + 512, bv.size())):
					if not plate_inside(bv[i].x / S, bv[i].z / S):
						outside += 1
	trim["building_vertices_outside"] = outside
	# street life: keep whole items that lie on the plate
	if slicer != null:
		slicer.phase = "trim_street"
	for k in range(2, STREET.size()):
		var mi: MeshInstance3D = kids[3 + k]
		var what: String = STREET[k][0]
		var per := int(STREET[k][1])
		if mi.mesh.get_surface_count() == 0:
			trim[what] = [0, 0]
			continue
		if _over(): await slicer.next()
		var arr: Array = mesh_arrays[k]
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var keep := PackedInt32Array()
		var dropped := PackedInt32Array()
		var step := maxi(1, TEST_STEP / per)          # V9.10.2: by vertices tested (a tree is 60), not by items
		for item in v.size() / per:
			if item % step == 0 and _over(): await slicer.next()
			var on := true
			for o in per:
				var p := v[item * per + o]
				if not plate_inside(p.x / S, p.z / S):
					on = false
					break
			if on:
				keep.append(item)
			else:
				dropped.append(item)
		trim[what] = [keep.size(), v.size() / per]           # [kept, built]
		trim_dropped[what] = dropped
		if keep.size() == v.size() / per:
			continue
		var out := []
		out.resize(Mesh.ARRAY_MAX)
		for a in Mesh.ARRAY_MAX:
			if arr[a] == null or arr[a].size() == 0:
				continue
			var src = arr[a]
			var w: int = src.size() / v.size()          # elements per vertex (a tangent array holds 4 floats)
			if w * v.size() != src.size():
				_refuse("%s array %d has %d elements for %d vertices" % [what, a, src.size(), v.size()])
				return
			var dst = src.duplicate()
			dst.resize(0)
			for item in keep:
				dst.append_array(src.slice(item * per * w, (item + 1) * per * w))
			out[a] = dst
		if _over(): await slicer.next()
		var nm := ArrayMesh.new()
		if keep.size() > 0:
			nm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, out)
			if nm.get_surface_count() != 1:
				_refuse("%s: the clipped mesh was refused by Godot" % what)
				return
			mesh_arrays[k] = out
		else:
			mesh_arrays.erase(k)
		mi.mesh = nm
