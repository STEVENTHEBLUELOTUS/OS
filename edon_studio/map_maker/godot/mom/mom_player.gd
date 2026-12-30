# Edon Mom slice (V9.10.3): the hero's controller.
# A CharacterBody3D with the hero's fitted capsule (0.43 x 1.80 m, V9.10.2 capsule_fit), feet at the body origin.
# Gaits move the body at the speed each clip itself steps at (measured from the clip at start-up: the planted
# point's speed in place, the planted point being whichever of the four candidates (each foot's ankle and ball) is
# nearest its own lowest height in the clip), so the planted foot does not slide; the clip speed then follows the
# body speed. The clip is chosen by gait (walk / jog / sprint); the sprint is kept at least 15% faster than the jog. Jump, small
# step-ups (curbs, shop steps), swimming at a per-character waterline and riding on a socket are modes of the same
# body. Input comes from the keyboard or from a driver (the playthrough bot) through move_input / want_jump.
extends CharacterBody3D

const GRAVITY := 9.8
const JUMP_V := 4.2
const STEP_H := 0.36
const STEP_BACK := 0.03            # how far back from the edge the way up is tried
const STEP_REACH := 0.36           # how far ahead a step's top is looked for
const STEP_FACING := 0.30          # the share of the way that must go at the edge; less and the body slides along it
const CAP_R := 0.215
const CAP_H := 1.80
const SWIM_IN_DEPTH := 1.0       # water this deep under the body: swim
const SWIM_OUT_DEPTH := 0.8      # shallower than this: stand again
const SWIM_ROOT_OVER_WATER := 0.01   # the hero's waterline (V9.10.2 locomotion test: swimmer root y 0.01)

var visual: Node3D
var anim: AnimationPlayer
var skel: Skeleton3D
var shape: CollisionShape3D
var foot := {"l": -1, "r": -1}
var ball := {"l": -1, "r": -1}
const CONTACT_H := 0.035         # a candidate within 3.5 cm of its lowest height in the clip is planted
var speeds := {"walk": 1.4, "jog": 3.2, "sprint": 5.6, "swim": 1.1}
var clip_speed := {}             # clip -> metres per second its stance foot moves in place
var clip_floor := {}             # clip -> slide left at the matched speed (the clip's own non-uniform contacts)
var clip_contact := {}           # clip -> contact time, travel and frames the calibration used
var clip_ymin := {}              # clip -> {candidate: its lowest height above the body origin in the clip}
var fwd_yaw := 0.0               # the model's forward axis in its own frame, from its stance feet (0 = +Z)
var mode := "ground"             # ground, air, swim, ride
var gait := "jog"
var move_input := Vector3.ZERO   # world-space wish direction, length 0..1
var want_jump := false
var speed_match := true
var cur_clip := ""
var one_shot_left := 0.0
var water_y := -INF
var water_rect := Rect2()        # x, z extent of the water
var ride_socket: Node3D = null
var t := 0.0
var events: Array = []
var clips_played := {}
var eased := Vector3.ZERO            # how far the drawn body is still behind the one that has taken a step
var step_ups := 0
var air_t := 0.0
var jump_y0 := 0.0
var jump_peak := 0.0
var swim_settle := 0.0
var swim_err_max := 0.0
var swim_ticks := 0
var foot_lock: Node = null       # foot_lock.gd (ANM-07 w3 proposal): holds the planted point with two-bone IK; null = off


func setup(hero: Node3D) -> void:
	visual = hero
	add_child(visual)
	shape = CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = CAP_R
	cap.height = CAP_H
	shape.shape = cap
	shape.position = Vector3(0, CAP_H * 0.5, 0)
	add_child(shape)
	floor_snap_length = 0.3
	floor_max_angle = deg_to_rad(46.0)
	safe_margin = 0.02
	anim = _find(visual, "AnimationPlayer") as AnimationPlayer
	skel = _find(visual, "Skeleton3D") as Skeleton3D
	if skel != null:
		foot["l"] = skel.find_bone("foot_l")
		foot["r"] = skel.find_bone("foot_r")
		ball["l"] = skel.find_bone("ball_l")
		ball["r"] = skel.find_bone("ball_r")
	if anim != null:
		anim.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_PHYSICS
		for n in anim.get_animation_list():
			if str(n).ends_with("_Loop"):
				anim.get_animation(n).loop_mode = Animation.LOOP_LINEAR


static func _find(n: Node, cls: String) -> Node:
	if n.is_class(cls):
		return n
	for c in n.get_children():
		var r := _find(c, cls)
		if r != null:
			return r
	return null


func foot_points() -> Dictionary:
	# world positions of both foot bones
	var out := {}
	for k in foot:
		if foot[k] >= 0:
			out[k] = skel.global_transform * skel.get_bone_global_pose(foot[k]).origin
	return out


func contact_points() -> Dictionary:
	# world positions of the four contact candidates: l_foot, r_foot (ankles), l_ball, r_ball
	var out := {}
	for k in foot:
		if foot[k] >= 0:
			out[k + "_foot"] = skel.global_transform * skel.get_bone_global_pose(foot[k]).origin
		if ball[k] >= 0:
			out[k + "_ball"] = skel.global_transform * skel.get_bone_global_pose(ball[k]).origin
	return out


static func pick_contact(pts: Dictionary, base_y: float, ymin: Dictionary, thr: float) -> String:
	# the planted candidate: the one nearest its own lowest height in the clip (a ball sits lower than an ankle);
	# "" when none is within thr of it (both feet off the ground)
	var best := ""
	var bh := INF
	for k in pts:
		if not ymin.has(k):
			continue
		var h: float = pts[k].y - base_y - float(ymin[k])
		if h < bh:
			bh = h
			best = k
	return best if bh <= thr else ""


func calibrate(clips: Array) -> Dictionary:
	# The speed a clip steps at. In place, the planted point moves backwards at the speed the body must move forwards.
	# Sampled at 120 Hz over one loop in the model's own frame (the visual unrotated). The planted point is the
	# candidate (each foot's ankle and ball) nearest its own lowest height in the clip, if within CONTACT_H; a contact
	# is a run of 3 or more frames with the same planted point. The clip's speed is the net travel over all contacts
	# divided by their time (a per-frame median is unstable when a contact starts slowly and then whips back, as in
	# this hero's sprint). The ankle alone is not the planted point: in the walk's toe-off the ball stays put while the
	# ankle lifts and swings, which read as 30% slide (V9.10.3 round 1). Also kept per clip:
	#   clip_floor: the slide that stays even at the matched speed (mean |planted point velocity + body velocity| over
	#               the contacts / body speed): what speed matching alone cannot remove, the clip's own defect;
	#   clip_ymin:  each candidate's lowest height, so the game tells planted from swinging with the same rule;
	#   the model's forward axis (opposite to the planted points' motion), so the hero faces the way it walks.
	var out := {}
	var back_sum := Vector2.ZERO
	var saved_yaw := visual.rotation.y
	visual.rotation.y = 0.0
	var inv := global_transform.affine_inverse()
	for c in clips:
		if anim == null or not anim.has_animation(c):
			continue
		var a := anim.get_animation(c)
		var n := int(a.length * 120.0)
		anim.play(c)
		var pts := []
		for i in range(n + 1):
			anim.seek(min(a.length, i / 120.0), true)
			if skel.has_method("force_update_all_bone_transforms"):
				skel.force_update_all_bone_transforms()
			var cp := contact_points()
			var loc := {}
			for k in cp:
				loc[k] = inv * cp[k]
			pts.append(loc)
		var ymin := {}
		for p in pts:
			for k in p:
				ymin[k] = minf(float(ymin.get(k, INF)), p[k].y)
		clip_ymin[c] = ymin
		var dist := 0.0
		var dur := 0.0
		var vels := []                                   # per contact frame: the planted point's velocity (x, z)
		var run_k := ""
		var run_p0 := Vector3.ZERO
		var run_n := 0
		for i in range(pts.size()):
			var k := pick_contact(pts[i], 0.0, ymin, CONTACT_H)
			if k != "" and k == run_k:
				run_n += 1
				var d: Vector3 = pts[i][k] - pts[i - 1][k]
				vels.append(Vector2(d.x, d.z) * 120.0)
			else:
				if run_n >= 3:
					var e: Vector3 = pts[i - 1][run_k] - run_p0
					dist += Vector2(e.x, e.z).length()
					dur += run_n / 120.0
				run_k = k
				run_p0 = pts[i][k] if k != "" else Vector3.ZERO
				run_n = 0
		if run_n >= 3:
			var e2: Vector3 = pts[pts.size() - 1][run_k] - run_p0
			dist += Vector2(e2.x, e2.z).length()
			dur += run_n / 120.0
		var speed := dist / dur if dur > 0.0 else 0.0
		out[c] = speed
		var mean := Vector2.ZERO
		for v in vels:
			mean += v
		if vels.size() > 0:
			mean /= vels.size()
		back_sum += mean
		var body := -mean.normalized() * speed           # the body's velocity that matches this clip
		var res := 0.0
		for v in vels:
			res += (v + body).length()
		clip_floor[c] = snappedf(res / vels.size() / speed, 0.0001) if vels.size() > 0 and speed > 0.0 else 1.0
		clip_contact[c] = {"contacts_s": snappedf(dur, 0.001), "travel_m": snappedf(dist, 0.001), "frames": vels.size()}
	anim.stop()
	var fwd := -back_sum.normalized()
	fwd_yaw = atan2(fwd.x, fwd.y) if back_sum.length() > 0.0 else 0.0
	visual.rotation.y = saved_yaw
	clip_speed = out
	# the foot lock needs clip_ymin, so it is added once the clips are calibrated
	if skel != null and foot_lock == null and ResourceLoader.exists("res://slice/foot_lock.gd"):
		foot_lock = load("res://slice/foot_lock.gd").new()
		foot_lock.name = "FootLock"
		foot_lock.player = self
		skel.add_child(foot_lock)
	if out.get("Walk_Loop", 0.0) > 0.3:
		speeds["walk"] = out["Walk_Loop"]
	if out.get("Jog_Fwd_Loop", 0.0) > 0.8:
		speeds["jog"] = out["Jog_Fwd_Loop"]
	if out.get("Sprint_Loop", 0.0) > 1.5:
		speeds["sprint"] = out["Sprint_Loop"]
	# a sprint slower than the jog is no sprint: keep it 15% faster (its clip then plays faster to match)
	speeds["sprint"] = maxf(speeds["sprint"], speeds["jog"] * 1.15)
	return out


func _event(name: String, data = null) -> void:
	events.append([snappedf(t, 0.001), name, data])


func _play(clip: String, blend := 0.2) -> void:
	if anim == null or clip == cur_clip or not anim.has_animation(clip):
		return
	anim.play(clip, blend)
	cur_clip = clip
	clips_played[clip] = clips_played.get(clip, 0) + 1


func play_once(clip: String, blend := 0.15) -> float:
	if anim == null or not anim.has_animation(clip):
		return 0.0
	cur_clip = ""
	anim.speed_scale = 1.0
	_play(clip, blend)
	one_shot_left = anim.get_animation(clip).length
	return one_shot_left


func start_ride(socket: Node3D) -> void:
	mode = "ride"
	ride_socket = socket
	shape.disabled = true
	velocity = Vector3.ZERO
	visual.rotation.y = -fwd_yaw                 # face the socket's forward
	anim.speed_scale = 1.0
	_play("Idle_Loop", 0.25)
	_event("ride_start")


func end_ride(exit_pos: Vector3, yaw: float) -> void:
	mode = "ground"
	ride_socket = null
	shape.disabled = false
	global_transform = Transform3D(Basis(), exit_pos)   # drop the socket's rotation: the body is never turned
	visual.rotation.y = yaw - fwd_yaw
	_event("ride_end")


func ground_below() -> float:
	var q := PhysicsRayQueryParameters3D.create(global_position + Vector3(0, 1.0, 0), global_position + Vector3(0, -6.0, 0))
	q.exclude = [get_rid()]
	var hit := get_world_3d().direct_space_state.intersect_ray(q)
	return hit["position"].y if hit else -INF


func _water_depth() -> float:
	if water_y == -INF or not water_rect.has_point(Vector2(global_position.x, global_position.z)):
		return 0.0
	var g := ground_below()
	return water_y - g if g > -INF else 99.0


func _physics_process(dt: float) -> void:
	t += dt
	if mode == "ride":
		global_transform = ride_socket.global_transform
		_animate(dt)
		return
	var depth := _water_depth()
	if mode != "swim" and depth > SWIM_IN_DEPTH:
		mode = "swim"
		velocity = Vector3.ZERO
		swim_settle = 0.6
		_event("swim_start", snappedf(depth, 0.01))
	elif mode == "swim" and depth < SWIM_OUT_DEPTH:
		mode = "ground"
		_event("swim_end", snappedf(depth, 0.01))
	var dir := Vector3(move_input.x, 0, move_input.z)
	var amt: float = min(1.0, dir.length())
	var target: float = speeds["swim" if mode == "swim" else gait] * amt
	var want := dir.normalized() * target if amt > 0.01 else Vector3.ZERO
	var hv := Vector3(velocity.x, 0, velocity.z)
	if mode == "swim":
		hv = hv.move_toward(want, 3.0 * dt)
		var ty := water_y + SWIM_ROOT_OVER_WATER
		velocity = Vector3(hv.x, (ty - global_position.y) * 10.0, hv.z)
		move_and_slide()
		swim_settle -= dt
		if swim_settle <= 0.0:
			swim_ticks += 1
			swim_err_max = max(swim_err_max, abs(global_position.y - ty))
		_face(hv, dt)
		_animate(dt)
		return
	var on_floor := is_on_floor()
	hv = hv.move_toward(want, (16.0 if on_floor else 3.0) * dt)
	velocity.x = hv.x
	velocity.z = hv.z
	if on_floor and want_jump:
		velocity.y = JUMP_V
		mode = "air"
		air_t = 0.0
		jump_y0 = global_position.y
		jump_peak = jump_y0
		play_once("Jump_Start", 0.1)
		one_shot_left = min(one_shot_left, 0.25)
		_event("jump")
	elif not on_floor:
		velocity.y -= GRAVITY * dt
	want_jump = false
	var before := global_position
	move_and_slide()
	var slid := global_position - before
	if is_on_floor() and want.length() > 0.1 and is_on_wall():
		var into := -get_wall_normal()
		into.y = 0.0
		if want.normalized().dot(into.normalized()) > STEP_FACING and _step_up(want * dt, into.normalized()):
			step_ups += 1
			slid = Vector3.ZERO
	_ease(dt, slid, on_floor)
	if mode == "air":
		air_t += dt
		jump_peak = max(jump_peak, global_position.y)
		if is_on_floor() and air_t > 0.1:
			mode = "ground"
			_event("land", {"apex_m": snappedf(jump_peak - jump_y0, 0.001), "air_s": snappedf(air_t, 0.001)})
			play_once("Jump_Land", 0.08)
			one_shot_left = min(one_shot_left, 0.3)
	elif not is_on_floor() and velocity.y < -1.0:
		mode = "air"
		air_t = 0.0
		jump_y0 = global_position.y
		jump_peak = jump_y0
	_face(hv, dt)
	_animate(dt)


func _step_up(motion: Vector3, into: Vector3) -> bool:
	# Curbs, shop steps, the boardwalk. Lift by STEP_H, go forward until the body comes down on something it can stand
	# on (up to STEP_REACH: the capsule's own radius and what a slant adds; first the way it walks, then straight at the
	# edge), and stand there. Moving by one tick's motion only, as before V9.12, slid a walking body back off the edge.
	var way := Vector3(motion.x, 0, motion.z)
	if way.length() < 0.0001:
		return false
	var xf := global_transform
	var up := Vector3(0, STEP_H + 0.01, 0)
	# the way up is tried from where the body stands and from a little back, and one of the two is enough: a body resting
	# against the kerb can overlap its top edge by a millimetre, which read as a ceiling (V9.13: the Mayaguez jam), and
	# where a road's shoulder rises right behind the hero the place a little back is inside that shoulder. What is over
	# the head stops both.
	if test_move(xf, up) and test_move(xf.translated(-into * STEP_BACK), up):
		return false
	var over := xf.translated(up)
	var col := KinematicCollision3D.new()
	for dir: Vector3 in [way.normalized(), into]:
		var d := maxf(way.length(), 0.05)
		while d <= STEP_REACH:
			if test_move(over, dir * d):
				break
			if test_move(over.translated(dir * d), -up, col) and col.get_normal().angle_to(Vector3.UP) <= floor_max_angle:
				var h: float = up.y + col.get_travel().y      # the step's height (travel is downwards, negative)
				if h > 0.01 and h <= STEP_H:
					global_position = xf.origin + dir * d + Vector3(0, h + 0.005, 0)
					eased += xf.origin - global_position
					_event("step_up", snappedf(h, 0.001))
					return true
			d += 0.05
	return false


func drawn_position() -> Vector3:
	# where the body is drawn: a step taken in one tick is eased over the time it takes to walk it
	return global_position + eased


func _ease(dt: float, moved: Vector3, on_floor: bool) -> void:
	# a floor that drops or rises by more than its slope within a tick (a curb down) is eased the same way
	var level := Vector2(moved.x, moved.z).length()
	if on_floor and is_on_floor() and absf(moved.y) > level * 1.1 + 0.03 and absf(moved.y) <= STEP_H + 0.02:
		eased.y -= moved.y
	var rate := maxf(1.4, Vector2(velocity.x, velocity.z).length())
	var flat := Vector2(eased.x, eased.z).move_toward(Vector2.ZERO, rate * dt)
	eased = Vector3(flat.x, move_toward(eased.y, 0.0, rate * dt), flat.y)
	if mode != "ground" or eased.length() > 0.8:
		eased = Vector3.ZERO
	visual.position = eased


func _face(hv: Vector3, dt: float) -> void:
	if hv.length() > 0.2:
		visual.rotation.y = lerp_angle(visual.rotation.y, atan2(hv.x, hv.z) - fwd_yaw, min(1.0, 10.0 * dt))


func _animate(dt: float) -> void:
	if anim == null:
		return
	if one_shot_left > 0.0:
		one_shot_left -= dt
		return
	var sp := Vector2(velocity.x, velocity.z).length()
	match mode:
		"ride":
			anim.speed_scale = 1.0
			_play("Idle_Loop", 0.25)
		"air":
			anim.speed_scale = 1.0
			_play("Jump_Loop", 0.15)
		"swim":
			anim.speed_scale = 1.0
			_play("Swim_Fwd_Loop" if sp > 0.2 else "Swim_Idle_Loop", 0.3)
		_:
			if sp < 0.15:
				anim.speed_scale = 1.0
				_play("Idle_Loop", 0.2)
				return
			# by gait; a running gait still walks while it is slower than halfway to the jog (starting, stopping)
			var clip := "Walk_Loop"
			if gait != "walk" and sp > (speeds["walk"] + speeds["jog"]) * 0.5:
				clip = "Sprint_Loop" if gait == "sprint" else "Jog_Fwd_Loop"
			_play(clip, 0.2)
			var cs: float = clip_speed.get(clip, 0.0)
			anim.speed_scale = clamp(sp / cs, 0.4, 2.0) if speed_match and cs > 0.0 else 1.0
