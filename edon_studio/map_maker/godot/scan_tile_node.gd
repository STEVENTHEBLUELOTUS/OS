extends "res://scripts/main.gd"
# One round-5 scan tile as its own node, for the V9.10 streaming swap.
# Extends Sigma's round-5 main.gd unchanged, so the tile is built by Sigma's own scan_tile() and helpers; this
# _ready replaces main.gd's (no street, plaza, cameras or renders): it builds only this tile, around the node's own
# origin, at round 5's 0.25 hybrid scale. The streamer places the node at the tile's island anchor and scales it.
# Data: (c) OpenStreetMap contributors (ODbL); USGS NAIP (public domain).

var tile_name := ""
var gw0 := 0.0
var gh0 := 0.0
var label_text := ""
var build_ms := -1


func _ready() -> void:
	var t0 := Time.get_ticks_msec()
	scan_tile(tile_name, 0.0, 0.0, gw0, gh0, label_text)
	build_ms = Time.get_ticks_msec() - t0


func built_counts() -> Array:
	# [buildings, roads] as scan_tile() counted them while building
	return tile_counts.get(tile_name, [-1, -1])
