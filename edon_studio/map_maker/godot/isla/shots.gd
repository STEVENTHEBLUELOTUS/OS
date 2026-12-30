# Edon island (V9.12): what a player sees, saved as PNG, at the same places after every change.
# PLACES: name, x, z, camera yaw (degrees, 0 looks north, 90 west), pitch (degrees), arm length.
# --only NAME,NAME: names holding one of these; --shard K/N: every Nth of them.
extends RefCounted

const PLACES := [
	["01_ponce_calle", -1040.0, 1370.0, 200.0, -8.0, 4.4],
	["02_ponce_orilla", -1190.0, 1130.0, 180.0, -8.0, 5.5],
	["03_san_juan_entre_ciudades", 2362.0, -1430.0, 60.0, -8.0, 6.0],
	["04_playa_fajardo", 5284.0, -1076.0, 320.0, -8.0, 5.5],
	["05_el_yunque", 4190.0, -560.0, 200.0, -4.0, 6.0],
	["06_cordillera", -300.0, 60.0, 0.0, -12.0, 6.5],
	["07_costa_sur_seca", -3050.0, 1560.0, 300.0, -10.0, 6.0],
	["08_pueblo", 2033.0, -790.0, 0.0, -8.0, 6.0],
	["09_lago", 0.0, 0.0, 0.0, -12.0, 7.0],
	["10_rio", 0.0, 0.0, 0.0, -14.0, 7.0],
	["11_playa_boqueron", -4792.0, 1204.0, 40.0, -8.0, 5.5],
	["12_vieques", 7012.0, 700.0, 130.0, -8.0, 5.5],
	["30_autopista", 0.0, 0.0, 0.0, -7.0, 6.0],
	["31_cruce", 0.0, 0.0, 0.0, -14.0, 9.0],
	["32_puente", 0.0, 0.0, 0.0, -6.0, 6.0],
	["33_curva_cerrada", 0.0, 0.0, 0.0, -12.0, 7.0],
	["34_terciaria", 0.0, 0.0, 0.0, -7.0, 6.0],
]
const AERIALS := [
	["20_isla_entera", Vector3(190, 5200, 4600), Vector3(190, 0, 130)],
	["21_san_juan_desde_el_mar", Vector3(2300, 260, -2050), Vector3(2300, 10, -1450)],
	["22_ponce_desde_el_aire", Vector3(-1170, 330, 1900), Vector3(-1170, 10, 1200)],
	["23_yunque_desde_el_aire", Vector3(4600, 420, 400), Vector3(4200, 90, -600)],
	["24_cordillera_central", Vector3(-900, 420, 1000), Vector3(-900, 130, 0)],
	["40_autopista_desde_el_aire", Vector3(-1290, 230, 760), Vector3(-1480, 120, 460)],
	["41_cruce_desde_el_aire", Vector3(2921, 60, -1262), Vector3(2921, 8, -1317)],
	["42_corte_mas_hondo_pr10", Vector3(-1010, 135, 1190), Vector3(-1136, 30, 1069)],
	["43_antes_38_m_adjuntas", Vector3(-1380, 250, 600), Vector3(-1486, 140, 457)],
	["44_borde_de_mayaguez", Vector3(-4440, 60, 330), Vector3(-4392, 11, 277)],
	# the architecture pass (loop 4): a person's eye in the street, then from the air; the plate is at 10.63 there
	["50_maya_calle_hotel", Vector3(-4287.9, 12.3, 170.0), Vector3(-4288.7, 12.6, 158.0)],
	["51_maya_catedral", Vector3(-4315.0, 12.3, 145.0), Vector3(-4302.0, 13.4, 143.8)],
	["52_maya_calle_farmacia", Vector3(-4303.6, 12.3, 148.9), Vector3(-4294.0, 12.6, 150.6)],
	["53_maya_calle_casita", Vector3(-4286.0, 12.3, 166.3), Vector3(-4297.0, 12.4, 164.9)],
	["54_maya_calle_plaza", Vector3(-4306.1, 12.3, 157.0), Vector3(-4316.0, 12.7, 157.0)],
	["55_maya_barrio_calle", Vector3(-4294.2, 12.3, 235.2), Vector3(-4304.0, 12.3, 232.4)],
	["56_maya_manzana_aire", Vector3(-4274.0, 27.0, 178.0), Vector3(-4297.0, 11.0, 156.0)],
	["57_maya_plaza_aire", Vector3(-4338.0, 42.0, 190.0), Vector3(-4308.0, 11.0, 146.0)],
	["58_maya_barrio_aire", Vector3(-4312.0, 30.0, 272.0), Vector3(-4288.0, 11.0, 236.0)],
	["59_maya_ciudad_aire", Vector3(-4180.0, 90.0, 290.0), Vector3(-4330.0, 11.0, 130.0)],
	["60_ponce_calle_libre", Vector3(-1027.4, 9.8, 1412.0), Vector3(-1017.6, 10.1, 1409.9)],
	["61_ponce_aire", Vector3(-985.0, 40.0, 1450.0), Vector3(-1030.0, 8.0, 1395.0)],
	["62_viejo_san_juan_calle", Vector3(2157.1, 10.2, -1766.3), Vector3(2166.8, 10.5, -1768.5)],
	["63_viejo_san_juan_aire", Vector3(2120.0, 42.0, -1700.0), Vector3(2165.0, 9.0, -1765.0)],
	["64_santurce_calle", Vector3(2501.8, 7.2, -1204.1), Vector3(2511.3, 7.6, -1200.8)],
	["65_santurce_aire", Vector3(2455.0, 38.0, -1150.0), Vector3(2500.0, 6.0, -1205.0)],
	["66_maya_plaza", Vector3(-4327.6, 12.5, 145.6), Vector3(-4311.0, 12.9, 143.4)],
]


static func pick(name: String, only: PackedStringArray) -> bool:
	if only.is_empty():
		return true
	for o in only:
		if name.contains(o):
			return true
	return false


static func more() -> Array:
	# cameras from a file, [[name, [eye], [what it looks at]], ...]: EDON_CAMERAS=/a/file.json
	var out := []
	var f := OS.get_environment("EDON_CAMERAS")
	if f != "":
		for q in JSON.parse_string(FileAccess.get_file_as_string(f)):
			out.append([q[0], Vector3(q[1][0], q[1][1], q[1][2]), Vector3(q[2][0], q[2][1], q[2][2])])
	return out


func run(m: Node3D, dir: String) -> void:
	RenderingServer.render_loop_enabled = false            # software rendering: only the frames saved are drawn
	if dir != "":
		DirAccess.make_dir_recursive_absolute(dir)
	var a: PackedStringArray = m.args
	var i := a.find("--only")
	var only: PackedStringArray = a[i + 1].split(",") if i >= 0 else PackedStringArray()
	i = a.find("--shard")
	var kn: PackedStringArray = a[i + 1].split("/") if i >= 0 else PackedStringArray(["0", "1"])
	var todo := []
	for p in PLACES + AERIALS + more():
		if pick(p[0], only):
			todo.append(p)
	var air := Camera3D.new()
	air.far = 20000.0
	air.near = 1.0
	air.fov = 55.0
	m.add_child(air)
	for k in range(int(kn[0]), todo.size(), int(kn[1])):
		var p: Array = todo[k]
		var t0 := Time.get_ticks_msec()
		if p[1] is Vector3:
			await _air(m, air, p)
		else:
			await _foot(m, p)
		var t1 := Time.get_ticks_msec()
		await draw(m)
		m.get_viewport().get_texture().get_image().save_png(dir.path_join(p[0] + ".png"))
		var ri := [RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME, RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME,
			RenderingServer.RENDERING_INFO_TOTAL_OBJECTS_IN_FRAME, RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED,
			RenderingServer.RENDERING_INFO_BUFFER_MEM_USED].map(func(q): return RenderingServer.get_rendering_info(q))
		print("ISLA_DRAWN %s draws %d triangles %d objects %d texture_mb %.1f buffer_mb %.1f" % [p[0], ri[0], ri[1], ri[2],
			ri[3] / 1048576.0, ri[4] / 1048576.0])
		print("ISLA_SHOT %s at %s %s, set up %d ms, drawn %d ms, %d ground patches" % [p[0],
			m.player.global_position.snapped(Vector3(0.1, 0.1, 0.1)), m.player.mode, t1 - t0, Time.get_ticks_msec() - t1, m.ground.count])
		m.player.move_input = Vector3.ZERO
	m.get_tree().quit()


func _foot(m: Node3D, p: Array) -> void:
	if m.env != null:
		m.env.fog_density = m.FOG_DENSITY
	m.hud.visible = true
	m.hint.visible = true
	m.cam.make_current()
	var x: float = p[1]
	var z: float = p[2]
	var yaw: float = p[3]
	if x == 0.0 and z == 0.0:                              # the widest lake or river, from its bank; a road
		var b: Array = road_view(m, p[0]) if int(p[0]) >= 30 else water_view(m, p[0])
		x = b[0]
		z = b[1]
		yaw = b[2]
	await m.place(x, z)
	m.driving = true
	m.cam_yaw = deg_to_rad(yaw)
	m.cam_pitch = deg_to_rad(p[4])
	m.arm.spring_length = p[5]
	var ahead := Vector3(-sin(m.cam_yaw), 0, -cos(m.cam_yaw))
	m.player.gait = "jog"
	for k in 50:                                           # a few steps away from the camera: mid-stride, facing ahead
		m.player.move_input = ahead
		await m.get_tree().physics_frame


func road_view(m: Node3D, name: String) -> Array:
	# a spot on the network: the highest motorway, a junction of four main roads, the tallest bridge, the tightest turn
	var r: Node = m.roads
	var best := -INF
	var at := Vector3.ZERO
	var d := Vector3.FORWARD
	var deg := {}
	for e in r.edges:
		for n in [int(e[0]), int(e[1])]:
			deg[n] = deg.get(n, 0) + (3 if e[2] == 1 else 1)
	for e in r.edges:
		var a := int(e[3])
		var n := int(e[4])
		if name.contains("cruce"):
			var s: float = deg[int(e[0])] + 0.001 * n
			if n > 12 and int(e[2]) == 1 and s > best:
				best = s
				at = r.at[a + 9]
				d = r.at[a] - r.at[a + 9]
			continue
		for k in range(a + 6, a + n - 6, 2):
			var p: Vector3 = r.at[k]
			var t: Vector3 = r.at[k + 3] - r.at[k - 3]
			var s := -INF
			if name.contains("autopista"):
				s = p.y if int(e[2]) == 0 else -INF
			elif name.contains("puente"):
				s = p.y - m.ground.height(p.x, p.z) - (0.0 if int(e[2]) < 2 else 4.0)
			elif name.contains("curva"):
				var u := Vector2(r.at[k].x - r.at[k - 4].x, r.at[k].z - r.at[k - 4].z)
				var v := Vector2(r.at[k + 4].x - r.at[k].x, r.at[k + 4].z - r.at[k].z)
				s = absf(u.angle_to(v)) if int(e[2]) == 2 else -INF
			elif int(e[2]) == 2:
				s = -absf(p.y - 60.0) - 100.0 * absf(t.normalized().y)
			if s > best:
				best = s
				at = p
				d = t
	if name.contains("curva") or name.contains("puente"):
		at -= d.normalized() * 14.0 * Vector3(1, 0, 1)
	return [at.x, at.z, rad_to_deg(atan2(-d.x, -d.z))]


func water_view(m: Node3D, name: String) -> Array:
	var g: Node = m.ground
	if name.contains("rio"):
		var best := [0.0, 0.0, 0.0, 0.0]
		for r in g.rivers:
			var k: int = r.x.size() * 2 / 3
			if r.w[k] > best[3] and k > 4 and r.y[k] > g.sea_y + 4.0:
				var d := Vector2(r.x[k] - r.x[k - 4], r.z[k] - r.z[k - 4]).normalized()      # looks upstream from the bank
				var side: Vector2 = Vector2(-d.y, d.x) * (float(r.w[k]) * 0.5 + 5.0)
				best = [r.x[k] + side.x, r.z[k] + side.y, rad_to_deg(atan2(d.x, d.y)), r.w[k]]
		return best
	var lake := {}
	for lk in g.lakes:                                     # a reservoir in the hills, not a lagoon by the sea
		if lk.level > g.sea_y + 6.0 and (lake.is_empty() or lk.cells > lake.cells):
			lake = lk
	var c := Vector2.ZERO
	var n := 0.0
	for q in lake.rects:
		var area: float = (q[2] - q[0]) * (q[3] - q[1])
		c += Vector2(g.x0 + (q[0] + q[2]) * 0.5 * g.cell, g.z0 + (q[1] + q[3]) * 0.5 * g.cell) * area
		n += area
	c /= n
	for r in range(1, 200):                                # out from the middle to dry land
		for a in 16:
			var v := Vector2.from_angle(a * TAU / 16.0)
			var s := c + v * r * 4.0
			var h: float = g.height(s.x, s.y)
			if h > float(lake.level) + 0.6 and h < float(lake.level) + 3.0:
				return [s.x + v.x * 3.0, s.y + v.y * 3.0, rad_to_deg(atan2(v.x, v.y))]
	return [c.x, c.y, 0.0]


func _air(m: Node3D, air: Camera3D, a: Array) -> void:
	m.hud.visible = false
	m.hint.visible = false
	await m.settle_at(a[2].x, a[2].z)
	air.near = 0.1 if a[1].y - a[2].y < 5.0 else 1.0         # a person's eye in a street, or a map's
	air.global_position = a[1]
	air.look_at(a[2])
	air.make_current()
	m.plants.show_round(a[1], true)
	if m.env != null:                                      # the haze a map has none of, from kilometres up
		m.env.fog_density = m.FOG_DENSITY * clampf(700.0 / a[1].y, 0.0, 1.0) * (0.15 if a[1].y > 2000.0 else 1.0)
	await m.get_tree().process_frame


static func draw(m: Node3D) -> void:
	RenderingServer.render_loop_enabled = true
	for k in 3:
		await RenderingServer.frame_post_draw
	RenderingServer.render_loop_enabled = false
