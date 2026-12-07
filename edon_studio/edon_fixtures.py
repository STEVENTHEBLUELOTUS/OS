#!/usr/bin/env python3
"""edon_fixtures.py - small, honest test assets generated with the stdlib.

ual65_skinned_fixture_glb(): a GLB with a REAL UAL65 skeleton: 65 joint nodes named exactly like
UAL65_BONES, in a human parent/child hierarchy, one skin with 65 inverse bind matrices, and one
triangle per joint rigidly weighted (weight 1.0) to that joint. It has no animation and is a test
rig, not a character: use it to test skin/joint code paths in CI at 3 KB.
"""
import json
import struct

from edon_3d_studio_packager import UAL65_BONES


def _parent(name):
    fixed = {"root": None, "pelvis": "root", "spine_01": "pelvis", "spine_02": "spine_01",
             "spine_03": "spine_02", "neck_01": "spine_03", "neck_02": "neck_01", "head": "neck_02",
             "jaw": "head", "eye_l": "head", "eye_r": "head"}
    if name in fixed:
        return fixed[name]
    side = name[-1]
    base = name[:-2]
    if base == "clavicle":
        return "spine_03"
    if base == "upperarm":
        return f"clavicle_{side}"
    if base == "lowerarm":
        return f"upperarm_{side}"
    if base == "hand":
        return f"lowerarm_{side}"
    if base == "thigh":
        return "pelvis"
    if base == "calf":
        return f"thigh_{side}"
    if base == "foot":
        return f"calf_{side}"
    if base == "ball":
        return f"foot_{side}"
    if base.startswith("twist_"):
        return f"{base[6:]}_{side}"
    for finger in ("thumb", "index", "middle", "ring", "pinky"):
        if base.startswith(finger + "_"):
            n = int(base.split("_")[1])
            return f"hand_{side}" if n == 1 else f"{finger}_{n - 1:02d}_{side}"
    raise ValueError(f"no parent rule for {name}")


def _local_offset(name):
    sgn = -1.0 if name.endswith("_r") else 1.0
    base = name[:-2] if name[-2:] in ("_l", "_r") else name
    table = {"pelvis": (0, 1.0, 0), "spine_01": (0, .12, 0), "spine_02": (0, .12, 0), "spine_03": (0, .12, 0),
             "neck_01": (0, .15, 0), "neck_02": (0, .06, 0), "head": (0, .06, 0), "jaw": (0, -.04, .05),
             "eye": (.03, .06, .08), "clavicle": (.05, .1, 0), "upperarm": (.14, 0, 0), "lowerarm": (.27, 0, 0),
             "hand": (.25, 0, 0), "thigh": (.09, -.05, 0), "calf": (0, -.45, 0), "foot": (0, -.43, 0),
             "ball": (0, -.05, .12)}
    if name in table:
        return table[name]
    if base in table:
        x, y, z = table[base]
        return (x * sgn, y, z)
    if base.startswith("twist_"):
        return (0.0, 0.0, 0.0)
    return (0.03 * sgn, 0.0, 0.0)  # finger segments


def _pad4(b, fill=b"\x00"):
    return b + fill * (-len(b) % 4)


def ual65_skinned_fixture_glb() -> bytes:
    names = list(UAL65_BONES)
    idx = {n: i for i, n in enumerate(names)}
    parents = {n: _parent(n) for n in names}
    world = {}
    for n in names:  # list order guarantees parents come first for these rules
        o = _local_offset(n)
        p = parents[n]
        base = world[p] if p else (0.0, 0.0, 0.0)
        world[n] = (base[0] + o[0], base[1] + o[1], base[2] + o[2])
    kids = {n: [] for n in names}
    for n in names:
        if parents[n]:
            kids[parents[n]].append(idx[n])
    nodes = []
    for n in names:
        o = _local_offset(n)
        node = {"name": n, "translation": [round(c, 6) for c in o]}
        if kids[n]:
            node["children"] = kids[n]
        nodes.append(node)
    mesh_node = len(nodes)
    nodes.append({"name": "UAL65_Fixture_Mesh", "mesh": 0, "skin": 0})

    pos, joints, weights, ind = [], [], [], []
    for j, n in enumerate(names):
        x, y, z = world[n]
        for k, (dx, dy, dz) in enumerate(((0, 0, 0), (.01, 0, 0), (0, .01, 0))):
            pos.append((x + dx, y + dy, z + dz))
            joints.append((j, 0, 0, 0))
            weights.append((1.0, 0.0, 0.0, 0.0))
            ind.append(j * 3 + k)
    ibm = []
    for n in names:
        x, y, z = world[n]
        ibm += [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1]

    chunks, views = [], []

    def add(blob, target=None):
        off = sum(len(c) for c in chunks)
        chunks.append(_pad4(blob))
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(blob)}
        if target:
            v["target"] = target
        views.append(v)
        return len(views) - 1

    v_pos = add(b"".join(struct.pack("<3f", *p) for p in pos), 34962)
    v_jnt = add(b"".join(struct.pack("<4B", *j) for j in joints), 34962)
    v_wgt = add(b"".join(struct.pack("<4f", *w) for w in weights), 34962)
    v_idx = add(b"".join(struct.pack("<H", i) for i in ind), 34963)
    v_ibm = add(b"".join(struct.pack("<16f", *ibm[i:i + 16]) for i in range(0, len(ibm), 16)))
    mn = [min(p[a] for p in pos) for a in range(3)]
    mx = [max(p[a] for p in pos) for a in range(3)]
    n_v = len(pos)
    accessors = [
        {"bufferView": v_pos, "componentType": 5126, "count": n_v, "type": "VEC3", "min": mn, "max": mx},
        {"bufferView": v_jnt, "componentType": 5121, "count": n_v, "type": "VEC4"},
        {"bufferView": v_wgt, "componentType": 5126, "count": n_v, "type": "VEC4"},
        {"bufferView": v_idx, "componentType": 5123, "count": len(ind), "type": "SCALAR"},
        {"bufferView": v_ibm, "componentType": 5126, "count": len(names), "type": "MAT4"},
    ]
    gltf = {
        "asset": {"version": "2.0", "generator": "Edon UAL65 skinned fixture (test rig, no animation)"},
        "scene": 0, "scenes": [{"nodes": [idx["root"], mesh_node]}], "nodes": nodes,
        "meshes": [{"name": "UAL65_Fixture", "primitives": [{
            "attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}, "indices": 3, "mode": 4}]}],
        "skins": [{"name": "UAL65", "joints": list(range(len(names))), "inverseBindMatrices": 4,
                   "skeleton": idx["root"]}],
        "accessors": accessors, "bufferViews": views,
        "buffers": [{"byteLength": sum(len(c) for c in chunks)}],
    }
    js = _pad4(json.dumps(gltf, separators=(",", ":")).encode(), b" ")
    bin_ = b"".join(chunks)
    total = 12 + 8 + len(js) + 8 + len(bin_)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(bin_), b"BIN\x00") + bin_)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "edon_ual65_skinned_fixture.glb"
    data = ual65_skinned_fixture_glb()
    open(out, "wb").write(data)
    print(out, len(data), "bytes")
