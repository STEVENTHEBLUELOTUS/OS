"""Edon 3-D Labs & Studio — 3MF -> OBJ / GLB / FBX converter (v9.1, stdlib only, Pydroid-safe).

Fixes over the v9.0 packager's converters (all reproduced against real files):
  1. GLB buffer views were swapped (indices pointed at position bytes and vice versa):
     every converted GLB failed the Khronos validator with 8 errors. Fixed and validated.
  2. A malformed or empty 3MF silently became a 1.75 m box. Now raises Mesh3MFError.
  3. 3MF triangle indices are local to each <mesh>; the old code offset per .model file,
     which breaks files with several objects. Offsets are now per <mesh>.
  4. 3MF units (default millimetre) and Z-up axes were ignored, so models came out lying
     down at 1000x size. Now converted to glTF metres, Y-up. Optional target height.
  5. The ASCII FBX had no Geometry object and no Connections, so FBXLoader loaded an empty
     scene. Now writes Geometry + Model + Connections (FBX 7.4), checked with three.js.
  6. GLB now carries smooth vertex normals so it shades correctly in viewers.
"""
from __future__ import annotations

import array
import hashlib
import io
import json
import math
import re
import struct
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

UNIT_TO_METRES = {
    "micron": 1e-6, "millimeter": 1e-3, "centimeter": 1e-2,
    "inch": 0.0254, "foot": 0.3048, "meter": 1.0,
}
MAX_3MF_MODEL_BYTES = 2_000_000_000  # refuse absurd model parts (zip bomb guard)


class Mesh3MFError(ValueError):
    """Raised when a 3MF cannot be converted. Never replaced by a placeholder mesh."""


@dataclass
class Mesh:
    name: str
    positions: array.array = field(default_factory=lambda: array.array("f"))  # xyz flat
    indices: array.array = field(default_factory=lambda: array.array("I"))    # 3 per tri
    unit: str = "meter"
    up_axis: str = "Y"

    @property
    def vertex_count(self) -> int:
        return len(self.positions) // 3

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

    def bounds(self):
        p = self.positions
        mn = [min(p[i::3]) for i in range(3)]
        mx = [max(p[i::3]) for i in range(3)]
        return mn, mx


# ---------------------------------------------------------------------------- 3MF
def parse_3mf(raw: bytes, name: str = "mesh") -> Mesh:
    """Parse every <mesh> in a 3MF package. Indices are offset per <mesh>.

    Returns positions in the file's own unit and axes (3MF is Z-up); see to_gltf_space().
    Raises Mesh3MFError on any structural problem instead of inventing geometry."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise Mesh3MFError(f"{name}: not a 3MF (zip) package") from exc
    models = [i for i in zf.infolist() if i.filename.lower().endswith(".model")]
    if not models:
        raise Mesh3MFError(f"{name}: 3MF has no .model part")
    mesh = Mesh(name=name, unit="millimeter", up_axis="Z")
    pos, idx = mesh.positions, mesh.indices
    unit_seen = None
    for info in models:
        if info.file_size > MAX_3MF_MODEL_BYTES:
            raise Mesh3MFError(f"{name}: model part too large ({info.file_size} bytes)")
        mesh_base = 0
        mesh_verts = 0
        with zf.open(info) as fh:
            try:
                for event, el in ET.iterparse(fh, events=("start", "end")):
                    tag = el.tag.rsplit("}", 1)[-1]
                    if event == "start":
                        if tag == "model" and unit_seen is None:
                            unit_seen = el.get("unit", "millimeter")
                        elif tag == "mesh":
                            mesh_base = len(pos) // 3
                            mesh_verts = 0
                        continue
                    if tag == "vertex":
                        pos.extend((float(el.get("x")), float(el.get("y")), float(el.get("z"))))
                        mesh_verts += 1
                        el.clear()
                    elif tag == "triangle":
                        a, b, c = int(el.get("v1")), int(el.get("v2")), int(el.get("v3"))
                        if not (0 <= a < mesh_verts and 0 <= b < mesh_verts and 0 <= c < mesh_verts):
                            raise Mesh3MFError(f"{name}: triangle index out of range for its <mesh>")
                        idx.extend((a + mesh_base, b + mesh_base, c + mesh_base))
                        el.clear()
            except ET.ParseError as exc:
                raise Mesh3MFError(f"{name}: malformed model XML ({exc})") from exc
            except (TypeError, ValueError) as exc:
                if isinstance(exc, Mesh3MFError):
                    raise
                raise Mesh3MFError(f"{name}: bad vertex or triangle attribute ({exc})") from exc
    if mesh.vertex_count == 0 or mesh.triangle_count == 0:
        raise Mesh3MFError(f"{name}: 3MF contains no geometry")
    unit = unit_seen or "millimeter"
    if unit not in UNIT_TO_METRES:
        raise Mesh3MFError(f"{name}: unknown 3MF unit '{unit}'")
    mesh.unit = unit
    return mesh


def to_gltf_space(mesh: Mesh, target_height_m: float | None = None) -> Mesh:
    """Convert to glTF conventions: metres, Y-up, feet on y=0, centred on x/z.

    3MF (x, y, z) Z-up  ->  glTF (x, z, -y) Y-up. If target_height_m is given the model is
    uniformly scaled to that height (for game characters); otherwise true size is kept."""
    if mesh.up_axis == "Y" and mesh.unit == "meter" and target_height_m is None:
        return mesh
    s = UNIT_TO_METRES[mesh.unit]
    src = mesh.positions
    out = array.array("f", bytes(len(src) * 4))
    for i in range(0, len(src), 3):
        x, y, z = src[i] * s, src[i + 1] * s, src[i + 2] * s
        if mesh.up_axis == "Z":
            x, y, z = x, z, -y
        out[i], out[i + 1], out[i + 2] = x, y, z
    res = Mesh(name=mesh.name, positions=out, indices=mesh.indices, unit="meter", up_axis="Y")
    (mnx, mny, mnz), (mxx, mxy, mxz) = res.bounds()
    height = mxy - mny
    k = (target_height_m / height) if (target_height_m and height > 0) else 1.0
    cx, cz = (mnx + mxx) / 2, (mnz + mxz) / 2
    for i in range(0, len(out), 3):
        out[i] = (out[i] - cx) * k
        out[i + 1] = (out[i + 1] - mny) * k
        out[i + 2] = (out[i + 2] - cz) * k
    return res


# ---------------------------------------------------------------------------- normals
def vertex_normals(mesh: Mesh) -> array.array:
    """Area-weighted smooth vertex normals (unit length; degenerate vertices get +Y)."""
    p, ix = mesh.positions, mesh.indices
    n = array.array("f", bytes(len(p) * 4))
    for t in range(0, len(ix), 3):
        a, b, c = ix[t] * 3, ix[t + 1] * 3, ix[t + 2] * 3
        ux, uy, uz = p[b] - p[a], p[b + 1] - p[a + 1], p[b + 2] - p[a + 2]
        vx, vy, vz = p[c] - p[a], p[c + 1] - p[a + 1], p[c + 2] - p[a + 2]
        fx, fy, fz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        for k in (a, b, c):
            n[k] += fx; n[k + 1] += fy; n[k + 2] += fz
    for k in range(0, len(n), 3):
        L = math.sqrt(n[k] * n[k] + n[k + 1] * n[k + 1] + n[k + 2] * n[k + 2])
        if L > 1e-20:
            n[k] /= L; n[k + 1] /= L; n[k + 2] /= L
        else:
            n[k], n[k + 1], n[k + 2] = 0.0, 1.0, 0.0
    return n


# ---------------------------------------------------------------------------- writers
def obj_text(mesh: Mesh) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]", "_", mesh.name)
    p, ix = mesh.positions, mesh.indices
    lines = [f"# Edon 3-D Labs & Studio v9.1 — {mesh.vertex_count} vertices, {mesh.triangle_count} triangles",
             f"o {safe}"]
    lines += [f"v {p[i]:.6f} {p[i + 1]:.6f} {p[i + 2]:.6f}" for i in range(0, len(p), 3)]
    lines += [f"f {ix[i] + 1} {ix[i + 1] + 1} {ix[i + 2] + 1}" for i in range(0, len(ix), 3)]
    return "\n".join(lines) + "\n"


def _pad4(b: bytes, fill: bytes = b"\x00") -> bytes:
    return b + fill * ((-len(b)) % 4)


def glb_bytes(mesh: Mesh, with_normals: bool = True) -> bytes:
    """Valid glTF 2.0 binary. Buffer layout: positions | normals | indices (each 4-aligned)."""
    if max(mesh.indices, default=0) >= mesh.vertex_count:
        raise ValueError("index out of range")
    mn, mx = mesh.bounds()
    parts, views, accessors = [], [], []
    offset = 0

    def add(blob: bytes, target: int):
        nonlocal offset
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(blob), "target": target})
        padded = _pad4(blob)
        parts.append(padded)
        offset += len(padded)
        return len(views) - 1

    v_pos = add(mesh.positions.tobytes(), 34962)
    accessors.append({"bufferView": v_pos, "componentType": 5126, "count": mesh.vertex_count,
                      "type": "VEC3", "min": [float(x) for x in mn], "max": [float(x) for x in mx]})
    attrs = {"POSITION": 0}
    if with_normals:
        v_nrm = add(vertex_normals(mesh).tobytes(), 34962)
        accessors.append({"bufferView": v_nrm, "componentType": 5126, "count": mesh.vertex_count, "type": "VEC3"})
        attrs["NORMAL"] = len(accessors) - 1
    v_idx = add(mesh.indices.tobytes(), 34963)
    accessors.append({"bufferView": v_idx, "componentType": 5125, "count": len(mesh.indices), "type": "SCALAR"})
    gltf = {
        "asset": {"version": "2.0", "generator": "Edon 3-D Labs & Studio v9.1 (3MF->GLB)"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"name": mesh.name, "mesh": 0}],
        "meshes": [{"name": mesh.name, "primitives": [{"attributes": attrs, "indices": len(accessors) - 1, "mode": 4}]}],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": offset}],
    }
    js = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    bin_chunk = b"".join(parts)
    total = 12 + 8 + len(js) + 8 + len(bin_chunk)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk)


def fbx_ascii_text(mesh: Mesh) -> str:
    """FBX 7.4 ASCII with Geometry, Model and Connections (the parts the v9.0 writer lacked).

    glTF/our meshes are metres; FBX conventionally uses centimetres, so UnitScaleFactor=100
    tells importers the file is in metres-as-cm-units. Geometry has positions + polygons only."""
    safe = re.sub(r"[^A-Za-z0-9_]", "_", mesh.name)
    p, ix = mesh.positions, mesh.indices
    coords = ",".join(f"{p[i]:.6f}" for i in range(len(p)))
    poly = ",".join(f"{ix[i]},{ix[i + 1]},{-ix[i + 2] - 1}" for i in range(0, len(ix), 3))
    geo_id, model_id = 1000001, 1000002
    # The first lines follow the layout real exporters write. three.js FBXLoader decides
    # "ASCII or not" by sampling characters at fixed offsets near the start of the file, and
    # an extra comment line here made it reject the file as "Unknown format".
    return f"""; FBX 7.4.0 project file
; ----------------------------------------------------

FBXHeaderExtension:  {{
\tFBXHeaderVersion: 1003
\tFBXVersion: 7400
\tCreator: "Edon 3-D Labs & Studio v9.1"
}}
GlobalSettings:  {{
\tVersion: 1000
\tProperties70:  {{
\t\tP: "UpAxis", "int", "Integer", "",1
\t\tP: "UpAxisSign", "int", "Integer", "",1
\t\tP: "FrontAxis", "int", "Integer", "",2
\t\tP: "FrontAxisSign", "int", "Integer", "",1
\t\tP: "CoordAxis", "int", "Integer", "",0
\t\tP: "CoordAxisSign", "int", "Integer", "",1
\t\tP: "UnitScaleFactor", "double", "Number", "",100
\t}}
}}
Definitions:  {{
\tVersion: 100
\tCount: 2
\tObjectType: "Geometry" {{
\t\tCount: 1
\t}}
\tObjectType: "Model" {{
\t\tCount: 1
\t}}
}}
Objects:  {{
\tGeometry: {geo_id}, "Geometry::{safe}", "Mesh" {{
\t\tVertices: *{len(p)} {{
\t\t\ta: {coords}
\t\t}}
\t\tPolygonVertexIndex: *{len(ix)} {{
\t\t\ta: {poly}
\t\t}}
\t\tGeometryVersion: 124
\t}}
\tModel: {model_id}, "Model::{safe}", "Mesh" {{
\t\tVersion: 232
\t\tProperties70:  {{
\t\t\tP: "DefaultAttributeIndex", "int", "Integer", "",0
\t\t}}
\t\tShading: T
\t\tCulling: "CullingOff"
\t}}
}}
Connections:  {{
\tC: "OO",{geo_id},{model_id}
\tC: "OO",{model_id},0
}}
"""


# ---------------------------------------------------------------------------- one call
def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def convert_3mf(raw: bytes, name: str, target_height_m: float | None = None) -> dict:
    """Convert a 3MF payload. Returns {'obj': str, 'glb': bytes, 'fbx': str, 'report': dict}."""
    src = parse_3mf(raw, name)
    mesh = to_gltf_space(src, target_height_m)
    (mnx, mny, mnz), (mxx, mxy, mxz) = mesh.bounds()
    obj, glb, fbx = obj_text(mesh), glb_bytes(mesh), fbx_ascii_text(mesh)
    report = {
        "name": name, "source_sha256": sha256(raw), "source_unit": src.unit, "source_up_axis": src.up_axis,
        "vertices": mesh.vertex_count, "triangles": mesh.triangle_count,
        "output_unit": "meter", "output_up_axis": "Y",
        "size_m": [round(mxx - mnx, 6), round(mxy - mny, 6), round(mxz - mnz, 6)],
        "target_height_m": target_height_m,
        "outputs": {"obj_sha256": sha256(obj.encode()), "glb_sha256": sha256(glb), "fbx_sha256": sha256(fbx.encode())},
    }
    return {"obj": obj, "glb": glb, "fbx": fbx, "report": report}
