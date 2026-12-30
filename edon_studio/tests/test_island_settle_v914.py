"""V9.14, island loop 4: the QA bot waits for a city by the clock, not by frames, run headless in Godot.

`settle_at` waited 6,000 frames for the city round a place. With nothing drawn that many pass in about a second, and with four
processes loading at once Mayaguez's new buildings took longer: two of four parts of a run went on without the city. Here a
city that is up after two and a half seconds must be waited for. Runs when EDON_GODOT names a Godot 4.4.1 binary."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

GODOT = os.environ.get("EDON_GODOT", "")
SRC = Path(__file__).resolve().parent.parent / "map_maker" / "godot"
pytestmark = pytest.mark.skipif(not (GODOT and Path(GODOT).is_file()), reason="EDON_GODOT does not name a Godot binary")

SCENE = r'''
extends "res://play/island_play.gd"
class City extends Node:
	var building := "mayaguez"
class Ground extends Node:
	func sync() -> void: pass
var t0 := 0
func _ready() -> void:
	player = CharacterBody3D.new()
	streamer = City.new()
	ground = Ground.new()
	for n in [player, streamer, ground]:
		add_child(n)
	t0 = Time.get_ticks_msec()
	var f0 := Engine.get_process_frames()
	await settle_at(10.0, 20.0)
	print("OUT up=%s ms=%d frames=%d" % [streamer.building == "", Time.get_ticks_msec() - t0, Engine.get_process_frames() - f0])
	get_tree().quit()
func _process(_dt: float) -> void:
	if t0 > 0 and Time.get_ticks_msec() - t0 > 2500:
		streamer.building = ""
func _physics_process(_dt: float) -> void: pass
func near_shown() -> bool: return true
'''


def test_the_bot_waits_for_a_city_by_the_clock(tmp_path):
    shutil.copytree(SRC / "island", tmp_path / "play")
    shutil.copytree(SRC / "mom", tmp_path / "slice")
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\nrun/main_scene="res://t.tscn"\n')
    (tmp_path / "t.gd").write_text(SCENE)
    (tmp_path / "t.tscn").write_text('[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://t.gd" id="1"]\n'
                                     '[node name="t" type="Node3D"]\nscript = ExtResource("1")\n')
    r = subprocess.run([GODOT, "--headless", "--audio-driver", "Dummy", "--fixed-fps", "60", "--path", str(tmp_path)],
                       capture_output=True, text=True, timeout=60, env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")})
    said = r.stdout + r.stderr
    got = re.search(r"^OUT up=(\w+) ms=(\d+) frames=(\d+)$", said, re.M)
    assert got and "SCRIPT ERROR" not in said, said[-3000:]
    assert got[1] == "true" and int(got[2]) < 10000, got[0]
