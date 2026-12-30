shader_type spatial;
render_mode cull_back, unshaded;
// The cities' walls, roofs and what stands out of them.
#include "res://isla/ground.gdshaderinc"
#include "res://isla/casas.gdshaderinc"

void fragment() {
	vec3 col = painted(UV).rgb;
	// years of rain and sun: broad stains down the walls, stronger under an edge
	float side = at.x * 0.83 + at.z * 0.71;
	float stain = noise(vec2(side * 1.9, at.y * 0.35)) * 0.6 + noise(vec2(side * 6.1, at.y * 0.9 + 7.0)) * 0.4;
	col *= 0.90 + 0.16 * stain;
	ALBEDO = col * light * daylight(at, out_);
}
