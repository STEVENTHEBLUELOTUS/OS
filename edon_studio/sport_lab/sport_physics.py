"""EDON sport lab physics (V9.2.6): projectile flight with floor bounces, launch solvers, track checks.

Pure Python/NumPy (no Blender), so it is unit-tested directly. Stated simplifications: no air drag, no
spin, a rigid floor at z = 0, fixed restitution per ball (illustrative values, not measured).
"""
import math

import numpy as np

G = 9.81
BALLS = {
    "soccer": {"radius": 0.110, "restitution": 0.80},
    "basketball": {"radius": 0.120, "restitution": 0.83},
    "baseball": {"radius": 0.0366, "restitution": 0.50},
}
BAT_Q = 0.2            # bat-ball collision efficiency: v_out = q * v_pitch + (1 + q) * v_bat


def _acc(g):
    return np.array([0.0, 0.0, -g])


class Flight:
    """Projectile motion from (p0, v0) at time t0, bouncing on the floor (ball centre at z = radius).

    Bounces keep the horizontal velocity and scale the vertical one by -restitution. Once a rebound is
    slower than `rest_speed` the ball rolls on at constant horizontal velocity (no friction)."""

    def __init__(self, p0, v0, radius, restitution, horizon, t0=0.0, g=G, rest_speed=0.05, max_bounces=60):
        self.r, self.e, self.g, self.t0 = float(radius), float(restitution), float(g), float(t0)
        a = _acc(g)
        t, p, v = float(t0), np.array(p0, dtype=float), np.array(v0, dtype=float)
        if p[2] < self.r - 1e-9:
            raise ValueError("ball starts below the floor")
        self.segments, self.bounces = [], []
        end = t0 + horizon
        while True:
            if len(self.bounces) >= max_bounces:
                self.segments.append((t, p, np.array([v[0], v[1], 0.0]), True))
                break
            self.segments.append((t, p, v, False))
            dz = max(p[2] - self.r, 0.0)
            tau = (v[2] + math.sqrt(v[2] * v[2] + 2 * g * dz)) / g
            if tau <= 1e-12 or t + tau > end:
                break
            v_in = v + a * tau
            p_hit = p + v * tau + 0.5 * a * tau * tau
            p_hit[2] = self.r
            v_out = np.array([v_in[0], v_in[1], -self.e * v_in[2]])
            self.bounces.append({"t": t + tau, "p": p_hit, "v_in": v_in, "v_out": v_out})
            t, p, v = t + tau, p_hit, v_out
            if v_out[2] < rest_speed:
                self.segments.append((t, p, np.array([v[0], v[1], 0.0]), True))
                break

    def state(self, t):
        seg = self.segments[0]
        for s in self.segments:
            if s[0] <= t + 1e-15:
                seg = s
        ts, p, v, rolling = seg
        tau = t - ts
        if rolling:
            return p + v * tau, v.copy()
        a = _acc(self.g)
        return p + v * tau + 0.5 * a * tau * tau, v + a * tau


def solve_launch_for_time(p0, target, T, g=G):
    """Launch velocity that puts the ball at `target` after T seconds (no bounce in between)."""
    p0, target = np.asarray(p0, float), np.asarray(target, float)
    return (target - p0 - 0.5 * _acc(g) * T * T) / T


def solve_launch_for_speed(p0, target, speed, g=G, lob=False):
    """Launch velocity of the given speed that passes through `target` (low arc unless lob); None if out of range."""
    p0, target = np.asarray(p0, float), np.asarray(target, float)
    dv = target[:2] - p0[:2]
    d, h, s2 = float(np.linalg.norm(dv)), float(target[2] - p0[2]), speed * speed
    disc = s2 * s2 - g * (g * d * d + 2 * h * s2)
    if disc < 0 or d < 1e-9:
        return None
    th = math.atan((s2 + (1 if lob else -1) * math.sqrt(disc)) / (g * d))
    u = dv / d
    return speed * np.array([math.cos(th) * u[0], math.cos(th) * u[1], math.sin(th)])


def solve_dribble_push(z_release, z_catch, T, radius, restitution, g=G):
    """Downward release speed so a ball released at z_release bounces once and is back at z_catch, rising,
    exactly T seconds later."""
    def flight_time(v0):
        vi = math.sqrt(v0 * v0 + 2 * g * (z_release - radius))
        u = restitution * vi
        return (vi - v0) / g + (u - math.sqrt(max(u * u - 2 * g * (z_catch - radius), 0.0))) / g
    u_min = math.sqrt(2 * g * (z_catch - radius))
    lo = math.sqrt(max((u_min / restitution) ** 2 - 2 * g * (z_release - radius), 0.0))
    hi = 60.0
    if flight_time(lo) < T or flight_time(hi) > T:
        raise ValueError("no dribble push reaches the catch height at that time")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if flight_time(mid) > T else (lo, mid)
    return 0.5 * (lo + hi)


def crossing_time(flight, axis, value, t_lo, t_hi, step=1e-3):
    """First time in [t_lo, t_hi] at which the ball centre's coordinate `axis` crosses `value`; None if never."""
    def f(t):
        return flight.state(t)[0][axis] - value
    a, fa = t_lo, f(t_lo)
    while a < t_hi:
        b = min(a + step, t_hi)
        fb = f(b)
        if fa == 0:
            return a
        if fa * fb <= 0:
            for _ in range(80):
                m = 0.5 * (a + b)
                fm = f(m)
                a, fa, b = (m, fm, b) if fa * fm > 0 else (a, fa, m)
            return 0.5 * (a + b)
        a, fa = b, fb
    return None


def bat_ball_exit_speed(v_pitch, v_bat, q=BAT_Q):
    return q * v_pitch + (1 + q) * v_bat


def launch_ratio(v_launch, v_striker):
    """(|v_launch| / |v_striker|, angle between them in degrees)."""
    a, b = np.asarray(v_launch, float), np.asarray(v_striker, float)
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    cos = float(np.clip(a @ b / (na * nb), -1.0, 1.0)) if na and nb else 1.0
    return (na / nb if nb else float("inf")), math.degrees(math.acos(cos))


def second_difference_check(times, positions, bounce_times, g=G, tol=1e-3, mask=None):
    """S5: free-flight samples obey gravity. Triples spanning a bounce, or outside `mask`, are skipped."""
    times, pos = np.asarray(times, float), np.asarray(positions, float)
    dt = times[1] - times[0]
    if np.abs(np.diff(times) - dt).max() > 1e-9:
        raise ValueError("samples must be evenly spaced")
    a = _acc(g)
    worst, wi, n = 0.0, None, 0
    for i in range(1, len(times) - 1):
        if mask is not None and not (mask[i - 1] and mask[i] and mask[i + 1]):
            continue
        if any(times[i - 1] - 1e-9 <= tb <= times[i + 1] + 1e-9 for tb in bounce_times):
            continue
        err = float(np.linalg.norm(pos[i + 1] - 2 * pos[i] + pos[i - 1] - a * dt * dt))
        n += 1
        if err > worst:
            worst, wi = err, i
    return {"max_error_m": worst, "worst_index": wi, "triples_checked": n, "tolerance_m": tol,
            "pass": n > 0 and worst <= tol}


def bounce_check(bounces, restitution, tol=0.01):
    """S5: every bounce keeps horizontal velocity and scales vertical velocity by -restitution (within tol)."""
    worst = 0.0
    ok = True
    for b in bounces:
        vin, vout = np.asarray(b["v_in"], float), np.asarray(b["v_out"], float)
        h_err = float(np.linalg.norm(vout[:2] - vin[:2]))
        v_err = abs(vout[2] + restitution * vin[2]) / max(abs(restitution * vin[2]), 1e-12)
        ok &= h_err <= 1e-9 + tol * float(np.linalg.norm(vin[:2])) and v_err <= tol
        worst = max(worst, v_err)
    return {"bounces": len(bounces), "worst_relative_error": worst, "tolerance": tol, "pass": bool(ok)}


def floor_check(positions, radius, tol=0.002):
    """S5: the ball centre never sinks more than `tol` below its radius above the floor."""
    low = float(np.asarray(positions, float)[:, 2].min() - radius)
    return {"lowest_clearance_m": low, "tolerance_m": tol, "pass": low >= -tol}
