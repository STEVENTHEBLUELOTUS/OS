# Edon island (V9.11.1): the views a player has, saved as PNG: the hero set down at a place, the follow camera behind,
# and a few from the air. PLACES: name, x, z, camera yaw (degrees, 0 looks north), pitch (degrees), arm length.
extends RefCounted

const PLACES := [
	["01_ponce_calle", -1040.0, 1370.0, 200.0, -8.0, 4.4],
	["02_ponce_orilla_hacia_la_ciudad", -1190.0, 1130.0, 180.0, -6.0, 5.5],
	["03_san_juan_entre_ciudades", 2362.0, -1430.0, 60.0, -8.0, 6.0],
	["04_playa_luquillo", 5205.0, -1035.0, 20.0, -7.0, 5.5],
	["05_el_yunque", 4190.0, -560.0, 200.0, -4.0, 6.0],
	["06_cordillera", -300.0, 60.0, 0.0, -12.0, 6.5],
	["07_autopista", 2751.0, -1410.0, 150.0, -8.0, 6.0],
	["08_pueblo", 2033.0, -790.0, 0.0, -8.0, 6.0],
]
const AERIALS := [
	["20_isla_entera", Vector3(190, 5200, 4600), Vector3(190, 0, 130)],
	["21_san_juan_desde_el_mar", Vector3(2300, 260, -2050), Vector3(2300, 10, -1450)],
	["22_ponce_desde_el_aire", Vector3(-1170, 330, 1900), Vector3(-1170, 10, 1200)],
	["23_yunque_desde_el_aire", Vector3(4600, 420, 400), Vector3(4200, 90, -600)],
]


func run(m: Node3D, dir: String) -> void:
	RenderingServer.render_loop_enabled = false            # software rendering: only the frames saved are drawn
	if dir != "":
		DirAccess.make_dir_recursive_absolute(dir)
	var info := []
	for p in PLACES:
		await m.place(p[1], p[2])
		m.driving = true
		m.cam_yaw = deg_to_rad(p[3])
		m.cam_pitch = deg_to_rad(p[4])
		m.arm.spring_length = p[5]
		var ahead := Vector3(-sin(m.cam_yaw), 0, -cos(m.cam_yaw))
		m.player.gait = "jog"
		for k in 50:                                       # a few steps away from the camera: mid-stride, facing ahead
			m.player.move_input = ahead
			await m.get_tree().physics_frame
		await _draw(m)
		info.append([p[0], m.player.global_position.snapped(Vector3(0.1, 0.1, 0.1)), m.player.mode])
		_save(m, dir.path_join(p[0] + ".png"))
		m.player.move_input = Vector3.ZERO
	m.hud.visible = false
	m.hint.visible = false
	var air := Camera3D.new()
	air.far = 20000.0
	air.near = 1.0
	air.fov = 55.0
	m.add_child(air)
	for a in AERIALS:
		await m.settle_at(a[2].x, a[2].z)
		air.global_position = a[1]
		air.look_at(a[2])
		air.make_current()
		await _draw(m)
		_save(m, dir.path_join(a[0] + ".png"))
	print("ISLAND_SHOTS ", info)
	m.get_tree().quit()


func _draw(m: Node3D) -> void:
	RenderingServer.render_loop_enabled = true
	for k in 3:
		await RenderingServer.frame_post_draw
	RenderingServer.render_loop_enabled = false


func _save(m: Node3D, path: String) -> void:
	m.get_viewport().get_texture().get_image().save_png(path)
	print("ISLAND_SHOT ", path)
