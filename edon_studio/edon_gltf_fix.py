"""Small, provably neutral structural fixes for GLB files (standard library only).

Each fix changes only the JSON chunk; the BIN chunk is passed through byte for byte. A fix that
cannot be shown to leave rendering unchanged raises instead of guessing. Original assets are
never written in place: callers write a new file.

    python3 edon_gltf_fix.py reroot IN.glb OUT.glb    # NODE_SKINNED_MESH_NON_ROOT
"""
from __future__ import annotations

import json
import struct
import sys

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
TRANSFORM_KEYS = ("translation", "rotation", "scale", "matrix")
IDENTITY = {
    "translation": [0.0, 0.0, 0.0],
    "rotation": [0.0, 0.0, 0.0, 1.0],
    "scale": [1.0, 1.0, 1.0],
    "matrix": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
}


def read_glb(data: bytes):
    """Return (gltf_json_dict, bin_chunk_bytes_or_None). Raises ValueError on a malformed GLB."""
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a GLB file")
    version, total = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise ValueError("unsupported GLB version %d" % version)
    if total > len(data):
        raise ValueError("GLB header length %d exceeds file size %d" % (total, len(data)))
    gltf = None
    bin_chunk = None
    off = 12
    while off + 8 <= total:
        length, kind = struct.unpack_from("<II", data, off)
        body = data[off + 8: off + 8 + length]
        if len(body) != length:
            raise ValueError("truncated GLB chunk")
        if kind == JSON_CHUNK and gltf is None:
            gltf = json.loads(body.rstrip(b" \x00"))
        elif kind == BIN_CHUNK and bin_chunk is None:
            bin_chunk = body
        off += 8 + length
    if gltf is None:
        raise ValueError("GLB has no JSON chunk")
    return gltf, bin_chunk


def write_glb(gltf: dict, bin_chunk: bytes | None) -> bytes:
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    parts = [struct.pack("<I4s", len(js), b"JSON"), js]
    if bin_chunk is not None:
        parts += [struct.pack("<I4s", len(bin_chunk), b"BIN\x00"), bin_chunk]
    body = b"".join(parts)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def _has_transform(node: dict) -> bool:
    return any(k in node and [float(x) for x in node[k]] != IDENTITY[k] for k in TRANSFORM_KEYS)


def reroot_skinned_meshes(data: bytes):
    """Move skinned-mesh nodes that sit under other nodes to the scene's root list.

    Neutral only when every ancestor of the mesh node has an identity transform (or none);
    otherwise raises ValueError. Returns (new_bytes, report). If nothing needs moving, the
    input bytes are returned unchanged."""
    gltf, bin_chunk = read_glb(data)
    nodes = gltf.get("nodes", [])
    parent = {}
    for i, node in enumerate(nodes):
        for c in node.get("children", []):
            parent[c] = i

    to_move = [i for i, n in enumerate(nodes) if "mesh" in n and "skin" in n and i in parent]
    report = {"moved": [], "former_parents": {}}
    if not to_move:
        return data, report

    for i in to_move:
        j = i
        while j in parent:
            j = parent[j]
            if _has_transform(nodes[j]):
                raise ValueError("ancestor node %d (%r) of skinned mesh node %d has a transform; "
                                 "moving the mesh is not provably neutral" % (j, nodes[j].get("name"), i))

    scenes = gltf.get("scenes", [])
    for i in to_move:
        p = parent[i]
        nodes[p]["children"] = [c for c in nodes[p]["children"] if c != i]
        if not nodes[p]["children"]:
            del nodes[p]["children"]  # an empty array is a Khronos EMPTY_ENTITY error
        for scene in scenes:
            # add to every scene that reaches the former parent, so visibility is unchanged
            if _reaches(scene.get("nodes", []), p, nodes) and i not in scene["nodes"]:
                scene["nodes"].append(i)
        report["moved"].append(i)
        report["former_parents"][str(i)] = p
    return write_glb(gltf, bin_chunk), report


def add_tangents(data: bytes, mesh_index: int, prim_index: int, tangents: bytes) -> bytes:
    """Append a TANGENT accessor (float32 VEC4 per vertex) to one primitive.

    `tangents` holds xyz unit vectors and w = +1/-1, in the primitive's vertex order and in glTF
    axes. Existing BIN bytes are kept in place; the new data goes after them. Refuses if the
    primitive already has TANGENT, if the count is wrong, or if any value is not a unit vector
    with a +1/-1 sign."""
    import array

    gltf, bin_chunk = read_glb(data)
    if bin_chunk is None:
        raise ValueError("GLB has no BIN chunk")
    buffers = gltf.get("buffers", [])
    if not buffers or "uri" in buffers[0]:
        raise ValueError("buffer 0 must be the GLB-embedded BIN buffer")
    prim = gltf["meshes"][mesh_index]["primitives"][prim_index]
    if "TANGENT" in prim["attributes"]:
        raise ValueError("primitive already has TANGENT")
    count = gltf["accessors"][prim["attributes"]["POSITION"]]["count"]
    vals = array.array("f")
    vals.frombytes(tangents)
    if sys.byteorder != "little":
        vals.byteswap()
    if len(vals) != count * 4:
        raise ValueError("got %d floats, expected %d (4 per vertex x %d vertices)"
                         % (len(vals), count * 4, count))
    for i in range(count):
        x, y, z, w = vals[4 * i: 4 * i + 4]
        if abs((x * x + y * y + z * z) ** 0.5 - 1.0) > 1e-3:
            raise ValueError("tangent %d is not a unit vector" % i)
        if w not in (1.0, -1.0):
            raise ValueError("tangent %d has sign %r, not +1/-1" % (i, w))

    offset = len(bin_chunk) + (-len(bin_chunk) % 4)
    payload = vals.tobytes() if sys.byteorder == "little" else _le(vals)
    new_bin = bin_chunk + b"\x00" * (offset - len(bin_chunk)) + payload
    gltf.setdefault("bufferViews", []).append(
        {"buffer": 0, "byteOffset": offset, "byteLength": len(payload), "target": 34962})
    gltf["accessors"].append({"bufferView": len(gltf["bufferViews"]) - 1, "componentType": 5126,
                              "count": count, "type": "VEC4"})
    prim["attributes"]["TANGENT"] = len(gltf["accessors"]) - 1
    buffers[0]["byteLength"] = len(new_bin)
    return write_glb(gltf, new_bin)


def append_animation(data: bytes, name: str, times, channels) -> bytes:
    """Append one animation clip; existing BIN bytes stay in place (new data goes after them).

    times: N non-negative, strictly increasing seconds (shared by every sampler).
    channels: (node_index, path, values) with path "translation"/"scale" (N x 3) or "rotation"
    (N x 4 quaternion x, y, z, w, unit length within 1e-3; stored normalized). LINEAR samplers.
    Refuses a clip name that already exists."""
    import array

    gltf, bin_chunk = read_glb(data)
    if bin_chunk is None:
        raise ValueError("GLB has no BIN chunk")
    buffers = gltf.get("buffers", [])
    if not buffers or "uri" in buffers[0]:
        raise ValueError("buffer 0 must be the GLB-embedded BIN buffer")
    if any(a.get("name") == name for a in gltf.get("animations", [])):
        raise ValueError("an animation named %r already exists" % name)
    t = [float(x) for x in times]
    if not t or t[0] < 0 or any(b <= a for a, b in zip(t, t[1:])):
        raise ValueError("times must be non-negative and strictly increasing")
    n_nodes = len(gltf.get("nodes", []))
    widths = {"translation": 3, "scale": 3, "rotation": 4}
    packed = []
    for node, path, values in channels:
        if not (0 <= int(node) < n_nodes):
            raise ValueError("channel node %r does not exist" % node)
        if path not in widths:
            raise ValueError("unsupported path %r" % path)
        rows = [list(map(float, r)) for r in values]
        if len(rows) != len(t) or any(len(r) != widths[path] for r in rows):
            raise ValueError("values for node %d %s must be %d x %d" % (node, path, len(t), widths[path]))
        if path == "rotation":
            fixed = []
            for r in rows:
                norm = sum(c * c for c in r) ** 0.5
                if abs(norm - 1.0) > 1e-3:
                    raise ValueError("rotation for node %d is not a unit quaternion" % node)
                fixed.append([c / norm for c in r])
            rows = fixed
        packed.append((int(node), path, rows))

    new_bin = bytearray(bin_chunk)
    views = gltf.setdefault("bufferViews", [])
    accs = gltf.setdefault("accessors", [])

    def add_floats(flat, count, kind, bounds=None):
        while len(new_bin) % 4:
            new_bin.append(0)
        arr = array.array("f", flat)
        if sys.byteorder != "little":
            arr.byteswap()
        views.append({"buffer": 0, "byteOffset": len(new_bin), "byteLength": len(arr) * 4})
        new_bin.extend(arr.tobytes())
        acc = {"bufferView": len(views) - 1, "componentType": 5126, "count": count, "type": kind}
        if bounds:
            acc["min"], acc["max"] = bounds
        accs.append(acc)
        return len(accs) - 1

    t32 = array.array("f", t)
    t_acc = add_floats(t, len(t), "SCALAR", ([float(t32[0])], [float(t32[-1])]))
    samplers, chans = [], []
    for node, path, rows in packed:
        o_acc = add_floats([c for r in rows for c in r], len(rows), "VEC4" if path == "rotation" else "VEC3")
        samplers.append({"input": t_acc, "output": o_acc, "interpolation": "LINEAR"})
        chans.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
    gltf.setdefault("animations", []).append({"name": name, "samplers": samplers, "channels": chans})
    while len(new_bin) % 4:
        new_bin.append(0)
    buffers[0]["byteLength"] = len(new_bin)
    return write_glb(gltf, bytes(new_bin))


def _le(vals) -> bytes:
    import array
    c = array.array("f", vals)
    c.byteswap()
    return c.tobytes()


def _reaches(roots, target, nodes) -> bool:
    stack = list(roots)
    seen = set()
    while stack:
        n = stack.pop()
        if n == target:
            return True
        if n in seen:
            continue
        seen.add(n)
        stack.extend(nodes[n].get("children", []))
    return False


def main(argv) -> int:
    if len(argv) != 3 or argv[0] != "reroot":
        print(__doc__)
        return 2
    src, dst = argv[1], argv[2]
    if src == dst:
        print("refusing to overwrite the input; give a new output path")
        return 2
    with open(src, "rb") as fh:
        data = fh.read()
    out, report = reroot_skinned_meshes(data)
    with open(dst, "xb") as fh:  # never overwrite an existing file
        fh.write(out)
    print("moved skinned mesh nodes:", report["moved"], "| former parents:", report["former_parents"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
