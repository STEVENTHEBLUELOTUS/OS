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

BVH source (V9.10.4): plain python3, no Blender:

python3 fight_lab/retarget_mixamo.py --source bvh --target TARGET.glb --out OUTDIR [--name-map MAP.json] [--fps 30] \
    SOURCE1.bvh [SOURCE2.bvh ...]

writes OUTDIR/CMU_<stem>/pose.npz and report.json per source (default name map CMU_MAP: CMU cgspeed 31-joint BVH;
MAP.json is {"map": {source_joint: canonical_joint or null}}). Method notes at CMU_MAP below.
"""
import json
import math
import os
import re
import sys

import numpy as np

try:  # the FBX source runs inside Blender; the BVH source (--source bvh) is plain numpy and needs neither
    import bpy
    from mathutils import Matrix, Quaternion, Vector
except ImportError:
    bpy = None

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


def parse(argv=None):
    argv = list(sys.argv if argv is None else argv)
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    o = {"target": None, "out": None, "source": "fbx", "name_map": None, "fps": 30.0, "sources": []}
    i = 0
    while i < len(argv):
        if argv[i] in ("--target", "--out", "--source", "--name-map", "--fps"):
            o[argv[i][2:].replace("-", "_")] = argv[i + 1]; i += 2
        else:
            o["sources"].append(argv[i]); i += 1
    o["fps"] = float(o["fps"])
    if o["source"] not in ("fbx", "bvh"):
        raise SystemExit("--source must be fbx or bvh")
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


# ------------------------------------------------------------------------------------------------------------------
# BVH source (V9.10.4, --source bvh): plain numpy, no Blender. Default name map: CMU cgspeed "MotionBuilder-friendly"
# BVH (31 joints, 120 fps, Y up, frame 0 a T-pose copy of frame 1, so clips start at frame 1). Same method as the FBX
# path, worked in glTF space: each mapped target bone is swung so its rest direction (joint -> main mapped child)
# matches the source rest direction, then follows the source bone's world rotation change from rest (BVH rest = every
# channel 0). A mapped bone without a mapped child (hand, ball, Head for CMU) keeps the swing of its nearest mapped
# ancestor, so it stays rigid to its parent as in the target's rest; unmapped target joints keep their rest local
# rotation (fingers stay at rest). Facing: rotation about +Y from the source hip axis to the target's. The pelvis
# moves by the source hip offset from the first clip frame (horizontal) and from the source standing height
# (vertical: hips above the lowest joint or End Site in the frame before the clip, the cgspeed T-pose; the rest pose
# when first_frame is 0), scaled by the leg-length ratio (thigh + calf : UpLeg + Leg; standing-height ratio when the
# source has no knees). Every other joint keeps its rest translation. Output: the same pose.npz as export_pose.
CMU_MAP = {"Hips": "pelvis", "LHipJoint": None, "LeftUpLeg": "thigh_l", "LeftLeg": "calf_l", "LeftFoot": "foot_l",
           "LeftToeBase": "ball_l", "RHipJoint": None, "RightUpLeg": "thigh_r", "RightLeg": "calf_r",
           "RightFoot": "foot_r", "RightToeBase": "ball_r", "LowerBack": "spine_01", "Spine": "spine_02",
           "Spine1": "spine_03", "Neck": "neck_01", "Neck1": None, "Head": "Head", "LeftShoulder": "clavicle_l",
           "LeftArm": "upperarm_l", "LeftForeArm": "lowerarm_l", "LeftHand": "hand_l", "LeftFingerBase": None,
           "LeftHandIndex1": None, "LThumb": None, "RightShoulder": "clavicle_r", "RightArm": "upperarm_r",
           "RightForeArm": "lowerarm_r", "RightHand": "hand_r", "RightFingerBase": None, "RightHandIndex1": None,
           "RThumb": None}
BVH_CHANNELS = ("Xposition", "Yposition", "Zposition", "Xrotation", "Yrotation", "Zrotation")
FOOT_JOINTS = ("foot_l", "foot_r", "ball_l", "ball_r", "ball_leaf_l", "ball_leaf_r")
_AX = {"X": 0, "Y": 1, "Z": 2}


def parse_bvh(text):
    """BVH text -> {names, parents (-1 = root), offsets (J,3), channels, ends {joint: [offset]}, frame_time, motion}."""
    tok = text.split()
    names, parents, offsets, channels, ends, stack = [], [], [], [], {}, []
    i = 0
    while i < len(tok) and tok[i] != "MOTION":
        t = tok[i]
        if t == "HIERARCHY":
            i += 1
        elif t in ("ROOT", "JOINT"):
            if tok[i + 2] != "{":
                raise ValueError(f"BVH: expected '{{' after {t} {tok[i + 1]}")
            names.append(tok[i + 1]); parents.append(stack[-1] if stack else -1)
            offsets.append([0.0, 0.0, 0.0]); channels.append([])
            stack.append(len(names) - 1); i += 3
        elif t == "End":
            if tok[i + 1:i + 4] != ["Site", "{", "OFFSET"] or tok[i + 7] != "}":
                raise ValueError("BVH: malformed End Site")
            ends.setdefault(stack[-1], []).append([float(v) for v in tok[i + 4:i + 7]]); i += 8
        elif t == "OFFSET":
            offsets[stack[-1]] = [float(v) for v in tok[i + 1:i + 4]]; i += 4
        elif t == "CHANNELS":
            n = int(tok[i + 1]); channels[stack[-1]] = tok[i + 2:i + 2 + n]; i += 2 + n
        elif t == "}":
            stack.pop(); i += 1
        else:
            raise ValueError(f"BVH: unexpected token {t!r}")
    if stack or not names:
        raise ValueError("BVH: unbalanced or empty HIERARCHY")
    if tok[i:i + 2] != ["MOTION", "Frames:"] or tok[i + 3:i + 5] != ["Frame", "Time:"]:
        raise ValueError("BVH: malformed MOTION header")
    for c in channels:
        bad = [ch for ch in c if ch not in BVH_CHANNELS]
        if bad:
            raise ValueError(f"BVH: unknown channel {bad[0]!r}")
    nf, dt = int(tok[i + 2]), float(tok[i + 5])
    nc = sum(len(c) for c in channels)
    vals = np.array(tok[i + 6:], dtype=np.float64)
    if vals.size != nf * nc:
        raise ValueError(f"BVH: {vals.size} motion values, header says {nf} frames x {nc} channels")
    return {"names": names, "parents": parents, "offsets": np.array(offsets, dtype=np.float64), "channels": channels,
            "ends": ends, "frame_time": dt, "motion": vals.reshape(nf, nc)}


def _axis_rot(axis, deg):
    """Degrees about X, Y or Z (any shape) -> right-handed rotation matrices (shape + (3, 3))."""
    a = np.radians(np.asarray(deg, dtype=np.float64)); c, s = np.cos(a), np.sin(a)
    i = _AX[axis]; j, k = (i + 1) % 3, (i + 2) % 3
    R = np.zeros(a.shape + (3, 3))
    R[..., i, i] = 1.0; R[..., j, j] = c; R[..., k, k] = c; R[..., j, k] = -s; R[..., k, j] = s
    return R


def _quat_to_mat(q):
    q = np.asarray(q, dtype=np.float64); q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    R = np.empty(q.shape[:-1] + (3, 3))
    R[..., 0, 0] = 1 - 2 * (y * y + z * z); R[..., 0, 1] = 2 * (x * y - z * w); R[..., 0, 2] = 2 * (x * z + y * w)
    R[..., 1, 0] = 2 * (x * y + z * w); R[..., 1, 1] = 1 - 2 * (x * x + z * z); R[..., 1, 2] = 2 * (y * z - x * w)
    R[..., 2, 0] = 2 * (x * z - y * w); R[..., 2, 1] = 2 * (y * z + x * w); R[..., 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def _mat_to_quat(R):
    """Rotation matrices (..., 3, 3) -> unit quaternions (..., 4) x, y, z, w (Shepperd: largest component first)."""
    R = np.asarray(R, dtype=np.float64)
    m = lambda a, b: R[..., a, b]  # noqa: E731
    tr = m(0, 0) + m(1, 1) + m(2, 2)
    k = np.argmax(np.stack([tr, m(0, 0), m(1, 1), m(2, 2)], -1), -1)
    s0 = 2 * np.sqrt(np.maximum(1 + tr, 1e-30)); s1 = 2 * np.sqrt(np.maximum(1 + m(0, 0) - m(1, 1) - m(2, 2), 1e-30))
    s2 = 2 * np.sqrt(np.maximum(1 - m(0, 0) + m(1, 1) - m(2, 2), 1e-30))
    s3 = 2 * np.sqrt(np.maximum(1 - m(0, 0) - m(1, 1) + m(2, 2), 1e-30))
    c = [np.stack([(m(2, 1) - m(1, 2)) / s0, (m(0, 2) - m(2, 0)) / s0, (m(1, 0) - m(0, 1)) / s0, s0 / 4], -1),
         np.stack([s1 / 4, (m(0, 1) + m(1, 0)) / s1, (m(0, 2) + m(2, 0)) / s1, (m(2, 1) - m(1, 2)) / s1], -1),
         np.stack([(m(0, 1) + m(1, 0)) / s2, s2 / 4, (m(1, 2) + m(2, 1)) / s2, (m(0, 2) - m(2, 0)) / s2], -1),
         np.stack([(m(0, 2) + m(2, 0)) / s3, (m(1, 2) + m(2, 1)) / s3, s3 / 4, (m(1, 0) - m(0, 1)) / s3], -1)]
    q = np.choose(k[..., None], c)
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def _swing(a, b):
    """Shortest-arc rotation matrix taking direction a onto direction b."""
    a = np.asarray(a, dtype=np.float64) / np.linalg.norm(a); b = np.asarray(b, dtype=np.float64) / np.linalg.norm(b)
    v = np.cross(a, b); c = float(np.dot(a, b)); s = float(np.linalg.norm(v))
    if s < 1e-12:
        if c > 0:
            return np.eye(3)
        p = np.cross(a, [1.0, 0.0, 0.0] if abs(a[0]) < 0.9 else [0.0, 1.0, 0.0]); p /= np.linalg.norm(p)
        return 2 * np.outer(p, p) - np.eye(3)
    k = v / s
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    ang = math.atan2(s, c)
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def _rot_angle_deg(R):
    return np.degrees(np.arccos(np.clip((np.trace(R, axis1=-2, axis2=-1) - 1) / 2, -1.0, 1.0)))


def bvh_rest_positions(b):
    """Joint positions with every channel 0 (the BVH rest pose), root at its OFFSET; and the End Site positions."""
    P = np.zeros((len(b["names"]), 3))
    for j, p in enumerate(b["parents"]):
        P[j] = b["offsets"][j] + (P[p] if p >= 0 else 0.0)
    ends = np.array([P[j] + o for j, os_ in b["ends"].items() for o in os_]).reshape(-1, 3)
    return P, ends


def bvh_pose(b, frames):
    """World rotations (F,J,3,3) and positions (F,J,3) of the BVH joints at the given frame indices.

    Rotation channels compose in the order listed (Zrotation Yrotation Xrotation -> Rz @ Ry @ Rx); the root's
    position channels are its world position; a joint without position channels sits at its OFFSET."""
    M = b["motion"][np.asarray(frames)]
    F, J = M.shape[0], len(b["names"])
    W = np.empty((F, J, 3, 3)); P = np.empty((F, J, 3))
    col = 0
    for j in range(J):
        R = np.broadcast_to(np.eye(3), (F, 3, 3)).copy()
        t = np.broadcast_to(b["offsets"][j], (F, 3)).copy()
        for ch in b["channels"][j]:
            if ch.endswith("rotation"):
                R = R @ _axis_rot(ch[0], M[:, col])
            else:
                t[:, _AX[ch[0]]] = M[:, col]
            col += 1
        p = b["parents"][j]
        if p < 0:
            W[:, j] = R; P[:, j] = t
        else:
            W[:, j] = W[:, p] @ R; P[:, j] = P[:, p] + np.einsum("fab,fb->fa", W[:, p], t)
    return W, P


def gltf_rig(glb):
    """Skin 0 of a GLB: joint names/nodes, parent joint index (-1 = none), parents-first order, rest local TRS,
    rest world positions and rotations, and the static frame above each top joint."""
    g, _ = gf.read_glb(glb)
    nodes = g["nodes"]; joints = g["skins"][0]["joints"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
        M = np.eye(4)
        M[:3, :3] = _quat_to_mat(n.get("rotation", [0, 0, 0, 1])) * np.array(n.get("scale", [1, 1, 1]), dtype=np.float64)
        M[:3, 3] = n.get("translation", [0, 0, 0])
        return M
    world = {}

    def walk(i, P):
        world[i] = P @ local(nodes[i])
        for c in nodes[i].get("children", []):
            walk(c, world[i])
    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    jk = {j: k for k, j in enumerate(joints)}
    par, top = [], {}
    for k, j in enumerate(joints):
        if "matrix" in nodes[j]:
            raise ValueError(f"joint {nodes[j].get('name')!r} has a matrix, not TRS")
        p = parent.get(j)
        par.append(jk.get(p, -1))
        if p is not None and p not in jk:
            a = parent.get(p)
            while a is not None:
                if a in jk:
                    raise ValueError("a non-joint node sits between two joints")
                a = parent.get(a)
        if p not in jk:
            top[k] = world[p] if p is not None else np.eye(4)

    def depth(k):
        return 0 if par[k] < 0 else 1 + depth(par[k])

    def polar(L):
        U, _, Vt = np.linalg.svd(L)
        return U @ Vt
    Wm = np.array([world[j] for j in joints])
    return {"joints": joints, "names": [nodes[j].get("name") for j in joints], "parent": par,
            "order": sorted(range(len(joints)), key=depth),
            "tl": np.array([nodes[j].get("translation", [0, 0, 0]) for j in joints], dtype=np.float64),
            "rl": _quat_to_mat(np.array([nodes[j].get("rotation", [0, 0, 0, 1]) for j in joints], dtype=np.float64)),
            "sl": np.array([nodes[j].get("scale", [1, 1, 1]) for j in joints], dtype=np.float64),
            "Pw": Wm[:, :3, 3].copy(), "Lw0": Wm[:, :3, :3].copy(), "Rw": np.array([polar(M[:3, :3]) for M in Wm]),
            "top": {k: (M[:3, :3].copy(), polar(M[:3, :3]), M[:3, 3].copy()) for k, M in top.items()}}


def retarget_bvh(glb, bvh, name_map=None, fps=30.0, first_frame=1, chunk=2048):
    """Parsed BVH (parse_bvh) -> pose arrays on skin 0 of the GLB bytes, plus a report."""
    name_map = CMU_MAP if name_map is None else name_map
    rig = gltf_rig(glb)
    tn, par, order = rig["names"], rig["parent"], rig["order"]
    ti = {n: k for k, n in enumerate(tn)}
    si = {n: j for j, n in enumerate(bvh["names"])}
    mapping = {t: si[s] for s, t in name_map.items() if t and s in si and t in ti}
    for need in ("pelvis", "thigh_l", "thigh_r"):
        if need not in mapping:
            raise ValueError(f"no source joint maps to {need}")
    Ps0, ends0 = bvh_rest_positions(bvh)
    Pt0, Rt0 = rig["Pw"], rig["Rw"]
    sa = Ps0[mapping["thigh_l"]] - Ps0[mapping["thigh_r"]]; ta = Pt0[ti["thigh_l"]] - Pt0[ti["thigh_r"]]
    yaw = math.atan2(sa[2] * ta[0] - sa[0] * ta[2], sa[0] * ta[0] + sa[2] * ta[2])
    Y = _axis_rot("Y", math.degrees(yaw))
    kids = {k: [c for c in range(len(tn)) if par[c] == k] for k in range(len(tn))}

    def main_child(k):
        ks = [tn[c] for c in kids[k] if tn[c] in mapping]
        return next((p for p in PRIORITY if p in ks), ks[0] if ks else None)
    SW, swings, checked = {}, {}, []
    for k in order:
        n = tn[k]
        if n not in mapping:
            continue
        ch = main_child(k) if n != "pelvis" else None
        if ch is not None:
            sd = Y @ (Ps0[mapping[ch]] - Ps0[mapping[n]]); td = Pt0[ti[ch]] - Pt0[k]
            if np.linalg.norm(sd) > 1e-9 and np.linalg.norm(td) > 1e-9:
                SW[n] = _swing(td, sd); swings[n] = round(float(_rot_angle_deg(SW[n])), 2)
                checked.append((n, ch, bvh["parents"][mapping[ch]] == mapping[n]))
                continue
        a = par[k]
        while a >= 0 and tn[a] not in SW:
            a = par[a]
        SW[n] = SW[tn[a]] if (a >= 0 and n != "pelvis") else np.eye(3)
    a = par[ti["pelvis"]]
    while a >= 0:
        if tn[a] in mapping:
            raise ValueError("the pelvis has a mapped ancestor")
        a = par[a]

    feet = [ti[n] for n in FOOT_JOINTS if n in ti] or list(range(len(tn)))

    def leg(P, j):
        return sum(np.linalg.norm(P[j[s + "calf"]] - P[j[s + "thigh"]]) + np.linalg.norm(P[j[s + "foot"]] - P[j[s + "calf"]])
                   for s in ("l", "r")) / 2
    ref = first_frame - 1 if first_frame >= 1 else None
    if ref is None:
        Pr, er = Ps0, ends0
    else:
        Wr, Pr = bvh_pose(bvh, [ref]); Wr, Pr = Wr[0], Pr[0]
        er = np.array([Pr[j] + Wr[j] @ np.asarray(o) for j, os_ in bvh["ends"].items() for o in os_]).reshape(-1, 3)
    H_s = Pr[mapping["pelvis"]][1] - min(Pr[:, 1].min(), er[:, 1].min() if len(er) else np.inf)
    H_t = Pt0[ti["pelvis"]][1] - Pt0[feet, 1].min()
    if H_s <= 1e-9:
        raise ValueError("the source standing height is not positive")
    if all(f"{b}_{s}" in mapping for b in ("calf", "foot") for s in "lr"):
        sj = {f"{s}{b}": mapping[f"{b}_{s}"] for b in ("thigh", "calf", "foot") for s in "lr"}
        tj = {f"{s}{b}": ti[f"{b}_{s}"] for b in ("thigh", "calf", "foot") for s in "lr"}
        scale, rule = leg(Pt0, tj) / leg(Ps0, sj), "leg_length"
    else:
        scale = H_t / H_s
        rule = "hip_height"
    dt = bvh["frame_time"]; nf = bvh["motion"].shape[0]
    if nf <= first_frame:
        raise ValueError("the BVH has no frames after first_frame")
    n_out = int(math.floor((nf - 1 - first_frame) * dt * fps + 1e-6)) + 1
    src = np.minimum(first_frame + np.rint(np.arange(n_out) / fps / dt).astype(int), nf - 1)
    J = len(tn); pk = ti["pelvis"]
    T = np.repeat(rig["tl"][None], n_out, axis=0); Q = np.empty((n_out, J, 4))
    _, Pfirst = bvh_pose(bvh, [first_frame])
    h0 = Pfirst[0, mapping["pelvis"]]
    Lp_pelvis = rig["top"][pk][0] if par[pk] < 0 else rig["Lw0"][par[pk]]   # static: no mapped ancestor
    dir_err, floor_min, ang_max, chord = 0.0, np.inf, 0.0, {}
    for c0 in range(0, n_out, chunk):
        idx = src[c0:c0 + chunk]; F = len(idx)
        Ws, Ps = bvh_pose(bvh, idx)
        Wt = np.empty((F, J, 3, 3)); Rl = np.empty((F, J, 3, 3))
        for k in order:
            Wp = Wt[:, par[k]] if par[k] >= 0 else rig["top"][k][1]
            if tn[k] in mapping:
                Wt[:, k] = (Y @ Ws[:, mapping[tn[k]]] @ Y.T @ SW[tn[k]]) @ Rt0[k]
            else:
                Wt[:, k] = Wp @ rig["rl"][k]
            Rl[:, k] = np.swapaxes(Wp, -1, -2) @ Wt[:, k]
        v = Ps[:, mapping["pelvis"]] - np.array([h0[0], H_s, h0[2]])
        d = (v @ Y.T) * scale
        Tc = T[c0:c0 + F]
        Tc[:, pk] = rig["tl"][pk] + d @ np.linalg.inv(Lp_pelvis).T
        Q[c0:c0 + F] = _mat_to_quat(Rl)
        # self-checks on the posed target: bone directions vs the source, feet vs the floor, largest rotation
        Lw = np.empty((F, J, 3, 3)); Pw = np.empty((F, J, 3))
        for k in order:
            if par[k] >= 0:
                Lp, Pp = Lw[:, par[k]], Pw[:, par[k]]
            else:
                Lp, Pp = rig["top"][k][0], rig["top"][k][2]
            Pw[:, k] = Pp + (Tc[:, k] @ Lp.T if Lp.ndim == 2 else np.einsum("fab,fb->fa", Lp, Tc[:, k]))
            Lw[:, k] = Lp @ (Rl[:, k] * rig["sl"][k])
        for n, ch, direct in checked:
            dtgt = Pw[:, ti[ch]] - Pw[:, ti[n]]
            dsrc = (Ps[:, mapping[ch]] - Ps[:, mapping[n]]) @ Y.T
            cosv = np.einsum("fa,fa->f", dtgt, dsrc) / (np.linalg.norm(dtgt, axis=1) * np.linalg.norm(dsrc, axis=1))
            e = float(np.degrees(np.arccos(np.clip(cosv, -1, 1))).max())
            if direct:
                dir_err = max(dir_err, e)
            else:
                chord[n] = max(chord.get(n, 0.0), e)
        floor_min = min(floor_min, float(Pw[:, feet, 1].min()))
        ang_max = max(ang_max, float(_rot_angle_deg(np.swapaxes(rig["rl"][None], -1, -2) @ Rl).max()))
    for fi in range(1, n_out):
        flip = np.einsum("ja,ja->j", Q[fi], Q[fi - 1]) < 0
        Q[fi, flip] *= -1
    rep = {"fps": fps, "frames": n_out, "source_frames": nf, "source_fps": round(1 / dt, 4), "first_frame": first_frame,
           "source_frames_used": src.tolist() if n_out <= 16 else [int(src[0]), int(src[-1])],
           "mapped_joints": len(mapping), "unmapped_target_joints": [n for n in tn if n not in mapping],
           "hip_scale": round(float(scale), 9), "scale_rule": rule, "facing_yaw_deg": round(math.degrees(yaw), 3),
           "rest_swing_deg": swings, "dir_err_max_deg": round(dir_err, 9), "dir_checked_bones": sum(1 for c in checked if c[2]),
           "chord_err_max_deg": {k: round(v, 3) for k, v in chord.items()}, "source_standing_height": round(float(H_s), 5),
           "foot_min_y": round(floor_min, 5), "foot_rest_min_y": round(float(Pt0[feet, 1].min()), 5),
           "max_local_rotation_from_rest_deg": round(ang_max, 3),
           "root_travel_m": round(float(np.linalg.norm((T[-1, pk] - T[0, pk])[[0, 2]])), 4)}
    pose = {"joint_nodes": np.array(rig["joints"]), "joint_names": np.array(tn), "translation": T, "rotation": Q,
            "rest_translation": rig["tl"].copy(), "fps": float(fps)}
    return pose, rep


def bvh_clip_name(path, prefix="CMU"):
    stem = os.path.splitext(os.path.basename(str(path)))[0]
    return prefix + "_" + re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9]+", "_", stem)).strip("_")


def load_name_map(path):
    if path is None:
        return CMU_MAP
    m = json.load(open(path))
    return m.get("map", m)


def retarget_bvh_file(target_path, src_path, out_dir, name_map=None, fps=30.0, prefix="CMU", first_frame=1):
    """One BVH file -> OUT/<clip>/pose.npz (export_clips / fight_export input) and report.json."""
    with open(src_path) as fh:
        bvh = parse_bvh(fh.read())
    with open(target_path, "rb") as fh:
        pose, rep = retarget_bvh(fh.read(), bvh, name_map=name_map, fps=fps, first_frame=first_frame)
    name = bvh_clip_name(src_path, prefix)
    os.makedirs(os.path.join(out_dir, name), exist_ok=True)
    np.savez_compressed(os.path.join(out_dir, name, "pose.npz"), **pose)
    rep = {"source": os.path.basename(str(src_path)), "clip": name, **rep}
    with open(os.path.join(out_dir, name, "report.json"), "w") as fh:
        json.dump(rep, fh, indent=1)
    return rep


def main_bvh(o):
    os.makedirs(o["out"], exist_ok=True)
    nm = load_name_map(o["name_map"])
    reps = []
    for src in o["sources"]:
        reps.append(retarget_bvh_file(o["target"], src, o["out"], name_map=nm, fps=o["fps"]))
        print("RETARGETED", json.dumps({k: reps[-1][k] for k in ("clip", "frames", "hip_scale", "dir_err_max_deg")}))
    with open(os.path.join(o["out"], "retarget_summary.json"), "w") as fh:
        json.dump(reps, fh, indent=1)
    return reps


def main():
    o = parse()
    if o["source"] == "bvh":
        return main_bvh(o)
    if bpy is None:
        raise SystemExit("the FBX source runs inside Blender (see the usage above); --source bvh does not")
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
