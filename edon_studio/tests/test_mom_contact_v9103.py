"""V9.10.3 Round 1: the Mom slice's fixes, checked on the scripts' text (each check fails on the round's first
playthrough code) and, when a Godot 4.4.1 binary is named in EDON_GODOT, the contact rule run headless."""
import os
import re
import subprocess
from pathlib import Path

import pytest

MOM = Path(__file__).resolve().parent.parent / "map_maker" / "godot" / "mom"


def _src(name):
    return (MOM / name).read_text(encoding="utf-8")


def _func(src, name):
    m = re.search(r"^(static )?func " + name + r"\b.*?(?=^(static )?func |\Z)", src, re.S | re.M)
    assert m, name
    return m.group(0)


def test_calibration_uses_the_planted_point_not_the_ankle():
    # round 1: the ankle alone read the walk's toe-off as 30% slide (Walk_Loop clip_floor 0.31 at 0.83 m/s)
    p = _src("mom_player.gd")
    cal = _func(p, "calibrate")
    assert "contact_points()" in cal and "pick_contact(" in cal and "clip_ymin[c]" in cal
    assert "foot_points()" not in cal
    cp = _func(p, "contact_points")
    assert '"_ball"' in cp and '"_foot"' in cp
    assert 'find_bone("ball_l")' in p and 'find_bone("ball_r")' in p


def test_game_measures_slide_with_the_calibration_rule():
    # round 1: the lowest ankle on every tick (flight and toe-off included): the 1.45x control slid less than the
    # speed-matched walk (0.40 vs 0.48), so the measure did not measure the planted foot
    s = _src("mom_slice.gd")
    ms = _func(s, "_measure_slide")
    assert "PlayerScript.pick_contact(" in ms and "player.clip_ymin" in ms
    assert '"|turning"' in ms and "slide_air" in ms
    assert "foot_points()" not in ms


def test_clip_is_chosen_by_gait_and_the_sprint_is_faster_than_the_jog():
    # round 1: by speed thresholds; with the sprint clip measured slower than the jog, the jog speed picked the sprint
    p = _src("mom_player.gd")
    an = _func(p, "_animate")
    assert 'gait == "sprint"' in an and 'gait != "walk"' in an
    assert '(speeds["jog"] + speeds["sprint"]) * 0.5' not in an
    assert 'speeds["sprint"] = maxf(speeds["sprint"], speeds["jog"] * 1.15)' in _func(p, "calibrate")


def test_end_ride_drops_the_socket_rotation():
    # round 1: the hero left the trolley with the socket's basis: it walked at ~45 degrees to its facing (slide 1.43)
    er = _func(_src("mom_player.gd"), "end_ride")
    assert "Transform3D(Basis(), exit_pos)" in er


def test_npc_paint_finds_the_importer_default_material():
    # round 1: Godot gives a glTF primitive with no material a white StandardMaterial3D, so "no material" found 0
    pb = _func(_src("mom_slice.gd"), "_paint_bare")
    assert "get_active_material(i)" in pb and 'resource_name == ""' in pb and "albedo_texture == null" in pb


def test_reports_the_clip_floors_as_their_own_check():
    s = _src("mom_slice.gd")
    assert '_check("clip_floors"' in s and "<= 0.15" in s


GODOT = os.environ.get("EDON_GODOT", "")


@pytest.mark.skipif(not GODOT or not Path(GODOT).is_file(), reason="set EDON_GODOT to a Godot 4.4.1 binary")
def test_pick_contact_runs_in_godot(tmp_path):
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    (tmp_path / "mom_player.gd").write_bytes((MOM / "mom_player.gd").read_bytes())
    (tmp_path / "t.gd").write_text(
        "extends SceneTree\n"
        "func _init():\n"
        "\tvar P = load(\"res://mom_player.gd\")\n"
        "\tvar ymin = {\"l_foot\": 0.08, \"r_foot\": 0.08, \"l_ball\": 0.02, \"r_ball\": 0.02}\n"
        "\t# toe-off: the left ankle 6 cm up, the left ball 1 mm above its lowest; the right foot swinging\n"
        "\tvar toe = {\"l_foot\": Vector3(0, 0.14, 0), \"l_ball\": Vector3(0, 0.021, 0.1),"
        " \"r_foot\": Vector3(0, 0.30, 0), \"r_ball\": Vector3(0, 0.25, 0)}\n"
        "\t# flight: every candidate at least 5 cm over its lowest\n"
        "\tvar fly = {\"l_foot\": Vector3(0, 0.15, 0), \"l_ball\": Vector3(0, 0.08, 0),"
        " \"r_foot\": Vector3(0, 0.20, 0), \"r_ball\": Vector3(0, 0.12, 0)}\n"
        "\t# the same toe-off 2 m up a slope: heights are taken over the body origin\n"
        "\tvar up = {}\n"
        "\tfor k in toe:\n"
        "\t\tup[k] = toe[k] + Vector3(0, 2.0, 0)\n"
        "\tprint(\"PICK \", P.pick_contact(toe, 0.0, ymin, 0.035), \" \", P.pick_contact(fly, 0.0, ymin, 0.035),"
        " \" \", P.pick_contact(up, 2.0, ymin, 0.035), \" \", P.pick_contact(toe, 0.0, {}, 0.035), \" END\")\n"
        "\tquit()\n")
    r = subprocess.run([GODOT, "--headless", "--path", str(tmp_path), "--script", "res://t.gd"],
                       capture_output=True, text=True, timeout=120)
    line = [x for x in r.stdout.splitlines() if x.startswith("PICK ")]
    assert line, r.stdout + r.stderr
    assert line[0] == "PICK l_ball  l_ball  END"
