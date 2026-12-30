shader_type spatial;
render_mode cull_disabled, unshaded;
// Railings: iron, balusters, pierced blocks. Close by a hole is a hole; far off, where a bar is thinner than a pixel, the
// share of iron in the pixel is dithered, so a railing fades into its own grey and does not vanish.
#include "res://isla/ground.gdshaderinc"
#include "res://isla/casas.gdshaderinc"

void fragment() {
	vec4 t = painted(UV);
	float px = max(length(dFdx(UV)), length(dFdy(UV))) * 256.0;
	if (t.a < mix(0.5, dither(FRAGCOORD.xy), smoothstep(2.0, 5.0, px))) {
		discard;
	}
	ALBEDO = t.rgb * light * daylight(at, out_);
}
