"""Sport lab props as a GLB (V9.2.6): one node per prop, animated by translation (and rotation).

Props: "ball" (UV sphere of `radius`) and "bat" (tapered cylinder along +Z from the knob at the node
origin to the tip at `length`, radius r_handle -> r_barrel). Pure Python + NumPy; the animation is
appended with edon_gltf_fix.append_animation, so samplers are LINEAR and times shared.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_gltf_fix as gf  # noqa: E402

KINDS = ("ball", "bat")


def _outward(verts, tris, centre_dir):
    """Flip triangles whose winding does not face along centre_dir(centroid) (CCW = front in glTF)."""
    v = verts.astype(np.float64)
    out = []
    for a, b, c in tris:
        n = np.cross(v[b] - v[a], v[c] - v[a])
        out.append((a, b, c) if n @ centre_dir((v[a] + v[b] + v[c]) / 3) >= 0 else (a, c, b))
    return np.array(out, dtype=np.uint16)


def sphere_mesh(r, n_lat=12, n_lon=24):
    verts, norms = [], []
    for i in range(n_lat + 1):
        th = math.pi * i / n_lat
        for j in range(n_lon + 1):
            ph = 2 * math.pi * j / n_lon
            n = (math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th))
            norms.append(n)
            verts.append(tuple(r * c for c in n))
    tris = []
    for i in range(n_lat):
        for j in range(n_lon):
            a = i * (n_lon + 1) + j
            b = a + n_lon + 1
            if i != 0:
                tris.append((a, b, a + 1))
            if i != n_lat - 1:
                tris.append((a + 1, b, b + 1))
    v = np.array(verts, dtype=np.float32)
    return v, np.array(norms, dtype=np.float32), _outward(v, tris, lambda c: c)


def bat_mesh(length, r_handle, r_barrel, n=20):
    slope = (r_barrel - r_handle) / length
    verts, norms, tris = [], [], []
    for z, r in ((0.0, r_handle), (length, r_barrel)):            # side rings
        for j in range(n + 1):
            ph = 2 * math.pi * j / n
            nv = np.array([math.cos(ph), math.sin(ph), -slope])
            verts.append((r * math.cos(ph), r * math.sin(ph), z))
            norms.append(tuple(nv / np.linalg.norm(nv)))
    for j in range(n):
        a, b = j, j + n + 1
        tris += [(a, b, a + 1), (a + 1, b, b + 1)]
    for z, r, s in ((0.0, r_handle, -1.0), (length, r_barrel, 1.0)):  # caps
        c = len(verts)
        verts.append((0.0, 0.0, z)); norms.append((0.0, 0.0, s))
        for j in range(n):
            ph = 2 * math.pi * j / n
            verts.append((r * math.cos(ph), r * math.sin(ph), z)); norms.append((0.0, 0.0, s))
        for j in range(n):
            tris.append((c, c + 1 + j, c + 1 + (j + 1) % n))
    v = np.array(verts, dtype=np.float32)

    def facing(cen):
        if abs(cen[2]) < 1e-9 and np.hypot(cen[0], cen[1]) < r_handle * 0.999:
            return np.array([0.0, 0.0, -1.0])
        if abs(cen[2] - length) < 1e-9 and np.hypot(cen[0], cen[1]) < r_barrel * 0.999:
            return np.array([0.0, 0.0, 1.0])
        return np.array([cen[0], cen[1], 0.0])
    return v, np.array(norms, dtype=np.float32), _outward(v, tris, facing)


def build(props, times, clip_name):
    """props: [{"name", "kind": "ball"|"bat", geometry, "color": [r, g, b], "translation": N x 3,
    "rotation": N x 4 (x, y, z, w; bat only, optional)}] -> GLB bytes with one animation."""
    times = np.asarray(times, dtype=np.float64)
    n = len(times)
    gltf = {"asset": {"version": "2.0", "generator": "EDON sport lab V9.2.6"}, "scene": 0,
            "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
            "bufferViews": [], "buffers": [{"byteLength": 0}]}
    blob = bytearray()

    def add(arr, comp_type, kind, target, bounds=False):
        while len(blob) % 4:
            blob.append(0)
        raw = np.ascontiguousarray(arr).astype("<f4" if comp_type == 5126 else "<u2").tobytes()
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw), "target": target})
        blob.extend(raw)
        acc = {"bufferView": len(gltf["bufferViews"]) - 1, "componentType": comp_type,
               "count": int(arr.shape[0] if kind != "SCALAR" else arr.size), "type": kind}
        if bounds:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        gltf["accessors"].append(acc)
        return len(gltf["accessors"]) - 1

    channels = []
    for p in props:
        name = p.get("name", "?")
        if p.get("kind") not in KINDS:
            raise ValueError(f"{name}: kind must be one of {KINDS}")
        tr = np.asarray(p["translation"], dtype=np.float64)
        if tr.shape != (n, 3):
            raise ValueError(f"{name}: translation must be {n} x 3")
        rot = None
        if "rotation" in p:
            rot = np.asarray(p["rotation"], dtype=np.float64)
            if rot.shape != (n, 4):
                raise ValueError(f"{name}: rotation must be {n} x 4")
        if p["kind"] == "ball":
            v, nr, t = sphere_mesh(float(p["radius"]))
        else:
            v, nr, t = bat_mesh(float(p["length"]), float(p["r_handle"]), float(p["r_barrel"]))
        pa = add(v, 5126, "VEC3", 34962, bounds=True)
        na = add(nr, 5126, "VEC3", 34962)
        ia = add(t.reshape(-1), 5123, "SCALAR", 34963)
        gltf["materials"].append({"name": name + "_mat", "pbrMetallicRoughness": {
            "baseColorFactor": [*map(float, p.get("color", [0.8, 0.8, 0.8])), 1.0],
            "metallicFactor": 0.0, "roughnessFactor": 0.8}})
        gltf["meshes"].append({"name": name, "primitives": [{"attributes": {"POSITION": pa, "NORMAL": na},
                                                              "indices": ia, "material": len(gltf["materials"]) - 1}]})
        node = {"name": name, "mesh": len(gltf["meshes"]) - 1, "translation": [float(x) for x in tr[0]]}
        if rot is not None:
            q = rot[0] / np.linalg.norm(rot[0])
            node["rotation"] = [float(x) for x in q]
        gltf["nodes"].append(node)
        ni = len(gltf["nodes"]) - 1
        gltf["scenes"][0]["nodes"].append(ni)
        channels.append((ni, "translation", tr))
        if rot is not None:
            channels.append((ni, "rotation", rot))
    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"][0]["byteLength"] = len(blob)
    return gf.append_animation(gf.write_glb(gltf, bytes(blob)), clip_name, times, channels)


def _read_accessor(gltf, blob, i):
    acc = gltf["accessors"][i]
    view = gltf["bufferViews"][acc["bufferView"]]
    comps = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[acc["type"]]
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    a = np.frombuffer(blob, dtype="<f4", count=acc["count"] * comps, offset=off)
    return a.reshape(acc["count"], comps) if comps > 1 else a.copy()


def read_track(data, clip_name, prop_name):
    """Read a prop's animated times / translation / rotation back from the GLB bytes (float32)."""
    gltf, blob = gf.read_glb(data)
    node = next(i for i, nd in enumerate(gltf["nodes"]) if nd.get("name") == prop_name)
    anim = next(a for a in gltf["animations"] if a.get("name") == clip_name)
    out = {}
    for ch in anim["channels"]:
        if ch["target"]["node"] != node:
            continue
        s = anim["samplers"][ch["sampler"]]
        out["times"] = _read_accessor(gltf, blob, s["input"])
        out[ch["target"]["path"]] = _read_accessor(gltf, blob, s["output"])
    return out
