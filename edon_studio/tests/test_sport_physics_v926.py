"""V9.2.6 sport lab: projectile flight, bounces, launch solvers and the S5 track checks."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sport_lab"))
import sport_physics as sp  # noqa: E402


def test_free_flight_matches_closed_form():
    f = sp.Flight([0, 0, 2.0], [3.0, 1.0, 4.0], radius=0.11, restitution=0.8, horizon=0.5)
    for t in (0.0, 0.1, 0.37):
        p, v = f.state(t)
        assert np.allclose(p, [3 * t, t, 2.0 + 4 * t - 0.5 * sp.G * t * t], atol=1e-12)
        assert np.allclose(v, [3.0, 1.0, 4.0 - sp.G * t], atol=1e-12)


def test_bounce_restitution_and_rebound_height():
    r, e, drop = 0.12, 0.83, 1.8                       # ball bottom dropped from 1.8 m
    f = sp.Flight([0, 0, drop + r], [0, 0, 0], radius=r, restitution=e, horizon=3.0)
    b = f.bounces[0]
    assert b["v_out"][2] == pytest.approx(-e * b["v_in"][2], rel=1e-12)
    t_apex = b["t"] + b["v_out"][2] / sp.G
    assert f.state(t_apex)[0][2] - r == pytest.approx(e * e * drop, rel=1e-9)
    assert sp.bounce_check(f.bounces, e)["pass"]


def test_bounce_check_flags_wrong_restitution():
    f = sp.Flight([0, 0, 1.0], [1.0, 0, 0], radius=0.11, restitution=0.6, horizon=2.0)
    assert not sp.bounce_check(f.bounces, 0.8)["pass"]


def test_launch_for_speed_reaches_target_and_out_of_range():
    p0, target = np.array([0.0, 0.0, 0.11]), np.array([11.0, -1.5, 1.0])
    v0 = sp.solve_launch_for_speed(p0, target, 18.0)
    assert np.linalg.norm(v0) == pytest.approx(18.0)
    f = sp.Flight(p0, v0, radius=0.11, restitution=0.8, horizon=2.0)
    t = sp.crossing_time(f, 0, 11.0, 0.0, 2.0)
    assert np.allclose(f.state(t)[0], target, atol=1e-6)
    assert sp.solve_launch_for_speed(p0, target, 5.0) is None


def test_launch_for_time_reaches_target():
    p0, target = np.array([0.2, 0.1, 2.3]), np.array([4.4, 0.0, 3.05])
    v0 = sp.solve_launch_for_time(p0, target, 1.0)
    f = sp.Flight(p0, v0, radius=0.12, restitution=0.83, horizon=1.5)
    assert np.allclose(f.state(1.0)[0], target, atol=1e-9)


def test_second_difference_check_passes_physics_and_catches_a_kink():
    fps = 60
    f = sp.Flight([0, 0, 1.0], [2.0, 0, 3.0], radius=0.11, restitution=0.8, horizon=2.0)
    times = np.arange(0, 2.0, 1 / fps)
    pos = np.array([f.state(t)[0] for t in times])
    ok = sp.second_difference_check(times, pos, [b["t"] for b in f.bounces])
    assert ok["max_error_m"] < 1e-9 and ok["pass"]
    pos[30, 2] += 0.005
    bad = sp.second_difference_check(times, pos, [b["t"] for b in f.bounces])
    assert not bad["pass"] and bad["max_error_m"] > 0.009


def test_floor_check_and_launch_ratio():
    assert sp.floor_check(np.array([[0, 0, 0.11], [0, 0, 0.109]]), 0.11)["pass"]
    assert not sp.floor_check(np.array([[0, 0, 0.105]]), 0.11)["pass"]
    ratio, angle = sp.launch_ratio([0, 12.0, 0], [0, 10.0, 0])
    assert ratio == pytest.approx(1.2) and angle == pytest.approx(0.0)
    ratio, angle = sp.launch_ratio([1.0, 1.0, 0], [1.0, 0, 0])
    assert angle == pytest.approx(45.0)


def test_bat_ball_exit_speed_collision_efficiency():
    assert sp.bat_ball_exit_speed(30.0, 25.0) == pytest.approx(0.2 * 30 + 1.2 * 25)


def test_dribble_cycle_solver_returns_to_catch_height():
    r, e = 0.12, 0.83
    z_r, z_c, T = 0.66, 0.80, 26 / 60
    v0 = sp.solve_dribble_push(z_r, z_c, T, r, e)
    f = sp.Flight([0, 0, z_r], [0, 0, -v0], radius=r, restitution=e, horizon=1.0)
    p, v = f.state(T)
    assert p[2] == pytest.approx(z_c, abs=1e-6) and v[2] > 0 and len(f.bounces) >= 1
    assert f.bounces[0]["t"] < T
