"""Bone-heat skin weights for a fitted rig, computed on a watertight voxel proxy (V9.2.11).

blender -b --factory-startup --python acceptance/blender_heat_weights.py -- RIGGED.glb OUT.npz [--voxel V] [--keep-largest]
    [--no-reaim] [--deform-root]
(default: voxel sizes 0.53%, 0.8%, 1.1%, 1.6% of the height with floating islands removed, then 0.53% with
islands kept, until Blender's heat solve succeeds)

V9.8: bone heat heats each vertex from its nearest visible bone SEGMENT (head -> tail), and the glTF importer
makes the tails up: its default points every bone along its joint's local +Y, which is right only for a
skeleton authored with +Y along each bone (Blender's own convention). On a skeleton with other joint axes the
thighs point up into the belly and back, the clavicles into the neck and the arms away from the elbow, and the
heat puts thigh weight on the back and shoulders (tests/shoulder_synth.py's template; docs/evidence/
v98_sofia_shoulders). So every bone whose imported direction is more than REAIM_DEG off the direction to its
main child (the child most in line with the chain: spine_03 -> neck_01, hand -> middle_01) is pointed at that
child before the solve; leaf bones then continue their parent's direction when they are that far off it. The
root bone and correctly aimed bones are left as imported, so a skeleton with +Y along its bones solves as before.
The "HEAT bones" line reports how many bones were re-aimed and the largest correction. --no-reaim: as before.
V9.8: the motion root (a parentless bone at the floor: "root") is kept out of the solve. Its bone stands between
the legs, so the heat gave it the inner thighs, the crotch and the lower torso (0.8 of their weight on the fixture),
and the far-influence check (root -> pelvis segment) let that through: vertices that then follow the root and not
the hips. --deform-root: as before.

The fitted rig (edon_fit_rig.py) supplies the skeleton. Clothing layers (open shirts over tees, sleeve
and trouser hems, shoe collars) make nearest-surface weights jump between neighbouring vertices, so
weights are solved on a voxel-remeshed copy of the character (one closed surface, no layers) with
Blender's bone-heat method, then copied to every original vertex with "nearest face interpolated".
The character mesh itself is not changed: only the weights are written out, keyed by vertex position
(glTF axes), for edon_fit_rig.py to put into the GLB.
"""
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
voxel = float(argv[argv.index("--voxel") + 1]) if "--voxel" in argv else 0.01
keep_largest = "--keep-largest" in argv     # drop floating islands of the voxel proxy (they can make the solve fail)
# bones a character may leave empty, e.g. a hand modelled fused to the thigh: it should follow the leg
allow_missing = set(argv[argv.index("--allow-missing") + 1].split(",")) if "--allow-missing" in argv else set()

REAIM_DEG = 30.0
reaim = "--no-reaim" not in argv

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent == arm)
arm.animation_data_clear()
arm.data.pose_position = "REST"


def reaim_bones(arm, max_deg=REAIM_DEG):
    """Point misaimed bones at their main child (see the module notes). Returns (re-aimed names, largest
    correction in degrees)."""
    import math
    from mathutils import Vector
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    for b in eb:
        b.use_connect = False                     # moving a tail must not drag a child's head
    order, done, fixed, worst = [], set(), [], 0.0
    stack = [b for b in eb if b.parent is None]
    while stack:                                  # parents before children
        b = stack.pop(0)
        order.append(b)
        stack.extend(b.children)

    def chain_dir(b):
        if b.parent is not None and (b.head - b.parent.head).length > 1e-6:
            return (b.head - b.parent.head).normalized()
        return Vector((0.0, 0.0, 1.0))

    for b in order:
        if b.parent is None:
            continue                              # the root stays as imported
        cur = (b.tail - b.head)
        if cur.length < 1e-9:
            continue
        kids = [c for c in b.children if (c.head - b.head).length > 1e-6]
        if kids:
            d = chain_dir(b)
            c = max(kids, key=lambda k: (k.head - b.head).normalized().dot(d))
            want = (c.head - b.head).normalized()
            length = (c.head - b.head).length
        else:
            want = (b.parent.tail - b.parent.head).normalized()
            length = cur.length
        ang = math.degrees(cur.normalized().angle(want))
        if ang > max_deg:
            b.tail = b.head + want * length
            fixed.append(b.name)
            worst = max(worst, ang)
    bpy.ops.object.mode_set(mode="OBJECT")
    return fixed, worst


if reaim:
    fixed, worst = reaim_bones(arm)
    print("HEAT bones re-aimed %d (largest correction %.1f deg): %s" % (len(fixed), worst, ",".join(fixed)))
else:
    print("HEAT bones re-aimed: off (--no-reaim)")


def floor_roots(arm, frac=0.05):
    """Parentless bones whose head is within frac of the armature's height of its lowest bone head: motion
    roots, not body parts."""
    heads = [b.head_local.z for b in arm.data.bones]
    lo, hi = min(heads), max(heads)
    return [b for b in arm.data.bones if b.parent is None and b.children and b.head_local.z <= lo + frac * (hi - lo)]


if "--deform-root" not in argv:
    roots = floor_roots(arm)
    for b in roots:
        b.use_deform = False
    print("HEAT root bones kept out of the solve:", ",".join(b.name for b in roots) or "none")
else:
    print("HEAT root bones kept out of the solve: off (--deform-root)")
for o in list(bpy.context.scene.objects):
    if o.type == "MESH" and o is not mesh:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.context.view_layer.update()

# proxy: a copy without skinning, voxel-remeshed into one closed surface; floating islands removed.
# Blender's heat solver sometimes fails outright ("failed to find solution", every group empty), which
# depends on the proxy, so several voxel sizes (relative to the character's height) are tried in turn.
import bmesh

H = max(v.co.z for v in mesh.data.vertices) - min(v.co.z for v in mesh.data.vertices)
H *= max(mesh.matrix_world.to_scale())


def make_proxy(vox, keep):
    proxy = mesh.copy()
    proxy.data = mesh.data.copy()
    bpy.context.scene.collection.objects.link(proxy)
    proxy.parent = None
    proxy.matrix_world = mesh.matrix_world.copy()
    for m in list(proxy.modifiers):
        proxy.modifiers.remove(m)
    proxy.vertex_groups.clear()
    rm = proxy.modifiers.new("remesh", "REMESH")
    rm.mode = "VOXEL"
    rm.voxel_size = vox
    rm.use_smooth_shade = True
    bpy.ops.object.select_all(action="DESELECT")
    proxy.select_set(True)
    bpy.context.view_layer.objects.active = proxy
    bpy.ops.object.modifier_apply(modifier=rm.name)
    if keep:
        bm = bmesh.new()
        bm.from_mesh(proxy.data)
        seen, islands = set(), []
        for v in bm.verts:
            if v.index in seen:
                continue
            stack, comp = [v], []
            seen.add(v.index)
            while stack:
                x = stack.pop()
                comp.append(x)
                for e in x.link_edges:
                    y = e.other_vert(x)
                    if y.index not in seen:
                        seen.add(y.index)
                        stack.append(y)
            islands.append(comp)
        islands.sort(key=len, reverse=True)
        bmesh.ops.delete(bm, geom=[v for comp in islands[1:] for v in comp], context="VERTS")
        bm.to_mesh(proxy.data)
        bm.free()
    bpy.ops.object.select_all(action="DESELECT")
    proxy.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    used = {g.group for v in proxy.data.vertices for g in v.groups if g.weight > 0}
    empty = [vg.name for vg in proxy.vertex_groups if vg.index not in used]
    return proxy, empty


# every one of these must receive weight, or the solve counts as failed (a partial failure once left a
# character's calves, feet and toes unweighted)
MAJOR = ["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head"] + [
    f"{b}_{s}" for b in ("clavicle", "upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball") for s in "lr"]
tries = [(voxel, keep_largest)] if "--voxel" in argv else \
    [(f * H, True) for f in (0.0053, 0.008, 0.011, 0.016)] + [(0.0053 * H, False)]
proxy, empty, used_try = None, [], None
for vox, keep in tries:
    proxy, empty = make_proxy(vox, keep)
    print("HEAT try voxel %.4f keep_largest %s -> empty groups %d, proxy vertices %d"
          % (vox, keep, len(empty), len(proxy.data.vertices)))
    missing = [b for b in MAJOR if b in empty and b not in allow_missing]
    if not missing:
        used_try = (vox, keep)
        break
    print("HEAT   rejected: major bones without weight:", ",".join(missing))
    bpy.data.objects.remove(proxy, do_unlink=True)
    proxy = None
if proxy is None:
    raise SystemExit("HEAT failed for every proxy setting")
print("HEAT groups", len(proxy.vertex_groups), "empty", len(empty), "used voxel %.4f keep_largest %s" % used_try)

# copy to the original mesh: nearest face interpolated
for m in list(mesh.modifiers):
    if m.type == "ARMATURE":
        mesh.modifiers.remove(m)
mesh.vertex_groups.clear()
dt = mesh.modifiers.new("dt", "DATA_TRANSFER")
dt.object = proxy
dt.use_vert_data = True
dt.data_types_verts = {"VGROUP_WEIGHTS"}
dt.vert_mapping = "POLYINTERP_NEAREST"
dt.layers_vgroup_select_src = "ALL"
dt.layers_vgroup_select_dst = "NAME"
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
bpy.context.view_layer.objects.active = mesh
bpy.ops.object.datalayout_transfer(modifier=dt.name)
bpy.ops.object.modifier_apply(modifier=dt.name)

names = [b.name for b in arm.data.bones]
col = {vg.index: names.index(vg.name) for vg in mesh.vertex_groups if vg.name in names}
n = len(mesh.data.vertices)
W = np.zeros((n, len(names)), np.float32)
for v in mesh.data.vertices:
    for g in v.groups:
        if g.group in col:
            W[v.index, col[g.group]] = g.weight
co = np.array([mesh.matrix_world @ v.co for v in mesh.data.vertices], np.float64)
gltf = np.stack([co[:, 0], co[:, 2], -co[:, 1]], 1)   # Blender Z-up -> glTF Y-up
# V9.8 stamp: rig_batch reuses a heat file only when it was solved this way (bones re-aimed, root kept out)
np.savez_compressed(out, positions=gltf, weights=W, names=np.array(names), empty=np.array(empty),
                    heat_version=np.array("9.8"), reaim=np.array(reaim), deform_root=np.array("--deform-root" in argv))
print("HEAT wrote", out, "vertices", n, "unweighted", int((W.sum(1) <= 0).sum()))
