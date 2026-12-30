"""V9.14, island loop 4: the entrance gate (godot/isla/qa_casas.gd) says how a walk along a wall ended, run headless in Godot.

Runs when EDON_GODOT names a Godot 4.4.1 binary. The gate's own script tests one door; the hero's walks are played by a script,
so that each way a walk can end is there once: a wall 6 m wide, a door in it, and before it a lamp's pole that stands between the
gate's three rays. Until 12-30 the gate excused every walk that ended early when anything at all stood within 1.4 m, a jam half a
metre before the lamp and a fall too (found by the independent reviewer)."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

GODOT = os.environ.get("EDON_GODOT", "")
QA = Path(__file__).resolve().parent.parent / "map_maker" / "godot" / "isla" / "qa_casas.gd"
pytestmark = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")

HERO = '''
extends CharacterBody3D
const CAP_R := 0.215
var move_input := Vector3.ZERO
var step_ups := 0
'''
MAIN = '''
extends Node3D
var player
var plants = self
func solid_round(_at, _now) -> void: pass
func top(_x, _z) -> float: return 0.0
'''
BOT = '''
extends Node
var m
var rep := {"gates": {}}
var part := 0
var parts := 1
var along := []                    # how the two walks along the wall end: [metres got, metres fallen]
func _space() -> PhysicsDirectSpaceState3D: return m.get_world_3d().direct_space_state
func _touch(_d) -> String: return ""
func _gate(n: String, ok: bool, v) -> void: rep.gates[n] = ["PASS" if ok else "FAIL", v]
func _land(at: Vector3) -> Dictionary:
	m.player.global_position = at + Vector3(0, 0.95, 0)
	return {"floor": true}
func _drive(dir: Vector3, _gait: String, _s: float, until := Callable()) -> Dictionary:
	var p = m.player
	var end: Vector3 = p.global_position
	if absf(dir.x) > 0.5:
		var w: Array = along.pop_front()
		end += dir * w[0] - Vector3(0, w[1], 0)
	elif dir.z > 0.5:
		end.z = -0.215                  # against the door
	else:
		end += dir * 0.6                # away from it
	p.global_position = end
	if until.is_valid():
		until.call(p)
	return {"below": 0.0, "end": end}
'''
RUN = '''
extends SceneTree
func box(size: Vector3, at: Vector3) -> void:
	var b := StaticBody3D.new()
	var c := CollisionShape3D.new()
	c.shape = BoxShape3D.new()
	c.shape.size = size
	b.add_child(c)
	b.position = at
	root.add_child(b)
func _initialize() -> void:
	_go()
func _go() -> void:
	box(Vector3(6, 3, 0.2), Vector3(0, 1.5, 0.1))                    # the wall: its face at z 0, the hero comes from -z
	# two lamps' poles 13 cm beside the hero's middle: 1.3 m to the right, 0.9 m to the left (there it is stopped after 0.68 m)
	box(Vector3(0.06, 3, 0.06), Vector3(1.3, 1.5, -1.43))
	box(Vector3(0.06, 3, 0.06), Vector3(-0.9, 1.5, -1.43))
	var out := {}
	for k in CASES:
		var m = load("res://main.gd").new()
		m.player = load("res://hero.gd").new()
		m.add_child(m.player)
		root.add_child(m)
		var bot = load("res://bot.gd").new()
		bot.m = m
		bot.along = CASES[k].duplicate(true)
		root.add_child(bot)
		var qa = load("res://qa_casas.gd").new()
		qa.bot = bot
		qa.m = m
		await physics_frame
		await physics_frame
		await qa._door("town", m, {"building": 1, "at": Vector3.ZERO, "out": Vector3(0, 0, -1), "along": Vector3(1, 0, 0), "step": 0.0})
		if qa.has_method("_gates"):
			qa._gates()
		out[k] = {"along": qa.out.along, "said": qa.out.defects.map(func(d): return d[0]), "reached": qa.out.reached, "gate": bot.rep.gates.get("casas_along", ["none"])[0]}
	print("OUT ", JSON.stringify(out))
	quit()
'''
CASES = {                                                        # the walk to the left, the walk to the right
    "clear": [[1.1, 0.0], [1.1, 0.0]],
    "jam in thin air before the lamp": [[1.1, 0.0], [0.2, 0.0]],
    "stopped by the lamp": [[0.68, 0.0], [1.1, 0.0]],
    "a fall before the lamp": [[1.1, 0.0], [0.5, 1.4]],
    "a fall at the end of the way": [[1.1, 1.4], [1.1, 0.0]],
}


@pytest.fixture(scope="module")
def ends(tmp_path_factory):
    d = tmp_path_factory.mktemp("entradas")
    shutil.copy(QA, d)
    for n, t in (("hero", HERO), ("main", MAIN), ("bot", BOT), ("run", RUN.replace("for k in CASES", "var CASES = JSON.parse_string('%s')\n\tfor k in CASES" % json.dumps(CASES)))):
        (d / f"{n}.gd").write_text(t)
    (d / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--fixed-fps", "60", "--path", str(d), "--script", "res://run.gd"],
                       capture_output=True, text=True, timeout=120)
    assert "SCRIPT ERROR" not in r.stdout + r.stderr, (r.stdout + r.stderr)[-3000:]
    return json.loads(re.search(r"^OUT (.*)$", r.stdout, re.M).group(1))


def test_a_clear_way_is_gone_to_its_end(ends):
    e = ends["clear"]
    assert e["reached"] == 1 and e["along"]["walks"] == 2 and e["along"]["on"] == 2 and not e["said"] and e["gate"] == "PASS", e


def test_a_jam_in_thin_air_is_a_jam_whatever_stands_farther_on(ends):
    e = ends["jam in thin air before the lamp"]
    assert e["along"]["jammed"] == 1 and e["said"] == ["along"] and e["gate"] == "FAIL", e


def test_a_walk_a_lamp_stops_is_excused_and_counted_apart(ends):
    e = ends["stopped by the lamp"]
    assert e["along"]["met"] == 1 and e["along"]["in_the_way"] == 0 and e["along"]["jammed"] == 0 and not e["said"] and e["gate"] == "PASS", e


@pytest.mark.parametrize("which", ["a fall before the lamp", "a fall at the end of the way"])
def test_nothing_excuses_a_fall(ends, which):
    e = ends[which]
    assert e["along"]["fell"] == 1 and e["said"] == ["fell along"] and e["gate"] == "FAIL", e
