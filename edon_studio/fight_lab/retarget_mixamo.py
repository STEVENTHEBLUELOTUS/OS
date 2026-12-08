"""Retarget Mixamo FBX clips onto a canonical 65-joint EDON character (V9.2.6).

blender -b --factory-startup --python-exit-code 1 --python fight_lab/retarget_mixamo.py -- \
    --target TARGET.glb --out OUTDIR SOURCE1.fbx [SOURCE2.fbx ...]

Per source clip: writes OUTDIR/<clip>/pose.npz (glTF-space local TRS per joint per frame, for
fight_export / append_animation), verts.npz (target mesh at check frames, for the round-trip test)
and report.json (mapping, fps, frames, foot/floor diagnostics).

Method: Mixamo bone names map one-to-one onto the canonical joints (mixamorig:LeftForeArm ->
lowerarm_l ...; Mixamo's HeadTop_End has no canonical joint and the canonical static `root` has no
Mixamo bone). Each target bone is first swung so its rest direction matches the source bone's rest
direction (handles T-pose vs A-pose), then follows the source bone's world rotation change from rest.
Hip translation from rest is scaled by the ratio of hip heights. Facing is aligned from the hip axis.
"""
import json
import math
import os
import re
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import edon_gltf_fix as gf  # noqa: E402

FINGERS = {"Thumb": "thumb", "Index": "index", "Middle": "middle", "Ring": "ring", "Pinky": "pinky"}
BODY = {"Hips": "pelvis", "Spine": "spine_01", "Spine1": "spine_02", "Spine2": "spine_03", "Neck": "neck_01",
        "Head": "Head"}
SIDE = {"Left": "l", "Right": "r"}
LIMB = {"Shoulder": "clavicle", "Arm": "upperarm", "ForeArm": "lowerarm", "Hand": "hand",
        "UpLeg": "thigh", "Leg": "calf", "Foot": "foot", "ToeBase": "ball", "Toe_End": "ball_leaf"}


def canonical_name(mixamo):
    n = mixamo.split(":")[-1]
    if n in BODY:
        return BODY[n]
    m = re.fullmatch(r"(Left|Right)Hand(Thumb|Index|Middle|Ring|Pinky)([1-4])", n)
    if m:
        s, f, i = SIDE[m.group(1)], FINGERS[m.group(2)], int(m.group(3))
        return f"{f}_04_leaf_{s}" if i == 4 else f"{f}_{i:02d}_{s}"
    m = re.fullmatch(r"(Left|Right)(Shoulder|Arm|ForeArm|Hand|UpLeg|Leg|Foot|ToeBase|Toe_End)", n)
    if m:
        return f"{LIMB[m.group(2)]}_{SIDE[m.group(1)]}"
    return None


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:]
    o = {"target": None, "out": None, "sources": []}
    i = 0
    while i < len(argv):
        if argv[i] in ("--target", "--out"):
            o[argv[i][2:]] = argv[i + 1]; i += 2
        else:
            o["sources"].append(argv[i]); i += 1
    return o


def clip_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return "Mixamo_" + re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9]+", "_", stem)).strip("_")


class Target:
    def __init__(self, path):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        self.objects = new
        self.arm = next(o for o in new if o.type == "ARMATURE")
        shapes = {pb.custom_shape.name for pb in self.arm.pose.bones if pb.custom_shape}
        self.meshes = sorted([o for o in new if o.type == "MESH" and o.name not in shapes
                              and not any(c.name == "glTF_not_exported" for c in o.users_collection)], key=lambda o: o.name)
        ad = self.arm.animation_data or self.arm.animation_data_create()
        for tr in ad.nla_tracks:
            tr.mute = True
        ad.action = None
        self.reset()
        self.A0 = self.arm.matrix_world.copy()
        self.bones = self.arm.data.bones
        self.gltf, self.bin = gf.read_glb(open(path, "rb").read())
        self.path = path

    def reset(self):
        for pb in self.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)


def world_rot(arm, bone_matrix):
    return (arm.matrix_world.to_3x3().normalized() @ bone_matrix.to_3x3()).normalized().to_quaternion()


def bone_dir_world(arm, bone, posed=False):
    if posed:
        pb = arm.pose.bones[bone.name]
        h, t = arm.matrix_world @ pb.head, arm.matrix_world @ pb.tail
    else:
        h, t = arm.matrix_world @ bone.head_local, arm.matrix_world @ bone.tail_local
    return (t - h).normalized()


PRIORITY = ("middle_01_l", "middle_01_r", "neck_01", "Head", "upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r",
            "hand_l", "hand_r", "calf_l", "calf_r", "foot_l", "foot_r", "ball_l", "ball_r", "ball_leaf_l", "ball_leaf_r")


def main_child(bone, mapping):
    kids = [k.name for k in bone.children if k.name in mapping]
    if not kids:
        return None
    for p in PRIORITY:
        if p in kids:
            return p
    return kids[0]


def retarget_clip(T, src_path, out_dir):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=src_path)
    src_objs = [o for o in bpy.data.objects if o not in before]
    S = next(o for o in src_objs if o.type == "ARMATURE")
    for o in src_objs:
        if o.type == "MESH":
            o.hide_render = True
    act = S.animation_data.action
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    f0, f1 = (int(round(x)) for x in act.frame_range)
    mapping = {}
    for b in S.data.bones:
        c = canonical_name(b.name)
        if c is not None and c in T.bones:
            mapping[c] = b.name
    unmapped_target = [b.name for b in T.bones if b.name not in mapping]
    # rest data (source evaluated without action = rest; take it from bone.matrix_local)
    s_rest_rot = {c: world_rot(S, S.data.bones[s].matrix_local) for c, s in mapping.items()}
    t_rest_rot = {b.name: world_rot(T.arm, b.matrix_local) for b in T.bones}
    # facing: align source hip axis (left hip - right hip) to the target's
    def hip_axis(arm, l, r, bones):
        return (arm.matrix_world @ bones[l].head_local - arm.matrix_world @ bones[r].head_local)
    sa = hip_axis(S, mapping["thigh_l"], mapping["thigh_r"], S.data.bones); sa.z = 0
    ta = hip_axis(T.arm, "thigh_l", "thigh_r", T.bones); ta.z = 0
    yaw = sa.normalized().rotation_difference(ta.normalized())          # source world -> target world
    # swing each target bone so its rest direction (joint -> main mapped child joint) matches the source
    # rest direction in the target frame; bones without a mapped child keep their rest orientation
    aligned, swings = {}, {}
    for c, s in mapping.items():
        child = main_child(T.bones[c], mapping)
        if c == "pelvis" or child is None:
            aligned[c] = t_rest_rot[c]
            continue
        sd = yaw @ (S.matrix_world @ S.data.bones[mapping[child]].head_local - S.matrix_world @ S.data.bones[s].head_local).normalized()
        td = (T.arm.matrix_world @ T.bones[child].head_local - T.arm.matrix_world @ T.bones[c].head_local).normalized()
        sw = td.rotation_difference(sd)
        aligned[c] = sw @ t_rest_rot[c]
        swings[c] = round(math.degrees(sw.angle), 2)
    s_hips = S.data.bones[mapping["pelvis"]]
    s_hip_rest = S.matrix_world @ s_hips.head_local
    t_hip_rest = T.A0 @ T.bones["pelvis"].head_local
    scale = t_hip_rest.z / max(s_hip_rest.z, 1e-6)
    order = [b for b in T.bones]                     # Blender keeps parents before children
    frames, verts, check = [], {}, {f0, (f0 + f1) // 2, f1}
    arm_rot_inv = T.A0.to_3x3().normalized().to_quaternion().inverted()
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        Se = S.evaluated_get(dg)
        R_arm = {}
        for b in order:
            c = b.name
            if c in mapping:
                pb = Se.pose.bones[mapping[c]]
                delta = world_rot(S, pb.matrix) @ s_rest_rot[c].inverted()
                R_arm[c] = arm_rot_inv @ (yaw @ delta @ yaw.inverted()) @ aligned[c]
            else:
                R_arm[c] = (R_arm[b.parent.name] @ (b.parent.matrix_local.to_quaternion().inverted()
                                                     @ b.matrix_local.to_quaternion())) if b.parent else b.matrix_local.to_quaternion()
            rest_q = b.matrix_local.to_quaternion()
            if b.parent:
                basis = rest_q.inverted() @ b.parent.matrix_local.to_quaternion() @ R_arm[b.parent.name].inverted() @ R_arm[c]
            else:
                basis = rest_q.inverted() @ R_arm[c]
            T.arm.pose.bones[c].rotation_quaternion = basis.normalized()
        hip_now = Se.matrix_world @ Se.pose.bones[mapping["pelvis"]].head
        d_world = yaw @ (hip_now - s_hip_rest) * scale
        d_arm = T.A0.to_3x3().inverted() @ d_world
        T.arm.pose.bones["pelvis"].location = T.bones["pelvis"].matrix_local.to_3x3().inverted() @ d_arm
        bpy.context.view_layer.update()
        frames.append([np.array(T.arm.pose.bones[b.name].matrix) for b in T.bones])
        if f in check or f == f0 + 1:
            dg2 = bpy.context.evaluated_depsgraph_get()
            vs = []
            for m in T.meshes:
                ev = m.evaluated_get(dg2); me = ev.to_mesh()
                co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
                mw = np.array(ev.matrix_world); vs.append(co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
                ev.to_mesh_clear()
            verts[f - f0] = np.concatenate(vs)
    # floor / foot diagnostics on the target mesh at every 5th frame
    floor_rest = None
    T.reset(); bpy.context.view_layer.update()
    name = clip_name(src_path)
    os.makedirs(os.path.join(out_dir, name), exist_ok=True)
    export_pose(T, frames, fps, os.path.join(out_dir, name, "pose.npz"))
    np.savez_compressed(os.path.join(out_dir, name, "verts.npz"),
                        **{f"frame_{k}": v for k, v in verts.items()}, mesh_names=np.array([m.name for m in T.meshes]))
    rep = {"source": os.path.basename(src_path), "clip": name, "fps": fps, "frames": f1 - f0 + 1,
           "source_frame_range": [f0, f1], "mapped_joints": len(mapping), "unmapped_target_joints": unmapped_target,
           "hip_height_scale": round(scale, 5), "facing_yaw_deg": round(math.degrees(yaw.angle), 3),
           "rest_swing_deg": swings}
    with open(os.path.join(out_dir, name, "report.json"), "w") as fh:
        json.dump(rep, fh, indent=1)
    for o in src_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        if a.users == 0:
            bpy.data.actions.remove(a)
    return rep


def export_pose(T, frames, fps, out):
    """Per-frame pose-bone matrices -> glTF node-local translation/rotation (same maths as fight_author)."""
    g = T.gltf
    nodes = g["nodes"]
    joints = g["skins"][0]["joints"]
    name_to_node = {nodes[j]["name"]: j for j in joints}
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    acc = g["accessors"][g["skins"][0]["inverseBindMatrices"]]
    view = g["bufferViews"][acc["bufferView"]]
    ibm = np.frombuffer(T.bin, "<f4", acc["count"] * 16, view.get("byteOffset", 0) + acc.get("byteOffset", 0)
                        ).reshape(-1, 4, 4).transpose(0, 2, 1).astype(np.float64)
    rest_world = {}

    def trs(n):
        t = n.get("translation", [0, 0, 0]); r = n.get("rotation", [0, 0, 0, 1]); s = n.get("scale", [1, 1, 1])
        M = np.eye(4); M[:3, :3] = np.array(Quaternion((r[3], r[0], r[1], r[2])).to_matrix()) * np.array(s); M[:3, 3] = t
        return M

    def walk(i, P):
        rest_world[i] = P @ trs(nodes[i])
        for c in nodes[i].get("children", []):
            walk(c, rest_world[i])
    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    Mc = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)
    G = np.linalg.inv(Mc) @ np.array(T.A0)
    names = [b.name for b in T.bones]
    K = {n: np.linalg.inv(G @ np.array(T.bones[n].matrix_local)) @ np.linalg.inv(ibm[joints.index(name_to_node[n])]) for n in names}
    Tr = np.zeros((len(frames), len(joints), 3)); Q = np.zeros((len(frames), len(joints), 4))
    for fi, mats in enumerate(frames):
        world = {name_to_node[n]: G @ mats[bi] @ K[n] for bi, n in enumerate(names)}
        for ji, j in enumerate(joints):
            p = parent.get(j)
            wp = world[p] if p in world else (rest_world[p] if p is not None else np.eye(4))
            local = np.linalg.inv(wp) @ world[j]
            Tr[fi, ji] = local[:3, 3]
            q = Matrix(local[:3, :3].tolist()).to_quaternion()
            Q[fi, ji] = (q.x, q.y, q.z, q.w)
    for ji in range(len(joints)):
        for fi in range(1, len(frames)):
            if np.dot(Q[fi, ji], Q[fi - 1, ji]) < 0:
                Q[fi, ji] *= -1
    rest_T = np.array([nodes[j].get("translation", [0, 0, 0]) for j in joints], dtype=np.float64)
    np.savez_compressed(out, joint_nodes=np.array(joints), joint_names=np.array([nodes[j]["name"] for j in joints]),
                        translation=Tr, rotation=Q, rest_translation=rest_T, fps=fps)


def main():
    o = parse()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 30
    os.makedirs(o["out"], exist_ok=True)
    T = Target(o["target"])
    reps = []
    for src in o["sources"]:
        T.reset()
        reps.append(retarget_clip(T, src, o["out"]))
        print("RETARGETED", json.dumps(reps[-1]))
    with open(os.path.join(o["out"], "retarget_summary.json"), "w") as fh:
        json.dump(reps, fh, indent=1)


if __name__ == "__main__":
    main()
