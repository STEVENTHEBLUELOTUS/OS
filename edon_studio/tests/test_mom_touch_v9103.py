"""V9.10.3 Round 2: touch controls and a HUD that wraps at phone width (Mom slice). The text checks fail on the
round 1 code; with EDON_GODOT set, the touch control and the HUD layout also run headless in Godot 4.4.1."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOM = ROOT / "map_maker" / "godot" / "mom"
sys.path.insert(0, str(ROOT / "map_maker"))
import mom_slice  # noqa: E402


def _src(name):
    return (MOM / name).read_text(encoding="utf-8")


def _func(src, name):
    m = re.search(r"^(static )?func " + name + r"\b.*?(?=^(static )?func |\Z)", src, re.S | re.M)
    assert m, name
    return m.group(0)


def test_the_slice_ships_the_touch_controls():
    # round 1 shipped mom_player.gd and mom_slice.gd only: a phone had no way to move the hero
    assert "mom_touch.gd" in mom_slice.SCRIPTS and (MOM / "mom_touch.gd").is_file()
    s = _src("mom_slice.gd")
    assert 'preload("res://slice/mom_touch.gd")' in s and '"--touch"' in s and "is_touchscreen_available()" in s


def test_each_finger_is_tracked_by_its_index_and_mouse_passes_through():
    t = _src("mom_touch.gd")
    inp = _func(t, "_input")
    assert "InputEventScreenTouch" in inp and "InputEventScreenDrag" in inp and "ev.index" in inp
    assert "MOUSE_FILTER_IGNORE" in _func(t, "layout")       # a desktop's right-drag camera still works


def test_keys_reads_the_touch_controls_and_buffers_a_tapped_jump():
    k = _func(_src("mom_slice.gd"), "_keys")
    for x in ("touch.stick()", 'touch.held("sprint")', 'touch.take("jump")', 'touch.take("use")', "touch.take_cam()",
              "jump_buf"):
        assert x in k, x
    # the stick picks a gait (walk or jog) rather than an in-between speed, so the clip's own speed is kept
    assert "touch.WALK_MAX" in k and "touch.DEAD" in k


def test_the_hud_wraps_and_a_probe_checks_it_fits():
    # round 1 run 3: the phone shots (390 px) cut the errand lines; the HUD label had no wrap and no width
    s = _src("mom_slice.gd")
    assert "AUTOWRAP_WORD_SMART" in _func(s, "_label")
    mh = _func(s, "_make_hud")
    assert "hud_layout(" in mh and "hud.size = " in mh and "prompt.size = " in mh
    pr = _func(s, "_layout_probe")
    assert '_check("hud_fits"' in pr and '_check("prompt_fits"' in pr and "_hud(true)" in pr


def test_the_prompt_names_the_touch_button():
    up = _func(_src("mom_slice.gd"), "_update_prompt")
    assert '"E - ' not in up and "use_key + " in up


def test_runner_starts_the_touch_test_and_the_touch_play_test(tmp_path, monkeypatch):
    calls = []

    class R:
        returncode = 0
        stdout = stderr = ""

    def fake(cmd, **kw):
        calls.append(cmd)
        return R()

    monkeypatch.setattr(mom_slice.subprocess, "run", fake)
    (tmp_path / "project").mkdir()
    mom_slice.run(tmp_path, "godot", "390x844", "tp", touch_test=True)
    mom_slice.run(tmp_path, "godot", "390x844", "ph", touch=True)
    mom_slice.run(tmp_path, "godot")                          # the Python default keeps round 1's play test
    play = [c for c in calls if "xvfb-run" in c]
    assert "--mom-touch-test" in play[0] and "--mom-play-test" not in play[0]
    assert "--mom-play-test" in play[1] and "--touch" in play[1]
    assert "--mom-play-test" in play[2] and "--touch" not in play[2] and "1280x720" in play[2]


GODOT = os.environ.get("EDON_GODOT", "")
HUD_TEXT = ("LOS MANDADOS DE MAMI\\n[ ] Toma el trolley en la parada (ride the trolley)\\n"
            "[ ] Compra el pan en el colmado (get bread at the colmado)\\n"
            "[ ] Llevale el pan a tio, el salvavidas (bring it to the lifeguard)\\n"
            "[ ] Nada hasta la boya (swim to the buoy)\\nLlevas: pan")

T_GD = """extends SceneTree

func tch(i, p, down):
	var e := InputEventScreenTouch.new()
	e.index = i
	e.position = p
	e.pressed = down
	return e

func drg(i, p):
	var e := InputEventScreenDrag.new()
	e.index = i
	e.position = p
	return e

func ok(name, cond, val):
	print(("OK " if cond else "BAD ") + name + " " + str(val))

func _initialize():
	var T = load("res://slice/mom_touch.gd")
	var c = T.new()
	root.add_child(c)
	c.layout(Vector2(390, 844))
	var sb: Vector2 = c.stick_base
	var R: float = c.radius
	c._input(tch(0, sb, true))
	c._input(drg(0, sb + Vector2(0, -R)))
	ok("stick_forward", c.stick().distance_to(Vector2(0, 1)) < 1e-4, c.stick())
	c._input(tch(1, c.buttons["jump"]["center"], true))
	ok("jump_edge_once", c.take("jump") and not c.take("jump"), "")
	ok("stick_kept_with_second_finger", c.stick().distance_to(Vector2(0, 1)) < 1e-4, c.stick())
	c._input(tch(1, c.buttons["jump"]["center"], false))
	c._input(tch(2, c.buttons["sprint"]["center"], true))
	ok("sprint_held", c.held("sprint"), "")
	c._input(tch(2, c.buttons["sprint"]["center"], false))
	ok("sprint_released", not c.held("sprint"), "")
	c._input(tch(3, Vector2(292, 295), true))
	c._input(drg(3, Vector2(192, 295)))
	var cd = c.take_cam()
	ok("camera_drag", cd.distance_to(Vector2(-100, 0)) < 1e-4 and c.take_cam() == Vector2.ZERO, cd)
	ok("camera_not_stick", c.stick().distance_to(Vector2(0, 1)) < 1e-4, c.stick())
	c._input(tch(3, Vector2(192, 295), false))
	c._input(tch(0, sb + Vector2(0, -R), false))
	ok("stick_released", c.stick().length() < 1e-6 and c.stick_finger == -1, c.stick())
	c._input(tch(5, sb, true))
	c._input(drg(5, sb + Vector2(3.0 * R, 0)))
	ok("stick_clamped", absf(c.stick().length() - 1.0) < 1e-4, c.stick())
	c._input(tch(5, sb, false))
	var rs: Dictionary = c.rects()
	var screen := Rect2(0, 0, 390, 844)
	var inside := true
	for k in rs:
		inside = inside and screen.encloses(rs[k])
	ok("controls_on_screen", inside and not rs["use"].intersects(rs["jump"]) and not rs["stick"].intersects(rs["use"]), rs)
	var S = load("res://slice/mom_slice.gd")
	var labels := []
	for vs in [Vector2(390, 844), Vector2(844, 390), Vector2(1280, 720), Vector2(2048, 1536)]:
		var lay: Dictionary = S.hud_layout(vs, vs.y - 180.0)
		var l := Label.new()
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		l.add_theme_font_size_override("font_size", lay["hud_font"])
		l.position = lay["hud_pos"]
		l.size = Vector2(lay["hud_w"], 0)
		l.text = "%s"
		root.add_child(l)
		labels.append([vs, l])
	var old := Label.new()
	old.position = Vector2(14, 10)
	old.add_theme_font_size_override("font_size", 18)
	old.text = "%s"
	root.add_child(old)
	await process_frame
	await process_frame
	for x in labels:
		ok("hud_fits_%%dx%%d" %% [int(x[0].x), int(x[0].y)], Rect2(Vector2.ZERO, x[0]).encloses(x[1].get_rect()), x[1].get_rect())
	ok("old_hud_cut_at_390", not Rect2(0, 0, 390, 844).encloses(old.get_rect()), old.get_rect())
	print("END")
	quit()
""" % (HUD_TEXT, HUD_TEXT)


@pytest.mark.skipif(not GODOT or not Path(GODOT).is_file(), reason="set EDON_GODOT to a Godot 4.4.1 binary")
def test_touch_control_and_hud_layout_run_in_godot(tmp_path):
    (tmp_path / "project.godot").write_text('config_version=5\n[application]\nconfig/name="t"\n')
    (tmp_path / "slice").mkdir()
    for s in mom_slice.SCRIPTS:
        (tmp_path / "slice" / s).write_bytes((MOM / s).read_bytes())
    (tmp_path / "t.gd").write_text(T_GD)
    r = subprocess.run([GODOT, "--headless", "--path", str(tmp_path), "-s", "res://t.gd"], capture_output=True,
                       text=True, timeout=120)
    out = r.stdout + r.stderr
    lines = [x for x in out.splitlines() if x.startswith(("OK ", "BAD "))]
    assert "END" in out, out[-2000:]
    assert not [x for x in lines if x.startswith("BAD ")], json.dumps(lines, indent=1)
    assert len(lines) == 15, json.dumps(lines, indent=1)      # 10 touch checks, 4 sizes, the old HUD cut at 390 px
