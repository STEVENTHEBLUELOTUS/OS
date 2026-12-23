shader_type spatial;
render_mode world_vertex_coords, cull_disabled, diffuse_lambert_wrap, specular_disabled;
// Every plant of the island: a model near the eye, its picture farther off, one fading into the other by dither (never
// blended, so nothing needs sorting). Vertex colour: r how much it sways, g how much light reaches it.

uniform sampler2D atlas : source_color, filter_nearest_mipmap, repeat_disable;
uniform float from = -100.0;       // metres from the eye: drawn between these
uniform float to = 95.0;
uniform float band = 16.0;         // fading over this much before `to` (and before `from`)
uniform float side = 0.0;          // > 0: the far picture, this many metres square
uniform vec4 cell = vec4(0.0, 0.0, 1.0, 1.0);   // its place in the atlas
uniform vec3 hero = vec3(0.0, -10000.0, 0.0);   // leaves between the eye and here open up

varying float light;
varying vec3 at;
varying flat vec2 seen;
varying flat vec3 tint;

float rnd(vec2 p) {
	return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

float dither(vec2 px) {
	return fract(52.9829189 * fract(dot(floor(px), vec2(0.06711056, 0.00583715))));
}

void vertex() {
	vec3 o = MODEL_MATRIX[3].xyz;
	float s = length(MODEL_MATRIX[1].xyz);
	float d = distance(CAMERA_POSITION_WORLD, o);
	seen = vec2(clamp((to - d) / band, 0.0, 1.0), clamp((d - from + band) / band, 0.0, 1.0));
	float r = rnd(floor(o.xz * 4.0));
	tint = vec3(0.90 + 0.22 * r, 0.93 + 0.14 * r, 0.86 + 0.20 * fract(r * 7.3));
	light = COLOR.g * 1.25;
	if (side > 0.0) {
		vec3 e = CAMERA_POSITION_WORLD - o;
		vec3 right = normalize(vec3(e.z, 0.0, -e.x) + vec3(1e-4, 0.0, 0.0));
		float high = smoothstep(0.45, 0.95, abs(e.y) / max(length(e), 0.1));
		vec3 up = normalize(mix(vec3(0.0, 1.0, 0.0), normalize(cross(e, right)), high * 0.7));
		float flip = r > 0.5 ? 1.0 : -1.0;
		VERTEX = o + (right * (UV.x - 0.5) * flip + up * (1.0 - UV.y)) * side * s;
		NORMAL = normalize(vec3(0.0, 1.0, 0.0) + 0.35 * normalize(e));
		UV = cell.xy + UV * cell.zw;
		light = 1.12;
	} else {
		float t = TIME * 1.5 + o.x * 0.11 + o.z * 0.07;
		VERTEX += vec3(sin(t), 0.0, cos(t * 0.8 + 1.0)) * COLOR.r * 0.075 + vec3(sin(t * 3.1 + VERTEX.y), 0.0, cos(t * 2.7 + VERTEX.x)) * COLOR.r * 0.020;
	}
	if (seen.x <= 0.0 || seen.y <= 0.0) {
		VERTEX = o;                    // out of range: nothing to fill
	}
	at = VERTEX;
}

void fragment() {
	vec4 c = texture(atlas, UV);
	float k = dither(FRAGCOORD.xy);
	vec3 way = hero - CAMERA_POSITION_WORLD;
	float far = max(length(way), 0.01);
	float t = clamp(dot(at - CAMERA_POSITION_WORLD, way) / (far * far), 0.0, 1.0);
	float open = t < 1.0 - 0.45 / far && far < 30.0 ? smoothstep(0.35, 1.25, distance(at, CAMERA_POSITION_WORLD + way * t)) : 1.0;
	if (c.a < 0.5 || k >= seen.x || 1.0 - k > seen.y || k >= open) {
		discard;
	}
	ALBEDO = c.rgb * light * tint;
	if (!FRONT_FACING) {
		NORMAL = -NORMAL;              // a leaf's light is its place in the crown, not which side is seen
	}
	ROUGHNESS = 1.0;
}
