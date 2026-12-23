shader_type spatial;
render_mode cull_disabled, depth_draw_opaque, specular_schlick_ggx;
// The sea, the lakes and the rivers. Depth comes from the ground's height grid; the way to the waterline is the depth over
// the bed's slope, so foam is as wide on a flat as on a steep beach. Waves only where the open sea reaches (waves_tex).

#include "res://isla/ground.gdshaderinc"
uniform sampler2D normal_tex : filter_linear_mipmap, repeat_disable;
uniform sampler2D waves_tex : hint_default_white, filter_linear, repeat_disable;
uniform float river = 0.0;
uniform float calm = 0.0;          // 1: a lake: still, greener, no surf

varying vec3 at;

void vertex() {
	at = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	NORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	vec2 g = (at.xz - grid.xy) / grid.z;
	bool on = g.x >= 0.0 && g.y >= 0.0 && g.x <= float(size.x - 1) && g.y <= float(size.y - 1);
	float depth = at.y - (on ? ground(g) : -30.0);
	vec2 uv = (g + 0.5) / vec2(size);
	vec2 n2 = texture(normal_tex, uv).rg * 2.0 - 1.0;
	float shore = on ? depth / clamp(length(n2) / sqrt(max(1.0 - dot(n2, n2), 0.02)), 0.05, 1.0) : 1000.0;    // metres
	float near = 1.0 - smoothstep(60.0, 420.0, length(VERTEX));
	float t = TIME;
	vec3 col;
	vec2 slope;
	float foam;
	float a;
	float edge;
	if (river > 0.5) {
		vec2 u = vec2(UV.x * 2.0, UV.y * 0.5 - t * 0.9);
		float w = noise(u * vec2(1.6, 1.0)) * 0.6 + noise(u * vec2(3.7, 2.3) + 9.0) * 0.4;
		col = mix(vec3(0.24, 0.33, 0.22), vec3(0.11, 0.25, 0.21), smoothstep(0.1, 1.2, depth)) * (0.86 + 0.28 * w);
		foam = smoothstep(0.70, 0.86, w) * 0.32 * near + (1.0 - smoothstep(0.05, 0.45, shore)) * 0.28;
		slope = vec2(w - 0.5) * 0.5 * near;
		a = smoothstep(0.0, 0.5, depth) * 0.35 + 0.55;
		edge = smoothstep(-0.05, 0.12, shore);
	} else {
		float w1 = noise(at.xz * 0.23 + vec2(t * 0.35, t * 0.18));
		float w2 = noise(at.xz * 0.61 - vec2(t * 0.42, -t * 0.31));
		float w3 = noise(at.xz * 0.045 + vec2(-t * 0.05, t * 0.07));
		float open = on ? texture(waves_tex, uv).r * (1.0 - calm) : 1.0;
		slope = ((vec2(w1, w2) - 0.5) * 0.42 * near + (vec2(w3, 1.0 - w3) - 0.5) * 0.10) * (0.4 + 0.6 * open);
		col = mix(vec3(0.20, 0.66, 0.62), vec3(0.05, 0.42, 0.56), smoothstep(0.3, 3.2, depth));
		col = mix(col, vec3(0.02, 0.22, 0.42), smoothstep(3.0, 13.0, depth));
		col *= 0.90 + 0.16 * w3 + 0.10 * (w1 - 0.5) * near;
		vec3 still = mix(vec3(0.19, 0.36, 0.27), vec3(0.06, 0.24, 0.25), smoothstep(0.1, 2.8, depth)) * (0.92 + 0.16 * w3);
		col = mix(still, col, mix(0.0, 1.0, max(open, smoothstep(6.0, 14.0, depth) * (1.0 - calm))));
		// waves that run up the beach, a line of foam on each, and the wash at the edge
		float run = shore * 0.13 + t * 0.42 + 1.7 * noise(at.xz * 0.05);
		float line = smoothstep(0.80, 1.0, sin(run * 3.14159)) * (1.0 - smoothstep(6.0, 24.0, shore)) * (1.0 - smoothstep(1.2, 2.6, depth));
		float wash = 1.0 - smoothstep(0.15, 0.9 + 1.1 * w1 + 0.5 * sin(t * 0.8 + 6.0 * w3), shore);
		foam = (line * (0.35 + 0.65 * w2) * 0.8 + wash * (0.55 + 0.45 * w2)) * open;
		a = mix(0.42, 0.97, smoothstep(0.05, mix(1.6, 3.0, open), depth));
		edge = smoothstep(0.0, 0.45, shore + (w2 - 0.5) * 0.3);
	}
	foam = clamp(foam, 0.0, 1.0);
	ALBEDO = mix(col, vec3(0.93, 0.97, 0.97), foam);
	ALPHA = clamp(max(a, foam * 0.9), 0.0, 1.0) * edge;
	NORMAL = normalize((VIEW_MATRIX * vec4(normalize(vec3(slope.x, 1.0, slope.y)), 0.0)).xyz);
	ROUGHNESS = mix(river > 0.5 ? 0.42 : 0.24, 0.8, foam);
	SPECULAR = 0.32;
}
