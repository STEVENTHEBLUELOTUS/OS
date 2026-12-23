"""V9.11.1, island loop 1: the island's collision (map_maker/godot/island/ground.gd) and the streamer's changes, in Godot.

Runs when EDON_GODOT names a Godot 4.4.1 binary. One small island (a 17 x 17 terrain grid with rounded columns, a
building, a lamp, a pier) under a stand-in for the city streamer, checked with physics rays."""
import os
import subprocess
from pathlib import Path

import pytest

GODOT = os.environ.get("EDON_GODOT", "")
MAPS = Path(__file__).resolve().parents[1] / "map_maker" / "godot"
pytestmark = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")

STUB = '''extends Node
# what ground.gd asks of the city streamer
var layout_error := ""
var terrain_l := 0
var lowerables := []
var mms := []
var props := []
var swap := {}
var events := []
var nodes := {}
var shown := []
class MM:
	var mesh: Mesh
	var xf := []
	var instance_count: int:
		get: return xf.size()
	func get_instance_transform(i): return xf[i]
func _orig_xf(m, i): return mms[m].orig[i]
func shown_tiles(): return shown
'''

TEST = '''extends SceneTree
const N := 17
var st
var g
var w: World3D

func _initialize() -> void:
	_go()

func check(name: String, ok: bool, what = "") -> void:
	print("CHECK %s %s %s" % [name, "PASS" if ok else "FAIL", what])

func hit(a: Vector3, b: Vector3, mask := 1):
	var r := w.direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(a, b, mask))
	return r.get("position")

func down(x: float, z: float, mask := 1):
	var p = hit(Vector3(x, 500, z), Vector3(x, -50, z), mask)
	return p.y if p != null else null

func near(a, b: float, tol: float) -> bool:
	return a != null and absf(a - b) < tol

func _go() -> void:
	create_timer(20.0).timeout.connect(quit)
	await physics_frame
	w = root.find_world_3d()
	st = load("res://stub.gd").new()
	root.add_child(st)
	# terrain: flat sea floor in the west, a steep hill in the east; columns rounded to 0.1 like round 2's
	var v := PackedVector3Array()
	for j in N:
		for i in N:
			var x: float = snappedf(-160.0 + 20.0 * i + (0.06 if i % 3 == 1 else -0.04), 0.1)
			v.append(Vector3(x, -14.0 if i < 9 else -14.0 + 22.0 * (i - 8) + 3.0 * (j % 2), -160.0 + 20.0 * j))
	var idx := PackedInt32Array()
	for j in N - 1:
		for i in N - 1:
			var k := j * N + i
			idx.append_array([k, k + N, k + 1, k + 1, k + N, k + N + 1])
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = v
	arr[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	var tn := MeshInstance3D.new()
	tn.mesh = mesh
	root.add_child(tn)
	st.lowerables = [{"node": tn, "mesh": mesh, "arrays": arr, "verts": v, "index": idx}]
	var house = st.MM.new()
	house.mesh = BoxMesh.new()
	house.xf = [Transform3D(Basis(Vector3.UP, 0.5) * Basis.from_scale(Vector3(30, 10, 8)), Vector3(-100, -9, 0))]
	var lamp = st.MM.new()
	var c := CylinderMesh.new()
	c.top_radius = 0.7
	c.bottom_radius = 0.9
	c.height = 17
	lamp.mesh = c
	lamp.xf = [Transform3D(Basis(), Vector3(-60, -5.5, 40))]
	st.mms = [{"mm": house, "kind": "buildings", "orig": house.xf.duplicate()}, {"mm": lamp, "kind": "lamps", "orig": lamp.xf.duplicate()}]
	var pier := MeshInstance3D.new()
	var b := BoxMesh.new()
	b.size = Vector3(10, 4, 40)
	pier.mesh = b
	pier.position = Vector3(-120, -10, -100)
	root.add_child(pier)
	st.props = [pier]
	var label := Label3D.new()
	root.add_child(label)

	g = load("res://ground.gd").new()
	root.add_child(g)
	g.setup(w, st, Callable())
	check("setup", g.error == "", g.error)
	# solid at once, flat chunks too, and exactly where it is drawn between rounded columns
	var worst := 0.0
	var missing := 0
	for j in N - 1:
		for i in N - 1:
			for t in [[1.0 / 3, 1.0 / 3], [2.0 / 3, 2.0 / 3], [0.5, 0.2]]:
				var x: float = lerpf(v[i].x, v[i + 1].x, t[0])
				var z: float = lerpf(v[j * N].z, v[(j + 1) * N].z, t[1])
				var y = down(x, z, 2)
				if y == null:
					missing += 1
				else:
					worst = maxf(worst, absf(y - g.height(x, z)))
	check("terrain_solid_at_once", missing == 0, missing)
	check("terrain_solid_as_drawn", worst < 0.02, worst)
	check("height_is_the_drawn_triangle", absf(g.height(lerpf(v[9].x, v[10].x, 0.5), v[0].z) - (v[9].y + v[10].y) / 2) < 0.001)
	check("off_the_grid_is_nan", is_nan(g.height(-5000, 0)))
	check("house_is_solid", near(down(-100, 0), -4.0, 0.01), down(-100, 0))
	var side = hit(Vector3(-100, -9, 30), Vector3(-100, -9, -30))
	var inv: Transform3D = house.xf[0].affine_inverse()
	check("house_wall_where_it_is_drawn", side != null and absf(absf((inv * side).z) - 0.5) < 0.002, side)
	check("lamp_and_pier_are_solid", near(down(-60, 40), 3.0, 0.05) and near(down(-120, -100), -8.0, 0.01))

	# a city shown: it hides the house, lowers the lamp, hides the pier and a label, and lowers the hill's foot
	var low := v.duplicate()
	var lv := PackedInt32Array()
	var ly := PackedFloat32Array()
	for j in N:
		low[j * N + 9].y = -14.0
		lv.append(j * N + 9)
		ly.append(-14.0)
	st.swap["a"] = {"inst": [[0, [0]]], "drop": [[1, [[0, 5.0]]]], "nodes": [label, pier], "pdrop": [], "low": [[0, lv, ly]]}
	house.xf[0] = Transform3D(Basis.from_scale(Vector3.ONE * 0.0001), house.xf[0].origin)
	lamp.xf[0].origin.y -= 5.0
	pier.visible = false
	var arr2 := arr.duplicate()
	arr2[Mesh.ARRAY_VERTEX] = low
	var m2 := ArrayMesh.new()
	m2.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr2)
	tn.mesh = m2
	st.events.append([1, "a", "show"])
	g.sync()
	check("shown_house_gone", near(down(-100, 0), -14.0, 0.01), down(-100, 0))
	check("shown_lamp_lowered", near(down(-60, 40), -2.0, 0.05), down(-60, 40))
	check("shown_pier_gone", near(down(-120, -100), -14.0, 0.01), down(-120, -100))
	var x9: float = v[9].x
	check("shown_ground_lowered", near(down(x9, 10), -14.0, 0.02) and absf(g.height(x9, 10) + 14.0) < 0.001, down(x9, 10))

	# and hidden again: everything back, solid at once (a shape only switched on stayed walk-through)
	house.xf[0] = st.mms[0].orig[0]
	lamp.xf[0] = st.mms[1].orig[0]
	pier.visible = true
	tn.mesh = mesh
	st.events.append([2, "a", "hide"])
	g.sync()
	check("hidden_house_back", near(down(-100, 0), -4.0, 0.01), down(-100, 0))
	check("hidden_lamp_back", near(down(-60, 40), 3.0, 0.05), down(-60, 40))
	check("hidden_pier_back", near(down(-120, -100), -8.0, 0.01), down(-120, -100))
	check("hidden_ground_back", near(down(x9, 10), g.height(x9, 10), 0.02) and g.height(x9, 10) > 0.0, down(x9, 10))
	st.events.append([3, "gone", "show"])                 # shown, hidden and freed before the ground looked
	st.events.append([3, "gone", "hide"])
	g.sync()
	check("a_city_gone_again_is_skipped", g.seen == 4, g.seen)
	st.layout_error = "no buffers"
	var g2 = load("res://ground.gd").new()
	root.add_child(g2)
	g2.setup(w, st, Callable())
	check("an_unread_island_is_refused", "no buffers" in g2.error, g2.error)

	# the streamer: distance to a city's edge, and a city solid only while it is shown
	var s = load("res://tile_streamer.gd").new()
	var hero := Node3D.new()
	root.add_child(hero)
	s.target = hero
	s.anchors = {"tiles": {"p": {"anchor": [0.0, 0.0], "footprint_tile": [-500.0, -100.0, 500.0, 100.0], "r_show": 300.0,
		"r_load": 700.0, "r_unload": 900.0, "plate": {"give_way": {"margin": 200.0}}}}}
	var vals := PackedFloat64Array()
	for j in 13:
		for i in 31:
			var dx := maxf(absf(-750.0 + 50.0 * i) - 500.0, 0.0)
			var dz := maxf(absf(-300.0 + 50.0 * j) - 100.0, 0.0)
			vals.append(sqrt(dx * dx + dz * dz))
	s.give = {"p": {"x0": -750.0, "z0": -300.0, "cell": 50.0, "nx": 31, "nz": 13, "v": vals}}
	hero.global_position = Vector3(450, 0, 0)              # in a street 450 m from the city's middle
	check("anchor_mode_hides_the_far_streets", s._dist("p") > s._r_show("p"), s._dist("p"))
	s.dist_mode = "plate"
	check("plate_mode_keeps_them", s._dist("p") == 0.0 and s._dist("p") < s._r_show("p"), s._dist("p"))
	hero.global_position = Vector3(3000, 0, 0)
	check("plate_mode_lets_a_far_city_go", s._dist("p") > s._r_unload("p") and is_finite(s._dist("p")), s._dist("p"))
	var tile := Node3D.new()
	var body := StaticBody3D.new()
	body.set_meta("layer", 1)
	body.collision_layer = 0
	tile.add_child(body)
	s.nodes = {"p": tile}
	s._solid("p", true)
	var on := body.collision_layer
	s._solid("p", false)
	check("a_city_is_solid_only_while_shown", on == 1 and body.collision_layer == 0, [on, body.collision_layer])
	quit()
'''


@pytest.fixture(scope="module")
def checks(tmp_path_factory):
    d = tmp_path_factory.mktemp("ground")
    (d / "project.godot").write_text('config_version=5\n[application]\nconfig/name="ground test"\n')
    (d / "stub.gd").write_text(STUB)
    (d / "t.gd").write_text(TEST)
    (d / "ground.gd").write_text((MAPS / "island" / "ground.gd").read_text())
    (d / "tile_streamer.gd").write_text((MAPS / "tile_streamer.gd").read_text())
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--path", str(d), "--script", "res://t.gd"],
                       capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    got = {x.split()[1]: x.split(maxsplit=3)[2:] for x in out.splitlines() if x.startswith("CHECK ")}
    errors = [x for x in out.splitlines() if "SCRIPT ERROR" in x or "Parse Error" in x]
    return got, errors, out


NAMES = ["setup", "terrain_solid_at_once", "terrain_solid_as_drawn", "height_is_the_drawn_triangle", "off_the_grid_is_nan",
         "house_is_solid", "house_wall_where_it_is_drawn", "lamp_and_pier_are_solid", "shown_house_gone",
         "shown_lamp_lowered", "shown_pier_gone", "shown_ground_lowered", "hidden_house_back", "hidden_lamp_back",
         "hidden_pier_back", "hidden_ground_back", "a_city_gone_again_is_skipped", "an_unread_island_is_refused",
         "anchor_mode_hides_the_far_streets", "plate_mode_keeps_them", "plate_mode_lets_a_far_city_go",
         "a_city_is_solid_only_while_shown"]


@pytest.mark.parametrize("name", NAMES)
def test_ground(checks, name):
    got, errors, out = checks
    assert name in got, out[-3000:]
    assert got[name][0] == "PASS", got[name]


def test_no_script_errors(checks):
    assert not checks[1], checks[1][:4]
