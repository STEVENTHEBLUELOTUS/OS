shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_disabled;
// The island's ground: heights from the grid, a surface per 4 m cell with ragged borders, the island photo's broad
// colour over it, the shade under trees and walls, the forest's canopy where the trees themselves are no longer drawn,
// and the roads: gravel round them always, their asphalt where their meshes (roads.gd) are no longer drawn.

#include "res://isla/ground.gdshaderinc"
uniform sampler2D surface_tex : filter_nearest, repeat_disable;
uniform sampler2D normal_tex : filter_linear_mipmap, repeat_disable;
uniform sampler2D tint_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform sampler2D shade_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform sampler2D road_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform sampler2DArray tiles : source_color, filter_nearest_mipmap, repeat_enable;
uniform sampler2DArray tiles_soft : source_color, filter_linear_mipmap, repeat_enable;      // the same tiles, smoothed
uniform float tile_m[16];
uniform vec3 eye;
uniform float r0 = 200.0;
uniform float canopy_from = 330.0; // metres: from here on the forest is drawn as its canopy
uniform float canopy_full = 430.0;

varying vec3 at;

void vertex() {
	float level = INSTANCE_CUSTOM.x;
	float s = MODEL_MATRIX[0].x;
	vec2 w = MODEL_MATRIX[3].xz + VERTEX.xz * s;
	vec2 g = (w - grid.xy) / grid.z;
	float r = r0 * exp2(level);
	float dist = distance(eye, vec3(w.x, ground(g), w.y));
	float k = clamp((dist - 0.72 * r) / (0.23 * r), 0.0, 1.0);
	vec2 odd = fract(round(VERTEX.xz * 16.0) * 0.5) * 2.0;
	g -= odd * k * exp2(level);
	w = grid.xy + g * grid.z;
	at = vec3(w.x, ground(g), w.y);
	VERTEX = vec3((w.x - MODEL_MATRIX[3].x) / s, at.y, (w.y - MODEL_MATRIX[3].z) / s);
	NORMAL = vec3(0.0, 1.0, 0.0);
}

int surface_at(ivec2 c) {
	return int(texelFetch(surface_tex, clamp(c, ivec2(0), size - 1), 0).r * 255.0 + 0.5);
}

// tile k at p: its texels, times the same tile seen much larger, turned and soft, so its repeats do not line up;
// .a: how light the texel is against its tile, for what lies over what at a border
vec4 tile(int k, vec3 p, vec3 dx, vec3 dy, vec3 n, vec3 tint) {
	vec2 u = p.xz;
	vec2 ux = dx.xz;
	vec2 uy = dy.xz;
	if (n.y < 0.80 && (k == 8 || k == 6)) {                 // rock and clay seen from their side on a steep bank
		bool side = abs(n.x) > abs(n.z);
		u = side ? p.zy : p.xy;
		ux = side ? dx.zy : dx.xy;
		uy = side ? dy.zy : dy.xy;
	}
	float m = 1.0 / tile_m[k];
	float l = float(k);
	mat2 r = mat2(vec2(0.80, 0.60), vec2(-0.60, 0.80)) * (m / 6.7);
	vec3 a = textureGrad(tiles, vec3(u * m, l), ux * m, uy * m).rgb;
	vec3 b = textureGrad(tiles_soft, vec3(r * u, l), r * ux, r * uy).rgb;
	vec3 mean = textureLod(tiles_soft, vec3(0.5, 0.5, l), 8.0).rgb;
	vec3 lum = vec3(0.30, 0.59, 0.11);
	float over = dot(a, lum) / dot(mean, lum) - 1.0;
	return vec4(a * mix(vec3(1.0), b / mean, 0.7) * mix(vec3(1.0), tint, (k == 5 || k == 7 || k >= 9) ? 0.25 : 0.8), over);
}

void fragment() {
	vec2 g = (at.xz - grid.xy) / grid.z;
	vec2 uv = (g + 0.5) / vec2(size);
	vec2 n2 = texture(normal_tex, uv).rg * 2.0 - 1.0;
	vec3 n = vec3(n2.x, sqrt(max(1.0 - dot(n2, n2), 0.02)), n2.y);
	float dist = distance(eye, at);
	vec3 dx = dFdx(at);
	vec3 dy = dFdy(at);
	vec3 t = texture(tint_tex, uv).rgb * 2.0;
	// the surfaces of the four points round the pixel, the borders between them bent by noise
	vec2 q = g + (vec2(noise(at.xz * 0.45), noise(at.xz * 0.45 + 71.0)) - 0.5) * 1.5 + (vec2(noise(at.xz * 1.7), noise(at.xz * 1.7 + 19.0)) - 0.5) * 0.5;
	ivec2 i = ivec2(floor(q));
	vec2 f = q - vec2(i);
	ivec4 s = ivec4(surface_at(i), surface_at(i + ivec2(1, 0)), surface_at(i + ivec2(0, 1)), surface_at(i + ivec2(1, 1)));
	vec4 w = vec4((1.0 - f.x) * (1.0 - f.y), f.x * (1.0 - f.y), (1.0 - f.x) * f.y, f.x * f.y);
	int k = s.x;                                            // the one with the most of it, and the next
	int k2 = -1;
	float wk = 0.0;
	float w2 = 0.0;
	for (int a = 0; a < 4; a++) {
		float sum = 0.0;
		for (int b = 0; b < 4; b++) {
			sum += s[b] == s[a] ? w[b] : 0.0;
		}
		if (sum > wk) {
			if (s[a] != k) {
				k2 = k;
				w2 = wk;
			}
			k = s[a];
			wk = sum;
		} else if (s[a] != k && sum > w2) {
			k2 = s[a];
			w2 = sum;
		}
	}
	vec4 one = tile(k, at, dx, dy, n, t);
	vec3 col = one.rgb;
	if (k2 >= 0) {                                          // the lighter grains and blades of one lie over the other
		vec4 two = tile(k2, at, dx, dy, n, t);
		float x = w2 / (wk + w2) + (two.a - one.a) * 0.22 * (1.0 - smoothstep(30.0, 120.0, dist));
		col = mix(col, two.rgb, smoothstep(0.40, 0.60, x));
	}
	float forest = dot(w, vec4(equal(s, ivec4(2))));
	if (forest > 0.0) {
		vec3 crown = textureGrad(tiles, vec3(at.xz / tile_m[12], 12.0), dx.xz / tile_m[12], dy.xz / tile_m[12]).rgb;
		col = mix(col, crown, forest * (0.62 * smoothstep(28.0, 110.0, dist) + 0.38 * smoothstep(canopy_from, canopy_full, dist)));
	}
	col *= 0.90 + 0.20 * noise(at.xz * 0.021);
	col *= mix(texture(shade_tex, uv).r, 1.0, 0.7 * smoothstep(canopy_from, canopy_full, dist));
	float past = texture(road_tex, uv).r * 16.0 - 8.0;       // metres past the nearest pavement's edge
	if (past < 5.0) {
		float px = max(length(dx.xz) + length(dy.xz), 0.25);
		float ragged = past + (noise(at.xz * 0.9) - 0.5) * 1.8 + (noise(at.xz * 3.1) - 0.5) * 0.7;
		float grain = 0.72 + 0.56 * noise(at.xz * 5.3) * (1.0 - smoothstep(20.0, 60.0, dist)) + 0.28 * smoothstep(20.0, 60.0, dist);
		col = mix(col, vec3(0.557, 0.494, 0.408) * grain, clamp((2.1 - ragged) / max(px, 0.8) + 0.5, 0.0, 1.0));
		col = mix(col, vec3(0.361, 0.357, 0.353) * (0.86 + 0.28 * noise(at.xz * 0.11)), clamp(0.5 - past / px, 0.0, 1.0));
	}
	// wet at the water's edge
	col *= mix(0.62, 1.0, smoothstep(grid.w - 0.05, grid.w + 0.55, at.y + (noise(at.xz * 0.6) - 0.5) * 0.25));
	ALBEDO = col;
	NORMAL = normalize((VIEW_MATRIX * vec4(n, 0.0)).xyz);
	ROUGHNESS = 1.0;
}
