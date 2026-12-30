shader_type spatial;
render_mode cull_back, unshaded;
// A city's ground from one picture (island_casas.py suelo()): r metres to the asphalt's edge, g how green the USGS photo is,
// b the open sky, a how far the plate's rim is, past the middle a plaza. Streets with their kerb and
// pavement, yards of concrete, earth and grass, all from the island's own tiles; at the rim the ground is the terrain's.
#include "res://isla/ground.gdshaderinc"
#include "res://isla/luz.gdshaderinc"
uniform bool cobbles = false;      // Viejo San Juan's streets are paved in blue slag bricks
uniform sampler2DArray street_tiles : source_color, filter_nearest_mipmap, repeat_enable;      // asphalt 0, concrete 1, pavement 6, paving 7
uniform sampler2D surface_tex : filter_nearest, repeat_disable;
uniform sampler2D tint_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform sampler2D shade_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform sampler2DArray tiles : source_color, filter_nearest_mipmap, repeat_enable;
uniform sampler2DArray tiles_soft : source_color, filter_linear_mipmap, repeat_enable;
uniform float tile_m[16];

varying vec3 at;
varying float up;

void vertex() {
	at = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	up = NORMAL.y;
}

vec3 tile(int k, vec2 u, vec3 tint) {              // as terrain.gdshader's tile() on level ground
	float m = 1.0 / tile_m[k];
	float l = float(k);
	mat2 r = mat2(vec2(0.80, 0.60), vec2(-0.60, 0.80)) * (m / 6.7);
	vec3 a = texture(tiles, vec3(u * m, l)).rgb;
	vec3 b = texture(tiles_soft, vec3(r * u, l)).rgb;
	vec3 mean = textureLod(tiles_soft, vec3(0.5, 0.5, l), 8.0).rgb;
	return a * mix(vec3(1.0), b / mean, 0.7) * mix(vec3(1.0), tint, (k == 5 || k == 7 || k >= 9) ? 0.25 : 0.8);
}

float edge(float d, float px) {                    // 0 before, 1 past
	return clamp(d / px + 0.5, 0.0, 1.0);
}

void fragment() {
	vec2 p = at.xz;
	vec4 q = texture(plan, (p - frame.xy) / frame.zw);
	vec2 g = (p - grid.xy) / grid.z;
	vec2 uv = (g + 0.5) / vec2(size);
	vec3 t = texture(tint_tex, uv).rgb * 2.0;
	float px = max(length(dFdx(p)) + length(dFdy(p)), 0.03) * 0.75;
	float d = (q.r * 255.0 - 128.0) / 100.0;         // metres outside the asphalt
	float broad = noise(p * 0.35);
	float fine = noise(p * 2.1);
	// yards: concrete swept or cracked, bare earth, grass where the photo is green
	vec3 floor_ = texture(street_tiles, vec3(p / 3.0, 1.0)).rgb * (0.80 + 0.26 * broad);
	float bare = smoothstep(0.52, 0.66, broad * 0.55 + fine * 0.45 + q.g * 0.25);
	vec3 yard = mix(floor_, tile(6, p, t) * 1.04, bare * 0.75);
	float green = smoothstep(0.34, 0.50, q.g + (fine - 0.5) * 0.30 + (noise(p * 0.9) - 0.5) * 0.22);
	yard = mix(yard, tile(0, p, t), green);
	// the pavement: slabs, a metre or so wide, and its kerb
	vec3 walk = texture(street_tiles, vec3(p / 3.0, 6.0)).rgb * (0.86 + 0.20 * broad);
	float wide = 0.95 + 0.25 * noise(p * 0.08);
	vec3 col = mix(walk, yard, edge(d - wide, px));
	vec3 kerb = vec3(0.60, 0.585, 0.55) * (0.88 + 0.2 * fine);
	col = mix(kerb, col, edge(d - 0.15, px));
	col = mix(col, col * 0.72, clamp(1.0 - abs(d - 0.15) / max(px, 0.018), 0.0, 1.0) * 0.8);
	// the street
	vec3 road;
	if (cobbles) {
		road = texture(street_tiles, vec3(p / 2.0, 7.0)).rgb * vec3(0.62, 0.70, 0.84) * (0.78 + 0.3 * broad);
	} else {
		road = texture(street_tiles, vec3(p / 4.0, 0.0)).rgb;
		road *= 0.80 + 0.26 * (noise(p * 0.11) + 0.5 * noise(p * 0.37 + 31.0));
		float patch_ = smoothstep(0.66, 0.69, noise(p * 0.55 + 11.0));                     // mended with a darker mix
		road *= mix(1.0, 0.76, patch_);
	}
	road *= mix(0.72, 1.0, smoothstep(0.0, 0.32, -d));                                     // dust and wet along the gutter
	col = mix(road, col, edge(d, px));
	// a plaza: paving in two tones, squares of 1.8 m on their corner
	float a = q.a * 255.0;
	float plaza = clamp((a - 127.0) / 128.0, 0.0, 1.0);
	if (plaza > 0.0) {
		vec3 pave = texture(street_tiles, vec3(p / 2.0, 7.0)).rgb;
		vec2 s = vec2(p.x + p.y, p.x - p.y) / 2.5456;
		float check = mod(floor(s.x) + floor(s.y), 2.0);
		pave *= mix(vec3(1.18, 1.10, 0.98), vec3(1.02, 0.80, 0.70), check) * (0.92 + 0.14 * broad);
		col = mix(col, pave, edge(plaza - 0.5, 0.2));
	}
	col *= daylight(at, vec3(0.0, 1.0, 0.0));
	// the rim: the plate goes over into the ground round it
	float rim = min(a / 127.0, 1.0) * 4.0;
	if (rim < 3.9) {
		vec2 c = g + (vec2(noise(p * 0.45), noise(p * 0.45 + 71.0)) - 0.5) * 1.5 + (vec2(noise(p * 1.7), noise(p * 1.7 + 19.0)) - 0.5) * 0.5;
		int k = int(texelFetch(surface_tex, clamp(ivec2(floor(c + 0.5)), ivec2(0), size - 1), 0).r * 255.0 + 0.5);
		vec3 land = tile(k, p, t) * (0.90 + 0.20 * noise(p * 0.021)) * texture(shade_tex, uv).r;
		float w = smoothstep(0.9, 2.6, rim + (noise(p * 0.8) - 0.5) * 1.6 + (fine - 0.5) * 0.6);
		col = mix(land, col, max(w, 1.0 - edge(d + 0.05, px)));                              // a street runs on to the rim
	}
	ALBEDO = col * (up < 0.5 ? 0.80 : 1.0);
}
