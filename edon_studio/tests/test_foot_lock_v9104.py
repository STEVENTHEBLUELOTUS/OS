"""Foot lock in the Mom slice (Round 2, V9.10.4; ANM-07 wave 3's proposal, integrated).

Text checks of the wiring (pytest has no Godot); the measured result is the slice's own `foot_lock` check, run under
xvfb with Godot 4.4.1 (EDON_GODOT): Sprint 0.0458 with the lock vs 0.5093 without on Round 2's run. Failing-first: on
V9.10.3 (b1a2919) the slice shipped neither script, the player added no FootLock, and the slide measure read the
clip's pose (Godot restores the animated pose after each skeleton update, so a lock would not have shown there).
"""
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map_maker"))
MOM = ROOT / "map_maker" / "godot" / "mom"
import mom_slice  # noqa: E402


def test_the_slice_ships_the_foot_lock_and_touch_scripts():
    assert "foot_lock.gd" in mom_slice.SCRIPTS and "mom_touch.gd" in mom_slice.SCRIPTS
    for s in mom_slice.SCRIPTS:
        assert (MOM / s).is_file()


def test_foot_lock_is_a_skeleton_modifier_with_the_documented_knobs():
    src = (MOM / "foot_lock.gd").read_text()
    assert re.search(r"^extends SkeletonModifier3D", src, re.M)
    assert "func _process_modification()" in src
    for knob in ("lock_enabled", "max_knee_step_m", "blend_in_s", "blend_out_s", "reach_max", "shown", "planted"):
        assert re.search(rf"\bvar {knob}\b", src), knob
    assert re.search(r"var max_knee_step_m\s*:?=\s*0\.045", src)


def test_the_player_adds_the_lock_after_calibration():
    src = (MOM / "mom_player.gd").read_text()
    cal = src[src.index("func calibrate("):]
    cal = cal[:cal.index("\nfunc ", 1)]
    assert 'load("res://slice/foot_lock.gd")' in cal and "skel.add_child(foot_lock)" in cal
    assert cal.index("clip_ymin") < cal.index("foot_lock = load")        # the lock needs the calibration's floor


def test_the_slide_measure_reads_the_drawn_points_and_the_control_turns_the_lock_off():
    src = (MOM / "mom_slice.gd").read_text()
    ms = src[src.index("func _measure_slide()"):]
    ms = ms[:ms.index("\nfunc ", 1)]
    assert "fl.shown" in ms and "fl.planted" in ms
    assert "lock_enabled = false" in src and "lock_enabled = true" in src
    assert '_check("foot_lock"' in src and '_check("foot_slide_control"' in src
