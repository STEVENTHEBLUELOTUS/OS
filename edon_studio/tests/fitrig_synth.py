"""Synthetic capsule figures for the V9.2.11 fitted-rig tests (no private template needed).

template_glb(): a T-pose template with production joint names, a rigidly skinned capsule body and two
clips ("TPose": every joint at rest; "Wave": the left upper arm raised).
character_glb(drop, scale, arm_scale): a static A-pose figure built from the same capsules (arms
hanging `drop` degrees below horizontal) plus its ground-truth joint positions.
"""
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edon_gltf_fix import write_glb  # noqa: E402

JOINTS = [  # name, parent, T-pose position (metres, +Y up, facing +Z)
    ("root", None, (0, 0, 0)), ("pelvis", "root", (0, 0.95, 0)), ("spine_01", "pelvis", (0, 1.06, 0)),
    ("spine_02", "spine_01", (0, 1.18, 0)), ("spine_03", "spine_02", (0, 1.31, 0)),
    ("neck_01", "spine_03", (0, 1.48, 0)), ("Head", "neck_01", (0, 1.57, 0))]
for s, sg in (("l", 1), ("r", -1)):
    JOINTS += [(f"clavicle_{s}", "spine_03", (0.03 * sg, 1.45, 0.03)), (f"upperarm_{s}", f"clavicle_{s}", (0.19 * sg, 1.44, 0)),
               (f"lowerarm_{s}", f"upperarm_{s}", (0.46 * sg, 1.44, 0)), (f"hand_{s}", f"lowerarm_{s}", (0.73 * sg, 1.44, 0)),
               (f"middle_01_{s}", f"hand_{s}", (0.82 * sg, 1.44, 0)), (f"middle_02_{s}", f"middle_01_{s}", (0.865 * sg, 1.44, 0)),
               (f"middle_03_{s}", f"middle_02_{s}", (0.895 * sg, 1.44, 0)),
               (f"middle_04_leaf_{s}", f"middle_03_{s}", (0.92 * sg, 1.44, 0)),
               (f"thigh_{s}", "pelvis", (0.09 * sg, 0.93, 0)), (f"calf_{s}", f"thigh_{s}", (0.09 * sg, 0.53, 0)),
               (f"foot_{s}", f"calf_{s}", (0.09 * sg, 0.10, -0.03)), (f"ball_{s}", f"foot_{s}", (0.09 * sg, 0.02, 0.11)),
               (f"ball_leaf_{s}", f"ball_{s}", (0.09 * sg, 0.02, 0.19))]
NAMES = [j[0] for j in JOINTS]
POS = {n: np.array(p, float) for n, _, p in JOINTS}
ARM = ("upperarm", "lowerarm", "hand", "middle_01")


def capsule(a, b, r, rings=10, seg=14):
    """Closed tube from a to b (flat caps): vertices, triangles."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    d /= np.linalg.norm(d)
    u = np.cross(d, [0, 0, 1.0] if abs(d[2]) < 0.9 else [1.0, 0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    V = []
    for i in range(rings + 1):
        c = a + (b - a) * i / rings
        for k in range(seg):
            t = 2 * math.pi * k / seg
            V.append(c + r * (math.cos(t) * u + math.sin(t) * v))
    V += [a, b]
    F = []
    for i in range(rings):
        for k in range(seg):
            p, q = i * seg + k, i * seg + (k + 1) % seg
            F += [(p, q, q + seg), (p, q + seg, p + seg)]
    ca, cb = len(V) - 2, len(V) - 1
    for k in range(seg):
        F += [(ca, (k + 1) % seg, k), (cb, rings * seg + k, rings * seg + (k + 1) % seg)]
    return np.array(V), np.array(F)


def _parts(pos, arm_dir=None, scale=1.0):
    """(start, end, radius, bone) capsules of the figure for joint positions `pos`."""
    P = pos
    out = [((0, 0.86, 0), (0, 1.0, 0), 0.14, "pelvis"), ((0, 1.0, 0), (0, 1.12, 0), 0.14, "spine_01"),
           ((0, 1.12, 0), (0, 1.25, 0), 0.15, "spine_02"), ((0, 1.25, 0), (0, 1.46, 0), 0.16, "spine_03"),
           ((0, 1.46, 0), (0, 1.57, 0), 0.05, "neck_01"), ((0, 1.57, 0), (0, 1.80, 0), 0.09, "Head")]
    out = [(np.array(a) * scale, np.array(b) * scale, r * scale, n) for a, b, r, n in out]
    for s in ("l", "r"):
        sh = P[f"upperarm_{s}"]
        d = (P[f"lowerarm_{s}"] - sh) / np.linalg.norm(P[f"lowerarm_{s}"] - sh)
        out += [(sh - d * 0.03 * scale, P[f"lowerarm_{s}"], 0.045 * scale, f"upperarm_{s}"),
                (P[f"lowerarm_{s}"], P[f"hand_{s}"], 0.04 * scale, f"lowerarm_{s}"),
                (P[f"hand_{s}"], P[f"middle_01_{s}"], 0.03 * scale, f"hand_{s}"),
                (P[f"middle_01_{s}"], P[f"middle_04_leaf_{s}"], 0.02 * scale, f"middle_01_{s}"),
                (P[f"thigh_{s}"] + np.array([0, 0.02, 0]) * scale, P[f"calf_{s}"], 0.075 * scale, f"thigh_{s}"),
                (P[f"calf_{s}"], P[f"foot_{s}"], 0.055 * scale, f"calf_{s}"),
                (P[f"foot_{s}"] + np.array([0, -0.06, -0.03]) * scale, P[f"ball_leaf_{s}"] + np.array([0, 0.02, 0.01]) * scale,
                 0.04 * scale, f"foot_{s}")]
    return out


def _mesh(parts):
    V, F, B = [], [], []
    base = 0
    for a, b, r, bone in parts:
        v, f = capsule(a, b, r)
        V.append(v)
        F.append(f + base)
        B += [bone] * len(v)
        base += len(v)
    return np.vstack(V), np.vstack(F), B


def _glb(gltf, chunks):
    blob = bytearray()
    for arr, target in chunks:
        while len(blob) % 4:
            blob.append(0)
        view = {"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes}
        if target:
            view["target"] = target
        gltf["bufferViews"].append(view)
        blob += arr.tobytes()
    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"] = [{"byteLength": len(blob)}]
    return write_glb(gltf, bytes(blob))


def _acc(gltf, chunks, arr, comp, typ, target=None, bounds=False):
    arr = np.ascontiguousarray(arr)
    chunks.append((arr, target))
    a = {"bufferView": len(gltf["bufferViews"]) + len(chunks) - 1, "componentType": comp,
         "count": int(arr.shape[0]), "type": typ}
    if bounds:
        a["min"] = [float(x) for x in arr.reshape(len(arr), -1).min(0)]
        a["max"] = [float(x) for x in arr.reshape(len(arr), -1).max(0)]
    gltf["accessors"].append(a)
    return len(gltf["accessors"]) - 1


def template_glb(wave_deg=60.0):
    V, F, B = _mesh(_parts(POS))
    k = {n: i for i, n in enumerate(NAMES)}
    J = np.zeros((len(V), 4), np.uint8)
    J[:, 0] = [k[b] for b in B]
    W = np.zeros((len(V), 4), np.float32)
    W[:, 0] = 1
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": [], "meshes": [],
         "accessors": [], "bufferViews": [], "skins": [], "animations": []}
    chunks = []
    pa = _acc(g, chunks, V.astype("<f4"), 5126, "VEC3", 34962, True)
    ja = _acc(g, chunks, J, 5121, "VEC4", 34962)
    wa = _acc(g, chunks, W, 5126, "VEC4", 34962)
    ia = _acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "Body", "primitives": [{"attributes": {"POSITION": pa, "JOINTS_0": ja, "WEIGHTS_0": wa},
                                                         "indices": ia}]})
    base = 2
    g["nodes"] = [{"name": "Body", "mesh": 0, "skin": 0}, {"name": "Armature", "children": [base]}]
    parent = {n: p for n, p, _ in JOINTS}
    for n in NAMES:
        t = POS[n] - (POS[parent[n]] if parent[n] else 0)
        node = {"name": n, "translation": [float(x) for x in t]}
        kids = [base + k[c] for c in NAMES if parent[c] == n]
        if kids:
            node["children"] = kids
        g["nodes"].append(node)
    ibm = np.tile(np.eye(4), (len(NAMES), 1, 1))
    for i, n in enumerate(NAMES):
        ibm[i, :3, 3] = -POS[n]
    g["skins"].append({"joints": [base + i for i in range(len(NAMES))],
                       "inverseBindMatrices": _acc(g, chunks, ibm.transpose(0, 2, 1).reshape(-1, 16).astype("<f4"),
                                                   5126, "MAT4")})
    times = _acc(g, chunks, np.array([0.0, 1.0], "<f4"), 5126, "SCALAR", bounds=True)
    for clip in ("TPose", "Wave"):
        samplers, channels = [], []
        for i, n in enumerate(NAMES):
            t = POS[n] - (POS[parent[n]] if parent[n] else 0)
            q = np.array([[0, 0, 0, 1.0], [0, 0, 0, 1.0]], "<f4")
            if clip == "Wave" and n == "upperarm_l":
                a = math.radians(wave_deg) / 2
                q[1] = [0, 0, math.sin(a), math.cos(a)]
            for path, vals in (("translation", np.tile(t, (2, 1)).astype("<f4")), ("rotation", q),
                               ("scale", np.ones((2, 3), "<f4"))):
                out = _acc(g, chunks, vals, 5126, "VEC4" if path == "rotation" else "VEC3")
                samplers.append({"input": times, "output": out, "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": base + i, "path": path}})
        g["animations"].append({"name": clip, "samplers": samplers, "channels": channels})
    return _glb(g, chunks)


ELBOW_F, WRIST_F = 0.186 / 0.440, 0.332 / 0.440     # human proportions along shoulder -> fingertip


def character_pose(drop=45.0, scale=1.08, arm_scale=1.1):
    """Ground-truth joint positions of an A-pose figure (human arm proportions, unlike the template)."""
    P = {n: p * scale for n, p in POS.items()}
    c, s_ = math.cos(math.radians(drop)), math.sin(math.radians(drop))
    for s, sg in (("l", 1), ("r", -1)):
        sh = P[f"upperarm_{s}"]
        d = np.array([c * sg, -s_, 0.0])
        total = abs(POS[f"middle_04_leaf_{s}"][0] - POS[f"upperarm_{s}"][0]) * scale * arm_scale
        P[f"lowerarm_{s}"] = sh + d * total * ELBOW_F
        P[f"hand_{s}"] = sh + d * total * WRIST_F
        hand_t = abs(POS[f"middle_04_leaf_{s}"][0] - POS[f"hand_{s}"][0])
        for n in ("middle_01", "middle_02", "middle_03", "middle_04_leaf"):
            f = abs(POS[f"{n}_{s}"][0] - POS[f"hand_{s}"][0]) / hand_t
            P[f"{n}_{s}"] = P[f"hand_{s}"] + d * total * (1 - WRIST_F) * f
    return P


def character_glb(drop=45.0, scale=1.08, arm_scale=1.1):
    """Static A-pose figure (one mesh, one primitive) and its ground-truth joints and per-vertex bones."""
    P = character_pose(drop, scale, arm_scale)
    V, F, B = _mesh(_parts(P, scale=scale))
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "C", "mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = _acc(g, chunks, V.astype("<f4"), 5126, "VEC3", 34962, True)
    ia = _acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)
    g["meshes"].append({"name": "C", "primitives": [{"attributes": {"POSITION": pa}, "indices": ia}]})
    return _glb(g, chunks), P, B, V
