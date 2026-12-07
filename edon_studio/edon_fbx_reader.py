#!/usr/bin/env python3
"""edon_fbx_reader.py - offline, stdlib-only FBX measurement (binary 7.x and ASCII).

Purpose: give the studio a real triangle count for .fbx files without Blender or Node,
so the studio triangle budget (200,000,000) can be certified. It only MEASURES; it does not convert.

What is counted
  geometries            Geometry nodes of subtype Mesh
  vertices              sum of Vertices/3 over geometries
  triangles             sum over polygons of (corners - 2), each Geometry counted once
  triangles_instanced   same, but a Geometry is counted once per Model that uses it
                        (this is what a viewer such as three.js FBXLoader draws)
  bones                 Model nodes whose type is LimbNode (skeleton bones)
  skin_clusters         Deformer nodes of subtype Cluster
  animation_stacks      AnimationStack nodes

Anything unreadable raises FBXError; callers must report such a file as UNMEASURED.
"""
import re
import struct
import zlib
from array import array

MAGIC = b"Kaydara FBX Binary  \x00"
HEADER_LEN = 27  # 21 magic + 2 bytes (0x1A 0x00) + uint32 version


class FBXError(ValueError):
    pass


def is_binary_fbx(head: bytes) -> bool:
    return head[:len(MAGIC)] == MAGIC


def is_ascii_fbx(head: bytes) -> bool:
    """ASCII FBX starts with a '; FBX x.y.z project file' comment and has no NUL bytes."""
    h = head[:4096]
    return b"\x00" not in h and h.lstrip(b"\xef\xbb\xbf \r\n\t")[:5] == b"; FBX"


def unwrap_bundle(data):
    """Meshy exports a ZIP with a .fbx extension; return (fbx_bytes, inner_name).
    Raises FBXError unless the ZIP holds exactly one .fbx file."""
    import io
    import zipfile
    try:
        zf = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile as exc:
        raise FBXError(f"ZIP-like file cannot be opened: {exc}")
    fbx = [i for i in zf.infolist() if not i.is_dir() and i.filename.lower().endswith(".fbx")]
    if len(fbx) != 1:
        raise FBXError(f"ZIP bundle holds {len(fbx)} .fbx files, expected exactly 1")
    return zf.read(fbx[0]), fbx[0].filename


# --------------------------------------------------------------------------- binary
def _read_props(buf, pos, end, count, want_array):
    """Return (props, new_pos). Arrays are returned as ('arr', length) unless want_array,
    in which case the decoded array('i'|'l'|'f'|'d') is returned."""
    props = []
    for _ in range(count):
        if pos >= end:
            raise FBXError("property list overruns node")
        t = buf[pos:pos + 1]
        pos += 1
        if t == b"Y":
            props.append(struct.unpack_from("<h", buf, pos)[0]); pos += 2
        elif t == b"C":
            props.append(buf[pos]); pos += 1
        elif t == b"I":
            props.append(struct.unpack_from("<i", buf, pos)[0]); pos += 4
        elif t == b"F":
            props.append(struct.unpack_from("<f", buf, pos)[0]); pos += 4
        elif t == b"D":
            props.append(struct.unpack_from("<d", buf, pos)[0]); pos += 8
        elif t == b"L":
            props.append(struct.unpack_from("<q", buf, pos)[0]); pos += 8
        elif t in (b"S", b"R"):
            n = struct.unpack_from("<I", buf, pos)[0]; pos += 4
            raw = bytes(buf[pos:pos + n]); pos += n
            props.append(raw.decode("utf-8", "replace") if t == b"S" else raw)
        elif t in (b"f", b"d", b"l", b"i", b"b"):
            alen, enc, clen = struct.unpack_from("<III", buf, pos); pos += 12
            data_pos = pos
            pos += clen
            if pos > end:
                raise FBXError("array overruns node")
            if want_array and t in (b"i", b"l", b"f", b"d"):
                raw = bytes(buf[data_pos:data_pos + clen])
                if enc == 1:
                    try:
                        raw = zlib.decompress(raw)
                    except zlib.error as exc:
                        raise FBXError(f"bad zlib array: {exc}")
                elif enc != 0:
                    raise FBXError(f"unknown array encoding {enc}")
                code = {b"i": "i", b"l": "q", b"f": "f", b"d": "d"}[t]
                arr = array(code)
                if len(raw) != alen * arr.itemsize:
                    raise FBXError("array size mismatch")
                arr.frombytes(raw)
                props.append(arr)
            else:
                props.append(("arr", alen))
        else:
            raise FBXError(f"unknown property type {t!r}")
    return props, pos


def _poly_stats(idx):
    """idx: array of int32 PolygonVertexIndex. Returns (polygons, triangles)."""
    polys = tris = run = 0
    for v in idx:
        run += 1
        if v < 0:
            polys += 1
            if run >= 3:
                tris += run - 2
            run = 0
    if run:
        raise FBXError("PolygonVertexIndex does not end with a negative (end-of-polygon) index")
    return polys, tris


def _parse_binary(buf):
    if len(buf) < HEADER_LEN:
        raise FBXError("file shorter than FBX header")
    version = struct.unpack_from("<I", buf, 23)[0]
    if not 6000 <= version <= 8000:
        raise FBXError(f"implausible FBX version {version} (corrupt header)")
    wide = version >= 7500
    hdr = 25 if wide else 13
    fmt = "<QQQ" if wide else "<III"
    size = len(buf)
    geoms, models, deformers, stacks, conns = {}, {}, {}, [], []
    model_names = {}

    def read_node(pos):
        if pos + hdr > size:
            raise FBXError("truncated node header")
        end, nprops, plen = struct.unpack_from(fmt, buf, pos)
        nlen = buf[pos + hdr - 1]
        if end == 0:
            return None, pos + hdr  # null record (all zero)
        if end > size or end < pos:
            raise FBXError("node end offset outside file (truncated or corrupt)")
        name = bytes(buf[pos + hdr:pos + hdr + nlen]).decode("ascii", "replace")
        ppos = pos + hdr + nlen
        return (name, nprops, plen, ppos, end), None

    def children(start, end):
        pos = start
        while pos < end:
            node, nxt = read_node(pos)
            if node is None:
                pos = nxt
                break
            yield node
            pos = node[4]

    pos = HEADER_LEN
    top = {}
    while pos < size:
        node, nxt = read_node(pos)
        if node is None:
            break
        top[node[0]] = top.get(node[0], []) + [node]
        pos = node[4]

    if "Objects" not in top:
        raise FBXError("no Objects section found (empty, truncated or corrupt FBX)")
    for objects in top.get("Objects", []):
        o_name, o_np, o_pl, o_ppos, o_end = objects
        cstart = o_ppos + o_pl
        for name, nprops, plen, ppos, end in children(cstart, o_end):
            if name not in ("Geometry", "Model", "Deformer", "AnimationStack"):
                continue
            props, _ = _read_props(buf, ppos, ppos + plen, nprops, False)
            oid = props[0] if props and isinstance(props[0], int) else None
            sub = props[2] if len(props) > 2 and isinstance(props[2], str) else ""
            if name == "AnimationStack":
                stacks.append(oid)
            elif name == "Model":
                models[oid] = sub
                mname = props[1].split("\x00")[0].split("::")[-1] if len(props) > 1 and isinstance(props[1], str) else ""
                model_names[oid] = mname
            elif name == "Deformer":
                deformers[oid] = sub
            else:  # Geometry
                if sub != "Mesh":
                    continue
                nverts = polys = tris = 0
                for cn, cnp, cpl, cppos, cend in children(ppos + plen, end):
                    if cn == "Vertices":
                        p, _ = _read_props(buf, cppos, cppos + cpl, cnp, False)
                        nverts = p[0][1] // 3 if p and isinstance(p[0], tuple) else 0
                    elif cn == "PolygonVertexIndex":
                        p, _ = _read_props(buf, cppos, cppos + cpl, cnp, True)
                        if not p or not isinstance(p[0], array):
                            raise FBXError("PolygonVertexIndex is not an int array")
                        polys, tris = _poly_stats(p[0])
                geoms[oid] = {"vertices": nverts, "polygons": polys, "triangles": tris}

    for c in top.get("Connections", []):
        c_name, c_np, c_pl, c_ppos, c_end = c
        for name, nprops, plen, ppos, end in children(c_ppos + c_pl, c_end):
            if name != "C":
                continue
            p, _ = _read_props(buf, ppos, ppos + plen, nprops, False)
            if len(p) >= 3 and p[0] == "OO":
                conns.append((p[1], p[2]))
    models = {k: (v, model_names.get(k, "")) for k, v in models.items()}
    return version, geoms, models, deformers, stacks, conns


# --------------------------------------------------------------------------- ascii
_RE_OBJ = re.compile(r'^\s*(Geometry|Model|Deformer|AnimationStack):\s*(-?\d+),\s*"([^"]*)",\s*"([^"]*)"', re.M)
_RE_ANIMSTACK = re.compile(r'^\s*AnimationStack:\s*(-?\d+)', re.M)
_RE_CONN = re.compile(r'^\s*C:\s*"OO",\s*(-?\d+),\s*(-?\d+)', re.M)


def _ascii_array(text, start, key):
    m = re.compile(r'\b' + key + r':\s*\*(\d+)\s*\{\s*a:\s*([^}]*)\}', re.S).search(text, start)
    if not m:
        return None, start
    n = int(m.group(1))
    body = m.group(2).strip()
    vals = [int(x) for x in body.split(",")] if key == "PolygonVertexIndex" and body else \
        ([None] * n if body else [])
    return (n, vals), m.end()


def _parse_ascii(text):
    if not re.search(r"^\s*Objects:", text, re.M):
        raise FBXError("ASCII FBX has no Objects section")
    geoms, models, deformers, stacks, conns = {}, {}, {}, [], []
    marks = list(_RE_OBJ.finditer(text))
    for i, m in enumerate(marks):
        kind, oid, mname, sub = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        if kind == "Model":
            models[oid] = (sub, mname.split("::")[-1])
        elif kind == "Deformer":
            deformers[oid] = sub
        elif kind == "AnimationStack":
            stacks.append(oid)
        elif sub == "Mesh":
            stop = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            seg = text[m.end():stop]
            v, _ = _ascii_array(seg, 0, "Vertices")
            p, _ = _ascii_array(seg, 0, "PolygonVertexIndex")
            if p is None:
                raise FBXError("ASCII Geometry without PolygonVertexIndex")
            polys, tris = _poly_stats(array("i", p[1]))
            geoms[oid] = {"vertices": (v[0] // 3) if v else 0, "polygons": polys, "triangles": tris}
    for m in _RE_CONN.finditer(text):
        conns.append((int(m.group(1)), int(m.group(2))))
    return None, geoms, models, deformers, stacks, conns


# --------------------------------------------------------------------------- api
def measure_fbx(data) -> dict:
    """Measure FBX bytes. Raises FBXError when the file cannot be read completely."""
    head = bytes(data[:4096])
    container, inner = "file", None
    if head[:4] == b"PK\x03\x04":
        data, inner = unwrap_bundle(data)
        head, container = bytes(data[:4096]), "zip_bundle"
    if is_binary_fbx(head):
        version, geoms, models, deformers, stacks, conns = _parse_binary(data)
        kind = "binary"
    elif is_ascii_fbx(head):
        version, geoms, models, deformers, stacks, conns = _parse_ascii(
            bytes(data).decode("utf-8", "replace"))
        kind = "ascii"
    else:
        raise FBXError("not an FBX file (no binary magic, no ASCII FBX header)")
    # OO connections are (child, parent): a Geometry child of a Model parent is one use.
    uses = {}
    for child, parent in conns:
        if child in geoms and parent in models:
            uses[child] = uses.get(child, 0) + 1
    inst = sum(g["triangles"] * uses.get(gid, 1) for gid, g in geoms.items())
    return {
        "container": container, "bundle_inner_name": inner,
        "fbx_encoding": kind, "fbx_version": version,
        "geometries": len(geoms),
        "vertices": sum(g["vertices"] for g in geoms.values()),
        "polygons": sum(g["polygons"] for g in geoms.values()),
        "triangles": sum(g["triangles"] for g in geoms.values()),
        "triangles_instanced": inst,
        "models": len(models),
        "bones": sum(1 for t, _ in models.values() if t == "LimbNode"),
        "bone_names_unique": len({n for t, n in models.values() if t == "LimbNode"}),
        "skin_clusters": sum(1 for t in deformers.values() if t == "Cluster"),
        "animation_stacks": len(stacks),
        "measured": True,
    }


if __name__ == "__main__":
    import json
    import sys
    for path in sys.argv[1:]:
        with open(path, "rb") as fh:
            try:
                print(path, json.dumps(measure_fbx(fh.read())))
            except FBXError as exc:
                print(path, json.dumps({"measured": False, "error": str(exc)}))
