# Edon V9.10.3 Round 2: on-screen controls for phones and tablets in the Mom slice (Godot 4.4.1).
# A floating stick on the left half of the screen (it starts where the finger lands), the Saltar / Usar / Correr
# buttons at the bottom right, and a camera drag anywhere else on the right half. Every finger is tracked by its
# touch index, so the stick, a button and the camera work at the same time. The slice reads stick(), held(),
# take() and take_cam() once per physics tick. Mouse events pass through (mouse_filter IGNORE), so a desktop's
# right-drag camera still works with the controls shown.
extends Control

const DEAD := 0.25        # stick deflection below this is no input
const WALK_MAX := 0.7     # up to this the hero walks; past it, jogs (Correr held: sprints)

var radius := 62.0
var stick_base := Vector2.ZERO
var stick_center := Vector2.ZERO
var stick_knob := Vector2.ZERO
var stick_finger := -1
var cam_finger := -1
var cam_last := Vector2.ZERO
var cam_delta := Vector2.ZERO
var buttons := {}
var edges := {}
var touches := 0
var drags := 0


func layout(vs: Vector2) -> void:
	var s := clampf(minf(vs.x, vs.y) / 390.0, 0.8, 1.6)
	radius = 62.0 * s
	var m := 22.0 * s
	stick_base = Vector2(m + radius + 6.0 * s, vs.y - m - radius - 6.0 * s)
	stick_center = stick_base
	stick_knob = stick_base
	var br := 34.0 * s
	var cx := vs.x - m - br
	var cy := vs.y - m - br
	buttons = {
		"jump": {"center": Vector2(cx, cy), "r": br, "label": "Saltar"},
		"use": {"center": Vector2(cx - 2.35 * br, cy), "r": br, "label": "Usar"},
		"sprint": {"center": Vector2(cx, cy - 2.35 * br), "r": br, "label": "Correr"},
	}
	for k in buttons:
		buttons[k]["finger"] = -1
		buttons[k]["down"] = false
		edges[k] = false
	position = Vector2.ZERO
	size = vs
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	queue_redraw()


func top() -> float:
	# the highest pixel any control reaches (the HUD prompt sits above this)
	var y := stick_base.y - radius
	for k in buttons:
		y = minf(y, buttons[k]["center"].y - buttons[k]["r"])
	return y


func rects() -> Dictionary:
	var r := {"stick": Rect2(stick_base - Vector2(radius, radius), Vector2(radius, radius) * 2.0)}
	for k in buttons:
		var b: Dictionary = buttons[k]
		r[k] = Rect2(b["center"] - Vector2(b["r"], b["r"]), Vector2(b["r"], b["r"]) * 2.0)
	return r


func _hit(p: Vector2) -> String:
	for k in buttons:
		if p.distance_to(buttons[k]["center"]) <= buttons[k]["r"] * 1.15:
			return k
	return ""


func _input(ev: InputEvent) -> void:
	if not visible:
		return
	if ev is InputEventScreenTouch:
		touches += 1
		if ev.pressed:
			_down(ev.index, ev.position)
		else:
			_up(ev.index)
		get_viewport().set_input_as_handled()
	elif ev is InputEventScreenDrag:
		drags += 1
		_drag(ev.index, ev.position)
		get_viewport().set_input_as_handled()


func _down(i: int, p: Vector2) -> void:
	var b := _hit(p)
	if b != "":
		buttons[b]["finger"] = i
		buttons[b]["down"] = true
		edges[b] = true
	elif p.x < size.x * 0.5 and stick_finger == -1:
		stick_finger = i
		stick_center = p
		stick_knob = p
	elif cam_finger == -1:
		cam_finger = i
		cam_last = p
	queue_redraw()


func _drag(i: int, p: Vector2) -> void:
	if i == stick_finger:
		stick_knob = stick_center + (p - stick_center).limit_length(radius)
	elif i == cam_finger:
		cam_delta += p - cam_last
		cam_last = p
	queue_redraw()


func _up(i: int) -> void:
	if i == stick_finger:
		stick_finger = -1
		stick_center = stick_base
		stick_knob = stick_base
	if i == cam_finger:
		cam_finger = -1
	for k in buttons:
		if buttons[k]["finger"] == i:
			buttons[k]["finger"] = -1
			buttons[k]["down"] = false
	queue_redraw()


func stick() -> Vector2:
	# x right, y forward (screen up), length 0..1
	var d := (stick_knob - stick_center) / radius
	return Vector2(d.x, -d.y)


func held(k: String) -> bool:
	return buttons.has(k) and buttons[k]["down"]


func take(k: String) -> bool:
	var v: bool = edges.get(k, false)
	edges[k] = false
	return v


func take_cam() -> Vector2:
	var d := cam_delta
	cam_delta = Vector2.ZERO
	return d


func _draw() -> void:
	draw_circle(stick_center, radius, Color(0, 0, 0, 0.28))
	draw_arc(stick_center, radius, 0.0, TAU, 48, Color(1, 1, 1, 0.6), 3.0)
	draw_circle(stick_knob, radius * 0.42, Color(1, 1, 1, 0.6))
	var font := get_theme_default_font()
	for k in buttons:
		var b: Dictionary = buttons[k]
		draw_circle(b["center"], b["r"], Color(1, 1, 1, 0.5) if b["down"] else Color(0, 0, 0, 0.32))
		draw_arc(b["center"], b["r"], 0.0, TAU, 40, Color(1, 1, 1, 0.75), 3.0)
		var fs := int(b["r"] * 0.42)
		var w := font.get_string_size(b["label"], HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x
		draw_string(font, b["center"] + Vector2(-w * 0.5, fs * 0.35), b["label"], HORIZONTAL_ALIGNMENT_LEFT, -1, fs,
			Color(1, 1, 1))
