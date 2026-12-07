"""Tiny binary-FBX writer used only by tests (version 7400 = 32-bit offsets, 7500 = 64-bit)."""
import struct
import zlib

MAGIC = b"Kaydara FBX Binary  \x00\x1a\x00"


def p_L(v):
    return b"L" + struct.pack("<q", v)


def p_S(s):
    b = s.encode()
    return b"S" + struct.pack("<I", len(b)) + b


def p_arr(code, values, compress=True):
    fmt = {"i": "<i", "d": "<d"}[code]
    raw = b"".join(struct.pack(fmt, v) for v in values)
    if compress:
        data, enc = zlib.compress(raw), 1
    else:
        data, enc = raw, 0
    return code.encode() + struct.pack("<III", len(values), enc, len(data)) + data


def build_node(name, props, kids, pos, wide):
    hdr = 25 if wide else 13
    pb = b"".join(props)
    nb = name.encode()
    cpos = pos + hdr + len(nb) + len(pb)
    body = b""
    for k in kids:
        kb = build_node(k[0], k[1], k[2], cpos, wide)
        body += kb
        cpos += len(kb)
    if kids:
        body += b"\x00" * hdr
        cpos += hdr
    fmt = "<QQQ" if wide else "<III"
    return struct.pack(fmt, cpos, len(props), len(pb)) + bytes([len(nb)]) + nb + pb + body


def build_fbx(meshes, version=7400, models_per_mesh=1, bones=0, compress=True, root_links=False):
    """meshes: list of (vertices[xyz tuples], polygon_index list ending each polygon with ~last).

    root_links=True also connects every Model to the scene root (id 0), as real exporters do;
    three.js FBXLoader needs that to load the file (used by the cross-check, off for unit tests)."""
    wide = version >= 7500
    objects, conns, oid = [], [], 1000
    for k, (verts, poly) in enumerate(meshes):
        gid = oid; oid += 1
        flat = [c for v in verts for c in v]
        objects.append(("Geometry", [p_L(gid), p_S(f"Geometry::g{k}\x00\x01Geometry"), p_S("Mesh")],
                        [("Vertices", [p_arr("d", flat, compress)], []),
                         ("PolygonVertexIndex", [p_arr("i", poly, compress)], [])]))
        for _ in range(models_per_mesh):
            mid = oid; oid += 1
            objects.append(("Model", [p_L(mid), p_S(f"Model::m{k}\x00\x01Model"), p_S("Mesh")], []))
            conns.append(("C", [p_S("OO"), p_L(gid), p_L(mid)], []))
            if root_links:
                conns.append(("C", [p_S("OO"), p_L(mid), p_L(0)], []))
    for b in range(bones):
        mid = oid; oid += 1
        objects.append(("Model", [p_L(mid), p_S(f"Model::bone{b}\x00\x01Model"), p_S("LimbNode")], []))
    top = [("Objects", [], objects), ("Connections", [], conns)]
    out = MAGIC + struct.pack("<I", version)
    pos = len(out)
    for t in top:
        nb = build_node(t[0], t[1], t[2], pos, wide)
        out += nb
        pos += len(nb)
    out += b"\x00" * (25 if wide else 13)
    if root_links:
        # Real exporters end with a footer (padding, version, 16-byte magic, ~160+ bytes). three.js
        # stops parsing 176 bytes before the end of the file, so without it the Connections block of
        # a small file is never read. A zero tail of footer size is enough for the loader.
        out += b"\x00" * 176
    return out


# one triangle + one quad (= 3 triangles in total), 6 vertices
TRI_QUAD = ([(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 0, 0), (2, 1, 0)],
            [0, 1, ~2, 1, 4, 5, ~3])
