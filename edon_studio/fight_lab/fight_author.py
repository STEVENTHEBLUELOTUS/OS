"""EDON fight lab (V9.2.6): two rigged 65-joint characters in a procedural, Wing Chun-inspired exchange.

blender -b --factory-startup --python-exit-code 1 --python fight_lab/fight_author.py -- \
    --a A.glb --b B.glb --out OUTDIR [--distance 0.92] [--render]

Choreography is SYNTHETIC: keyframed IK targets for wrists and ankles, FK pelvis and spine, hit
targets found by raycasting the opponent's deformed mesh at the hit frame. It is not motion capture.
Fingers are not curled (the PR Flag's finger joints carry no skin weights), so strikes are open-hand.

Writes OUTDIR/fight_report.json (events, F1-F5 gates, reach checks), OUTDIR/pose_{A,B}.npz (per-frame
glTF-space local translation/rotation of every joint node, for edon_gltf_fix.append_animation) and
OUTDIR/verts_{A,B}.npz (fighter-local deformed vertices at check frames, for the round-trip test).
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import edon_gltf_fix as gf  # noqa: E402
sys.path.insert(0, HERE)
from fight_export import in_bone_set  # noqa: E402

FPS = 30
FRAMES = 180                      # frames 0..179, 6 s
CHECK_FRAMES = (0, 36, 44, 52, 92, 124, 136, 179)
SIDES = ("l", "r")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:]
    o = {"a": None, "b": None, "out": None, "gap": 0.05, "render": False, "style": "wing_chun"}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k == "render":
            o["render"] = True; i += 1
        else:
            o[k] = float(argv[i + 1]) if k == "gap" else argv[i + 1]; i += 2
    if not (o["a"] and o["b"] and o["out"]):
        raise SystemExit("--a, --b and --out are required")
    os.makedirs(o["out"], exist_ok=True)
    return o


# ---------------------------------------------------------------- fighters
class Fighter:
    def __init__(self, tag, path):
        self.tag, self.path = tag, path
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        self.arm = next(o for o in new if o.type == "ARMATURE")
        shapes = {pb.custom_shape.name for pb in self.arm.pose.bones if pb.custom_shape}
        self.meshes = sorted([o for o in new if o.type == "MESH" and o.name not in shapes
                              and not any(c.name == "glTF_not_exported" for c in o.users_collection)],
                             key=lambda o: o.name)
        for o in new:
            if o.type == "MESH" and o not in self.meshes:
                o.hide_render = True
        ad = self.arm.animation_data or self.arm.animation_data_create()
        for tr in ad.nla_tracks:
            tr.mute = True
        ad.action = None
        for pb in self.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)
        self.A0 = self.arm.matrix_world.copy()
        self.root = bpy.data.objects.new(tag + "_root", None)
        bpy.context.scene.collection.objects.link(self.root)
        self.arm.parent = self.root
        self.gltf, self.bin = gf.read_glb(open(path, "rb").read())
        self.bones = self.arm.data.bones
        # rest measurements in fighter-local (f, r, u): forward = -Y, right = -X, up = +Z
        self.rest = {b.name: self.flu(b.head_local) for b in self.bones}
        self.reach = {s: (self.bones["upperarm_" + s].head_local - self.bones["lowerarm_" + s].head_local).length
                      + (self.bones["lowerarm_" + s].head_local - self.bones["hand_" + s].head_local).length for s in SIDES}
        self.hand_len = {s: max((self.bones["hand_" + s].head_local - self.bones[n].tail_local).length
                                for n in self.bones.keys() if n.startswith("middle_") and n.endswith("_" + s))
                         for s in SIDES}
        self.leg = {s: (self.bones["thigh_" + s].head_local - self.bones["calf_" + s].head_local).length
                    + (self.bones["calf_" + s].head_local - self.bones["foot_" + s].head_local).length for s in SIDES}
        self.empties = {}
        self.vgroups = self._vertex_sets()
        self.dominant = np.concatenate([self._dominant(m) for m in self.meshes])

    def _dominant(self, m):
        names = {g.index: g.name for g in m.vertex_groups}
        return np.array([names.get(max(v.groups, key=lambda g: g.weight).group, "?") if len(v.groups) else "-"
                         for v in m.data.vertices], dtype="U24")

    @staticmethod
    def flu(v):
        return Vector((-v.y, -v.x, v.z))

    @staticmethod
    def xyz(f, r, u):
        return Vector((-r, -f, u))

    def _vertex_sets(self):
        """Per mesh: vertex indices dominated by limb bones (weight > 0.3)."""
        arm_bones = {s: {"hand_" + s, "lowerarm_" + s} | {n for n in self.bones.keys()
                         if n.split("_")[0] in FINGERS and n.endswith("_" + s)} for s in SIDES}
        leg_bones = {s: {"foot_" + s, "ball_" + s, "ball_leaf_" + s, "calf_" + s} for s in SIDES}
        foot_bones = {s: {"foot_" + s, "ball_" + s, "ball_leaf_" + s} for s in SIDES}
        knee_bones = {s: {"thigh_" + s, "calf_" + s} for s in SIDES}
        elbow_bones = {s: {"upperarm_" + s, "lowerarm_" + s} for s in SIDES}
        fullleg_bones = {s: {"thigh_" + s} | leg_bones[s] for s in SIDES}
        fullarm_bones = {s: {"upperarm_" + s} | arm_bones[s] for s in SIDES}
        sets = {}
        for m in self.meshes:
            names = {g.index: g.name for g in m.vertex_groups}
            entry = {}
            for key, groups in (("arm", arm_bones), ("leg", leg_bones), ("foot", foot_bones),
                                ("knee", knee_bones), ("elbow", elbow_bones),
                                ("fullleg", fullleg_bones), ("fullarm", fullarm_bones)):
                for s in SIDES:
                    idx = [v.index for v in m.data.vertices
                           if in_bone_set([(names.get(g.group), g.weight) for g in v.groups], groups[s])]
                    entry[f"{key}_{s}"] = np.array(idx, dtype=np.int64)
            entry["head"] = np.array([v.index for v in m.data.vertices
                                      if in_bone_set([(names.get(g.group), g.weight) for g in v.groups], {"Head", "neck_01"})],
                                     dtype=np.int64)
            sets[m.name] = entry
        return sets

    # ---- controls
    def empty(self, name, loc, rot=None):
        e = bpy.data.objects.new(f"{self.tag}_{name}", None)
        bpy.context.scene.collection.objects.link(e)
        e.parent = self.root
        e.location = loc
        e.rotation_mode = "QUATERNION"
        if rot is not None:
            e.rotation_quaternion = rot
        self.empties[name] = e
        return e

    def rig(self):
        for s in SIDES:
            w = self.empty("wrist_" + s, self.bones["hand_" + s].head_local)
            ep = self.empty("elbow_pole_" + s, self.xyz(0.0, (0.45 if s == "r" else -0.45), self.rest["upperarm_" + s].z - 0.55))
            c = self.arm.pose.bones["lowerarm_" + s].constraints.new("IK")
            c.target, c.pole_target, c.chain_count = w, ep, 2
            fb = self.bones["foot_" + s]
            a = self.empty("ankle_" + s, fb.head_local, fb.matrix_local.to_quaternion())
            kp = self.empty("knee_pole_" + s, self.xyz(0.6, self.rest["thigh_" + s].y, 0.45))
            c = self.arm.pose.bones["calf_" + s].constraints.new("IK")
            c.target, c.pole_target, c.chain_count = a, kp, 2
            cr = self.arm.pose.bones["foot_" + s].constraints.new("COPY_ROTATION")
            cr.target, cr.target_space, cr.owner_space = a, "WORLD", "WORLD"

    def calibrate_poles(self):
        """Pick each pole angle (45-degree steps) that puts the elbow/knee on the pole's side."""
        chosen = {}
        for s in SIDES:
            for bone, top, end, pole in (("lowerarm_" + s, "upperarm_" + s, "hand_" + s, "elbow_pole_" + s),
                                         ("calf_" + s, "thigh_" + s, "foot_" + s, "knee_pole_" + s)):
                c = self.arm.pose.bones[bone].constraints[0]
                best = None
                for deg in range(-180, 180, 45):
                    c.pole_angle = math.radians(deg)
                    bpy.context.view_layer.update()
                    pb = self.arm.pose.bones
                    mid = (pb[top].head + pb[end].head) / 2
                    joint = pb[bone].head
                    pole_l = self.root.matrix_world.inverted() @ self.empties[pole].matrix_world.translation
                    pole_a = self.A0.inverted() @ pole_l
                    score = (joint - mid).normalized().dot((pole_a - mid).normalized())
                    if best is None or score > best[0]:
                        best = (score, deg)
                c.pole_angle = math.radians(best[1])
                chosen[bone] = {"pole_angle_deg": best[1], "alignment": round(best[0], 3)}
        bpy.context.view_layer.update()
        return chosen

    # ---- keyframes
    def key(self, name, frame, f, r, u, rot=None):
        e = self.empties[name]
        e.location = self.xyz(f, r, u)
        e.keyframe_insert("location", frame=frame)
        if name.startswith("ankle_"):
            base = self.bones["foot_" + name[-1]].matrix_local.to_quaternion()
            e.rotation_quaternion = (rot @ base) if rot is not None else base
            e.keyframe_insert("rotation_quaternion", frame=frame)

    def key_body(self, frame, df=0.0, du=0.0, yaw=0.0, pitch=0.0, dr=0.0, roll=0.0):
        """Pelvis offset (forward df, right dr, up du) and torso yaw/pitch/roll in degrees over the spine
        (roll > 0 leans toward the character's right)."""
        pb = self.arm.pose.bones["pelvis"]
        rest_rot = self.bones["pelvis"].matrix_local.to_3x3()
        pb.location = rest_rot.inverted() @ self.xyz(df, dr, du)
        q_rest = rest_rot.to_quaternion()
        pb.rotation_quaternion = q_rest.inverted() @ Quaternion((0, 0, 1), math.radians(yaw) * 0.25) @ q_rest
        pb.keyframe_insert("location", frame=frame); pb.keyframe_insert("rotation_quaternion", frame=frame)
        for name in ("spine_01", "spine_02", "spine_03"):
            q = self.bones[name].matrix_local.to_quaternion()
            d = (Quaternion((0, 0, 1), math.radians(yaw) * 0.25) @ Quaternion((1, 0, 0), math.radians(pitch) / 3)
                 @ Quaternion((0, 1, 0), -math.radians(roll) / 3))
            sb = self.arm.pose.bones[name]
            sb.rotation_quaternion = q.inverted() @ d @ q
            sb.keyframe_insert("rotation_quaternion", frame=frame)

    def to_local(self, world):
        return self.flu(self.root.matrix_world.inverted() @ world)

    def bone_world(self, name):
        dg = bpy.context.evaluated_depsgraph_get()
        ev = self.arm.evaluated_get(dg)
        return ev.matrix_world @ ev.pose.bones[name].head

    def eval_mesh(self):
        """Deformed world vertices and triangles of all character meshes (stacked)."""
        dg = bpy.context.evaluated_depsgraph_get()
        verts, tris, offsets, off = [], [], {}, 0
        for m in self.meshes:
            ev = m.evaluated_get(dg)
            me = ev.to_mesh()
            co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
            mw = np.array(ev.matrix_world)
            co = co @ mw[:3, :3].T + mw[:3, 3]
            me.calc_loop_triangles()
            t = np.empty(len(me.loop_triangles) * 3, dtype=np.int64); me.loop_triangles.foreach_get("vertices", t)
            verts.append(co); tris.append(t.reshape(-1, 3) + off); offsets[m.name] = off
            off += len(co)
            ev.to_mesh_clear()
        return np.concatenate(verts), np.concatenate(tris), offsets

    def limb_indices(self, key, offsets):
        return np.concatenate([self.vgroups[m.name][key] + offsets[m.name] for m in self.meshes])


HAND_BONES = lambda s: {"hand_" + s, "lowerarm_" + s} | {f"{f}_{i:02d}_{s}" for f in FINGERS for i in (1, 2, 3)} \
    | {f"{f}_04_leaf_{s}" for f in FINGERS}


LIMB_SET = {"hand": "arm", "foot": "leg", "knee": "knee", "elbow": "elbow", "forearm": "arm"}
# the striking LIMB excluded from the overlap gate during a hit window (contact itself is checked on LIMB_SET)
STRIKING_LIMB = {"hand": "arm", "foot": "leg", "knee": "fullleg", "elbow": "fullarm", "forearm": "arm"}


def event_windows(events, w=3):
    """frame -> events active there: grabs over [frame, end_frame], everything else frame +- w."""
    out = {}
    for e in events:
        lo, hi = (e["frame"], e["end_frame"]) if e["type"] == "grab" else (e["frame"] - w, e["frame"] + w)
        for fr in range(lo, hi + 1):
            out.setdefault(fr, []).append(e)
    return out


def limb_key(limb):
    kind, side = limb.rsplit("_", 1)
    return f"{LIMB_SET[kind]}_{side}"


def involved_masks(A, B, data, frame_events, table=None):
    """Vertices excluded from the overlap gate at one frame. `table` maps strike kind -> excluded limb;
    the default is the whole striking limb (the pre-registered wording); LIMB_SET gives the narrower
    set the lab used before 2026-12-08, kept as a reported diagnostic."""
    table = STRIKING_LIMB if table is None else table
    inv = {"A": np.zeros(len(data["A"][0]), bool), "B": np.zeros(len(data["B"][0]), bool)}
    for e in frame_events:
        att = A if e["attacker"] == "A" else B
        dfn = B if att is A else A
        if e["type"] == "hit":
            kind, side = e["limb"].rsplit("_", 1)
            inv[att.tag][att.limb_indices(f"{table[kind]}_{side}", data[att.tag][2])] = True
        elif e["type"] == "block":
            inv[dfn.tag][dfn.limb_indices(limb_key(e["limb"]), data[dfn.tag][2])] = True
            inv[att.tag][att.limb_indices(limb_key(e["blocks"]), data[att.tag][2])] = True
        elif e["type"] == "grab":
            for sd in SIDES:
                inv[att.tag][att.limb_indices("arm_" + sd, data[att.tag][2])] = True
            inv[dfn.tag][dfn.limb_indices("head", data[dfn.tag][2])] = True
    return inv


def resolve_hand_clipping(A, B, at, ev_by_frame, frames, limit=0.015, max_passes=6):
    """Nudge wrist targets apart wherever a hand clips into the opponent outside strike/block windows.
    Returns the nudge log. Only hands are moved; bodies, feet and strike keys are left alone."""
    log = []
    for p in range(max_passes):
        moved = 0
        for fr in frames:
            at(fr)
            data = {F.tag: F.eval_mesh() for F in (A, B)}
            inv = involved_masks(A, B, data, ev_by_frame.get(fr, []))
            for me, other in ((A, B), (B, A)):
                v, _, _ = data[me.tag]
                ov, ot, _ = data[other.tag]
                keep_t = ~inv[other.tag][ot].any(axis=1)
                tree = bvh(ov, ot[keep_t])
                idx = np.flatnonzero(~inv[me.tag])
                depth = signed_depths(v[idx], tree)
                if not len(depth) or depth.max() <= limit:
                    continue
                k = idx[int(depth.argmax())]
                bone = str(me.dominant[k])
                side = next((sd for sd in SIDES if bone in HAND_BONES(sd)), None)
                if side is None:
                    continue                          # not a hand: leave it for the gate to report
                loc, nrm, _, _ = tree.find_nearest(Vector(v[k]))
                push = (Vector(v[k]) - loc).normalized() if (Vector(v[k]) - loc).length > 1e-6 else -nrm
                push = -nrm if push.dot(nrm) > 0 else push      # inside: move out along the outward normal
                push = nrm.normalized()
                cur = me.empties["wrist_" + side].matrix_world.translation.copy()
                new_w = cur + push * (float(depth.max()) + 0.015)
                e = me.to_local(new_w)
                me.key("wrist_" + side, fr, e.x, e.y, e.z)
                log.append({"pass": p, "frame": fr, "fighter": me.tag, "hand": side,
                            "depth_m": round(float(depth.max()), 4), "into": str(other.dominant[ot[keep_t][tree.find_nearest(Vector(v[k]))[2]][0]])})
                moved += 1
        if not moved:
            break
    return log


def bvh(verts, tris):
    # plain Python floats/ints: numpy scalars crash Blender 4.0's BVHTree.FromPolygons
    return BVHTree.FromPolygons(np.asarray(verts, dtype=np.float64).tolist(), np.asarray(tris, dtype=np.int64).tolist())


def signed_depths(points, tree, limit=0.06):
    """Depth (m) of points inside the tree's surface (normal-based sign); 0 when outside or far."""
    out = np.zeros(len(points))
    for i, p in enumerate(points):
        hit = tree.find_nearest(Vector(p), limit)
        if hit[0] is not None:
            d = (Vector(p) - hit[0]).dot(hit[1])
            if d < 0:
                out[i] = -d
    return out


def surface_distance(points, tree):
    best, depth = 1e9, 0.0
    for p in points:
        loc, nrm, _, dist = tree.find_nearest(Vector(p))
        if loc is None:
            continue
        s = (Vector(p) - loc).dot(nrm)
        best = min(best, dist if s >= 0 else 0.0)
        depth = max(depth, -s if s < 0 else 0.0)
    return best, depth


def ray_to_surface(origin, target, tree):
    d = (target - origin).normalized()
    loc, nrm, _, dist = tree.ray_cast(origin, d, 5.0)
    return loc, d


# ---------------------------------------------------------------- choreography toolkit
STYLE = {   # hands: (forward, right, up relative to stance shoulder); feet: (lead f, rear f, extra width)
    "wing_chun": dict(lead=(0.36, -0.02, -0.10), rear=(0.22, 0.02, -0.16), feet=(0.12, -0.18, 0.04), drop=0.07),
    "boxing": dict(lead=(0.28, -0.05, -0.06), rear=(0.16, 0.06, -0.08), feet=(0.15, -0.22, 0.06), drop=0.06),
    "muay_thai": dict(lead=(0.30, -0.06, -0.03), rear=(0.20, 0.07, -0.04), feet=(0.12, -0.16, 0.02), drop=0.03),
    "karate": dict(lead=(0.36, -0.02, -0.22), rear=(0.06, 0.14, -0.40), feet=(0.24, -0.26, 0.07), drop=0.08),
    "kickboxing_taekwondo": dict(lead=(0.30, -0.04, -0.10), rear=(0.18, 0.05, -0.12), feet=(0.15, -0.20, 0.03), drop=0.05),
}


class Ctx:
    def __init__(self, A, B, scene, events, reach, style):
        self.A, self.B, self.scene, self.events, self.reach = A, B, scene, events, reach
        self.p = STYLE[style]

    def at(self, fr):
        self.scene.frame_set(fr)
        return bpy.context.evaluated_depsgraph_get()

    def guard(self, F, fr, df=0.0, dr=0.0, du=0.0):
        sh_u = F.rest["upperarm_l"].z - self.p["drop"]
        (lf, lr, lu), (rf, rr, ru) = self.p["lead"], self.p["rear"]
        F.key("wrist_l", fr, lf + df, lr + dr, sh_u + lu + du)
        F.key("wrist_r", fr, rf + df, rr + dr, sh_u + ru + du)

    def stance(self, F, fr, df_lead=0.0, df_rear=0.0, lift_lead=0.0, lift_rear=0.0):
        a_u = F.rest["foot_l"].z
        lf, rf, w = self.p["feet"]
        F.key("ankle_l", fr, lf + df_lead, F.rest["thigh_l"].y - w, a_u + lift_lead)
        F.key("ankle_r", fr, rf + df_rear, F.rest["thigh_r"].y + w, a_u + lift_rear)

    def body(self, F, fr, df=0.0, du=None, yaw=0.0, pitch=0.0, dr=0.0, roll=0.0):
        F.key_body(fr, df=df, du=-self.p["drop"] if du is None else du, yaw=yaw, pitch=pitch, dr=dr, roll=roll)

    def step(self, F, fr, df_from, df_to, frames=6):
        """Lead foot then rear foot travel df_from -> df_to with a 5 cm lift; pelvis follows."""
        mid = (df_from + df_to) / 2
        self.stance(F, fr, df_lead=df_from, df_rear=df_from)
        self.stance(F, fr + frames // 3, df_lead=mid, df_rear=df_from, lift_lead=0.05)
        self.stance(F, fr + frames // 2, df_lead=df_to, df_rear=df_from)
        self.stance(F, fr + 2 * frames // 3 + 1, df_lead=df_to, df_rear=mid, lift_rear=0.05)
        self.stance(F, fr + frames, df_lead=df_to, df_rear=df_to)

    # ---- strikes: raycast to the defender's mesh at the hit frame, then close the loop on the gap
    def strike(self, att, dfn, side, fr_start, fr_hit, fr_back, target_bone, up=0.0, kind="hand", shape="straight",
               pitch=-50.0):
        C = self
        C.at(fr_hit)
        dv, dt, _ = dfn.eval_mesh(); tree = bvh(dv, dt)
        hip, sh = att.bone_world("thigh_" + side), att.bone_world("upperarm_" + side)
        out = 1.0 if side == "r" else -1.0                          # outward = towards the striking side
        lateral = att.root.matrix_world.to_3x3() @ att.xyz(0.0, out, 0.0)
        fwd = att.root.matrix_world.to_3x3() @ att.xyz(1.0, 0.0, 0.0)
        tgt = dfn.bone_world(target_bone) + Vector((0, 0, up))
        if kind in ("hand", "elbow"):
            origin = sh + (lateral * 0.35 + fwd * 0.05 if shape == "hook" else Vector((0, 0, -0.35)) if shape == "uppercut" else Vector())
            base_pt = sh
        else:
            origin = hip + (lateral * 0.45 + fwd * 0.15 if shape == "round" else Vector())
            base_pt = hip
        loc, d = ray_to_surface(origin, tgt, tree)
        if loc is None:
            raise SystemExit(f"no surface between {att.tag} and {dfn.tag} at frame {fr_hit}")
        if kind == "hand":
            contact, limit, ctrl = loc - d * att.hand_len[side], att.reach[side], "wrist_" + side
            end = contact
        elif kind == "elbow":
            contact = loc - d * 0.05
            limit = (att.bones["upperarm_" + side].head_local - att.bones["lowerarm_" + side].head_local).length
            ctrl = "wrist_" + side
            end = contact + att.root.matrix_world.to_3x3() @ att.xyz(-0.12, -0.20 * out, 0.03)
        elif kind == "knee":
            contact = loc - d * 0.07
            limit = (att.bones["thigh_" + side].head_local - att.bones["calf_" + side].head_local).length
            ctrl = "ankle_" + side
            end = contact + att.root.matrix_world.to_3x3() @ att.xyz(-0.34, 0.14 * out, -0.20)
        else:
            tip = {"front": (att.bones["foot_" + side].head_local - att.bones["ball_" + side].head_local).length + 0.03,
                   "round": 0.12, "side": 0.06}[shape]
            contact = end = loc - d * tip
            limit, ctrl = att.leg[side], "ankle_" + side
        need = (contact - base_pt).length
        C.reach.append({"attacker": att.tag, "frame": fr_hit, "limb": f"{kind}_{side}", "shape": shape,
                        "needed_m": round(need, 4), "available_m": round(limit, 4), "ok": need <= limit * 0.995})
        rot = None
        if kind == "foot":
            rot = {"front": Quaternion((1, 0, 0), math.radians(pitch)),
                   "round": Quaternion((0, 0, 1), math.radians(75 * out)) @ Quaternion((1, 0, 0), math.radians(-30)),
                   "side": Quaternion((0, 0, 1), math.radians(90 * out)) @ Quaternion((1, 0, 0), math.radians(-20))}[shape]
        elif kind == "knee":
            rot = Quaternion((1, 0, 0), math.radians(25))
        e = att.to_local(end)
        if kind in ("foot", "knee"):
            C.at(fr_start - 3)
            held = att.empties[ctrl].location.copy()
            hp = Vector((-held.y, -held.x, held.z))               # empty location -> (f, r, u)
            att.key(ctrl, fr_start - 3, hp.x, hp.y, hp.z)          # flat and planted until the lift
            C.at(fr_hit)
            knee = att.to_local(att.bone_world("calf_" + side))
            if kind == "foot" and shape == "round":
                ch = att.to_local(hip) + Vector((0.15, out * 0.30, 0.0)); ch.z = 0.55
            elif kind == "foot" and shape == "side":
                ch = att.to_local(hip) + Vector((0.20, -out * 0.05, 0.0)); ch.z = 0.60
            else:
                ch = Vector((knee.x + 0.05, knee.y, knee.z - 0.15))
            att.key(ctrl, fr_start, ch.x, ch.y, ch.z, rot)
            att.key(ctrl, fr_back, ch.x, ch.y, ch.z, rot)
        elif shape in ("hook", "uppercut"):
            pre = e + (Vector((-0.10, 0.25 * out, 0.0)) if shape == "hook" else Vector((-0.05, 0.0, -0.25)))
            att.key(ctrl, fr_hit - 2, pre.x, pre.y, pre.z)
        elif kind == "elbow":
            sh_l = att.to_local(sh)
            att.key(ctrl, fr_hit - 4, sh_l.x + 0.10, sh_l.y + 0.06 * out, sh_l.z + 0.12)
        att.key(ctrl, fr_hit, e.x, e.y, e.z, rot)
        key = f"{LIMB_SET[kind]}_{side}"
        base_l = att.to_local(base_pt)
        gain, tries = (1.6, 6) if kind == "knee" else (1.0, 4)
        for _ in range(tries):                      # close the loop on the measured contact gap
            C.at(fr_hit)
            av, _, aoffs = att.eval_mesh(); dv2, dt2, _ = dfn.eval_mesh()
            gap, depth = surface_distance(av[att.limb_indices(key, aoffs)], bvh(dv2, dt2))
            stp = gap - 0.005 if gap > 0.01 else (-(depth - 0.01) if depth > 0.02 else 0.0)
            if stp == 0.0:
                break
            dl = (att.root.matrix_world.to_3x3().inverted() @ d)
            dl = Vector((-dl.y, -dl.x, dl.z)).normalized()          # world direction -> (f, r, u)
            cand = e + dl * stp * gain
            if kind == "hand" and (cand - base_l).length > limit * 0.995:
                cand = base_l + (cand - base_l).normalized() * limit * 0.995
            e = cand
            att.key(ctrl, fr_hit, e.x, e.y, e.z, rot)
        C.events.append({"type": "hit", "frame": fr_hit, "attacker": att.tag, "defender": dfn.tag,
                         "limb": f"{kind}_{side}", "shape": shape, "target_bone": target_bone})

    def punch_at(self, att, dfn, side, fr_hit, target_bone, frac=0.92, up=0.0, surface=False):
        """Key a straight hand strike toward where the target bone is now (for blocks and slips).
        surface=True stops the fingertips 2 cm short of the defender's surface as it is at fr_hit
        (a slipped punch must end where the target WAS, not deep past it)."""
        self.at(fr_hit)
        tgt = att.to_local(dfn.bone_world(target_bone) + Vector((0, 0, up)))
        sh = att.to_local(att.bone_world("upperarm_" + side))
        d = (tgt - sh); d.normalize()
        p = sh + d * (att.reach[side] * frac)
        if surface:
            dv, dt, _ = dfn.eval_mesh()
            src = att.bone_world("upperarm_" + side)
            loc, dw = ray_to_surface(src, dfn.bone_world(target_bone) + Vector((0, 0, up)), bvh(dv, dt))
            if loc is not None:
                e = loc - dw * (att.hand_len[side] + 0.02)
                p = att.to_local(e)
                if (p - sh).length > att.reach[side] * 0.995:
                    p = sh + (p - sh).normalized() * att.reach[side] * 0.995
        att.key("wrist_" + side, fr_hit, p.x, p.y, p.z)
        bpy.context.view_layer.update()

    def block(self, dfn, att, side_d, side_a, fr_block, kind_a="hand"):
        """Defender's hand intercepts the attacker's wrist or ankle at fr_block (4 cm toward the defender)."""
        self.at(fr_block)
        w = att.bone_world(("hand_" if kind_a == "hand" else "foot_") + side_a)
        toward = (dfn.bone_world("spine_03") - w); toward.z = 0; toward.normalize()
        e = dfn.to_local(w + toward * 0.04)
        dfn.key("wrist_" + side_d, fr_block, e.x, e.y, e.z)
        self.events.append({"type": "block", "frame": fr_block, "attacker": att.tag, "defender": dfn.tag,
                            "limb": f"hand_{side_d}", "blocks": f"{kind_a}_{side_a}"})

    def slip(self, dfn, att, side_a, fr_hit, dr, du=-0.04, roll=8.0, df=0.0):
        """Defender slips the attacker's punch: torso and guard shift sideways and bend; a clean miss is
        checked (the attacker's fist must stay clear)."""
        self.body(dfn, fr_hit - 4, df=df)
        self.body(dfn, fr_hit, df=df, du=-self.p["drop"] + du, dr=dr, roll=roll)
        self.body(dfn, fr_hit + 6, df=df)
        lean = math.sin(math.radians(roll)) * 0.45                 # shoulders move further than the pelvis
        self.guard(dfn, fr_hit - 4, df=df)
        self.guard(dfn, fr_hit, df=df, dr=dr + lean, du=du)
        self.guard(dfn, fr_hit + 6, df=df)
        self.events.append({"type": "evade", "frame": fr_hit, "attacker": att.tag, "defender": dfn.tag,
                            "limb": f"hand_{side_a}"})

    def grab(self, att, dfn, fr0, fr1):
        """Clinch: the attacker's hands come over the shoulders, then sit behind the defender's neck."""
        self.at(fr0 - 4)
        neck = dfn.bone_world("neck_01")
        lat = dfn.root.matrix_world.to_3x3() @ dfn.xyz(0.0, 1.0, 0.0)
        fwd = dfn.root.matrix_world.to_3x3() @ dfn.xyz(1.0, 0.0, 0.0)
        for sd, sgn in (("l", 1.0), ("r", -1.0)):
            e = att.to_local(neck + lat * (0.26 * sgn) + fwd * 0.10 + Vector((0, 0, 0.20)))
            att.key("wrist_" + sd, fr0 - 4, e.x, e.y, e.z)
        for fr in (fr0, (fr0 + fr1) // 2, fr1):
            self.at(fr)
            neck = dfn.bone_world("neck_01")
            lat = dfn.root.matrix_world.to_3x3() @ dfn.xyz(0.0, 1.0, 0.0)
            back = dfn.root.matrix_world.to_3x3() @ dfn.xyz(-1.0, 0.0, 0.0)
            for sd, sgn in (("l", 1.0), ("r", -1.0)):
                e = att.to_local(neck + lat * (0.075 * sgn) + back * 0.05)
                att.key("wrist_" + sd, fr, e.x, e.y, e.z)
        self.at(fr1 + 3)
        neck = dfn.bone_world("neck_01")
        for sd, sgn in (("l", 1.0), ("r", -1.0)):                  # release: out and over, then home
            e = att.to_local(neck + lat * (0.26 * sgn) + fwd * 0.10 + Vector((0, 0, 0.20)))
            att.key("wrist_" + sd, fr1 + 3, e.x, e.y, e.z)
        sh_u = att.rest["upperarm_l"].z - self.p["drop"]
        for sd, sgn in (("l", -1.0), ("r", 1.0)):                  # out to the side before coming home
            att.key("wrist_" + sd, fr1 + 5, 0.12, 0.40 * sgn, sh_u + 0.02)
        self.guard(att, fr1 + 9, df=0.02, du=0.10)
        bpy.context.view_layer.update()
        self.events.append({"type": "grab", "frame": fr0 - 4, "end_frame": fr1 + 3, "attacker": att.tag,
                            "defender": dfn.tag, "limb": "hand_l"})


# ---------------------------------------------------------------- styles (180 frames, 30 fps)
def common_base(C, A_in=0.22, B_in=0.18):
    A, B = C.A, C.B
    for F in (A, B):
        C.stance(F, 0); C.guard(F, 0); C.body(F, 0)
        C.stance(F, 179); C.guard(F, 179); C.body(F, 179)


def wing_chun(C):
    A, B = C.A, C.B
    common_base(C)
    C.stance(A, 20); C.body(A, 20)
    C.stance(A, 25, df_lead=0.11, lift_lead=0.05); C.stance(A, 30, df_lead=0.22, df_rear=0.0)
    C.stance(A, 32, df_lead=0.22, df_rear=0.11, lift_rear=0.05); C.stance(A, 34, df_lead=0.22, df_rear=0.22)
    C.body(A, 30, df=0.22, du=-0.08, pitch=6)
    for fr in (34, 64):
        C.stance(A, fr, df_lead=0.22, df_rear=0.22)
    C.stance(A, 67, df_lead=0.16, df_rear=0.22, lift_lead=0.05); C.stance(A, 70, df_lead=0.10, df_rear=0.22)
    C.stance(A, 73, df_lead=0.10, df_rear=0.16, lift_rear=0.05); C.stance(A, 76, df_lead=0.10, df_rear=0.10)
    C.body(A, 64, df=0.22, du=-0.08, pitch=4); C.body(A, 76, df=0.10)
    for fr in (76, 150):
        C.stance(A, fr, df_lead=0.10, df_rear=0.10)
    C.stance(A, 154, df_lead=0.05, df_rear=0.10, lift_lead=0.05); C.stance(A, 157, df_lead=0.0, df_rear=0.10)
    C.stance(A, 160, df_lead=0.0, df_rear=0.05, lift_rear=0.05); C.stance(A, 163)
    C.body(A, 150, df=0.10); C.body(A, 163)
    for fr in (20, 106, 122):
        C.stance(B, fr)
    C.stance(B, 126, df_lead=0.09, lift_lead=0.05); C.stance(B, 131, df_lead=0.18, df_rear=0.09, lift_rear=0.05)
    C.stance(B, 134, df_lead=0.18, df_rear=0.18)
    C.stance(B, 150, df_lead=0.18, df_rear=0.18); C.stance(B, 153, df_lead=0.09, df_rear=0.18, lift_lead=0.05)
    C.stance(B, 156, df_lead=0.0, df_rear=0.18); C.stance(B, 159, df_lead=0.0, df_rear=0.09, lift_rear=0.05); C.stance(B, 162)
    C.body(B, 122); C.body(B, 134, df=0.18, du=-0.08, pitch=5); C.body(B, 150, df=0.18, du=-0.08); C.body(B, 162)
    for fr in (20, 28, 46, 60, 64, 76, 112, 118, 130, 142, 150, 160):
        C.guard(A, fr, df=0.22 if 30 <= fr <= 64 else (0.10 if 64 < fr <= 150 else 0.0))
    for fr in (20, 28, 40, 48, 60, 72, 80, 104, 116, 120, 128, 144, 160):
        C.guard(B, fr, df=0.18 if 128 <= fr <= 150 else 0.0)
    yield "calibrate"
    for fr, yaw, pitch in ((32, 18, 8), (36, 22, 9), (40, 0, 7), (44, -20, 9), (48, 0, 7), (52, 24, 10), (58, 0, 6)):
        C.body(A, fr, df=0.22, du=-0.08, yaw=yaw, pitch=pitch)
    C.punch_at(A, B, "r", 36, "spine_03", up=0.02); A.key("wrist_r", 42, 0.44, 0.02, A.rest["upperarm_l"].z - 0.23)
    C.punch_at(A, B, "l", 44, "spine_03", up=0.02); C.guard(A, 50, df=0.22)
    C.block(B, A, "l", "r", 36); C.block(B, A, "r", "l", 44)
    C.strike(A, B, "r", 46, 52, 58, "spine_03")
    C.body(B, 52); C.body(B, 58, df=-0.06, du=-0.06, pitch=-7); C.body(B, 70)
    C.body(B, 84, pitch=-6); C.body(B, 92, du=-0.05, pitch=-12); C.body(B, 104)
    C.body(A, 92, df=0.10); C.body(A, 98, df=0.03, du=-0.06, pitch=12); C.body(A, 110, df=0.10)
    C.strike(B, A, "r", 86, 92, 98, "spine_01", up=0.05, kind="foot", shape="front", pitch=-50)
    C.stance(B, 106)
    C.body(A, 120, df=0.10, yaw=-16, pitch=6); C.body(A, 124, df=0.10, yaw=-22, pitch=8); C.body(A, 130, df=0.10)
    C.punch_at(A, B, "l", 124, "spine_03", frac=0.94)
    C.block(B, A, "r", "l", 124)
    C.body(B, 136, df=0.18, du=-0.08, yaw=22, pitch=9); C.body(B, 142, df=0.18, du=-0.08)
    C.body(A, 136, df=0.10); C.body(A, 142, df=0.04, du=-0.06, pitch=-8); C.body(A, 150, df=0.10)
    C.strike(B, A, "r", 130, 136, 142, "spine_03", up=0.02)


def boxing(C):
    """Jab (parried), cross (slipped), lead hook to the head (lands), counter uppercut to the body (lands),
    one-two from B (blocked, lands)."""
    A, B = C.A, C.B
    common_base(C)
    C.step(A, 14, 0.0, 0.20); C.body(A, 14); C.body(A, 20, df=0.20)
    for fr in (20, 70): C.stance(A, fr, df_lead=0.20, df_rear=0.20)
    C.step(A, 70, 0.20, 0.08); C.body(A, 76, df=0.08)
    for fr in (76, 150): C.stance(A, fr, df_lead=0.08, df_rear=0.08)
    C.step(A, 150, 0.08, 0.0); C.body(A, 156)
    for fr in (20, 110): C.stance(B, fr)
    C.step(B, 110, 0.0, 0.16); C.body(B, 116, df=0.16)
    for fr in (116, 150): C.stance(B, fr, df_lead=0.16, df_rear=0.16)
    C.step(B, 150, 0.16, 0.0); C.body(B, 156)
    for fr in (14, 22, 34, 40, 48, 60, 66, 76, 100, 112, 124, 140, 156): C.guard(A, fr, df=0.10 if 14 < fr <= 70 else 0.04)
    for fr in (14, 22, 30, 40, 50, 56, 66, 80, 104, 112, 130, 146, 156): C.guard(B, fr, df=0.16 if 116 <= fr <= 150 else 0.0)
    yield "calibrate"
    C.body(A, 26, df=0.20, yaw=-6, pitch=4); C.body(A, 30, df=0.20, yaw=-10, pitch=6); C.body(A, 34, df=0.20)
    C.punch_at(A, B, "l", 30, "Head", up=-0.02); C.block(B, A, "r", "l", 30)
    C.body(A, 40, df=0.20, yaw=18, pitch=8); C.body(A, 44, df=0.20, yaw=24, pitch=10); C.body(A, 48, df=0.20)
    C.punch_at(A, B, "r", 44, "Head", surface=True)
    C.slip(B, A, "r", 44, dr=-0.14, roll=-12.0)
    C.body(A, 52, df=0.20, yaw=-12, pitch=4); C.body(A, 56, df=0.20, yaw=-28, pitch=6); C.body(A, 62, df=0.20)
    C.strike(A, B, "l", 50, 56, 62, "Head", up=0.0, shape="hook")
    C.body(B, 56); C.body(B, 60, du=-0.05, yaw=14, roll=6.0); C.body(B, 68)
    C.body(B, 82, du=-0.10, yaw=10, pitch=6); C.body(B, 88, du=-0.08, yaw=22, pitch=8); C.body(B, 96)
    C.strike(B, A, "r", 82, 88, 94, "spine_02", up=0.0, shape="uppercut")
    C.body(A, 88, df=0.08); C.body(A, 94, df=0.02, pitch=10); C.body(A, 104, df=0.08)
    C.body(B, 120, df=0.16, yaw=-8, pitch=4); C.body(B, 124, df=0.16, yaw=-12, pitch=6); C.body(B, 128, df=0.16)
    C.punch_at(B, A, "l", 124, "Head", up=-0.02); C.block(A, B, "r", "l", 124)
    C.body(B, 132, df=0.16, yaw=20, pitch=8); C.body(B, 136, df=0.16, yaw=24, pitch=10); C.body(B, 142, df=0.16)
    C.strike(B, A, "r", 130, 136, 142, "spine_03", up=0.02)
    C.body(A, 136, df=0.08); C.body(A, 142, df=0.02, pitch=-8); C.body(A, 150, df=0.08)


def muay_thai(C):
    """Teep to the midsection (lands), rear roundhouse to the body (lands), clinch with a knee (lands),
    elbow from the clinch to the head (lands), Leo's counter leg kick to the lead thigh (lands)."""
    A, B = C.A, C.B
    common_base(C)
    C.stance(A, 20)
    C.step(A, 34, 0.0, 0.10); C.body(A, 34); C.body(A, 40, df=0.10)
    for fr in (40, 60): C.stance(A, fr, df_lead=0.10, df_rear=0.10)
    C.step(A, 60, 0.10, 0.38); C.body(A, 66, df=0.38)
    for fr in (66, 118): C.stance(A, fr, df_lead=0.38, df_rear=0.38)
    C.step(A, 118, 0.38, 0.10); C.body(A, 124, df=0.10)
    for fr in (124, 156): C.stance(A, fr, df_lead=0.10, df_rear=0.10)
    C.step(A, 156, 0.10, 0.0); C.body(A, 162)
    for fr in (20, 156): C.stance(B, fr)
    for fr in (16, 30, 40, 56, 62, 124, 132, 156): C.guard(A, fr, df=0.10 if 40 <= fr <= 62 or 124 <= fr <= 156 else 0.0)
    for fr in (16, 40, 50, 60, 66, 112, 124, 150, 160): C.guard(B, fr)
    for fr in (70, 100): C.guard(B, fr, df=-0.14, du=-0.04)            # compact guard inside the clinch
    C.guard(A, 64, df=0.02, du=0.10)                                      # hands up by the face while stepping in
    sq = STYLE["muay_thai"]["feet"][1] - STYLE["muay_thai"]["feet"][0]     # lead foot back level with the rear
    C.stance(B, 66); C.stance(B, 72, df_lead=sq / 2, lift_lead=0.04); C.stance(B, 76, df_lead=sq)
    C.stance(B, 100, df_lead=sq); C.stance(B, 104, df_lead=sq / 2, lift_lead=0.04); C.stance(B, 108)
    yield "calibrate"
    C.body(A, 18); C.body(A, 24, du=-0.01, pitch=-6); C.body(A, 32)
    C.strike(A, B, "l", 18, 24, 30, "spine_01", up=0.02, kind="foot", shape="front", pitch=-45)
    C.stance(A, 34)
    C.body(B, 24); C.body(B, 30, df=-0.05, pitch=8); C.body(B, 40)
    C.body(A, 44, df=0.10, yaw=24); C.body(A, 50, df=0.10, yaw=40, pitch=-4); C.body(A, 56, df=0.10)
    C.strike(A, B, "r", 44, 50, 56, "spine_02", up=-0.02, kind="foot", shape="round")
    C.stance(A, 60, df_lead=0.10, df_rear=0.10)
    C.body(B, 50); C.body(B, 56, dr=0.05, roll=-6.0); C.body(B, 66)
    C.grab(A, B, 72, 100)
    C.body(A, 84, df=0.38, pitch=4); C.body(A, 90, df=0.40, pitch=-6); C.body(A, 98, df=0.38)
    C.strike(A, B, "r", 84, 90, 96, "spine_01", up=0.0, kind="knee")
    C.stance(A, 100, df_lead=0.38, df_rear=0.38)
    C.body(B, 90); C.body(B, 96, pitch=14); C.body(B, 110, pitch=10); C.body(B, 118, pitch=-6, roll=8.0); C.body(B, 128)
    C.body(A, 104, df=0.38, yaw=-12); C.body(A, 110, df=0.38, yaw=-32, pitch=6); C.body(A, 116, df=0.38)
    C.strike(A, B, "r", 104, 110, 116, "Head", up=0.0, kind="elbow")
    C.body(B, 138, yaw=24); C.body(B, 144, yaw=38, pitch=-4); C.body(B, 150)
    C.strike(B, A, "r", 138, 144, 150, "thigh_l", up=-0.10, kind="foot", shape="round")
    C.stance(B, 154)
    C.body(A, 144, df=0.10); C.body(A, 148, df=0.10, roll=-6.0); C.body(A, 156, df=0.10)


def karate(C):
    """Reverse punch (gyaku-zuki, lands), front kick (mae-geri) caught by a low block, counter reverse
    punch (lands), rising-block of a lunge punch."""
    A, B = C.A, C.B
    common_base(C)
    C.step(A, 16, 0.0, 0.24); C.body(A, 16); C.body(A, 24, df=0.24, du=-0.10)
    for fr in (24, 66): C.stance(A, fr, df_lead=0.24, df_rear=0.24)
    C.step(A, 66, 0.24, 0.08); C.body(A, 74, df=0.08)
    for fr in (74, 150): C.stance(A, fr, df_lead=0.08, df_rear=0.08)
    C.step(A, 150, 0.08, 0.0); C.body(A, 158)
    for fr in (20, 104): C.stance(B, fr)
    C.step(B, 104, 0.0, 0.20); C.body(B, 112, df=0.20, du=-0.10)
    for fr in (112, 150): C.stance(B, fr, df_lead=0.20, df_rear=0.20)
    C.step(B, 150, 0.20, 0.0); C.body(B, 158)
    for fr in (16, 24, 40, 50, 66, 80, 96, 110, 126, 140, 158): C.guard(A, fr, df=0.24 if fr <= 66 else 0.08)
    for fr in (16, 24, 44, 60, 70, 88, 104, 114, 132, 146, 158): C.guard(B, fr, df=0.20 if 112 <= fr <= 150 else 0.0)
    yield "calibrate"
    C.body(A, 28, df=0.24, du=-0.10, yaw=10); C.body(A, 34, df=0.24, du=-0.11, yaw=26, pitch=6); C.body(A, 42, df=0.24, du=-0.10)
    C.strike(A, B, "r", 28, 34, 40, "spine_03", up=0.0)
    C.body(B, 34); C.body(B, 40, df=-0.05, pitch=-8); C.body(B, 52)
    C.body(B, 76, pitch=-4); C.body(B, 84, du=-0.05, pitch=-10); C.body(B, 92)
    C.stance(B, 76); C.stance(B, 92)
    C.at(84)
    k = B.to_local(B.bone_world("calf_r")); kick = B.to_local(A.bone_world("pelvis")) * 0.5 + B.to_local(B.bone_world("thigh_r")) * 0.5
    B.key("ankle_r", 80, k.x + 0.05, k.y, k.z - 0.15, Quaternion((1, 0, 0), math.radians(-45)))
    B.key("ankle_r", 84, kick.x, kick.y, max(kick.z, 0.45), Quaternion((1, 0, 0), math.radians(-45)))
    B.key("ankle_r", 90, k.x + 0.05, k.y, k.z - 0.15, Quaternion((1, 0, 0), math.radians(-45)))
    bpy.context.view_layer.update()
    C.block(A, B, "l", "r", 84, kind_a="foot")
    C.body(A, 84, df=0.08, du=-0.12, pitch=10)
    C.body(B, 118, df=0.20, du=-0.10, yaw=10); C.body(B, 124, df=0.20, du=-0.11, yaw=26, pitch=6); C.body(B, 132, df=0.20, du=-0.10)
    C.punch_at(B, A, "r", 124, "Head", frac=0.95)
    C.block(A, B, "r", "r", 124)
    sh_u = A.rest["upperarm_l"].z - C.p["drop"]
    for fr in (116, 128):
        A.key("wrist_l", fr, 0.20 + 0.08, -0.12, sh_u - 0.30)
    C.body(A, 132, df=0.08, yaw=24, pitch=6); C.body(A, 138, df=0.08, yaw=28, pitch=8); C.body(A, 144, df=0.08)
    C.strike(A, B, "r", 132, 138, 144, "spine_02", up=0.0)
    C.body(B, 138, df=0.20, du=-0.10); C.body(B, 144, df=0.14, du=-0.09, pitch=-8); C.body(B, 150, df=0.20, du=-0.10)


def kickboxing_taekwondo(C):
    """Jab (parried), rear roundhouse kick to the body (lands), side kick counter (lands), cross (lands)."""
    A, B = C.A, C.B
    common_base(C)
    C.step(A, 14, 0.0, 0.16); C.body(A, 14); C.body(A, 20, df=0.16)
    for fr in (20, 80): C.stance(A, fr, df_lead=0.16, df_rear=0.16)
    C.step(A, 80, 0.16, 0.04); C.body(A, 86, df=0.04)
    for fr in (86, 150): C.stance(A, fr, df_lead=0.04, df_rear=0.04)
    C.step(A, 150, 0.04, 0.0); C.body(A, 156)
    for fr in (20, 120): C.stance(B, fr)
    C.step(B, 120, 0.0, 0.18); C.body(B, 126, df=0.18)
    for fr in (126, 150): C.stance(B, fr, df_lead=0.18, df_rear=0.18)
    C.step(B, 150, 0.18, 0.0); C.body(B, 156)
    for fr in (14, 22, 30, 40, 64, 86, 104, 126, 140, 156): C.guard(A, fr, df=0.16 if fr <= 80 else 0.04)
    for fr in (14, 22, 34, 44, 60, 80, 110, 126, 140, 156): C.guard(B, fr, df=0.18 if 126 <= fr <= 150 else 0.0)
    yield "calibrate"
    C.body(A, 24, df=0.16, yaw=-8, pitch=4); C.body(A, 28, df=0.16, yaw=-10, pitch=6); C.body(A, 32, df=0.16)
    C.punch_at(A, B, "l", 28, "Head", up=-0.02); C.block(B, A, "r", "l", 28)
    C.body(A, 44, df=0.16, yaw=26); C.body(A, 50, df=0.16, yaw=44, pitch=-4); C.body(A, 58, df=0.16)
    C.strike(A, B, "r", 44, 50, 56, "spine_02", up=-0.02, kind="foot", shape="round")
    C.stance(A, 62, df_lead=0.16, df_rear=0.16)
    C.body(B, 50); C.body(B, 56, dr=0.05, roll=-6.0); C.body(B, 66)
    C.body(B, 92, yaw=-30, pitch=-6); C.body(B, 100, yaw=-60, pitch=-12); C.body(B, 110)
    C.strike(B, A, "r", 92, 100, 108, "spine_02", up=0.0, kind="foot", shape="side")
    C.stance(B, 112)
    C.body(A, 100, df=0.04); C.body(A, 106, df=-0.02, pitch=10); C.body(A, 116, df=0.04)
    C.body(B, 130, df=0.18, yaw=18, pitch=8); C.body(B, 134, df=0.18, yaw=24, pitch=10); C.body(B, 140, df=0.18)
    C.strike(B, A, "r", 128, 134, 140, "spine_03", up=0.02)
    C.body(A, 134, df=0.04); C.body(A, 140, df=-0.02, pitch=-8); C.body(A, 148, df=0.04)


STYLES = {"wing_chun": wing_chun, "boxing": boxing, "muay_thai": muay_thai, "karate": karate,
          "kickboxing_taekwondo": kickboxing_taekwondo}


def main():
    o = parse()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 0, FRAMES - 1
    A, B = Fighter("A", o["a"]), Fighter("B", o["b"])
    A.root.rotation_euler = (0, 0, math.pi / 2); B.root.rotation_euler = (0, 0, -math.pi / 2)
    for F in (A, B):
        F.rig()
    events, reach = [], []
    C = Ctx(A, B, scene, events, reach, o["style"])
    for F in (A, B):
        C.stance(F, 0); C.guard(F, 0); C.body(F, 0)
    # place them so the closest points of the two meshes, in guard at frame 0, are `gap` apart
    D = 1.6
    for _ in range(8):
        A.root.location = (-D / 2, 0, 0); B.root.location = (D / 2, 0, 0)
        scene.frame_set(0); bpy.context.view_layer.update()
        av = A.eval_mesh()[0]; bv = B.eval_mesh()[0]
        gap_now = float(bv[:, 0].min() - av[:, 0].max())   # B faces -X at +x, A faces +X at -x
        D += o["gap"] - gap_now
        if abs(o["gap"] - gap_now) < 1e-3:
            break
    at = C.at
    poles = {}
    for stage in STYLES[o["style"]](C):
        if stage == "calibrate":
            bpy.context.view_layer.update()
            poles = {"A": A.calibrate_poles(), "B": B.calibrate_poles()}
    events.sort(key=lambda e: e["frame"])

    ev_win = event_windows(events)
    nudges = resolve_hand_clipping(A, B, at, ev_win, range(FRAMES))

    # --- measure every frame
    gate_rows, poses = [], {"A": [], "B": []}
    contact_window = 3
    feet_hist = {(F.tag, s): [] for F in (A, B) for s in SIDES}
    com_ok, com_n = 0, 0
    floor_min = {"A": 1e9, "B": 1e9}
    floor_where = {}
    verts_local = {"A": {}, "B": {}}
    ev_by_frame = event_windows(events, contact_window)
    for fr in range(FRAMES):
        dg = at(fr)
        data = {}
        for F in (A, B):
            v, t, offs = F.eval_mesh()
            data[F.tag] = (v, t, offs, bvh(v, t))
            evA = F.arm.evaluated_get(dg)
            poses[F.tag].append([np.array(evA.pose.bones[b.name].matrix) for b in F.bones])
            for s in SIDES:
                feet_hist[(F.tag, s)].append((np.array(F.bone_world("foot_" + s)),
                                              np.array(F.empties["ankle_" + s].matrix_world.translation)))
            foot_idx = np.concatenate([F.limb_indices("foot_" + s, offs) for s in SIDES])
            zmin = float(v[foot_idx, 2].min())
            if zmin < floor_min[F.tag]:
                floor_min[F.tag] = zmin
                floor_where[F.tag] = {"frame": fr, "bone": str(F.dominant[foot_idx[int(v[foot_idx, 2].argmin())]])}
            low = foot_idx[v[foot_idx, 2] < 0.03]
            if len(low) >= 3:
                com = v.mean(axis=0)[:2]
                inside = _in_hull(com, v[low, :2])
                com_ok += int(inside); com_n += 1
            if fr in CHECK_FRAMES:
                inv = np.array(F.root.matrix_world.inverted())
                verts_local[F.tag][fr] = v @ inv[:3, :3].T + inv[:3, 3]
        row = {"frame": fr}
        fev = ev_by_frame.get(fr, [])
        involved = involved_masks(A, B, {k: v[:3] for k, v in data.items()}, fev)
        if any(e["type"] == "hit" and STRIKING_LIMB[e["limb"].rsplit("_", 1)[0]] != LIMB_SET[e["limb"].rsplit("_", 1)[0]]
               for e in fev):                                   # diagnostic: the narrower pre-12-08 exclusion
            narrow = involved_masks(A, B, {k: v[:3] for k, v in data.items()}, fev, LIMB_SET)
            for me, other in (("A", "B"), ("B", "A")):
                keep_t = ~narrow[other][data[other][1]].any(axis=1)
                idx = np.flatnonzero(~narrow[me])
                depth = signed_depths(data[me][0][idx], bvh(data[other][0], data[other][1][keep_t]))
                row[f"{me}_into_{other}_narrow_exclusion_m"] = float(depth.max()) if len(depth) else 0.0
                if len(depth) and depth.max() > 0.005:
                    row[f"{me}_narrow_deepest_bone"] = str((A if me == "A" else B).dominant[idx[int(depth.argmax())]])
        for me, other in (("A", "B"), ("B", "A")):
            v = data[me][0]
            ov, ot = data[other][0], data[other][1]
            if involved[other].any():
                keep_t = ~involved[other][ot].any(axis=1)
                tree = bvh(ov, ot[keep_t])
            else:
                tree = data[other][3]
            idx = np.flatnonzero(~involved[me])
            depth = signed_depths(v[idx], tree)
            row[f"{me}_into_{other}_max_m"] = float(depth.max()) if len(depth) else 0.0
            if len(depth) and depth.max() > 0.005:
                F_me = A if me == "A" else B
                row[f"{me}_deepest_bone"] = str(F_me.dominant[idx[int(depth.argmax())]])
                hit = tree.find_nearest(Vector(v[idx[int(depth.argmax())]]))
                F_o = B if me == "A" else A
                row[f"{me}_into_{other}_surface_bone"] = str(F_o.dominant[ot[keep_t][hit[2]][0]]) if involved[other].any() else str(F_o.dominant[ot[hit[2]][0]])
        gate_rows.append(row)

    # --- events: contact distances at hit/block frames
    for e in events:
        at(e["frame"])
        att = A if e["attacker"] == "A" else B
        dfn = B if att is A else A
        av, _, aoffs = att.eval_mesh(); dv, dt, doffs = dfn.eval_mesh()
        if e["type"] in ("hit", "evade"):
            pts = av[att.limb_indices(limb_key(e["limb"]), aoffs)]
            dist, depth = surface_distance(pts, bvh(dv, dt))
        elif e["type"] == "block":
            pts = dv[dfn.limb_indices(limb_key(e["limb"]), doffs)]
            sub = att.limb_indices(limb_key(e["blocks"]), aoffs)
            dist, depth = surface_distance(pts, bvh(av[sub], _sub_tris(at_tris(att), sub)))
        else:                                                   # grab: hands against the head and neck
            pts = np.concatenate([av[att.limb_indices("arm_" + sd, aoffs)] for sd in SIDES])
            sub = dfn.limb_indices("head", doffs)
            dist, depth = surface_distance(pts, bvh(dv[sub], _sub_tris(at_tris(dfn), sub)))
        e["contact_distance_m"], e["penetration_m"] = round(dist, 4), round(depth, 4)

    # --- feet
    slides = {}
    for (tag, s), hist in feet_hist.items():
        h = np.array([a for a, _ in hist]); tgt = np.array([b for _, b in hist])
        moving = np.r_[False, np.linalg.norm(np.diff(tgt, axis=0), axis=1) > 1e-4]
        planted = ~(moving | np.r_[moving[1:], False])           # target still on both sides of the frame
        worst, start = 0.0, None
        for i, p in enumerate(planted):
            if p and start is None:
                start = i
            if p and start is not None:
                worst = max(worst, float(np.linalg.norm(h[i, :2] - h[start, :2])))
            if not p:
                start = None
        slides[f"{tag}_{s}"] = round(worst, 4)

    pen = {k: max(r[k] for r in gate_rows) for k in ("A_into_B_max_m", "B_into_A_max_m")}
    hits = [e for e in events if e["type"] == "hit"]
    gates = {
        "F1_body_interpenetration_max_m": {"value": round(max(pen.values()), 4), "limit": 0.02, "pass": max(pen.values()) <= 0.02},
        "F2_strikes_reach_target": {"value": [e["contact_distance_m"] for e in hits], "limit": 0.03,
                                    "pass": all(e["contact_distance_m"] <= 0.03 for e in hits)},
        "F3_planted_foot_slide_max_m": {"value": slides, "limit": 0.02, "pass": max(slides.values()) <= 0.02},
        "F4_floor_penetration_m": {"value": {k: round(max(0.0, -v), 4) for k, v in floor_min.items()}, "limit": 0.01,
                                   "lowest_point": floor_where,
                                   "pass": all(-v <= 0.01 for v in floor_min.values())},
        "F5_com_over_support_ratio": {"value": round(com_ok / max(com_n, 1), 4), "report_only": True},
        "F1_diag_narrow_exclusion_max_m": {
            "value": round(max([r[k] for r in gate_rows for k in r if k.endswith("_narrow_exclusion_m")] or [0.0]), 4),
            "frames_over_limit": [r["frame"] for r in gate_rows
                                  if max([r[k] for k in r if k.endswith("_narrow_exclusion_m")] or [0.0]) > 0.02],
            "report_only": True,
            "note": "F1 recomputed at knee/elbow hit frames with the narrower exclusion used before 2026-12-08 "
                    "(knee strike: thigh+calf only; elbow: upper+lower arm only); F1 itself excludes the whole "
                    "striking limb, as pre-registered"},
        "evade_clearance_m": {"value": [e["contact_distance_m"] for e in events if e["type"] == "evade"],
                              "report_only": True, "note": "a clean slip keeps the fist at least 3 cm away"},
    }

    # --- poses in glTF space (per joint node: local translation and rotation per frame)
    for F in (A, B):
        export_pose(F, poses[F.tag], os.path.join(o["out"], f"pose_{F.tag}.npz"))
        np.savez_compressed(os.path.join(o["out"], f"verts_{F.tag}.npz"),
                            **{f"frame_{k}": v for k, v in verts_local[F.tag].items()},
                            mesh_names=np.array([m.name for m in F.meshes]))
    report = {"schema": "edon.fight_lab.1", "style": o["style"], "synthetic": True, "fps": FPS, "frames": FRAMES,
              "fighters": {F.tag: {"file": os.path.basename(F.path), "sha256": _sha(F.path), "reach_m": F.reach,
                                   "leg_m": F.leg, "hand_len_m": F.hand_len} for F in (A, B)},
              "placement": {"root_distance_m": round(D, 4), "guard_gap_m": o["gap"], "A": "x=-D/2 facing +X", "B": "x=+D/2 facing -X"},
              "pole_calibration": poles, "reach_checks": reach, "events": events, "gates": gates,
              "auto_hand_clipping_nudges": nudges,
              "all_gates_pass": all(g.get("pass", True) for g in gates.values()),
              "per_frame_interpenetration": gate_rows}
    with open(os.path.join(o["out"], "fight_report.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print("FIGHT", json.dumps({k: (v.get("pass") if isinstance(v, dict) else v) for k, v in gates.items()}),
          "| events", [(e["type"], e["frame"], e.get("contact_distance_m")) for e in events])
    print("REACH", reach)
    if o["render"]:
        render_sheet(o["out"], (0, 36, 44, 52, 88, 92, 124, 136, 179))


_TRIS = {}


def at_tris(F):
    v, t, offs = F.eval_mesh()
    return t


def _sub_tris(tris, idx):
    keep = set(int(i) for i in idx)
    remap = {old: new for new, old in enumerate(sorted(keep))}
    out = [[remap[a], remap[b], remap[c]] for a, b, c in tris if a in keep and b in keep and c in keep]
    return np.array(out if out else [[0, 0, 0]], dtype=np.int64)


def _in_hull(p, pts):
    pts = np.unique(np.round(pts, 4), axis=0)
    if len(pts) < 3:
        return False
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def half(points):
        h = []
        for q in points:
            while len(h) >= 2 and np.cross(h[-1] - h[-2], q - h[-2]) <= 0:
                h.pop()
            h.append(q)
        return h
    hull = half(pts)[:-1] + half(pts[::-1])[:-1]
    for i in range(len(hull)):
        a, b = hull[i], hull[(i + 1) % len(hull)]
        if np.cross(b - a, p - a) < 0:
            return False
    return True


def _sha(path):
    import hashlib
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def export_pose(F, frames, out):
    """Convert per-frame Blender pose-bone matrices to glTF node-local TRS for every joint node."""
    g = F.gltf
    nodes = g["nodes"]
    joints = g["skins"][0]["joints"]
    name_to_node = {nodes[j]["name"]: j for j in joints}
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    rest_world = _rest_world(g)
    ibm = _ibms(g, F.bin)
    Mc = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)
    G = np.linalg.inv(Mc) @ np.array(F.A0)
    bone_names = [b.name for b in F.bones]
    K = {}
    for bi, name in enumerate(bone_names):
        j = name_to_node[name]
        bind_world = np.linalg.inv(ibm[joints.index(j)])
        K[name] = np.linalg.inv(G @ np.array(F.bones[name].matrix_local)) @ bind_world
        R = K[name][:3, :3]
        if abs(np.linalg.det(R) - 1) > 1e-4 or np.abs(R @ R.T - np.eye(3)).max() > 1e-4 or np.abs(K[name][:3, 3]).max() > 1e-4:
            raise SystemExit(f"bone correction for {name} is not a pure rotation")
    T = np.zeros((len(frames), len(joints), 3)); Q = np.zeros((len(frames), len(joints), 4))
    for fi, mats in enumerate(frames):
        world = {}
        for bi, name in enumerate(bone_names):
            world[name_to_node[name]] = G @ mats[bi] @ K[name]
        for ji, j in enumerate(joints):
            p = parent.get(j)
            wp = world[p] if p in world else (rest_world[p] if p is not None else np.eye(4))
            local = np.linalg.inv(wp) @ world[j]
            T[fi, ji] = local[:3, 3]
            Q[fi, ji] = _quat(local[:3, :3])
    for ji in range(len(joints)):            # hemisphere continuity
        for fi in range(1, len(frames)):
            if np.dot(Q[fi, ji], Q[fi - 1, ji]) < 0:
                Q[fi, ji] *= -1
    rest_T = np.array([nodes[j].get("translation", [0, 0, 0]) for j in joints], dtype=np.float64)
    np.savez_compressed(out, joint_nodes=np.array(joints), joint_names=np.array([nodes[j]["name"] for j in joints]),
                        translation=T, rotation=Q, rest_translation=rest_T, fps=FPS)


def _trs(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    t = n.get("translation", [0, 0, 0]); r = n.get("rotation", [0, 0, 0, 1]); s = n.get("scale", [1, 1, 1])
    M = np.eye(4); M[:3, :3] = np.array(Quaternion((r[3], r[0], r[1], r[2])).to_matrix()) * np.array(s)
    M[:3, 3] = t
    return M


def _rest_world(g):
    nodes = g["nodes"]; out = {}

    def walk(i, P):
        W = P @ _trs(nodes[i]); out[i] = W
        for c in nodes[i].get("children", []):
            walk(c, W)
    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    return out


def _ibms(g, blob):
    acc = g["accessors"][g["skins"][0]["inverseBindMatrices"]]
    view = g["bufferViews"][acc["bufferView"]]
    a = np.frombuffer(blob, dtype="<f4", count=acc["count"] * 16, offset=view.get("byteOffset", 0) + acc.get("byteOffset", 0))
    return [m.reshape(4, 4).T.astype(np.float64) for m in a.reshape(-1, 16)]


def _quat(R):
    q = Matrix(R.tolist()).to_quaternion()
    return np.array([q.x, q.y, q.z, q.w])


def render_sheet(out_dir, frames):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"; scene.cycles.device = "CPU"; scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 320
    world = scene.world or bpy.data.worlds.new("w"); scene.world = world; world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.82, 0.85, 1)
    bpy.ops.object.light_add(type="SUN", location=(2, -3, 4)); bpy.context.active_object.data.energy = 3.0
    bpy.ops.object.camera_add(location=(0, -3.3, 1.15)); cam = bpy.context.active_object
    cam.rotation_euler = (Vector((0, 0, 0.95)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 35; scene.camera = cam
    tiles = []
    for i, fr in enumerate(frames):
        scene.frame_set(fr)
        p = os.path.join(out_dir, f"tile_{i:02d}_f{fr:03d}.png"); scene.render.filepath = p
        bpy.ops.render.render(write_still=True); tiles.append(p)
    size = 320
    sheet = np.ones((size, size * len(tiles), 4), dtype=np.float32)
    for i, p in enumerate(tiles):
        img = bpy.data.images.load(p)
        sheet[:, i * size:(i + 1) * size] = np.array(img.pixels[:], dtype=np.float32).reshape(size, size, 4)
        bpy.data.images.remove(img); os.remove(p)
    im = bpy.data.images.new("sheet", width=size * len(tiles), height=size, alpha=True)
    im.pixels = sheet.ravel(); im.filepath_raw = os.path.join(out_dir, "fight_sequence.png"); im.file_format = "PNG"; im.save()
    print("SHEET", os.path.join(out_dir, "fight_sequence.png"))


if __name__ == "__main__":
    main()
