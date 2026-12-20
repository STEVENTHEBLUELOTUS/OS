# Edon Mom slice: foot-lock IK for the hero (proposal, ANM-07 wave 3). Godot 4.4.1 only; it calls the contact rule of
# the slice's mom_player.gd (pick_contact, clip_ymin, cur_clip, CONTACT_H) and nothing else.
#
# A SkeletonModifier3D, a child of the hero's Skeleton3D. Godot 4.4.1 calls _process_modification() (its only
# virtual; there is no delta variant) in the skeleton's update, after the AnimationMixer has applied this tick's clip
# pose; with the AnimationPlayer in physics callback mode and Skeleton3D.modifier_callback_mode_process = PHYSICS (set
# here) the clip, the body's move and the lock share one physics tick. While a foot is planted by the calibration's own
# rule (mom_player.gd pick_contact(): the candidate among each foot's ankle and ball nearest its own lowest height in
# the clip, within CONTACT_H), that planted point is held at the world position where the contact began. Thigh and calf
# are solved analytically (two-bone IK; the knee in the plane of hip, target and the animated knee, i.e. toward the
# animated knee's direction); the foot keeps its animated orientation, so a planted ball stays put while the heel lifts.
#   Blend: in over blend_in_s, out over blend_out_s (smoothstep weights). The anchor is where the point is drawn at the
#     contact's first tick, so starting or re-anchoring never moves the foot (blend_in_s = 0, the default, is seamless;
#     a 0.1 s blend-in lets the point slide while the weight ramps, and the sprint's contacts last ~3 ticks). On release
#     the hold's offset from the animated ankle is frozen (skeleton space) and faded out, so the lifting foot moves
#     with the clip's own motion plus a fading offset.
#   Reach clamp: the hip-ankle distance never exceeds reach_max of thigh + calf, and past the animated distance and
#     reach_soft it extends only softly; bones are only rotated, never stretched.
#   Knee step limit (max_knee_step_m > 0): the knee's correction (drawn minus animated, skeleton space) changes by at
#     most about max_knee_step_m per physics tick: the knee is placed first (last tick's correction plus the clamped
#     change, back on the thigh's sphere), then the ankle as near its goal as the calf reaches from there; the held
#     point gives way by the rest. Near a straight leg a few cm of ankle move the knee ~sqrt(leg x shortening): 3 cm
#     moves it ~11 cm, so a limit on the ankle side (run 5) or a search along the ankle's path (run 6) cannot bound it.
#   Knee direction: the animated knee's offset from the animated hip-ankle line; where the animated leg is nearly
#     straight that offset is too short to point anywhere, so the direction is also kept in the thigh's own frame
#     while it is well defined, and the two are blended by the offset's length.
# Godot restores the animated (unmodified) bone poses after each skeleton update, so get_bone_global_pose() read in a
# _physics_process (as mom_slice.gd _measure_slide does) returns the clip's pose, not what is drawn. Read the drawn pose
# in the skeleton's skeleton_updated signal, or use `shown` (the drawn contact points of this tick).
extends SkeletonModifier3D

@export var lock_enabled := true      # false: compute the rule and the targets, leave the pose as animated
@export var blend_in_s := 0.0         # 0.1 s measured: the foot keeps sliding while the weight ramps (sprint 0.348 vs 0.031)
@export var blend_out_s := 0.1
@export var reach_soft := 0.97        # of thigh + calf: past the animated hip-ankle distance, soft from here
@export var reach_max := 0.995        # of thigh + calf: hard limit
@export var max_knee_step_m := 0.045  # per physics tick; 0 = no limit
@export var force_physics_mode := true
var player: Node = null               # the hero's mom_player.gd body

const SIDES := ["l", "r"]
var idx := {}            # side -> {"thigh", "calf", "foot", "ball"}: bone indices
var st := {}             # side -> {"on": planted now, "bone": "foot"|"ball", "pos": anchor (world), "w": 0..1,
                         #          "rel": the released offset from the animated ankle (skeleton space)}
var knee_fwd := {}       # side -> the animated knee's direction in the thigh's frame, from a well-bent pose
var last_n := {}         # side -> the knee direction last used (skeleton space)
var planted := ""        # this tick's planted candidate by the rule, on the animated pose ("" = none)
var anim_pts := {}       # this tick, world, as animated: side -> {"thigh", "calf", "foot", "ball"} origins
var shown := {}          # this tick, world, as drawn: "l_foot", "l_ball", "r_foot", "r_ball"
var clamped := {}        # side -> the reach clamp shortened the leg this tick
var limited := {}        # side -> the knee step limit held the correction back this tick
var miss := {}           # side -> metres the solved ankle is short of its goal (world)
var dbg := {}            # side -> this tick's solve (extension ratios, knee direction trust) for diagnostics
var starts := 0          # anchors set (new contacts and ankle <-> ball hand-overs)
var calls := 0
var _last_frame := -1
var _xf := Transform3D()
var _last := {}          # side -> [physics frame, ankle correction, knee correction] applied (skeleton space)


func _ready() -> void:
	var sk := get_skeleton()
	if sk == null:
		push_warning("foot_lock: no parent Skeleton3D")
		return
	if force_physics_mode:
		sk.modifier_callback_mode_process = Skeleton3D.MODIFIER_CALLBACK_MODE_PROCESS_PHYSICS
	for s in SIDES:
		var d := {"thigh": sk.find_bone("thigh_" + s), "calf": sk.find_bone("calf_" + s),
			"foot": sk.find_bone("foot_" + s), "ball": sk.find_bone("ball_" + s)}
		if d.values().has(-1):
			push_warning("foot_lock: leg %s not found" % s)
			idx = {}
			return
		idx[s] = d
	reset()


func reset() -> void:
	for s in SIDES:
		st[s] = {"on": false, "bone": "foot", "pos": Vector3.ZERO, "w": 0.0, "rel": Vector3.ZERO}
		clamped[s] = false
		limited[s] = false
		miss[s] = 0.0
	planted = ""
	_last = {}


func _tick_dt() -> float:
	# 4.4.1's _process_modification() has no delta: one physics frame per call in physics mode (0 when called twice)
	var f := Engine.get_physics_frames()
	var dt := 0.0 if _last_frame < 0 else float(f - _last_frame) / float(Engine.physics_ticks_per_second)
	_last_frame = f
	return dt


func _process_modification() -> void:
	calls += 1
	var sk := get_skeleton()
	if sk == null or idx.is_empty() or player == null:
		return
	var dt := _tick_dt()
	var xf := sk.global_transform
	_xf = xf
	var cp := {}
	for s in SIDES:
		var p := {}
		for b in ["thigh", "calf", "foot", "ball"]:
			p[b] = xf * sk.get_bone_global_pose(idx[s][b]).origin
		anim_pts[s] = p
		cp[s + "_foot"] = p["foot"]
		cp[s + "_ball"] = p["ball"]
	var grounded: bool = player.mode == "ground" and player.is_on_floor() and float(player.one_shot_left) <= 0.0
	planted = ""
	if grounded:
		planted = player.pick_contact(cp, player.global_position.y, player.clip_ymin.get(player.cur_clip, {}), player.CONTACT_H)
	var inv := xf.affine_inverse()
	for s in SIDES:
		_update_leg(s, dt)
		clamped[s] = false
		limited[s] = false
		miss[s] = 0.0
		if lock_enabled and (float(st[s]["w"]) > 0.0 or _last.has(s)):
			_solve_leg(sk, s, xf, inv)
	shown = {}
	for s in SIDES:
		shown[s + "_foot"] = xf * sk.get_bone_global_pose(idx[s]["foot"]).origin
		shown[s + "_ball"] = xf * sk.get_bone_global_pose(idx[s]["ball"]).origin


func _update_leg(s: String, dt: float) -> void:
	var S: Dictionary = st[s]
	var p: Dictionary = anim_pts[s]
	if planted.begins_with(s + "_"):
		var kb := planted.substr(2)
		if not S["on"] or S["bone"] != kb:
			# anchor at the point's drawn position now (seamless at any weight), so a lock never pops in
			var shown_now: Vector3 = _ankle_goal(s) + (p[kb] - p["foot"])
			var fresh := float(S["w"]) <= 0.0
			S["bone"] = kb
			S["pos"] = shown_now
			S["on"] = true
			starts += 1
			if not fresh or blend_in_s <= 0.0:
				S["w"] = 1.0
		elif blend_in_s > 0.0:
			S["w"] = move_toward(float(S["w"]), 1.0, dt / blend_in_s)
	else:
		if S["on"]:
			# released: freeze the hold's offset from the animated ankle and fade it (see the header)
			var lock_ankle: Vector3 = S["pos"] - (p[S["bone"]] - p["foot"])
			S["rel"] = _xf.basis.inverse() * (lock_ankle - p["foot"])
			S["on"] = false
		S["w"] = move_toward(float(S["w"]), 0.0, dt / blend_out_s) if blend_out_s > 0.0 else 0.0


func _ankle_goal(s: String) -> Vector3:
	# world position the ankle is sent to: the animated ankle, pulled toward the lock by the eased weight
	var S: Dictionary = st[s]
	var p: Dictionary = anim_pts[s]
	var w := smoothstep(0.0, 1.0, float(S["w"]))
	if w <= 0.0:
		return p["foot"]
	if not S["on"]:
		return p["foot"] + _xf.basis * (S["rel"] as Vector3) * w
	var lock_ankle: Vector3 = S["pos"] - (p[S["bone"]] - p["foot"])     # the foot keeps its animated orientation
	return p["foot"].lerp(lock_ankle, w)


func _solve_leg(sk: Skeleton3D, s: String, xf: Transform3D, inv: Transform3D) -> void:
	var d: Dictionary = idx[s]
	var g_th := sk.get_bone_global_pose(d["thigh"])
	var g_ca := sk.get_bone_global_pose(d["calf"])
	var g_ft := sk.get_bone_global_pose(d["foot"])
	var H := g_th.origin
	var K := g_ca.origin
	var A := g_ft.origin
	var a := H.distance_to(K)
	var b := K.distance_to(A)
	var d_anim := H.distance_to(A)
	if a < 1e-5 or b < 1e-5 or d_anim < 1e-5:
		return
	var goal_w := _ankle_goal(s)
	var o_des: Vector3 = inv * goal_w - A
	var f := Engine.get_physics_frames()
	var lst: Array = _last.get(s, [])
	var have_last := lst.size() == 3 and int(lst[0]) == f - 1
	if float(st[s]["w"]) <= 0.0 and o_des.length() < 1e-6 and (not have_last or (lst[2] as Vector3).length() < 1e-5):
		_last.erase(s)
		return
	# the knee's direction, once per tick
	var u0 := (A - H) / d_anim
	var pole := (K - H) - u0 * (K - H).dot(u0)
	var pole_len := pole.length()
	var trust := smoothstep(0.02 * a, 0.08 * a, pole_len)
	if pole_len > 1e-6 and (trust > 0.999 or not knee_fwd.has(s)):
		knee_fwd[s] = (g_th.basis.inverse() * (pole / pole_len)).normalized()
	var kf: Vector3 = (g_th.basis * (knee_fwd[s] as Vector3)).normalized() if knee_fwd.has(s) else u0.cross(g_th.basis.x).normalized()
	var nd: Vector3 = (pole / pole_len) * trust + kf * (1.0 - trust) if pole_len > 1e-6 else kf
	var sol := _ik(H, a, b, d_anim, nd, A + o_des, s)
	if max_knee_step_m > 0.0 and have_last:
		var lim := max_knee_step_m / maxf(xf.basis.get_scale().x, 1e-6)        # metres -> skeleton units
		var o_last: Vector3 = lst[1]
		var k_last: Vector3 = lst[2]
		if ((sol[0] as Vector3) - K - k_last).length() > lim:
			limited[s] = true
			var kc: Vector3 = (sol[0] as Vector3) - K
			var Kp := K
			for i in 4:
				var dk: Vector3 = kc - k_last
				if dk.length() > lim:
					dk = dk.normalized() * lim
				Kp = H + (K + k_last + dk - H).normalized() * a          # back on the thigh's sphere
				kc = Kp - K
				if (kc - k_last).length() <= lim * 1.001:
					break
			var goal_s := A + o_des
			var Ap := Kp + (goal_s - Kp).normalized() * b if (goal_s - Kp).length() > 1e-6 else (sol[1] as Vector3)
			sol = [Kp, Ap, true]
	var K2: Vector3 = sol[0]
	var A2: Vector3 = sol[1]
	clamped[s] = sol[2]
	# thigh: shortest turn taking the knee K -> K2; calf: shortest turn about the new knee taking the ankle to A2
	var R1 := _arc(K - H, K2 - H)
	var A1 := H + R1 * (A - H)
	var R2 := _arc(A1 - K2, A2 - K2)
	sk.set_bone_global_pose(d["thigh"], Transform3D(R1 * g_th.basis, H))
	sk.set_bone_global_pose(d["calf"], Transform3D(R2 * R1 * g_ca.basis, K2))
	sk.set_bone_global_pose(d["foot"], Transform3D(g_ft.basis, A2))
	_last[s] = [f, A2 - A, K2 - K]
	var uf := (A2 - H).normalized()
	var nf := (K2 - H) - uf * (K2 - H).dot(uf)
	if nf.length() > 1e-6:
		last_n[s] = nf.normalized()
	miss[s] = (xf * A2).distance_to(goal_w)
	dbg[s] = {"anim_ratio": snappedf(d_anim / (a + b), 0.0001), "ratio": snappedf(H.distance_to(A2) / (a + b), 0.0001),
		"goal_ratio": snappedf((A + o_des - H).length() / (a + b), 0.0001), "pole_len": snappedf(pole_len, 0.0001),
		"trust": snappedf(trust, 0.001), "limited": limited[s], "frame": f}


func _ik(H: Vector3, a: float, b: float, d_anim: float, nd: Vector3, T: Vector3, s: String) -> Array:
	# two-bone IK in skeleton space with the reach clamp: [knee, ankle, clamped]
	var to := T - H
	var d_goal := to.length()
	var u := to / d_goal if d_goal > 1e-6 else Vector3(0, -1, 0)
	var full := a + b
	var hard := maxf(d_anim, full * reach_max)
	var soft := minf(maxf(d_anim, full * reach_soft), hard)
	var dd := d_goal
	if dd > soft:
		var span := hard - soft
		dd = soft + span * (1.0 - exp(-(dd - soft) / span)) if span > 1e-6 else soft
	dd = maxf(dd, absf(a - b) + 1e-4)
	var n := nd - u * nd.dot(u)
	if n.length() < 1e-6:
		n = last_n.get(s, Vector3.ZERO)
		n = n - u * n.dot(u)
		if n.length() < 1e-6:
			n = u.cross(Vector3.RIGHT if absf(u.x) < 0.9 else Vector3.UP)
	n = n.normalized()
	var x := (a * a - b * b + dd * dd) / (2.0 * dd)
	var h := sqrt(maxf(0.0, a * a - x * x))
	return [H + u * x + n * h, H + u * dd, dd < d_goal - 1e-6]


static func _arc(v0: Vector3, v1: Vector3) -> Basis:
	var a := v0.normalized()
	var b := v1.normalized()
	var axis := a.cross(b)
	var sn := axis.length()
	if sn < 1e-9:
		return Basis()
	return Basis(axis / sn, atan2(sn, a.dot(b)))
