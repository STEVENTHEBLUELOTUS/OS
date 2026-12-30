"""V9.14, island loop 4: the hero does not jam against a kerb (criterion A1), run headless in Godot.

Runs when EDON_GODOT names a Godot 4.4.1 binary. The scene is a floor and a plate a few centimetres over it, made as the
scan cities' plates are: one sheet of triangles, both faces solid, nothing under its edge. The hero is its own script,
driven at that edge.

Two jams, both measured on this scene and on the island's kerbs:
- V9.13 (mom_player.gd of 26191fd), Mayaguez: sliding up the edge and being pulled back down to the floor leaves the
  capsule 7 to 10 mm over the edge. From 6 to 7.5 mm on, more than Godot's own push-out takes back, the step-up's first
  question, is there room to rise, took the kerb itself for a ceiling, every tick.
- 6ca413b asked that from 3 cm further back only. Between a kerb and a ring road the hero stands on the foot of the road's
  shoulder, and 3 cm further back is inside it: at kerbs it had always crossed it now jammed.
A real ceiling must still stop the step, also one over the hero's front only, which is not there from 3 cm further back.
test_the_poses_are_the_ones_measured keeps the others honest: it fails if the places they start from stop reading so."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

GODOT = os.environ.get("EDON_GODOT", "")
MOM = Path(__file__).resolve().parent.parent / "map_maker" / "godot" / "mom"
pytestmark = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")

KERB = r'''
extends SceneTree
# the floor's top is y 0, the plate's edge x 0; the hero walks toward +x
var p
func _initialize() -> void:
	_go()

func sheet(y: float, x0: int, x1: int) -> StaticBody3D:
	var f := PackedVector3Array()
	for i in range(x0, x1):
		for j in range(-5, 5):
			var q := func(a, d): return Vector3(i + a, y, j + d)
			f.append_array([q.call(0, 0), q.call(1, 0), q.call(1, 1), q.call(0, 0), q.call(1, 1), q.call(0, 1)])
	var s := ConcavePolygonShape3D.new()
	s.backface_collision = true
	s.set_faces(f)
	return solid(s, Vector3.ZERO)

func lid(x0: float, under: float) -> StaticBody3D:
	# a slab from x0 on, its underside at `under`
	var s := BoxShape3D.new()
	s.size = Vector3(4.0 - x0, 0.3, 10.0)
	return solid(s, Vector3((4.0 + x0) * 0.5, under + 0.15, 0))

func road(wide: float) -> StaticBody3D:
	# a ring road beside the plate, a body of its own as on the island: its shoulder (31 degrees, 13 cm) comes up through the
	# level ground `wide` metres from the plate's edge
	var line := [Vector2(0.10 - wide, -0.061), Vector2(-wide - 0.213, 0.13), Vector2(-4.0, 0.27)]
	var f := PackedVector3Array()
	for i in 2:
		var q := func(a, z): return Vector3(line[i + a].x, line[i + a].y, z)
		f.append_array([q.call(0, -5), q.call(1, -5), q.call(1, 5), q.call(0, -5), q.call(1, 5), q.call(0, 5)])
	var s := ConcavePolygonShape3D.new()
	s.backface_collision = true
	s.set_faces(f)
	return solid(s, Vector3.ZERO)

func solid(s: Shape3D, at: Vector3) -> StaticBody3D:
	var b := StaticBody3D.new()
	var c := CollisionShape3D.new()
	c.shape = s
	c.position = at
	b.add_child(c)
	root.add_child(b)
	return b

func rest(h: float, deep: float) -> Vector3:
	# standing on the floor with the capsule `deep` metres over the plate's edge
	var r: float = p.CAP_R - deep
	var under: float = maxf(0.0, p.CAP_R - h)              # how far the edge is under the middle of the round part
	return Vector3(-sqrt(r * r - under * under), 0.0, 0.31)

func walk(from: Vector3, deg: float, gait: String, ticks: int) -> bool:
	# true once it has crossed: past the edge, on the plate
	p.global_position = from
	p.velocity = Vector3.ZERO
	p.mode = "ground"
	p.gait = gait
	p.eased = Vector3.ZERO
	for k in ticks:
		p.move_input = Vector3(cos(deg_to_rad(deg)), 0, sin(deg_to_rad(deg)))
		await physics_frame
		if p.global_position.x > 0.3:
			return true
	return false

func _go() -> void:
	sheet(0.0, -4, 5)
	p = load("res://slice/mom_player.gd").new()
	root.add_child(p)
	p.setup(Node3D.new())
	p.speeds["walk"] = 0.98
	p.speeds["jog"] = 5.78
	p.set_physics_process(true)
	var way_up := Vector3(0, p.STEP_H + 0.01, 0)
	var out := {"walks": 0, "walks_jammed": [], "rests": 0, "rests_jammed": [], "rests_open": [], "ditches": 0, "ditches_jammed": [], "ditches_open": [], "lids": {}, "lids_open": []}
	for h in [0.08, 0.10, 0.12, 0.14, 0.18, 0.26, 0.34]:
		var plate := sheet(h, 0, 4)
		await physics_frame
		await physics_frame
		for deg in [0.0, 10.0, 25.0, 40.0]:
			for k in 24:                                        # 4 mm apart: one tick of a jog, and every phase of it
				out.walks += 1
				if not await walk(Vector3(-0.55 - 0.004 * k, 0.02, 0.31), deg, "jog", 50):
					out.walks_jammed.append("%.2f m, %d deg, from %.3f" % [h, deg, -0.55 - 0.004 * k])
		for mm in ([8, 10, 12] if h > 0.13 else []):              # walking straight at it all of these jammed
			var at := rest(h, mm * 0.001)
			if not p.test_move(Transform3D(Basis(), at), way_up):
				out.rests_open.append("%.2f m, %d mm" % [h, mm])
			for deg in [0.0, 25.0]:
				out.rests += 1
				if not await walk(at, deg, "jog", 60):
					out.rests_jammed.append("%.2f m, %d mm over it, %d deg" % [h, mm, deg])
		plate.queue_free()
		await physics_frame
	for h in [0.10, 0.14, 0.26]:
		var plate := sheet(h, 0, 4)
		# what is over the kerb: a slab with less room than the hero is high, over all of it or from the hero's front on; and
		# one with room for the hero to rise and stand
		var starts := [rest(h, 0.0), Vector3(-0.55, 0.02, 0.31), Vector3(-0.59, 0.02, 0.31), Vector3(-0.63, 0.02, 0.31)]
		var at0 := Transform3D(Basis(), rest(h, 0.0))
		for c in [["low, all over", -3.0, h + 1.78], ["low, over its front 2 cm", at0.origin.x + p.CAP_R - 0.02, h + 1.78], ["high", -3.0, h + 2.10]]:
			var over := lid(c[1], c[2])
			await physics_frame
			await physics_frame
			if c[0] == "low, over its front 2 cm" and (not p.test_move(at0, way_up) or p.test_move(at0.translated(Vector3(-0.03, 0, 0)), way_up)):
				out.lids_open.append("%.2f m" % h)
			var up := 0
			var n := 0
			for at in starts + ([] if c[0] == "high" else [rest(h, 0.008), rest(h, 0.012)]):
				n += 1
				up += int(await walk(at, 0.0, "jog", 60))
				if c[0] != "high" and (p.global_position.x > 0.0 or p.global_position.y > 0.5 * h):
					up += 100                                       # neither across nor lifted onto the edge
			out.lids["%s, %.2f m" % [c[0], h]] = [up, n]
			over.queue_free()
			await physics_frame
		plate.queue_free()
		await physics_frame
	for c in [[0.14, 0.24], [0.16, 0.24], [0.20, 0.26]]:         # the kerb and the ditch: as beside the island's ring roads
		var plate := sheet(c[0], 0, 4)
		var low := road(c[1])
		await physics_frame
		await physics_frame
		var at := Transform3D(Basis(), Vector3(0.024 - c[1], 0.023, 0.31))        # where it stood in the jam: on the shoulder's foot
		if p.test_move(at, way_up) or not p.test_move(at.translated(Vector3(-0.03, 0, 0)), way_up):
			out.ditches_open.append("%.2f m, %.2f m wide" % c)
		for gait in ["walk", "jog"]:
			for k in 24:
				out.ditches += 1
				if not await walk(Vector3(-0.55 - 0.004 * k, 0.17, 0.31), 0.0, gait, 110):
					out.ditches_jammed.append("%.2f m, %.2f m wide, %s from %.3f" % [c[0], c[1], gait, -0.55 - 0.004 * k])
		low.queue_free()
		plate.queue_free()
		await physics_frame
	print("OUT ", JSON.stringify(out))
	quit()
'''


@pytest.fixture(scope="module")
def kerb(tmp_path_factory):
    d = tmp_path_factory.mktemp("kerb")
    shutil.copytree(MOM, d / "slice")
    (d / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    (d / "t.gd").write_text(KERB)
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--fixed-fps", "60", "--path", str(d), "--script", "res://t.gd"],
                       capture_output=True, text=True, timeout=120, env={**os.environ, "XDG_DATA_HOME": str(d / "user")})
    said = r.stdout + r.stderr
    got = re.search(r"^OUT (.*)$", said, re.M)
    assert got and "SCRIPT ERROR" not in said, said[-3000:]
    return json.loads(got.group(1))


def test_the_hero_crosses_the_kerb_from_every_start(kerb):
    assert kerb["walks"] == 672 and kerb["walks_jammed"] == []


def test_a_hero_resting_against_the_edge_steps_up(kerb):
    assert kerb["rests"] == 24 and kerb["rests_jammed"] == []


def test_the_hero_climbs_out_of_a_ditch(kerb):
    assert kerb["ditches"] == 144 and kerb["ditches_jammed"] == []


def test_the_poses_are_the_ones_measured(kerb):
    # against the edge and under the lid the way up reads as blocked from where the hero stands; in the ditch only from 3 cm
    # further back, and there under the lid it does not
    assert kerb["rests_open"] == [] and kerb["ditches_open"] == [] and kerb["lids_open"] == []


def test_a_real_ceiling_still_stops_the_step(kerb):
    low = {k: v for k, v in kerb["lids"].items() if k.startswith("low")}
    assert len(low) == 6 and all(v == [0, 6] for v in low.values()), low


def test_with_room_overhead_the_same_kerb_is_climbed(kerb):
    high = {k: v for k, v in kerb["lids"].items() if k.startswith("high")}
    assert len(high) == 3 and all(v == [4, 4] for v in high.values()), high
