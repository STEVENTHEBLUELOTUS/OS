"""EDON sport lab (V9.2.6): one rigged 65-joint athlete with props.

blender -b --factory-startup --python-exit-code 1 --python sport_lab/sport_author.py -- \
    --athlete A.glb --clip soccer_kick|basketball_dribble|basketball_shot|baseball_pitch|baseball_swing \
    --out OUTDIR [--render]

Choreography is SYNTHETIC (keyframed IK wrists/ankles, FK pelvis/spine), 60 fps; it is not motion capture.
Props follow an analytic track (sport_physics.py): driven by the hand, foot or bat while in contact, then
projectile motion with floor bounces (no drag, no spin). Hands are placed on props by a closed loop on the
measured mesh gap. Gates S1-S9: docs/evidence/v926/sport/PREREGISTRATION_SPORT_V926.md.

Writes OUTDIR/sport_report.json, pose.npz (glTF-space joint TRS for export_clips.py), verts.npz (athlete-
local vertices at check frames, for fight_roundtrip.py), props.glb (+ prop_track.npz) and sequence.png.
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "fight_lab"), HERE):
    sys.path.insert(0, _p)
import fight_author as fa  # noqa: E402  (rig, mesh evaluation, BVH helpers, pose export)
import props_glb  # noqa: E402
import sport_physics as sp  # noqa: E402

FPS = 60
fa.FPS = FPS                      # export_pose writes the clip at this rate
SIDES = fa.SIDES
WINDOW = 3                        # frames either side of a contact/hold where the contact limb is excluded (S3)
CLIPS = {"soccer_kick": ("Sport_Soccer_Kick", 150), "basketball_dribble": ("Sport_Basketball_Dribble", 181),
         "basketball_shot": ("Sport_Basketball_Shot", 210), "baseball_pitch": ("Sport_Baseball_Pitch", 180),
         "baseball_swing": ("Sport_Baseball_Swing", 150)}
COLORS = {"soccer": (0.95, 0.95, 0.95), "basketball": (0.85, 0.42, 0.12), "baseball": (0.97, 0.96, 0.92),
          "bat": (0.55, 0.36, 0.20)}
BAT = {"length": 0.84, "r_handle": 0.014, "r_barrel": 0.033}
MC_INV = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])     # Blender (Z-up) -> glTF (Y-up)


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:]
    o = {"athlete": None, "clip": None, "out": None, "render": False}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k == "render":
            o["render"] = True; i += 1
        else:
            o[k] = argv[i + 1]; i += 2
    if not (o["athlete"] and o["clip"] in CLIPS and o["out"]):
        raise SystemExit("--athlete, --clip (one of %s) and --out are required" % ", ".join(CLIPS))
    os.makedirs(o["out"], exist_ok=True)
    return o


def W(p):
    """athlete-local (f, r, u) -> world (root at the origin, facing +X)."""
    return np.array([p[0], -p[1], p[2]], dtype=float)


def Lc(p):
    """world -> athlete-local (f, r, u)."""
    return Vector((float(p[0]), -float(p[1]), float(p[2])))


def unit(v):
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def spline(keys, n):
    """Per-frame positions (n x 3) through keys [(frame, pos, vel_per_s or None)] (cubic Hermite;
    missing velocities are Catmull-Rom). Held constant before the first and after the last key."""
    keys = sorted(keys, key=lambda k: k[0])
    t = np.array([k[0] for k in keys], dtype=float)
    p = np.array([k[1] for k in keys], dtype=float)
    m = np.zeros_like(p)
    for i, k in enumerate(keys):
        if k[2] is not None:
            m[i] = np.asarray(k[2], dtype=float) / FPS
        elif 0 < i < len(keys) - 1:
            m[i] = (p[i + 1] - p[i - 1]) / (t[i + 1] - t[i - 1])
    out = np.zeros((n, 3))
    for fr in range(n):
        if fr <= t[0]:
            out[fr] = p[0]; continue
        if fr >= t[-1]:
            out[fr] = p[-1]; continue
        i = int(np.searchsorted(t, fr, side="right") - 1)
        h = t[i + 1] - t[i]
        s = (fr - t[i]) / h
        h00, h10, h01, h11 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s, -2 * s**3 + 3 * s**2, s**3 - s**2
        out[fr] = h00 * p[i] + h10 * h * m[i] + h01 * p[i + 1] + h11 * h * m[i + 1]
    return out


def fib_sphere(n=200):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n); th = math.pi * (1 + 5 ** 0.5) * i
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)


class Lab:
    def __init__(self, path, clip):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.scene.render.fps = FPS
        self.clip = clip
        self.clip_name, self.frames = CLIPS[clip]
        self.scene.frame_start, self.scene.frame_end = 0, self.frames - 1
        F = self.F = fa.Fighter("A", path)
        F.root.rotation_euler = (0, 0, math.pi / 2)
        F.rig()
        bpy.context.view_layer.update()
        # IK pole targets live in root space; they must travel with the pelvis or the knees and elbows invert
        # once the athlete has moved past them (the soccer run-up covers 2 m)
        self.pole_base = {n: F.empties[n].location.copy() for n in F.empties if "pole" in n}
        self.sets = {}
        for s in SIDES:
            self.sets["hand_" + s] = self._vset(fa.HAND_BONES(s) - {"lowerarm_" + s})
            self.sets["foot_" + s] = self._vset({"foot_" + s, "ball_" + s, "ball_leaf_" + s})
            self.sets["leg_" + s] = self._vset({"calf_" + s, "foot_" + s, "ball_" + s, "ball_leaf_" + s})
            self.sets["tips_" + s] = self._vset({f"{f}_03_{s}" for f in ("index", "middle", "ring")}
                                                | {f"{f}_04_leaf_{s}" for f in ("index", "middle", "ring")})
            self.sets["knuckles_" + s] = self._vset({f"{f}_01_{s}" for f in ("index", "middle", "ring", "pinky")})
        R = F.rest
        self.R = R
        self.au = R["foot_r"].z
        self.reach = F.reach["r"]
        self.props, self.events, self.flights, self.windows = {}, [], [], []
        self.outcome, self.notes, self.body_keys, self.loop_gaps = {}, [], [], {}
        self.check_frames = sorted({0, self.frames // 5, 2 * self.frames // 5, 3 * self.frames // 5,
                                    4 * self.frames // 5, self.frames - 1})
        # toe geometry for kicks: ankle -> ball-of-foot vector at rest
        d = R["ball_r"] - R["foot_r"]
        self.toe_len = d.length + 0.06
        self.foot_rest_deg = math.degrees(math.atan2(-d.z, max(d.x, 1e-6)))

    # ---------------------------------------------------------------- helpers
    def _vset(self, bones):
        out = {}
        for m in self.F.meshes:
            names = {g.index: g.name for g in m.vertex_groups}
            # a vertex belongs to the set if any one of its bones carries > 0.3 or their weights sum past 0.5
            # (smoothly skinned fingers spread weight so no single bone passes 0.3)
            out[m.name] = np.array([v.index for v in m.data.vertices
                                    if any(names.get(g.group) in bones and g.weight > 0.3 for g in v.groups)
                                    or sum(g.weight for g in v.groups if names.get(g.group) in bones) > 0.5], dtype=np.int64)
        return out

    def idx(self, key, offs):
        return np.concatenate([self.sets[key][m.name] + offs[m.name] for m in self.F.meshes])

    def at(self, fr):
        self.scene.frame_set(fr)
        return bpy.context.evaluated_depsgraph_get()

    def body(self, fr, df=0.0, du=0.0, yaw=0.0, pitch=0.0, dr=0.0, roll=0.0):
        self.F.key_body(fr, df=df, du=du, yaw=yaw, pitch=pitch, dr=dr, roll=roll)
        self.body_keys.append((fr, df, dr))
        for n, base in self.pole_base.items():                    # poles follow the pelvis (root-space xyz)
            e = self.F.empties[n]
            e.location = base + Vector((-dr, -df, 0.0))
            e.keyframe_insert("location", frame=fr)

    def df_at(self, fr):
        ks = sorted(self.body_keys)
        if fr <= ks[0][0]:
            return ks[0][1], ks[0][2]
        for (f0, a0, b0), (f1, a1, b1) in zip(ks, ks[1:]):
            if f0 <= fr <= f1:
                s = (fr - f0) / max(f1 - f0, 1)
                return a0 + s * (a1 - a0), b0 + s * (b1 - b0)
        return ks[-1][1], ks[-1][2]

    def ankle(self, s, fr, f, r, u, pitch=0.0, yaw=0.0):
        rot = None
        if pitch or yaw:
            rot = Quaternion((0, 0, 1), math.radians(yaw)) @ Quaternion((1, 0, 0), math.radians(pitch))
        self.F.key("ankle_" + s, fr, f, r, u, rot)

    def wrist(self, s, fr, f, r, u):
        self.F.key("wrist_" + s, fr, f, r, u)

    def wrist_world(self, s, fr, p):
        q = Lc(p)
        self.F.key("wrist_" + s, fr, q.x, q.y, q.z)

    def step(self, s, fr0, fr1, a, b, lift=0.08, pitch_mid=0.0):
        """Foot `s` travels from (f, r) a to b between fr0 and fr1 with a lift at mid-step; flat at both ends."""
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        self.ankle(s, fr0, a[0], a[1], self.au)
        self.ankle(s, (fr0 + fr1) // 2, mid[0], mid[1], self.au + lift, pitch=pitch_mid)
        self.ankle(s, fr1, b[0], b[1], self.au)

    def shoulder_track(self, side="r"):
        out = np.zeros((self.frames, 3))
        for fr in range(self.frames):
            self.at(fr)
            out[fr] = np.array(self.F.bone_world("upperarm_" + side))
        return out

    @staticmethod
    def torso_point(Sr, Sl, fr, fwd, lat, up):
        """A point fwd ahead of the sternum line, lat to the right, up above shoulder height (world)."""
        mid = (Sr[fr] + Sl[fr]) / 2
        right = unit(Sr[fr] - Sl[fr])
        front = unit(np.cross([0.0, 0.0, 1.0], right))
        return mid + front * fwd + right * lat + np.array([0.0, 0.0, up])

    def from_shoulder(self, S, ball, fr, dist):
        """Initial wrist guess: on the line from the ball towards the shoulder, `dist` from the ball centre."""
        return ball["track"][fr] + unit(S[fr] - ball["track"][fr]) * dist

    def add_ball(self, name, kind):
        r = sp.BALLS[kind]["radius"]
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=r, location=(0, 0, r))
        ob = bpy.context.active_object; ob.name = name
        self._material(ob, COLORS[kind])
        self.props[name] = {"kind": "ball", "ball": kind, "radius": r, "restitution": sp.BALLS[kind]["restitution"],
                            "obj": ob, "track": np.full((self.frames, 3), np.nan), "flight_mask": np.zeros(self.frames, bool)}
        return self.props[name]

    def add_bat(self):
        bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=BAT["r_handle"], radius2=BAT["r_barrel"], depth=BAT["length"])
        ob = bpy.context.active_object; ob.name = "bat"
        for v in ob.data.vertices:
            v.co.z += BAT["length"] / 2                     # knob at the object origin, tip at +length
        ob.rotation_mode = "QUATERNION"
        self._material(ob, COLORS["bat"])
        self.props["bat"] = {"kind": "bat", "obj": ob, "track": np.full((self.frames, 3), np.nan),
                             "dir": np.full((self.frames, 3), np.nan), **BAT}
        return self.props["bat"]

    @staticmethod
    def _material(ob, color):
        mat = bpy.data.materials.new(ob.name + "_mat"); mat.use_nodes = True
        mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1.0)
        ob.data.materials.append(mat)

    def prop_gap(self, name, fr, pts):
        """Signed gap of each point to the prop surface (negative = inside) and the unit direction
        from the surface towards the point (world)."""
        P = self.props[name]
        if P["kind"] == "ball":
            d = pts - P["track"][fr]
            dist = np.linalg.norm(d, axis=1)
            return dist - P["radius"], d / np.maximum(dist, 1e-9)[:, None]
        K, D = P["track"][fr], P["dir"][fr]
        rel = pts - K
        s = np.clip(rel @ D, 0.0, P["length"])
        radial = rel - s[:, None] * D
        dist = np.linalg.norm(radial, axis=1)
        rad = P["r_handle"] + (P["r_barrel"] - P["r_handle"]) * s / P["length"]
        return dist - rad, radial / np.maximum(dist, 1e-9)[:, None]

    def hold(self, s, frames, name, init=None, target=0.004, iters=7, anchor=None):
        """Key wrist_s on each frame so the hand touches prop `name` (closed loop on the measured gap).
        anchor="tips": steer the fingertip centroid onto the surface instead of the nearest hand point, so a
        small ball stays at the fingertips rather than sliding along the hand."""
        ctrl = "wrist_" + s
        if init is not None:
            for fr in frames:
                self.wrist_world(s, fr, init(fr))
        last = {}
        for _ in range(iters):
            moved = 0
            for fr in frames:
                self.at(fr)
                v, t, offs = self.F.eval_mesh()
                if anchor in ("tips", "knuckles"):
                    tip = v[self.idx(f"{anchor}_" + s, offs)].mean(axis=0)[None, :]
                    gap, d = self.prop_gap(name, fr, tip)
                    k = 0
                else:
                    gap, d = self.prop_gap(name, fr, v[self.idx("hand_" + s, offs)])
                    k = int(np.argmin(gap))
                g = float(gap[k])
                last[fr] = g
                if abs(g - target) <= 0.003:
                    continue
                loc = self.F.empties[ctrl].location
                cur = Vector((-loc.y, -loc.x, loc.z))
                mv = -d[k] * (g - target)
                self.F.key(ctrl, fr, cur.x + mv[0], cur.y - mv[1], cur.z + mv[2])
                moved += 1
            if not moved:
                break
        self.loop_gaps.setdefault("hand_" + s + "->" + name, {}).update({int(k): round(v, 4) for k, v in last.items()})
        far = {}
        for fr in frames:
            if abs(last.get(fr, 0.0) - target) > 0.006:
                self.at(fr)
                c = self.props[name]["track"][fr] if self.props[name]["kind"] == "ball" else None
                if c is not None:
                    far[int(fr)] = round(float(np.linalg.norm(c - np.array(self.F.bone_world("upperarm_" + s)))), 3)
        if far:
            self.loop_gaps.setdefault("prop_to_shoulder_when_off_m", {})[f"hand_{s}->{name}"] = far
        self.reach_limit = self.reach + self.F.hand_len[s]
        fs = sorted(frames)
        runs, start = [], fs[0]
        for a, b in zip(fs, fs[1:] + [None]):
            if b is None or b != a + 1:
                runs.append((start, a)); start = b
        for lo, hi in runs:
            self.events.append({"type": "hold", "limb": "hand_" + s, "prop": name, "lo": int(lo), "hi": int(hi)})
            self.windows.append(("hand_" + s, name, int(lo) - WINDOW, int(hi) + WINDOW))
        return last

    def fly(self, name, fr0, p0, v0, horizon_frames=None):
        """Projectile + bounces from frame fr0 (state p0, v0) to the end of the clip."""
        P = self.props[name]
        n = (self.frames - 1 - fr0) if horizon_frames is None else horizon_frames
        f = sp.Flight(p0, v0, P["radius"], P["restitution"], horizon=max(n, 1) / FPS)
        for fr in range(fr0, min(fr0 + n, self.frames - 1) + 1):
            P["track"][fr] = f.state((fr - fr0) / FPS)[0]
            P["flight_mask"][fr] = True
        self.flights.append({"prop": name, "frame": fr0, "p0": list(map(float, p0)), "v0": list(map(float, v0)),
                             "speed_m_s": float(np.linalg.norm(v0)), "bounces": [
                                 {"t": b["t"], "frame": fr0 + b["t"] * FPS, "v_in": b["v_in"].tolist(), "v_out": b["v_out"].tolist()}
                                 for b in f.bounces], "restitution": P["restitution"], "_flight": f})
        return f

    def patch_velocity(self, limb, name, fr, mode, radius=0.01):
        """Velocity of the limb's contact patch at fr: vertices within `radius` of the prop surface (the five
        nearest if fewer than three). Central difference (fr-1, fr+1) for strikes, backward (fr-1, fr) for
        releases. The gate uses radius 1 cm (the surface touching the ball); 3 cm is reported alongside."""
        self.at(fr)
        v, t, offs = self.F.eval_mesh()
        ii = self.idx(limb, offs)
        gap, _ = self.prop_gap(name, fr, v[ii])
        sel = ii[gap < radius] if (gap < radius).sum() >= 3 else ii[np.argsort(gap)[:5]]
        a, b = (fr - 1, fr + 1) if mode == "strike" else (fr - 1, fr)
        pos = {}
        for f in (a, b):
            self.at(f)
            pos[f] = self.F.eval_mesh()[0][sel].mean(axis=0)
        self.at(fr)
        return (pos[b] - pos[a]) * FPS / (b - a), sel

    def launch_record(self, kind, limb, name, fr, v_ball, v_limb, extra=None):
        ratio, angle = sp.launch_ratio(v_ball, v_limb)
        if limb in self.sets:
            v3, _ = self.patch_velocity(limb, name, fr, kind, radius=0.03)
            r3, a3 = sp.launch_ratio(v_ball, v3)
            extra = dict(extra or {}, limb_speed_3cm_patch_m_s=float(np.linalg.norm(v3)), ratio_3cm_patch=r3)
        lim = (0.8, 1.6) if kind == "strike" else (0.85, 1.15)
        rec = {"type": kind, "limb": limb, "prop": name, "frame": fr, "ball_speed_m_s": float(np.linalg.norm(v_ball)),
               "limb_speed_m_s": float(np.linalg.norm(v_limb)), "ratio": ratio, "angle_deg": angle,
               "ratio_limits": lim, "pass": lim[0] <= ratio <= lim[1] and (kind != "strike" or angle <= 35.0)}
        rec.update(extra or {})
        self.events.append(rec)
        return rec

    # ---------------------------------------------------------------- clips
    def soccer_kick(self):
        R, au = self.R, self.au
        ball = self.add_ball("ball", "soccer")
        fb, rb = 1.70, 0.12                                   # planned ball spot (forward, right) in athlete coords
        c = 86                                                # contact frame
        pitch_c = 35.0
        u_c = self.toe_len * math.sin(math.radians(self.foot_rest_deg + pitch_c)) + 0.035
        fl0, fr0_ = R["foot_l"].x, R["foot_r"].x
        yl, yr = R["foot_l"].y, R["foot_r"].y
        # pelvis: run-up, plant, lean back at contact, follow through
        for fr, df, du, yaw, pitch, roll in ((0, 0, 0, 0, 0, 0), (10, 0.02, -0.01, 0, 3, 0), (28, 0.27, -0.02, 0, 6, 0),
                                             (44, 0.62, -0.03, 0, 6, 0), (58, 0.97, -0.03, -6, 5, -2), (74, 1.30, -0.06, -12, 0, -6),
                                             (c, 1.45, -0.05, 0, -8, -10), (96, 1.62, -0.04, 14, -2, -5), (112, fb + 0.12, -0.03, 6, 3, 0),
                                             (132, fb + 0.28, -0.01, 0, 1, 0), (149, fb + 0.30, 0, 0, 0, 0)):
            self.body(fr, df=df, du=du, yaw=yaw, pitch=pitch, roll=roll)
        # feet: three run-up steps, plant beside the ball, swing, land
        self.ankle("r", 0, fr0_, yr, au); self.ankle("l", 0, fl0, yl, au)
        self.step("r", 10, 28, (fr0_, yr), (fr0_ + 0.45, yr * 0.6), lift=0.10)
        self.step("l", 24, 44, (fl0, yl), (fl0 + 0.95, yl * 0.6), lift=0.10)
        self.step("r", 40, 58, (fr0_ + 0.45, yr * 0.6), (fb - 0.55, rb - 0.02), lift=0.10)
        self.step("l", 56, 74, (fl0 + 0.95, yl * 0.6), (fb - 0.08, rb - 0.26), lift=0.09)
        self.ankle("l", 116, fb - 0.08, rb - 0.26, au)                          # planted through the kick
        self.step("l", 116, 132, (fb - 0.08, rb - 0.26), (fb + 0.32, rb - 0.30), lift=0.05)
        self.ankle("r", 62, fb - 0.55, rb - 0.02, au)
        self.ankle("r", 74, fb - 0.82, rb + 0.02, au + 0.32, pitch=25)           # back-swing, knee flexed
        self.ankle("r", c - 2, fb - 0.50, rb, u_c + 0.01, pitch=pitch_c)
        self.ankle("r", c, fb - 0.12, rb, u_c, pitch=pitch_c)                    # contact
        self.ankle("r", c + 2, fb + 0.30, rb - 0.02, u_c + 0.14, pitch=pitch_c)
        self.ankle("r", c + 8, fb + 0.55, rb - 0.04, u_c + 0.45, pitch=15)       # follow-through
        self.ankle("r", 104, fb + 0.45, rb - 0.05, au + 0.25, pitch=5)
        self.ankle("r", 114, fb + 0.32, rb - 0.04, au)
        # arms: run-up swing, then balance arm out at the kick
        shl, shr = R["upperarm_l"], R["upperarm_r"]
        for fr, (al, ar) in ((0, (0.0, 0.0)), (19, (0.18, -0.16)), (35, (-0.16, 0.18)), (50, (0.18, -0.16)),
                             (66, (0.05, -0.05))):
            df, _ = self.df_at(fr)
            self.wrist("l", fr, df + shl.x + al, shl.y - 0.18, shl.z - 0.38)
            self.wrist("r", fr, df + shr.x + ar, shr.y + 0.18, shr.z - 0.38)
        for fr, l, r in ((80, (0.10, -0.40, -0.12), (-0.22, 0.14, -0.40)), (c, (0.12, -0.42, -0.08), (-0.24, 0.16, -0.38)),
                         (100, (0.15, -0.36, -0.20), (0.05, 0.18, -0.38)), (125, (0.02, -0.18, -0.38), (0.0, 0.18, -0.38)),
                         (149, (0.0, -0.18, -0.38), (0.0, 0.18, -0.38))):
            df, _ = self.df_at(fr)
            self.wrist("l", fr, df + shl.x + l[0], shl.y + l[1], shl.z + l[2])
            self.wrist("r", fr, df + shr.x + r[0], shr.y + r[1], shr.z + r[2])
        bpy.context.view_layer.update()
        self.F.calibrate_poles()
        # place the ball where the foot meets it at the contact frame (touching, 3 mm clear)
        rad = ball["radius"]
        self.at(c)
        v, t, offs = self.F.eval_mesh()
        foot = v[self.idx("leg_r", offs)]
        band = foot[(foot[:, 2] > 0.02) & (foot[:, 2] < 2 * rad)]
        yc = float(np.median(band[:, 1]))
        need = (rad + 0.003) ** 2 - (foot[:, 1] - yc) ** 2 - (foot[:, 2] - rad) ** 2
        if not (need > 0).any():
            raise SystemExit("no foot vertex reaches the ball band at the contact frame")
        xc = float(np.max(foot[need > 0, 0] + np.sqrt(need[need > 0])))
        pc = np.array([xc, yc, rad])
        ball["track"][:c + 1] = pc
        self.events.append({"type": "contact", "limb": "leg_r", "prop": "ball", "frame": c})
        self.windows.append(("leg_r", "ball", c - WINDOW, c + WINDOW))
        v_foot, _ = self.patch_velocity("leg_r", "ball", c, "strike")
        speed = 1.2 * float(np.linalg.norm(v_foot))
        goal_x = xc + 11.0
        target = np.array([goal_x, yc - 1.5, 1.0])
        v0 = sp.solve_launch_for_speed(pc, target, speed)
        if v0 is None:
            raise SystemExit(f"foot speed {np.linalg.norm(v_foot):.1f} m/s cannot reach the goal")
        self.fly("ball", c, pc, v0)
        self.launch_record("strike", "leg_r", "ball", c, v0, v_foot, {"strike_ratio_used": 1.2})
        long = sp.Flight(pc, v0, rad, ball["restitution"], horizon=5.0)
        tx = sp.crossing_time(long, 0, goal_x, 0.0, 5.0)
        px = long.state(tx)[0] if tx is not None else None
        ok = px is not None and abs(px[1] - yc) <= 3.66 - rad and rad <= px[2] <= 2.44 - rad
        self.outcome = {"goal_line_x_m": goal_x, "crossing_time_s": tx, "crossing_point": None if px is None else px.tolist(),
                        "mouth_half_width_m": 3.66, "bar_m": 2.44, "pass": bool(ok)}
        self.camera = ((fb - 0.2, -4.6, 1.15), (fb - 0.3, 0.0, 0.70))
        self.sheet_frames = (0, 30, 58, 74, c, c + 6, 112, 149)

    def basketball_dribble(self):
        R, au = self.R, self.au
        ball = self.add_ball("ball", "basketball")
        rad, e = ball["radius"], ball["restitution"]
        for fr in (0, self.frames - 1):
            self.body(fr, du=-0.12, pitch=18)
        lf = (R["foot_l"].x + 0.10, R["foot_l"].y - 0.10); rf = (R["foot_r"].x - 0.05, R["foot_r"].y + 0.10)
        for fr in (0, self.frames - 1):
            self.ankle("l", fr, lf[0], lf[1], au); self.ankle("r", fr, rf[0], rf[1], au)
        shl = R["upperarm_l"]
        for fr in (0, self.frames - 1):
            self.wrist("l", fr, shl.x + 0.30, shl.y + 0.05, shl.z - 0.42)
        bpy.context.view_layer.update()
        self.F.calibrate_poles()
        S = self.shoulder_track("r")[0]
        off_f, off_r = 0.30, 0.24                                 # ball ahead of / outside the right shoulder
        down = math.sqrt(max((0.93 * self.reach) ** 2 - off_f ** 2 - off_r ** 2, 0.05))
        z_r = S[2] - down - 0.18
        z_c = z_r + 0.14                                       # the hand pushes the ball down ~17 cm
        u_min = math.sqrt(2 * sp.G * (z_c - rad))
        vi = u_min / e
        v0min = math.sqrt(max(vi * vi - 2 * sp.G * (z_r - rad), 0.0))
        t_max = (vi - v0min) / sp.G + u_min / sp.G
        period = 45
        n_fl = min(28, int(t_max * FPS) - 1)
        n_ct = period - n_fl
        v0 = sp.solve_dribble_push(z_r, z_c, n_fl / FPS, rad, e)
        xy = np.array([S[0] + off_f, S[1] - off_r])               # in front of and outside the right shoulder
        catches = [k * period for k in range(self.frames // period + 1)]
        u = None
        for k, fc in enumerate(catches):
            fr_rel = fc + n_ct
            if fc >= self.frames:
                break
            f = None
            if fr_rel < self.frames:
                p_rel = np.array([*xy, z_r])
                f = self.fly("ball", fr_rel, p_rel, [0.0, 0.0, -v0], horizon_frames=n_fl)
                if u is None:
                    u = float(f.state(n_fl / FPS)[1][2])
            vc = [0.0, 0.0, u if u is not None else 0.0]
            seg = spline([(fc, [*xy, z_c], vc), (fr_rel, [*xy, z_r], [0.0, 0.0, -v0])], self.frames)
            for fr in range(fc, min(fr_rel, self.frames - 1) + 1):
                ball["track"][fr] = seg[fr]
        for fl in self.flights:                                  # a catch frame is a hold frame, not free flight
            if fl["frame"] + n_fl < self.frames:
                ball["flight_mask"][fl["frame"] + n_fl] = False
        hold_frames = [fr for fr in range(self.frames) if not ball["flight_mask"][fr]
                       or any(fl["frame"] == fr for fl in self.flights)]
        Str = self.shoulder_track("r")
        self.hold("r", hold_frames, "ball", init=lambda fr: self.from_shoulder(Str, ball, fr, rad + 0.5 * self.F.hand_len["r"]))
        # flight frames: the hand follows through, then rises to meet the ball
        for fl in self.flights:
            fr0 = fl["frame"]; fr1 = min(fr0 + n_fl, self.frames - 1)
            self.at(fr0); a = np.array(self.F.empties["wrist_r"].location)
            self.at(fr1); b = np.array(self.F.empties["wrist_r"].location)
            for fr, base, dz in ((fr0 + 4, a, -0.03), ((fr0 + fr1) // 2, b, 0.04), (fr1 - 4, b, 0.015)):
                if fr0 < fr < fr1:
                    self.F.empties["wrist_r"].location = Vector((base[0], base[1], base[2] + dz))
                    self.F.empties["wrist_r"].keyframe_insert("location", frame=fr)
        for fl in self.flights:
            fr0 = fl["frame"]
            v_hand, _ = self.patch_velocity("hand_r", "ball", fr0, "release")
            self.launch_record("release", "hand_r", "ball", fr0, np.array(fl["v0"]), v_hand)
            if fr0 + n_fl < self.frames:
                self.events.append({"type": "contact", "limb": "hand_r", "prop": "ball", "frame": fr0 + n_fl})
        self.outcome = {"catches": [e["frame"] for e in self.events if e["type"] == "contact"], "period_frames": period,
                        "contact_frames": n_ct, "flight_frames": n_fl, "release_speed_m_s": v0,
                        "catch_height_m": z_c, "release_height_m": z_r, "bounces": sum(len(f["bounces"]) for f in self.flights)}
        self.camera = ((0.35, -3.0, 1.0), (0.35, 0.0, 0.70))
        self.sheet_frames = (0, 8, 16, 24, 34, 45, 90, 179)

    def basketball_shot(self):
        R, au = self.R, self.au
        ball = self.add_ball("ball", "basketball")
        rad = ball["radius"]
        rel, set_fr = 126, 118
        for fr, du, pitch in ((0, 0, 0), (40, 0, 2), (75, -0.12, 8), (100, -0.10, 6), (rel, 0.0, -2), (160, 0.0, -2), (209, 0, 0)):
            self.body(fr, du=du, pitch=pitch)
        lf = (R["foot_l"].x - 0.02, R["foot_l"].y - 0.04); rf = (R["foot_r"].x + 0.06, R["foot_r"].y + 0.04)
        for fr in (0, self.frames - 1):
            self.ankle("l", fr, lf[0], lf[1], au); self.ankle("r", fr, rf[0], rf[1], au)
        bpy.context.view_layer.update()
        self.F.calibrate_poles()
        S = self.shoulder_track("r")
        Sl = self.shoulder_track("l")
        toe = R["ball_r"].x + 0.05
        ring = np.array([toe + 4.225, 0.0, 3.05])
        arm_dir = unit([0.55, 0.12, 0.83])
        p_rel = S[rel] + W(arm_dir * 0.95 * self.reach) + W(arm_dir * (0.10 + rad))
        best = None
        for T in np.arange(0.80, 1.31, 0.01):
            v = sp.solve_launch_for_time(p_rel, ring, T)
            ang = math.degrees(math.atan2(v[2], np.linalg.norm(v[:2])))
            if best is None or abs(ang - 52) < abs(best[1] - 52):
                best = (v, ang, T)
        v_rel, ang, T = best
        chest = lambda fr: self.torso_point(S, Sl, fr, 0.30, 0.04, -0.22)
        n_acc = rel - set_fr
        p_set = p_rel - unit(v_rel) * np.linalg.norm(v_rel) * n_acc / (2 * FPS) + W([0.06, 0.0, -0.02])
        keys = [(0, chest(0), None), (40, chest(40), None), (75, self.torso_point(S, Sl, 75, 0.30, 0.04, -0.40), None),
                (100, S[100] + W([0.30, 0.0, -0.06]), None), (set_fr, p_set, [0.0, 0.0, 0.0]), (rel, p_rel, v_rel)]
        path = spline(keys, self.frames)
        ball["track"][:rel + 1] = path[:rel + 1]
        f = self.fly("ball", rel, p_rel, v_rel)
        self.hold("r", list(range(0, rel + 1)), "ball", init=lambda fr: self.from_shoulder(S, ball, fr, rad + 0.08))
        self.hold("l", list(range(0, set_fr + 1)), "ball",
                  init=lambda fr: ball["track"][fr] + W([-0.02, -(rad + 0.07), -0.02]))
        self.at(set_fr); wl = self.F.to_local(self.F.bone_world("hand_l"))
        self.wrist("l", set_fr + 6, wl.x - 0.02, wl.y - 0.10, wl.z - 0.02)
        self.wrist("l", 150, wl.x - 0.05, wl.y - 0.10, wl.z - 0.10)
        self.wrist("l", 200, Sl[200][0] + 0.05, -Sl[200][1] - 0.05, Sl[200][2] - 0.42)
        self.at(rel); wr = self.F.empties["wrist_r"].location.copy()
        q = Vector((-wr.y, -wr.x, wr.z))
        self.wrist("r", rel + 6, q.x + 0.03, q.y, q.z + 0.02)
        self.wrist("r", 160, q.x + 0.03, q.y, q.z + 0.02)
        self.wrist("r", 200, S[200][0] + 0.02, -S[200][1] + 0.08, S[200][2] - 0.42)
        v_hand, _ = self.patch_velocity("hand_r", "ball", rel, "release")
        self.launch_record("release", "hand_r", "ball", rel, v_rel, v_hand, {"release_angle_deg": ang, "flight_time_to_ring_s": T})
        long = sp.Flight(p_rel, v_rel, rad, ball["restitution"], horizon=4.0)
        t_apex = max(v_rel[2] / sp.G, 0.0)
        tz = sp.crossing_time(long, 2, 3.05, t_apex, 4.0)
        pz = long.state(tz)[0] if tz is not None else None
        off = float(np.linalg.norm(pz[:2] - ring[:2])) if pz is not None else None
        self.outcome = {"ring_centre": ring.tolist(), "descends_through_ring_plane_at_s": tz,
                        "offset_from_ring_centre_m": off, "limit_m": 0.105, "pass": off is not None and off <= 0.105}
        self.camera = ((2.3, -6.6, 1.7), (2.3, 0.0, 1.65))
        self.sheet_frames = (0, 60, 100, set_fr, rel, 150, 180, 209)

    def baseball_pitch(self):
        R, au = self.R, self.au
        ball = self.add_ball("ball", "baseball")
        rad = ball["radius"]
        rel = 86
        L = self.F.leg["r"]
        stride, df_rel, du_rel = 1.0 * L, 0.46 * L, -0.23 * L       # sized so both legs reach their feet
        yl, yr, xl, xr = R["foot_l"].y, R["foot_r"].y, R["foot_l"].x, R["foot_r"].x
        lift = L / 0.69
        for fr, df, du, yaw, pitch in ((0, 0, -0.02, 0, 0), (30, 0, -0.02, -5, 0), (50, -0.02, 0, -25, -3), (62, 0.03, -0.02, -25, 0),
                                       (80, 0.75 * df_rel, 0.8 * du_rel, -10, 4), (rel, df_rel, du_rel, 28, 18),
                                       (96, df_rel + 0.10 * L, du_rel + 0.03, 38, 30), (120, 0.80 * stride, -0.06, 25, 14),
                                       (150, 0.88 * stride, -0.02, 8, 4), (179, 0.88 * stride, 0, 0, 0)):
            self.body(fr, df=df, du=du, yaw=yaw, pitch=pitch)
        self.ankle("r", 0, xr, yr, au); self.ankle("l", 0, xl + 0.04, yl + 0.04, au)
        self.ankle("l", 30, xl + 0.04, yl + 0.04, au)
        self.ankle("l", 50, xl + 0.08, yl, au + 0.38 * lift, pitch=20)          # leg lift
        self.ankle("l", 62, xl + 0.02, yl, au + 0.30 * lift, pitch=10)
        self.ankle("l", 74, xl + 0.65 * stride, yl - 0.04, au + 0.10)
        self.ankle("l", 80, xl + stride, yl - 0.05, au)                         # stride lands
        self.ankle("l", 179, xl + stride, yl - 0.05, au)
        self.ankle("r", 84, xr, yr, au)                                         # pivot foot leaves at release
        self.ankle("r", 98, xr + 0.5 * stride, yr - 0.02, au + 0.16, pitch=-10)
        self.ankle("r", 112, xr + 0.85 * stride, yr + 0.02, au)
        self.ankle("r", 179, xr + 0.85 * stride, yr + 0.02, au)
        bpy.context.view_layer.update()
        self.F.calibrate_poles()
        S = self.shoulder_track("r"); Sl = self.shoulder_track("l")
        toe = R["ball_r"].x + 0.05
        plate_x = toe + 18.44
        target = np.array([plate_x, 0.0, 0.80])
        p_rel = S[rel] + W([0.38, 0.04, 0.12])
        T = 0.95
        v_rel = sp.solve_launch_for_time(p_rel, target, T)
        V = float(np.linalg.norm(v_rel))
        cock_off, mid_off, rel_off = W([-0.28, 0.26, 0.10]), W([0.0, 0.30, 0.30]), W([0.38, 0.04, 0.12])
        arc = np.linalg.norm(mid_off - cock_off) + np.linalg.norm(rel_off - mid_off) + np.linalg.norm(S[rel] - S[rel - 5])
        n_acc = 8                                                # 8-frame push: the last frame is near release speed
        cock_fr = rel - n_acc
        chest = lambda fr: self.torso_point(S, Sl, fr, 0.26, 0.02, -0.16)
        keys = [(0, chest(0), None), (30, chest(30), None), (62, chest(62), None),
                (66, S[66] + W([0.18, 0.22, -0.33]), None), (71, S[71] + W([-0.10, 0.30, -0.30]), None),
                (cock_fr, S[cock_fr] + cock_off, [0.0, 0.0, 0.0])]
        path = spline(keys, self.frames)
        vS_c = (S[cock_fr + 1] - S[cock_fr - 1]) * FPS / 2
        vS_r = (S[rel] - S[rel - 1]) * FPS
        off = spline([(cock_fr, cock_off, -vS_c), ((cock_fr + rel) // 2, mid_off, None), (rel, rel_off, v_rel - vS_r)],
                     self.frames)
        for fr in range(cock_fr, rel + 1):                       # ball = shoulder + arc offset: stays within reach
            path[fr] = S[fr] + off[fr]
        ball["track"][:rel + 1] = path[:rel + 1]
        self.fly("ball", rel, p_rel, v_rel)
        self.hold("r", list(range(0, cock_fr)), "ball", init=lambda fr: self.from_shoulder(S, ball, fr, rad + 0.6 * self.F.hand_len["r"]),
                  iters=10)
        self.hold("r", list(range(cock_fr, rel + 1)), "ball",
                  init=lambda fr: self.from_shoulder(S, ball, fr, rad + 0.9 * self.F.hand_len["r"]), anchor="tips", target=0.010, iters=12)
        self.hold("l", list(range(0, 63)), "ball", init=lambda fr: ball["track"][fr] + W([0.0, -0.10, -0.04]))
        for fr, off in ((70, (0.25, -0.05, -0.15)), (80, (0.42, 0.02, 0.02)), (rel, (0.20, -0.10, -0.25)),
                        (100, (0.05, -0.12, -0.36)), (179, (0.02, -0.18, -0.38))):
            self.wrist_world("l", fr, Sl[fr] + W(off))
        for fr, off in ((92, (0.42, -0.22, -0.30)), (104, (0.36, -0.42, -0.62)), (125, (0.20, -0.10, -0.40)),
                        (179, (0.02, 0.18, -0.38))):
            self.wrist_world("r", fr, S[fr] + W(off))
        v_hand, _ = self.patch_velocity("hand_r", "ball", rel, "release")
        self.launch_record("release", "hand_r", "ball", rel, v_rel, v_hand, {"flight_time_to_plate_s": T,
                                                                             "acceleration_frames": n_acc})
        long = sp.Flight(p_rel, v_rel, rad, ball["restitution"], horizon=3.0)
        tx = sp.crossing_time(long, 0, plate_x, 0.0, 3.0)
        px = long.state(tx)[0] if tx is not None else None
        ok = px is not None and abs(px[1]) <= 0.216 + rad and 0.45 <= px[2] <= 1.10
        self.outcome = {"plate_front_x_m": plate_x, "crossing_point": None if px is None else px.tolist(),
                        "zone": {"half_width_m": 0.216 + rad, "height_m": [0.45, 1.10]}, "pass": bool(ok),
                        "note": "plate distance 18.44 m from the toe of the pivot foot, as pre-registered"}
        self.camera = ((0.6, -4.4, 1.25), (0.6, 0.0, 1.0))
        self.sheet_frames = (0, 50, 66, cock_fr, rel - 2, rel, 104, 140)

    def baseball_swing(self):
        R, au = self.R, self.au
        bat = self.add_bat()
        ball = self.add_ball("ball", "baseball")
        rad = ball["radius"]
        c = 76
        for fr, du, yaw, pitch, roll in ((0, -0.08, -12, 8, 0), (50, -0.08, -15, 8, 0), (60, -0.09, -22, 8, 2),
                                         (68, -0.10, -10, 10, 0), (c, -0.10, 30, 10, -4), (84, -0.09, 55, 6, -6),
                                         (100, -0.07, 60, 2, -4), (149, -0.06, 55, 0, -2)):
            self.body(fr, du=du, yaw=yaw, pitch=pitch, roll=roll)
        self.ankle("r", 0, R["foot_r"].x - 0.02, R["foot_r"].y + 0.20, au)
        self.ankle("r", 149, R["foot_r"].x - 0.02, R["foot_r"].y + 0.20, au)
        self.step("l", 55, 66, (R["foot_l"].x, R["foot_l"].y - 0.18), (R["foot_l"].x + 0.04, R["foot_l"].y - 0.32), lift=0.06)
        self.ankle("l", 0, R["foot_l"].x, R["foot_l"].y - 0.18, au)
        self.ankle("l", 149, R["foot_l"].x + 0.04, R["foot_l"].y - 0.32, au)
        bpy.context.view_layer.update()
        self.F.calibrate_poles()
        S = self.shoulder_track("r"); Sl = self.shoulder_track("l")
        mid = lambda fr: (S[fr] + Sl[fr]) / 2
        L = BAT["length"]
        knob_keys = [(0, S[0] + W([0.30, -0.08, -0.06]), None), (50, S[50] + W([0.30, -0.07, -0.06]), None),
                     (60, S[60] + W([0.28, -0.04, -0.10]), None), (70, S[70] + W([0.30, -0.04, -0.28]), None),
                     (73, mid(73) + W([0.20, 0.10, -0.42]), None), (c, mid(c) + W([0.30, -0.02, -0.44]), None),
                     (79, mid(79) + W([0.28, -0.20, -0.38]), None), (84, Sl[84] + W([0.26, -0.06, 0.0]), None),
                     (100, Sl[100] + W([0.20, -0.06, 0.10]), None), (149, Sl[149] + W([0.20, -0.06, 0.10]), None)]
        dir_keys = [(0, W(unit([-0.45, 0.30, 0.84])), None), (50, W(unit([-0.45, 0.30, 0.84])), None),
                    (60, W(unit([-0.45, 0.35, 0.82])), None), (70, W(unit([-0.40, 0.50, 0.77])), None),
                    (73, W(unit([0.05, 0.99, 0.05])), None), (c, W(unit([1.0, 0.0, -0.05])), None),
                    (79, W(unit([0.05, -0.99, 0.08])), None), (84, W(unit([-0.55, -0.50, 0.67])), None),
                    (100, W(unit([-0.50, -0.30, 0.81])), None), (149, W(unit([-0.50, -0.30, 0.81])), None)]
        bat["track"][:] = spline(knob_keys, self.frames)
        D = spline(dir_keys, self.frames)
        bat["dir"][:] = D / np.linalg.norm(D, axis=1)[:, None]
        # hands on the handle: bottom (left) at 5 cm from the knob, top (right) at 13 cm
        grip = {"l": 0.05, "r": 0.13}
        Smid = (S + Sl) / 2

        def beside(fr, s):
            g = bat["track"][fr] + bat["dir"][fr] * grip[s]
            to_body = Smid[fr] - g
            n = unit(to_body - (to_body @ bat["dir"][fr]) * bat["dir"][fr])
            return g + n * (BAT["r_handle"] + 0.06)
        for s in ("l", "r"):
            self.hold(s, list(range(self.frames)), "bat", init=lambda fr, s=s: beside(fr, s), target=0.012, iters=9,
                      anchor="knuckles")
        # the pitch arrives at the barrel's sweet spot at the contact frame
        s_star = L - 0.15
        K, Dc = bat["track"][c], bat["dir"][c]
        B = K + Dc * s_star
        toward_pitcher = np.array([0.0, 1.0, 0.0])
        n_p = unit(toward_pitcher - (toward_pitcher @ Dc) * Dc)
        r_bat = BAT["r_handle"] + (BAT["r_barrel"] - BAT["r_handle"]) * s_star / L
        pc = B + n_p * (r_bat + rad + 0.002)
        T = 0.65
        n_pitch = int(round(T * FPS))
        p_rel = np.array([pc[0], pc[1] + 17.5, 1.75])
        v_pitch = sp.solve_launch_for_time(p_rel, pc, T)
        f_in = sp.Flight(p_rel, v_pitch, rad, ball["restitution"], horizon=T)
        ball["track"][:c - n_pitch] = p_rel
        for fr in range(c - n_pitch, c + 1):
            ball["track"][fr] = f_in.state((fr - (c - n_pitch)) / FPS)[0]
            ball["flight_mask"][fr] = True
        v_in = f_in.state(T)[1]
        self.flights.append({"prop": "ball", "frame": c - n_pitch, "p0": p_rel.tolist(), "v0": v_pitch.tolist(),
                             "speed_m_s": float(np.linalg.norm(v_pitch)), "bounces": [], "restitution": ball["restitution"],
                             "_flight": f_in, "note": "incoming pitch"})
        pt = lambda fr: bat["track"][fr] + bat["dir"][fr] * s_star
        v_bat = (pt(c + 1) - pt(c - 1)) * FPS / 2
        speed_out = sp.bat_ball_exit_speed(float(np.linalg.norm(v_in)), float(np.linalg.norm(v_bat)))
        h = unit([v_bat[0], v_bat[1], 0.0])
        v_out = speed_out * np.array([h[0] * math.cos(math.radians(15)), h[1] * math.cos(math.radians(15)), math.sin(math.radians(15))])
        self.fly("ball", c, pc, v_out)
        self.events.append({"type": "contact", "limb": "bat", "prop": "ball", "frame": c, "bat_param_m": s_star})
        self.launch_record("strike", "bat", "ball", c, v_out, v_bat, {"pitch_speed_m_s": float(np.linalg.norm(v_in)),
                                                                       "collision_efficiency_q": sp.BAT_Q})
        ang = math.degrees(math.atan2(abs(v_out[0]), v_out[1]))
        self.outcome = {"barrel_contact_param_m": s_star, "barrel_region_m": [L - 0.25, L], "batted_direction_from_centre_deg": ang,
                        "rising": bool(v_out[2] > 0), "pass": bool(L - 0.25 <= s_star <= L and ang <= 45 and v_out[2] > 0)}
        self.camera = ((0.45, -4.2, 1.2), (0.55, 0.0, 1.0))
        self.sheet_frames = (0, 60, 70, 73, c, 79, 84, 120)

    # ---------------------------------------------------------------- measure, export
    def key_props(self):
        for name, P in self.props.items():
            ob = P["obj"]
            if np.isnan(P["track"]).any():
                bad = np.flatnonzero(np.isnan(P["track"]).any(axis=1))
                raise SystemExit(f"{name}: track undefined at frames {bad[:5].tolist()}...")
            for fr in range(self.frames):
                ob.location = Vector(P["track"][fr])
                ob.keyframe_insert("location", frame=fr)
                if P["kind"] == "bat":
                    ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(Vector(P["dir"][fr]))
                    ob.keyframe_insert("rotation_quaternion", frame=fr)
            for fc in ob.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    def overlap(self, name, fr, v, t, ex):
        """Deepest prop-body overlap (m) at fr, excluding vertices `ex` (and triangles touching them)."""
        P = self.props[name]
        keep = ~ex
        kept = np.flatnonzero(keep)
        gap, _ = self.prop_gap(name, fr, v[keep])
        body_into = float(max(0.0, -gap.min())) if len(gap) else 0.0
        self._last_bone = str(self.F.dominant[kept[int(np.argmin(gap))]]) if len(gap) and gap.min() < 0.01 else None
        if P["kind"] == "ball":
            if len(gap) and gap.min() > 0.06:
                return body_into, 0.0
            samples = P["track"][fr] + fib_sphere(200) * P["radius"]
        else:
            if len(gap) and gap.min() > 0.06:
                return body_into, 0.0
            s = np.linspace(0, P["length"], 15)
            rr = P["r_handle"] + (P["r_barrel"] - P["r_handle"]) * s / P["length"]
            D = P["dir"][fr]; a = unit(np.cross(D, [0, 0, 1]) if abs(D[2]) < 0.9 else np.cross(D, [1, 0, 0])); b = np.cross(D, a)
            ang = np.linspace(0, 2 * math.pi, 12, endpoint=False)
            samples = np.array([P["track"][fr] + D * si + ri * (math.cos(q) * a + math.sin(q) * b)
                                for si, ri in zip(s, rr) for q in ang])
        keep_t = ~ex[t].any(axis=1)
        if not keep_t.any():
            return body_into, 0.0
        depth = fa.signed_depths(samples, fa.bvh(v, t[keep_t]))
        self._last_s = None
        if depth.max() > 0.005:
            k = int(np.argmax(depth))
            if P["kind"] == "bat":
                self._last_s = round(float(np.linspace(0, P["length"], 15)[k // 12]), 3)
            near = kept[int(np.argmin(np.linalg.norm(v[kept] - samples[k], axis=1)))]
            self._last_bone = str(self.F.dominant[near])
        return body_into, float(depth.max())

    def measure(self):
        F = self.F
        rows, poses, verts_local = [], [], {}
        feet = {s: [] for s in SIDES}
        floor_min, floor_where, com_ok, com_n = 1e9, None, 0, 0
        held = {i: [] for i, e in enumerate(self.events) if e["type"] in ("hold", "contact")}
        for fr in range(self.frames):
            dg = self.at(fr)
            v, t, offs = F.eval_mesh()
            ev = F.arm.evaluated_get(dg)
            poses.append([np.array(ev.pose.bones[b.name].matrix) for b in F.bones])
            for s in SIDES:
                feet[s].append((np.array(F.bone_world("foot_" + s)), np.array(F.empties["ankle_" + s].matrix_world.translation)))
            fi = np.concatenate([self.idx("foot_" + s, offs) for s in SIDES])
            z = float(v[fi, 2].min())
            if z < floor_min:
                floor_min, floor_where = z, {"frame": fr, "bone": str(F.dominant[fi[int(v[fi, 2].argmin())]])}
            low = fi[v[fi, 2] < 0.03]
            if len(low) >= 3:
                com_ok += int(fa._in_hull(v.mean(axis=0)[:2], v[low, :2])); com_n += 1
            if fr in self.check_frames:
                inv = np.array(F.root.matrix_world.inverted())
                verts_local[fr] = v @ inv[:3, :3].T + inv[:3, 3]
            row = {"frame": fr}
            for name in self.props:
                ex = np.zeros(len(v), bool)
                for limb, prop, lo, hi in self.windows:
                    if prop == name and lo <= fr <= hi and limb in self.sets:
                        ex[self.idx(limb, offs)] = True
                if name == "bat":
                    for s in SIDES:
                        ex[self.idx("hand_" + s, offs)] = True
                a, b = self.overlap(name, fr, v, t, ex)
                row[f"{name}_body_into_prop_m"], row[f"{name}_prop_into_body_m"] = a, b
                if max(a, b) > 0.005 and self._last_bone:
                    row[f"{name}_nearest_bone"] = self._last_bone
                if name == "bat" and getattr(self, "_last_s", None) is not None:
                    row["bat_deepest_s"] = self._last_s
            for i, e in enumerate(self.events):
                if e["type"] == "hold" and e["lo"] <= fr <= e["hi"] or e["type"] == "contact" and e["frame"] == fr:
                    if e["limb"] == "bat":
                        P = self.props["bat"]; Pb = self.props[e["prop"]]
                        g = float(self.prop_gap("bat", fr, Pb["track"][fr][None, :])[0][0] - Pb["radius"])
                    else:
                        g = float(self.prop_gap(e["prop"], fr, v[self.idx(e["limb"], offs)])[0].min())
                    held[i].append((fr, g))
            rows.append(row)
        return rows, poses, verts_local, feet, floor_min, floor_where, com_ok, com_n, held

    def gates(self, rows, feet, floor_min, floor_where, com_ok, com_n, held):
        s1 = []; s2 = []
        for i, vals in held.items():
            e = self.events[i]
            worst_gap = max(g for _, g in vals); worst_pen = max(0.0, -min(g for _, g in vals))
            rec = {"limb": e["limb"], "prop": e["prop"], "frames": [vals[0][0], vals[-1][0]], "max_gap_m": round(worst_gap, 4),
                   "max_penetration_m": round(worst_pen, 4), "pass": worst_gap <= 0.03 and worst_pen <= 0.015}
            (s1 if e["type"] == "contact" else s2).append(rec)
        num = lambda r: max(v for k, v in r.items() if k.endswith("_m"))
        ov = max(num(r) for r in rows) if self.props else 0.0
        worst_row = max(rows, key=num)
        launches = [e for e in self.events if e["type"] in ("strike", "release")]
        slides = {}
        for s, hist in feet.items():
            h = np.array([a for a, _ in hist]); tgt = np.array([b for _, b in hist])
            moving = np.r_[False, np.linalg.norm(np.diff(tgt, axis=0), axis=1) > 1e-4]
            planted = ~(moving | np.r_[moving[1:], False])
            worst, start = 0.0, None
            for i, p in enumerate(planted):
                if p and start is None:
                    start = i
                if p and start is not None:
                    worst = max(worst, float(np.linalg.norm(h[i, :2] - h[start, :2])))
                if not p:
                    start = None
            slides[s] = round(worst, 4)
        return {
            "S1_contact": {"value": s1, "pass": all(x["pass"] for x in s1)},
            "S2_hold": {"value": s2, "pass": all(x["pass"] for x in s2)},
            "S3_prop_body_overlap_max_m": {"value": round(ov, 4), "worst_frame": worst_row["frame"], "limit": 0.01, "pass": ov <= 0.01},
            "S4_launch_consistency": {"value": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in e.items()} for e in launches],
                                      "pass": all(e["pass"] for e in launches)},
            "S6_outcome": dict(self.outcome, **({"pass": all(x["pass"] for x in s1)} if "pass" not in self.outcome else {})),
            "S7_planted_foot_slide_max_m": {"value": slides, "limit": 0.02, "pass": max(slides.values()) <= 0.02},
            "S8_floor_penetration_m": {"value": round(max(0.0, -floor_min), 4), "lowest_point": floor_where, "limit": 0.01,
                                       "pass": -floor_min <= 0.01},
            "S9_com_over_support_ratio": {"value": round(com_ok / max(com_n, 1), 4), "report_only": True},
        }

    def to_gltf(self, p):
        inv = np.array(self.F.root.matrix_world.inverted())
        q = inv[:3, :3] @ np.asarray(p) + inv[:3, 3]
        return MC_INV @ q

    def export_props(self, out_dir):
        times = np.arange(self.frames) / FPS
        props = []
        for name, P in self.props.items():
            tr = np.array([self.to_gltf(p) for p in P["track"]])
            item = {"name": name, "kind": P["kind"], "translation": tr, "color": COLORS[P.get("ball", "bat")]}
            if P["kind"] == "ball":
                item["radius"] = P["radius"]
            else:
                inv = np.array(self.F.root.matrix_world.inverted())[:3, :3]
                rots = []
                for d in P["dir"]:
                    dg = MC_INV @ (inv @ d)
                    q = Vector((0, 0, 1)).rotation_difference(Vector(dg))
                    rots.append([q.x, q.y, q.z, q.w])
                item.update(BAT); item["rotation"] = np.array(rots)
            props.append(item)
        data = props_glb.build(props, times, self.clip_name)
        with open(os.path.join(out_dir, "props.glb"), "wb") as fh:
            fh.write(data)
        np.savez_compressed(os.path.join(out_dir, "prop_track.npz"), times=times,
                            **{f"{n}_world": P["track"] for n, P in self.props.items()})
        # S5: read the export back; gravity on free-flight frames, restitution at bounces, floor
        s5 = []
        for name, P in self.props.items():
            if P["kind"] != "ball":
                continue
            back = props_glb.read_track(data, self.clip_name, name)
            tb = back["translation"].astype(np.float64)
            local = np.stack([tb[:, 0], -tb[:, 2], tb[:, 1]], axis=1)       # glTF -> Blender athlete-local (Z up)
            fls = [f for f in self.flights if f["prop"] == name]
            bt = [f["frame"] / FPS + b["t"] for f in fls for b in f["_flight"].bounces]
            mask = P["flight_mask"].copy()
            for f in fls:
                mask[f["frame"]] = mask[f["frame"]] and False          # the launch frame joins two motions
            sd = sp.second_difference_check(times, local, bt, mask=mask)
            bc = sp.bounce_check([b for f in fls for b in f["_flight"].bounces], P["restitution"])
            flc = sp.floor_check(local, P["radius"])
            s5.append({"prop": name, "gravity": sd, "bounces": bc, "floor": flc,
                       "pass": sd["pass"] and bc["pass"] and flc["pass"]})
        return {"value": s5, "pass": all(x["pass"] for x in s5)}

    def render(self, out_dir):
        scene = self.scene
        scene.render.engine = "CYCLES"; scene.cycles.device = "CPU"; scene.cycles.samples = 16
        scene.cycles.use_denoising = False
        scene.render.resolution_x = scene.render.resolution_y = 320
        world = scene.world or bpy.data.worlds.new("w"); scene.world = world; world.use_nodes = True
        world.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.82, 0.85, 1)
        bpy.ops.mesh.primitive_plane_add(size=40, location=(5, 0, 0))
        self._material(bpy.context.active_object, (0.55, 0.62, 0.50))
        if self.clip == "basketball_shot":
            ring = self.outcome["ring_centre"]
            bpy.ops.mesh.primitive_torus_add(location=ring, major_radius=0.2325, minor_radius=0.0075)
            self._material(bpy.context.active_object, (0.9, 0.3, 0.1))
        bpy.ops.object.light_add(type="SUN", location=(2, -3, 4)); bpy.context.active_object.data.energy = 3.0
        loc, look = self.camera
        bpy.ops.object.camera_add(location=loc); cam = bpy.context.active_object
        cam.rotation_euler = (Vector(look) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 35; scene.camera = cam
        size, tiles = 320, []
        for i, fr in enumerate(self.sheet_frames):
            scene.frame_set(fr)
            p = os.path.join(out_dir, f"tile_{i:02d}.png"); scene.render.filepath = p
            bpy.ops.render.render(write_still=True); tiles.append(p)
        sheet = np.ones((size, size * len(tiles), 4), dtype=np.float32)
        for i, p in enumerate(tiles):
            img = bpy.data.images.load(p)
            sheet[:, i * size:(i + 1) * size] = np.array(img.pixels[:], dtype=np.float32).reshape(size, size, 4)
            bpy.data.images.remove(img); os.remove(p)
        im = bpy.data.images.new("sheet", width=size * len(tiles), height=size, alpha=True)
        im.pixels = sheet.ravel(); im.filepath_raw = os.path.join(out_dir, "sequence.png"); im.file_format = "PNG"; im.save()


def main():
    o = parse()
    lab = Lab(o["athlete"], o["clip"])
    getattr(lab, o["clip"])()
    lab.key_props()
    rows, poses, verts_local, feet, floor_min, floor_where, com_ok, com_n, held = lab.measure()
    gates = lab.gates(rows, feet, floor_min, floor_where, com_ok, com_n, held)
    gates["S5_ballistics_export"] = lab.export_props(o["out"])
    fa.export_pose(lab.F, poses, os.path.join(o["out"], "pose.npz"))
    np.savez_compressed(os.path.join(o["out"], "verts.npz"), **{f"frame_{k}": v for k, v in verts_local.items()},
                        mesh_names=np.array([m.name for m in lab.F.meshes]))
    order = ["S1_contact", "S2_hold", "S3_prop_body_overlap_max_m", "S4_launch_consistency", "S5_ballistics_export",
             "S6_outcome", "S7_planted_foot_slide_max_m", "S8_floor_penetration_m", "S9_com_over_support_ratio"]
    gates = {k: gates[k] for k in order}
    flights = [{k: v for k, v in f.items() if k != "_flight"} for f in lab.flights]
    report = {"schema": "edon.sport_lab.1", "clip": o["clip"], "clip_name": lab.clip_name, "synthetic": True, "fps": FPS,
              "frames": lab.frames, "athlete": {"file": os.path.basename(o["athlete"]), "sha256": fa._sha(o["athlete"]),
                                                 "reach_m": lab.F.reach, "leg_m": lab.F.leg},
              "props": {n: {k: v for k, v in P.items() if k in ("kind", "ball", "radius", "restitution", "length", "r_handle", "r_barrel")}
                        for n, P in lab.props.items()},
              "physics": {"g_m_s2": sp.G, "drag": None, "spin": None, "bat_collision_efficiency_q": sp.BAT_Q},
              "events": [{k: v for k, v in e.items()} for e in lab.events], "flights": flights, "gates": gates,
              "closed_loop_anchor_gap_m": lab.loop_gaps,
              "all_gates_pass": all(g.get("pass", True) for g in gates.values()), "check_frames": lab.check_frames,
              "per_frame_overlap": rows}
    with open(os.path.join(o["out"], "sport_report.json"), "w") as fh:
        json.dump(report, fh, indent=1, default=float)
    print("SPORT", o["clip"], json.dumps({k: g.get("pass") for k, g in gates.items()}))
    if o["render"]:
        lab.render(o["out"])
        print("SHEET", os.path.join(o["out"], "sequence.png"))


if __name__ == "__main__":
    main()
