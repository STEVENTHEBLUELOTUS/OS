shader_type spatial;
render_mode cull_disabled, unshaded;
// Railings: iron, balusters, pierced blocks. Close by a hole is a hole; farther off, where a bar is thinner than a pixel, the
// share of iron in the pixel is dithered, so a railing does not vanish. Farther still the dots were only noise, black on
// white where balconies stand in rows: there every pixel is drawn, in the mix of iron and house wall the eye would see.
#include "res://isla/ground.gdshaderinc"
#include "res://isla/casas.gdshaderinc"

void fragment() {
	vec4 t = painted(UV);
	vec2 px = vec2(length(dFdx(UV)), length(dFdy(UV))) * 256.0;      // the tile's texels in a pixel, across and down
	float drawn = mix(t.a, 1.0, smoothstep(4.0, 9.0, min(px.x, px.y)));
	if (drawn < mix(0.5, dither(FRAGCOORD.xy), smoothstep(2.0, 5.0, max(px.x, px.y)))) {
		discard;
	}
	ALBEDO = mix(wall * 0.8, t.rgb, t.a / max(drawn, 0.01)) * light * daylight(at, out_);
}
