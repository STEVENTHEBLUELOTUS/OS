"""Synthetic skinned rigs with known animation and skin defects, for the fluidity audit (V9.7). No pytest needed.

chain_glb(): a 1.2 m vertical tube (a spine or tentacle) on a chain of six bones. Raw weights overlap along the chain
(a Gaussian per bone, so about five bones touch every vertex and the plain and continuous top-4 differ), and a looping
2 s "Wave" clip with keys at 30 per second bends every joint around Z. Each option injects one defect:
  top4="plain" | "continuous" | "rigid" (one bone per vertex: hard hinges)
  interp="STEP" | "CUBICSPLINE", rate=keys per second, flips=True (every other key stored as -q, the same rotation),
  jitter_deg (noise on every key), pop_deg (the last key is off, so the loop jumps), stretch (a joint's offset
  animated: the bone changes length), seam_mismatch (the UV-seam copies of the seam column get other weights).
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_fit_rig as fr  # noqa: E402
import fitrig_synth as fs  # noqa: E402


def tube(length=1.2, radius=0.06, rings=49, seg=16, ring_jitter=0.35, seed=7):
    """Vertical tube along +Y, closed with fan caps, outward winding. The first column is duplicated (a UV seam,
    as exporters split it). Inner rings are moved by up to ring_jitter of their spacing (fixed seed), as on a real
    mesh, so no ring sits exactly where two bones swap rank. Returns (V, F, seam_copy)."""
    cols = seg + 1
    V = []
    ys = np.linspace(0.0, length, rings)
    if ring_jitter and rings > 2:
        step = length / (rings - 1)
        ys[1:-1] += ring_jitter * step * np.random.default_rng(seed).uniform(-1, 1, rings - 2)
    for y in ys:
        for i in range(cols):
            a = 2 * math.pi * (i % seg) / seg
            V.append((radius * math.cos(a), y, radius * math.sin(a)))
    F = []
    for r in range(rings - 1):
        for i in range(seg):
            a, b = r * cols + i, r * cols + i + 1
            c, d = a + cols, b + cols
            F += [(a, c, b), (b, c, d)]
    cb, ct = len(V), len(V) + 1
    V += [(0.0, 0.0, 0.0), (0.0, length, 0.0)]
    top = (rings - 1) * cols
    for i in range(seg):
        F += [(cb, i, i + 1), (ct, top + i + 1, top + i)]
    seam_copy = np.array([r * cols + seg for r in range(rings)])
    return np.array(V, float), np.array(F, np.int64), seam_copy


def _wave(n_bones, times, amp_deg, phase=0.9):
    """Angle (radians) of every joint at every time: a travelling wave, period 2 s (loops)."""
    k = np.arange(n_bones)[None, :]
    a = math.radians(amp_deg) * np.sin(2 * math.pi * times[:, None] / 2.0 + phase * k)
    a[:, 0] = 0.0                                  # the base joint stays put
    return a


def chain_glb(n_bones=6, length=1.2, radius=0.06, rings=49, seg=16, sigma_bones=1.1, top4="continuous", ring_jitter=0.35,
              interp="LINEAR", rate=30, flips=False, jitter_deg=0.0, pop_deg=0.0, stretch=0.0,
              seam_mismatch=0.0, amp_deg=25.0, seed=0, extra_clip=None, names=None):
    V, F, seam_copy = tube(length, radius, rings, seg, ring_jitter)
    bl = length / n_bones
    heads = np.array([(0.0, k * bl, 0.0) for k in range(n_bones)])
    centres = heads[:, 1] + bl / 2
    D = np.exp(-((V[:, 1:2] - centres[None, :]) / (sigma_bones * bl)) ** 2)
    if top4 == "rigid":
        D = np.eye(n_bones)[np.clip((V[:, 1] / bl).astype(int), 0, n_bones - 1)]
    D = D / D.sum(1, keepdims=True)
    J, W = fr.top4(np.pad(D, ((0, 0), (0, max(0, 5 - n_bones)))), "plain" if top4 == "rigid" else top4)
    if seam_mismatch:
        Ds = np.exp(-((V[seam_copy, 1:2] + seam_mismatch - centres[None, :]) / (sigma_bones * bl)) ** 2)
        Js, Ws = fr.top4(Ds / Ds.sum(1, keepdims=True), "continuous")
        J[seam_copy], W[seam_copy] = Js, Ws
    names = list(names) if names else [f"seg_{k + 1:02d}" for k in range(n_bones)]
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
         "nodes": [{"name": "Body", "mesh": 0, "skin": 0}, {"name": "Armature", "children": [2]}],
         "meshes": [], "accessors": [], "bufferViews": [], "skins": [], "animations": []}
    chunks = []
    pa = fs._acc(g, chunks, V.astype("<f4"), 5126, "VEC3", 34962, True)
    ja = fs._acc(g, chunks, J.astype("<u1"), 5121, "VEC4", 34962)
    wa = fs._acc(g, chunks, W.astype("<f4"), 5126, "VEC4", 34962)
    ia = fs._acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "Body", "primitives": [{"attributes": {"POSITION": pa, "JOINTS_0": ja,
                                                                       "WEIGHTS_0": wa}, "indices": ia}]})
    for k, n in enumerate(names):
        node = {"name": n, "translation": [0.0, 0.0 if k == 0 else bl, 0.0]}
        if k + 1 < n_bones:
            node["children"] = [3 + k]
        g["nodes"].append(node)
    ibm = np.tile(np.eye(4), (n_bones, 1, 1))
    ibm[:, :3, 3] = -heads
    g["skins"].append({"joints": [2 + k for k in range(n_bones)], "skeleton": 2,
                       "inverseBindMatrices": fs._acc(g, chunks, ibm.transpose(0, 2, 1).reshape(-1, 16)
                                                      .astype("<f4"), 5126, "MAT4")})
    rng = np.random.default_rng(seed)
    times = np.linspace(0.0, 2.0, int(round(2.0 * rate)) + 1)
    ang = _wave(n_bones, times, amp_deg)
    if jitter_deg:
        ang[:, 1:] += np.radians(jitter_deg) * rng.standard_normal(ang[:, 1:].shape)
    if pop_deg:
        ang[-1, 1:] += math.radians(pop_deg)
    q = np.zeros(ang.shape + (4,))
    q[..., 2], q[..., 3] = np.sin(ang / 2), np.cos(ang / 2)
    if flips:
        q[1::2] *= -1
    ta = fs._acc(g, chunks, times.astype("<f4"), 5126, "SCALAR", bounds=True)
    samplers, channels = [], []
    for k in range(1, n_bones):
        vals = q[:, k]
        if interp == "CUBICSPLINE":                       # tangents from the analytic derivative (radians / s)
            da = np.gradient(ang[:, k], times)
            dq = np.zeros_like(vals)
            dq[:, 2], dq[:, 3] = np.cos(ang[:, k] / 2) * da / 2, -np.sin(ang[:, k] / 2) * da / 2
            vals = np.stack([dq, vals, dq], 1).reshape(-1, 4)
        out = fs._acc(g, chunks, vals.astype("<f4"), 5126, "VEC4")
        samplers.append({"input": ta, "output": out, "interpolation": interp})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": 2 + k, "path": "rotation"}})
    if stretch:
        k = n_bones // 2
        off = np.zeros((len(times), 3))
        off[:, 1] = bl * (1 + stretch * np.sin(2 * math.pi * times / 2.0))
        out = fs._acc(g, chunks, off.astype("<f4"), 5126, "VEC3")
        samplers.append({"input": ta, "output": out, "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": 2 + k, "path": "translation"}})
    g["animations"].append({"name": "Wave", "samplers": samplers, "channels": channels})
    if extra_clip:
        g["animations"].append(extra_clip(g, chunks, n_bones))
    return fs._glb(g, chunks)


def hold_clip(g, chunks, n_bones):
    """A one-key pose clip (every joint bent 10 degrees): a pose hold, not motion."""
    ta = fs._acc(g, chunks, np.array([0.0], "<f4"), 5126, "SCALAR", bounds=True)
    samplers, channels = [], []
    a = math.radians(10) / 2
    for k in range(1, n_bones):
        out = fs._acc(g, chunks, np.array([[0, 0, math.sin(a), math.cos(a)]], "<f4"), 5126, "VEC4")
        samplers.append({"input": ta, "output": out, "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": 2 + k, "path": "rotation"}})
    return {"name": "Hold", "samplers": samplers, "channels": channels}
