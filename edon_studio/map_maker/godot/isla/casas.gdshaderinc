// A city's walls (island_casas.py): the tile, the two paints and the face's own light come packed in UV2; the shadows of the
// island's sun and the open sky come from two pictures of the whole city.
uniform sampler2DArray tiles : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2DArray mask : filter_linear_mipmap_anisotropic, repeat_enable;      // r: how much is the wall's paint, g: the doors'
uniform vec3 paint[64] : source_color;
#include "res://isla/luz.gdshaderinc"

varying flat float layer;
varying flat vec3 wall;
varying flat vec3 trim;
varying flat vec3 out_;
varying float light;
varying vec3 at;

void vertex() {
	out_ = (floor(mod(vec3(UV2.x, UV2.x / 256.0, UV2.x / 65536.0), 256.0)) - 128.0) / 127.0;
	NORMAL = out_;
	float w = UV2.y;                               // a whole number up to 2^24: nothing may be added to it
	layer = mod(w, 32.0);
	wall = paint[int(mod(floor(w / 32.0), 64.0))];
	trim = paint[int(mod(floor(w / 2048.0), 64.0))];
	light = floor(w / 131072.0) / 127.0;
	at = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

vec4 painted(vec2 uv) {
	vec4 t = texture(tiles, vec3(uv, layer));
	vec2 m = texture(mask, vec3(uv, layer)).rg;
	return vec4(t.rgb * (1.0 - m.r - m.g + m.r * wall + m.g * trim), t.a);
}
