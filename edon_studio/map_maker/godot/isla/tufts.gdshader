shader_type spatial;
render_mode world_vertex_coords, cull_disabled, diffuse_lambert_wrap, specular_disabled;
// Grass at the feet: one grid of tufts that stays round the eye. Each finds its own piece of ground, and grows as that
// surface lets it, so no tuft is stored anywhere and the same spot always has the same grass.
#include "res://isla/ground.gdshaderinc"
uniform sampler2D surface_tex : filter_nearest, repeat_disable;
uniform sampler2D atlas : source_color, filter_nearest_mipmap, repeat_disable;
uniform sampler2D shade_tex : hint_default_white, filter_linear, repeat_disable;
uniform sampler2D road_tex : hint_default_white, filter_linear, repeat_disable;
uniform float step_m = 0.95;       // metres between tufts
uniform float n = 56.0;            // tufts along a side of the grid
uniform float chance[16];          // by surface: how many of its places have a tuft,
uniform float tall[16];            // how tall, metres,
uniform vec4 look[16];             // and its picture's place in the atlas

varying float light;
varying flat vec3 tint;

void vertex() {
	vec2 q = INSTANCE_CUSTOM.xy;
	vec3 e = CAMERA_POSITION_WORLD;
	vec2 c = floor((e.xz / step_m - q) / n + 0.5) * n + q;
	float r1 = hash(c + 0.5);
	float r2 = hash(c + 57.5);
	float r3 = hash(c + 113.5);
	vec2 w = (c + vec2(r1, r2)) * step_m;
	vec2 g = (w - grid.xy) / grid.z;
	int k = int(texelFetch(surface_tex, clamp(ivec2(floor(g + 0.5)), ivec2(0), size - 1), 0).r * 255.0 + 0.5);
	float y = ground(g);
	float d = distance(e, vec3(w.x, y, w.y));
	float reach = n * step_m * 0.5;
	float h = tall[k] * (0.7 + 0.6 * r3) * (1.0 - smoothstep(0.62 * reach, 0.96 * reach, d));
	float patch = noise(w * 0.09);
	h *= smoothstep(1.3, 2.6, textureLod(road_tex, (g + 0.5) / vec2(size), 0.0).r * 16.0 - 8.0);      // none on a road's gravel
	if (r3 > chance[k] * (0.35 + 1.1 * patch) || h < 0.03 || y < grid.w + 0.25) {
		VERTEX = vec3(w.x, y - 1.0, w.y);
	} else {
		float a = r1 * 6.283;
		vec2 p = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a))) * VERTEX.xz * h * 1.5;
		float sway = sin(TIME * 1.9 + w.x * 0.35 + w.y * 0.21) * 0.10 * h * VERTEX.y;
		vec2 at = w + p + vec2(sway, sway * 0.6);
		VERTEX = vec3(at.x, ground((w + p - grid.xy) / grid.z) - 0.03 + VERTEX.y * h, at.y);
	}
	light = mix(0.62, 1.15, 1.0 - UV.y) * mix(texture(shade_tex, (g + 0.5) / vec2(size)).r, 1.0, 0.15);
	UV = look[k].xy + UV * look[k].zw;
	tint = vec3(0.92 + 0.18 * r2, 0.95 + 0.10 * r1, 0.88 + 0.16 * r3);
	NORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	vec4 c = texture(atlas, UV);
	if (c.a < 0.5) {
		discard;
	}
	ALBEDO = c.rgb * light * tint;
	if (!FRONT_FACING) {
		NORMAL = -NORMAL;
	}
	ROUGHNESS = 1.0;
}
