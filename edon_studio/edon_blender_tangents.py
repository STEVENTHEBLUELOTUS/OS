"""Add MikkTSpace tangents to a single-primitive GLB without changing its geometry.

Run (from edon_studio/):
    blender -b --factory-startup --python-exit-code 1 --python edon_blender_tangents.py -- IN.glb OUT.glb

Why: Khronos warns MESH_PRIMITIVE_GENERATED_TANGENT_SPACE when a material uses a normal map but the
mesh has no TANGENT attribute, so every engine generates its own. This writes MikkTSpace tangents
(the algorithm the glTF spec asks engines to use) computed by Blender, converted to glTF axes the
same way Blender's own glTF exporter does: xyz -> (x, z, -y), sign = Blender's bitangent_sign,
flipped only if the mesh-to-armature transform mirrors.

Fails closed (writes nothing) unless: the file has exactly one mesh with one primitive; Blender
imports exactly one character mesh with the same vertex count and order as the file; and every
vertex's corners agree on its tangent within 1 degree and on its sign. Existing BIN bytes stay in
place (edon_gltf_fix.add_tangents appends). OUT must not exist; IN is never modified.
"""
import json
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "acceptance"))
import edon_gltf_fix as gf  # noqa: E402
from blender_acceptance import _helper_objects  # noqa: E402

MAX_SPREAD_DEG = 1.0
MAX_POSITION_DIFF = 1e-5


def fail(msg):
    print("REFUSED:", msg)
    sys.exit(1)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 2:
        fail("usage: -- IN.glb OUT.glb")
    src, dst = argv
    if os.path.exists(dst):
        fail("output exists; give a new path: " + dst)
    data = open(src, "rb").read()
    gltf, bin_chunk = gf.read_glb(data)
    meshes = gltf.get("meshes", [])
    if len(meshes) != 1 or len(meshes[0]["primitives"]) != 1:
        fail("only one mesh with one primitive is supported (got %d meshes)" % len(meshes))
    prim = meshes[0]["primitives"][0]
    if "TANGENT" in prim["attributes"]:
        fail("primitive already has TANGENT")
    if "TEXCOORD_0" not in prim["attributes"] or "NORMAL" not in prim["attributes"]:
        fail("tangents need NORMAL and TEXCOORD_0")
    acc = gltf["accessors"][prim["attributes"]["POSITION"]]
    view = gltf["bufferViews"][acc["bufferView"]]
    if view.get("byteStride", 12) != 12:
        fail("interleaved POSITION not supported")
    pos = np.frombuffer(bin_chunk, dtype="<f4", count=acc["count"] * 3,
                        offset=view.get("byteOffset", 0) + acc.get("byteOffset", 0)).reshape(-1, 3)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    helpers = {o.name for o, _ in _helper_objects()}
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in helpers]
    if len(objs) != 1:
        fail("expected one character mesh in Blender, got %d" % len(objs))
    obj = objs[0]
    me = obj.data
    if len(me.vertices) != acc["count"]:
        fail("Blender has %d vertices, file has %d" % (len(me.vertices), acc["count"]))
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    as_gltf = np.stack([co[:, 0], co[:, 2], -co[:, 1]], axis=1)
    pos_diff = float(np.abs(as_gltf - pos).max())
    if pos_diff > MAX_POSITION_DIFF:
        fail("Blender vertex order differs from the file (max diff %.3g)" % pos_diff)
    if not me.uv_layers:
        fail("no UV map")

    # Blender 4.0 computes tangents against split normals only if they are computed first; without
    # this call the loop normals read back as zero and tangents follow Blender's own normals instead
    # of the file's custom normals (found 2026-12-08: median 11 deg off Blender's exporter).
    if hasattr(me, "calc_normals_split"):
        me.calc_normals_split()
    me.calc_tangents(uvmap=me.uv_layers.active.name)
    nl = len(me.loops)
    vi = np.empty(nl, dtype=np.int64)
    me.loops.foreach_get("vertex_index", vi)
    t = np.empty(nl * 3)
    me.loops.foreach_get("tangent", t)
    t = t.reshape(-1, 3)
    s = np.empty(nl)
    me.loops.foreach_get("bitangent_sign", s)

    n = len(me.vertices)
    used = np.zeros(n, bool)
    used[vi] = True
    if not used.all():
        fail("%d vertices are not used by any face" % int((~used).sum()))
    summed = np.zeros((n, 3))
    np.add.at(summed, vi, t)
    norm = np.linalg.norm(summed, axis=1)
    if (norm < 1e-12).any():
        fail("%d vertices have cancelling tangents" % int((norm < 1e-12).sum()))
    vt = summed / norm[:, None]
    spread = np.degrees(np.arccos(np.clip((t * vt[vi]).sum(axis=1), -1.0, 1.0)))
    first_sign = np.zeros(n)
    first_sign[vi[::-1]] = s[::-1]
    sign_mismatch = int((s != first_sign[vi]).sum())
    if spread.max() > MAX_SPREAD_DEG or sign_mismatch:
        fail("tangents differ inside a vertex (max %.3f deg, %d sign mismatches); "
             "the vertices would need splitting, which changes geometry" % (spread.max(), sign_mismatch))

    # The tangents must follow the FILE's normals: check Blender's per-vertex normals against them,
    # then make each tangent exactly perpendicular to the file normal (Gram-Schmidt).
    nacc = gltf["accessors"][prim["attributes"]["NORMAL"]]
    nview = gltf["bufferViews"][nacc["bufferView"]]
    if nview.get("byteStride", 12) != 12:
        fail("interleaved NORMAL not supported")
    fn = np.frombuffer(bin_chunk, dtype="<f4", count=nacc["count"] * 3,
                       offset=nview.get("byteOffset", 0) + nacc.get("byteOffset", 0)).reshape(-1, 3).astype(np.float64)
    fn /= np.linalg.norm(fn, axis=1)[:, None]
    ln = np.empty(nl * 3)
    me.loops.foreach_get("normal", ln)
    ln = ln.reshape(-1, 3)
    if not np.isfinite(ln).all() or (np.linalg.norm(ln, axis=1) < 0.5).any():
        fail("Blender returned empty loop normals; tangents would not follow the file normals")
    ln_gltf = np.stack([ln[:, 0], ln[:, 2], -ln[:, 1]], axis=1)
    normal_err = np.degrees(np.arccos(np.clip((ln_gltf * fn[vi]).sum(axis=1), -1.0, 1.0)))
    if normal_err.max() > MAX_SPREAD_DEG:
        fail("Blender's normals differ from the file's by up to %.3f deg" % normal_err.max())

    flip = False
    arm = obj.find_armature()
    if arm is not None:
        m = (arm.matrix_world.inverted_safe() @ obj.matrix_world).to_quaternion().to_matrix()
        flip = m.determinant() < 0
    w = first_sign * (-1.0 if flip else 1.0)
    out = np.empty((n, 4), dtype="<f4")
    out[:, 0] = vt[:, 0]
    out[:, 1] = vt[:, 2]
    out[:, 2] = -vt[:, 1]
    out[:, 3] = w
    t3 = out[:, :3].astype(np.float64)
    t3 -= fn * (t3 * fn).sum(axis=1)[:, None]
    tn = np.linalg.norm(t3, axis=1)
    if (tn < 1e-6).any():
        fail("%d tangents are parallel to their normal" % int((tn < 1e-6).sum()))
    t3 /= tn[:, None]
    correction = np.degrees(np.arccos(np.clip((t3 * out[:, :3]).sum(axis=1) /
                                              np.linalg.norm(out[:, :3], axis=1), -1.0, 1.0)))
    # A vertex whose every triangle has zero UV area has no defined tangent (MikkTSpace returns an
    # arbitrary one). Those are orthogonalized and listed; every other vertex must pass the limit.
    uv = np.empty(nl * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    starts = np.empty(len(me.polygons), dtype=np.int64)
    totals = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", starts)
    me.polygons.foreach_get("loop_total", totals)
    if (totals != 3).any():
        fail("mesh is not triangulated in Blender (%d non-triangles)" % int((totals != 3).sum()))
    l0, l1, l2 = starts, starts + 1, starts + 2
    uv_area = 0.5 * np.abs((uv[l1, 0] - uv[l0, 0]) * (uv[l2, 1] - uv[l0, 1])
                           - (uv[l2, 0] - uv[l0, 0]) * (uv[l1, 1] - uv[l0, 1]))
    defined = np.zeros(n, bool)
    good = uv_area > 1e-12
    for corner in (l0, l1, l2):
        defined[vi[corner[good]]] = True
    undefined = np.flatnonzero(~defined)
    checked = correction[defined]
    if checked.size and checked.max() > MAX_SPREAD_DEG:
        fail("tangents needed up to %.3f deg of correction to be perpendicular to the file normals"
             % checked.max())
    out[:, :3] = t3
    max_dot = float(np.abs((t3 * fn).sum(axis=1)).max())

    new = gf.add_tangents(data, 0, 0, out.tobytes())
    with open(dst, "xb") as fh:
        fh.write(new)
    report = {"input": src, "output": dst, "vertices": n, "loops": nl,
              "max_corner_spread_deg": float(spread.max()), "position_check_max_diff": pos_diff,
              "max_normal_vs_file_deg": float(normal_err.max()),
              "max_orthogonalization_deg": float(checked.max()) if checked.size else 0.0,
              "max_abs_tangent_dot_normal": max_dot,
              "undefined_tangent_vertices": undefined.tolist(),
              "undefined_tangent_corrections_deg": [round(float(correction[i]), 3) for i in undefined],
              "sign_counts": {"+1": int((w > 0).sum()), "-1": int((w < 0).sum())},
              "mirror_flip": flip}
    print("TANGENTS", json.dumps(report))


if __name__ == "__main__":
    main()
