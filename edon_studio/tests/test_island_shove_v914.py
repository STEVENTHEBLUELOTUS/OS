"""V9.14, island loop 4: a door step far from the world's middle does not throw the hero to one side, run headless in Godot.

Measured on the island (`--qa casas`, each of three walks at Mayaguez's 1,954 doors watched tick by tick): 25 times the hero was
moved to one side within one tick, by up to 0.70 m; at 7 doors it ended there and not at the door. The cause is in the solids,
not in the hero. From 4,096 m on a coordinate is kept to 1/2048 m; a corner between two steps is rounded when Godot adds the
city's place to it, so the edge that meets the capsule is not quite the edge the contact is looked up on, and its far end is
taken for the contact. island_casas.py now puts every corner of its solids on that grid (on_grid).

The scene: 24 door steps on a floor before a wall, made of triangles as the baker makes them, at the world's middle and where
Mayaguez stands. Runs when EDON_GODOT names a Godot 4.4.1 binary; the first test needs none."""
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from map_maker import island_casas as ic

GODOT = os.environ.get("EDON_GODOT", "")
MOM = Path(__file__).resolve().parent.parent / "map_maker" / "godot" / "mom"
MAYAGUEZ = (-4392.82, 10.632, 119.45)

SHOVE = r'''
extends SceneTree
# the wall's foot is x 0 and the way out +x, turned; the walks go toward the wall
var p
func _initialize() -> void:
	_go()

func step(b: StaticBody3D, flat: Array) -> void:
	var f := PackedVector3Array()
	for k in range(0, flat.size(), 3):
		f.append(Vector3(flat[k], flat[k + 1], flat[k + 2]))
	var s := ConcavePolygonShape3D.new()
	s.backface_collision = true
	s.set_faces(f)
	var c := CollisionShape3D.new()
	c.shape = s
	b.add_child(c)

func put(at: Vector3) -> void:
	p.global_position = at
	p.velocity = Vector3.ZERO
	p.mode = "ground"
	p.gait = "jog"
	p.eased = Vector3.ZERO

func go(way: Vector3, ticks: int, until := Callable()) -> float:
	# the farthest a tick moved the body to one side of its way: sliding along something gives 0.05 at most (a step up goes
	# over the edge it faces: not counted)
	var worst := 0.0
	for q in ticks:
		var was: Vector3 = p.global_position
		var ups: int = p.step_ups
		p.move_input = way
		await physics_frame
		if p.step_ups == ups:
			worst = maxf(worst, absf((p.global_position - was).cross(way).y))
		if until.is_valid() and until.call():
			break
	return worst

func _go() -> void:
	p = load("res://slice/mom_player.gd").new()
	root.add_child(p)
	p.setup(Node3D.new())
	p.speeds["jog"] = 5.78
	p.speeds["walk"] = 0.98
	p.set_physics_process(true)
	var all := {}
	var runs: Array = JSON.parse_string(FileAccess.get_file_as_string("res://runs.json"))
	for run in runs:
		var place := Vector3(run.at[0], run.at[1], run.at[2])
		var out := {"walks": 0, "thrown": [], "short": [], "slants": 0, "slants_thrown": [], "slants_held": [], "along": 0, "along_held": []}
		for a in run.steps.size():
			var turn: float = run.steps[a].turn
			var b := StaticBody3D.new()
			b.position = place + Vector3(a * 0.37 - 90.0, 0, a * 0.81 + 40.0)
			root.add_child(b)
			step(b, run.steps[a].faces)
			await physics_frame
			await physics_frame
			var o := Basis(Vector3.UP, turn) * Vector3(1, 0, 0)
			var w := Vector3(-o.z, 0, o.x)
			var out_of := func(): return (p.global_position - b.position).dot(o)
			for k in 16:
				out.walks += 1
				put(b.position + o * (0.80 + 0.006 * k) + Vector3(0, 0.02, 0))
				var most: float = await go(-o, 50, func(): return out_of.call() < p.CAP_R + 0.02)
				most = maxf(most, await go(-o, 12))                     # and pressing on
				var name := "%d, phase %d" % [a, k]
				if most > 0.10: out.thrown.append([name, snappedf(most, 0.001)])
				if out_of.call() > p.CAP_R + 0.06 or absf((p.global_position - b.position).dot(w)) > 0.05: out.short.append(name)
				if k % 4 == 0:                                           # from there along the wall
					var from: Vector3 = p.global_position
					var s := 1.0 if k % 8 == 0 else -1.0
					out.along += 1
					await go(w * s, 30)
					if (p.global_position - from).dot(w * s) < 1.0: out.along_held.append(name)
			for k in 8:                                                 # slanted: it gets to the wall and slides on along it
				var deg: float = [25.0, -40.0, 55.0, -65.0][k % 4]
				var way := (-o).rotated(Vector3.UP, deg_to_rad(deg))
				var from: Vector3 = b.position - way * (0.95 + 0.013 * k) + Vector3(0, 0.02, 0)
				out.slants += 1
				put(from)
				var most: float = await go(way, 45)
				if most > 0.10: out.slants_thrown.append(["%d, %d deg" % [a, deg], snappedf(most, 0.001)])
				if (p.global_position - from).dot(way) < 1.0: out.slants_held.append("%d, %d deg" % [a, deg])
			b.queue_free()
			await physics_frame
		all[run.name] = out
	print("OUT ", JSON.stringify(all))
	quit()
'''


def step(turn, wide, h, deep):
    """A door step as island_casas.py builds it: front, top and ends, before a wall, on a floor: triangles as corners."""
    c, s, w, tri = np.cos(turn), np.sin(turn), wide / 2, []
    for q in (((deep, h, -w), (deep, h, w), (deep, 0, w), (deep, 0, -w)), ((0, h, -w), (0, h, w), (deep, h, w), (deep, h, -w)),
              ((0, h, -w), (deep, h, -w), (deep, 0, -w), (0, 0, -w)), ((0, h, w), (deep, h, w), (deep, 0, w), (0, 0, w)),
              ((0, 3, -5), (0, 3, 5), (0, 0, 5), (0, 0, -5)), ((-6, 0, -6), (6, 0, -6), (6, 0, 6), (-6, 0, 6))):
        q = [(x * c + z * s, y, -x * s + z * c) for x, y, z in q]
        tri += [q[0], q[1], q[2], q[0], q[2], q[3]]
    return np.array(tri, np.float64)


def steps(put):
    out = []
    for a in range(24):
        turn = a * 0.2618 + 0.07
        f = step(turn, (0.9, 1.15, 1.43)[a % 3], (0.08, 0.12, 0.14, 0.16)[a % 4], (0.14, 0.24, 0.30)[a % 3])
        out.append({"turn": turn, "faces": put(f).ravel().tolist()})
    return out


def test_a_corner_on_the_grid_keeps_its_place_at_mayaguez():
    rng = np.random.default_rng(3)
    p = rng.uniform(-200, 200, (4000, 3))
    at = np.array(MAYAGUEZ, np.float32)

    def lost(v):                                                          # Godot's single-precision sum, and back
        v = v.astype(np.float32)
        return np.abs(((v + at) - at).astype(np.float64) - v)[:, [0, 2]].max()
    q = ic.on_grid(p)
    assert np.abs(q - p).max() <= 0.5 / 2048 and (ic.on_grid(q) == q).all()
    assert lost(q) < 0.00002 and lost(p) > 0.0002      # (Godot takes an edge for an edge up to 0.0002 rad off square)


@pytest.fixture(scope="module")
def shove(tmp_path_factory):
    if not (GODOT and Path(GODOT).is_file()):
        pytest.skip("EDON_GODOT does not name a Godot binary")
    runs = {"middle": ((0, 0, 0), ic.on_grid), "mayaguez": (MAYAGUEZ, ic.on_grid), "mayaguez, corners as they come": (MAYAGUEZ, lambda f: f)}

    def play(name):
        d = tmp_path_factory.mktemp("shove")
        shutil.copytree(MOM, d / "slice")
        (d / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
        (d / "t.gd").write_text(SHOVE)
        (d / "runs.json").write_text(json.dumps([{"name": name, "at": runs[name][0], "steps": steps(runs[name][1])}]))
        r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--fixed-fps", "60", "--path", str(d), "--script", "res://t.gd"],
                           capture_output=True, text=True, timeout=180, env={**os.environ, "XDG_DATA_HOME": str(d / "user")})
        said = r.stdout + r.stderr
        got = re.search(r"^OUT (.*)$", said, re.M)
        assert got and "SCRIPT ERROR" not in said, said[-3000:]
        return json.loads(got.group(1))
    with ThreadPoolExecutor(3) as pool:
        return {k: v for one in pool.map(play, runs) for k, v in one.items()}


@pytest.mark.parametrize("place", ["middle", "mayaguez"])
def test_the_hero_walks_straight_up_to_a_door_and_along_the_wall(shove, place):
    s = shove[place]
    assert (s["walks"], s["slants"], s["along"]) == (384, 192, 96)
    assert s["thrown"] == [] and s["short"] == []
    assert s["slants_thrown"] == [] and s["slants_held"] == [] and s["along_held"] == []


def test_this_scene_does_find_the_fault(shove):
    s = shove["mayaguez, corners as they come"]
    if not s["thrown"]:
        pytest.skip("this Godot does not have the fault: nothing here proves the grid is needed")
    assert len(s["thrown"]) >= 20 and max(m for _, m in s["thrown"]) > 0.3 and s["short"]
