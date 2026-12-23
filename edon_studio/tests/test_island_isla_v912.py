"""V9.12, island loop 2, in Godot: the new world's ground, plants, water and the hero's step, run headless.

Runs when EDON_GODOT names a Godot 4.4.1 binary. A small island is built with the real tools (island_terrain.compose and
save, island_plants), then loaded by terrain.gd, plants.gd and water.gd: rays meet the ground where the grid says it is
(Python's reading and GDScript's), every plant stands where island_plants.py put it and its trunk is solid there, water
levels are the lakes', the rivers' and the sea's own. The hero's step up is tried on kerbs of every height and angle."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

GODOT = os.environ.get("EDON_GODOT", "")
MAP = Path(__file__).resolve().parent.parent / "map_maker"
pytest.importorskip("scipy")
pytest.importorskip("PIL")
pytestmark = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")
sys.path[:0] = [str(MAP), str(Path(__file__).resolve().parent)]
import island_plants as P  # noqa: E402
import island_terrain as T  # noqa: E402
import test_island_terrain_v912 as small  # noqa: E402


def godot(d: Path, script: str, timeout=60) -> str:
    (d / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    (d / "t.gd").write_text(script)
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--fixed-fps", "60", "--path", str(d), "--script", "res://t.gd"],
                       capture_output=True, text=True, timeout=timeout, env={**os.environ, "XDG_DATA_HOME": str(d / "user")})
    out = r.stdout + r.stderr
    assert "SCRIPT ERROR" not in out, out[-3000:]
    return out


WORLD = r'''
extends SceneTree
func _initialize() -> void:
	_go()
func _go() -> void:
	var ask: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://ask.json"))
	var g = load("res://isla/terrain.gd").new(); root.add_child(g)
	g.setup(root.world_3d, "res://ter", false)
	var w = load("res://isla/water.gd").new(); root.add_child(w); w.setup(g, false)
	var pl = load("res://isla/plants.gd").new(); root.add_child(pl); pl.setup(g, "res://ter", false)
	assert(g.error == "" and pl.error == "")
	for k in 3:
		await physics_frame
	var space: PhysicsDirectSpaceState3D = root.world_3d.direct_space_state
	var out := {"rays": [], "stand": [], "trunks": [], "levels": []}
	for p in ask.points:
		var q := PhysicsRayQueryParameters3D.create(Vector3(p[0], 400, p[1]), Vector3(p[0], -60, p[1]), 1)
		var hit := space.intersect_ray(q)
		out.rays.append([hit.position.y if hit else -999.0, g.height(p[0], p[1])])
	for c in ask.cells:
		var s: Array = pl.stand(int(c[0]), int(c[1]))
		out.stand.append([s[0].x, s[0].y, s[0].z, s[1], s[2]])
	for c in ask.trunks:
		var s: Array = pl.stand(int(c[0]), int(c[1]))
		pl.solid_round(s[0], true)
		await physics_frame
		var a: Vector3 = s[0] + Vector3(1.5, 0.9, 0)
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(a, s[0] + Vector3(0, 0.9, 0), pl.PLANT_BIT))
		out.trunks.append(1.5 - a.distance_to(hit.position) if hit else -1.0)
	for p in ask.levels:
		out.levels.append(w.level(p[0], p[1]))
	print("OUT ", JSON.stringify(out))
	quit()
'''


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("isla")
    H, cover = small.isle(257, 257, 420.0)
    z, x = np.mgrid[0:257, 0:257]
    H = np.where(H > 0, np.maximum(H - 40 * np.exp(-((z - 128) / 9.0) ** 2) * (x > 128), 3), 0).astype(np.float32)
    cover[60:76, 100:120] = 80                                       # a lake in the hills
    H[60:76, 100:120] = H[60:76, 100:120].mean()
    res = T.compose(H, cover, cell=4.0, x0=-512.0, z0=-512.0, min_km2=2.0)
    ter = d / "ter"
    T.save({**res, "tint": None}, ter, {"x0": -512.0, "z0": -512.0, "cell": 4.0})
    P.write_kinds(ter)
    water = json.loads((ter / "water.json").read_text())
    m = P.plant_map(res["h"], res["surface"], res["dry"], res["pads"], water, 4.0, -512.0, -512.0, T.SEA_Y)
    m.tofile(ter / "isla_plants.u8")
    shutil.copytree(MAP / "godot" / "isla", d / "isla")
    f = T.HeightField(res["h"], -512.0, -512.0, 4.0)
    r = np.random.default_rng(1)
    pts = r.uniform(-505, 505, (400, 2))
    j, i = np.nonzero(m)
    pick = r.choice(len(j), 60, replace=False)
    trunks = [(int(a), int(b)) for a, b in zip(i, j) if P.KINDS[m[b, a] - 1][2] == 0]
    lake = water["lakes"][0]
    q = lake["rects"][0]
    riv = max(water["rivers"], key=lambda v: len(v["x"]))
    k = len(riv["x"]) // 2
    levels = [[-512 + (q[0] + q[2]) * 2.0, -512 + (q[1] + q[3]) * 2.0], [riv["x"][k], riv["z"][k]], [-505.0, -505.0], [0.0, 60.0]]
    ask = {"points": pts.tolist(), "cells": [[int(i[c]), int(j[c])] for c in pick], "trunks": trunks[::max(1, len(trunks) // 25)][:25], "levels": levels}
    (d / "ask.json").write_text(json.dumps(ask))
    out = json.loads(re.search(r"^OUT (.*)$", godot(d, WORLD), re.M).group(1))
    return {"f": f, "ask": ask, "out": out, "map": m, "lake": lake["level"], "river": riv["y"][k]}


def test_the_solid_ground_is_the_grid_everywhere(world):
    p = np.array(world["ask"]["points"])
    ray, gd = np.array(world["out"]["rays"]).T
    want = world["f"].height(p[:, 0], p[:, 1])
    assert np.abs(ray - want).max() < 0.005 and np.abs(gd - want).max() < 0.002


def test_plants_stand_where_the_scatter_put_them(world):
    c = np.array(world["ask"]["cells"])
    x, z, turn, size = P.stand(c[:, 0], c[:, 1], -512.0, -512.0, 4.0)
    got = np.array(world["out"]["stand"])
    assert np.allclose(got[:, 0], x, atol=1e-3) and np.allclose(got[:, 2], z, atol=1e-3)
    assert np.allclose(got[:, 3], turn, atol=1e-5) and np.allclose(got[:, 4], size, atol=1e-5)
    assert np.allclose(got[:, 1], world["f"].height(x, z), atol=2e-3)


def test_trunks_are_solid_at_the_width_they_are_drawn(world):
    kinds = json.loads(json.dumps([{"trunk": 0}]))
    kinds = {k: t for k, t in enumerate(m["trunk"] for m in P.make()[1])}
    for (i, j), r in zip(world["ask"]["trunks"], world["out"]["trunks"]):
        k = int(world["map"][j, i]) - 1
        want = max(0.08, kinds[k] * float(P.stand(i, j, 0, 0, 4.0)[3]))
        assert r == pytest.approx(want, abs=0.02), P.KINDS[k][0]


def test_each_water_has_its_own_level(world):
    lake, river, sea, land = world["out"]["levels"]
    assert lake == pytest.approx(world["lake"], abs=1e-3) and lake > T.SEA_Y + 3
    assert river == pytest.approx(world["river"], abs=0.02)
    assert sea == T.SEA_Y and land == T.SEA_Y


# ------------------------------------------------------------------ the hero's step
STEPS = r'''
extends SceneTree
func _initialize() -> void:
	_go()
func kerb(h: float, mesh: bool) -> StaticBody3D:
	var b := StaticBody3D.new(); var c := CollisionShape3D.new()
	if mesh:
		var f := PackedVector3Array()
		for i in 8:
			for j in range(-8, 8):
				var p := func(a, d): return Vector3(i + a, h, j + d)
				f.append_array([p.call(0, 0), p.call(1, 0), p.call(0, 1), p.call(1, 0), p.call(1, 1), p.call(0, 1)])
		for j in range(-8, 8):
			f.append_array([Vector3(0, h, j), Vector3(0, h, j + 1), Vector3(0, h - 0.7, j), Vector3(0, h, j + 1), Vector3(0, h - 0.7, j + 1), Vector3(0, h - 0.7, j)])
		var s := ConcavePolygonShape3D.new(); s.backface_collision = true; s.set_faces(f); c.shape = s
	else:
		var s := BoxShape3D.new(); s.size = Vector3(8, 1, 16); c.shape = s; c.position = Vector3(4, h - 0.5, 0)
	b.add_child(c); root.add_child(b); return b
func _go() -> void:
	var fb := StaticBody3D.new(); var fc := CollisionShape3D.new(); fc.shape = WorldBoundaryShape3D.new(); fb.add_child(fc); root.add_child(fb)
	var p = load("res://slice/mom_player.gd").new(); root.add_child(p); p.setup(Node3D.new())
	p.speeds["walk"] = 0.98; p.speeds["jog"] = 5.78; p.set_physics_process(true)
	await physics_frame
	var out := {"tries": 0, "stuck": [], "jump": 0.0, "over_wall": 0}
	for h in [0.10, 0.20, 0.34, 0.45]:
		for mesh in [false, true]:
			var s := kerb(h, mesh)
			for ang in [0.0, 25.0, 38.0]:
				for gait in ["jog", "walk"]:
					p.global_position = Vector3(-0.8, 0.02, 0.3); p.velocity = Vector3.ZERO; p.mode = "ground"; p.gait = gait; p.eased = Vector3.ZERO
					var dir := Vector3(cos(deg_to_rad(ang)), 0, sin(deg_to_rad(ang)))
					var n := 0
					var was: Vector3 = p.drawn_position()
					while n < 260 and p.global_position.x < 1.0:
						p.move_input = dir; await physics_frame; n += 1
						if n > 2:
							out.jump = maxf(out.jump, was.distance_to(p.drawn_position()))
						was = p.drawn_position()
					if h > 0.36:
						out.over_wall += int(n < 260 and absf(p.global_position.z) < 7.0)      # past its end is not over it
					else:
						out.tries += 1
						if n >= 260: out.stuck.append("%s %.2f m %d deg %s" % ["mesh" if mesh else "box", h, ang, gait])
			s.queue_free(); await physics_frame
	print("OUT ", JSON.stringify(out))
	quit()
'''


def test_the_hero_steps_up_every_kerb_and_no_wall(tmp_path):
    shutil.copytree(MAP / "godot" / "mom", tmp_path / "slice")
    out = json.loads(re.search(r"^OUT (.*)$", godot(tmp_path, STEPS), re.M).group(1))
    assert out["tries"] == 36 and out["stuck"] == [] and out["over_wall"] == 0
    assert out["jump"] < 0.20                                        # the drawn body does not hop: a jog is 0.096 m a tick
