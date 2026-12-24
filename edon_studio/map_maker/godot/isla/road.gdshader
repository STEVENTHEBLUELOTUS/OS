shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_disabled;
// The island's roads: a tile a layer, asphalt laid by the world's own metres so no seam shows where roads meet, and the
// markings drawn from where on the road a point is: metres right of its middle, metres along, metres to its ends.
#include "res://isla/ground.gdshaderinc"
uniform sampler2DArray tiles : source_color, filter_nearest_mipmap, repeat_enable;
uniform sampler2D shade_tex : hint_default_white, filter_linear_mipmap, repeat_disable;
uniform vec2 tile_m[12];
uniform vec4 width;                // paved, by kind

varying vec3 at;
varying vec3 up;
varying vec4 tag;                  // layer, kind and flags, metres to the start, to the end

void vertex() {
	at = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 e = CAMERA_POSITION_WORLD - at;                                 // over the ground's coarser triangles far off:
	float d = length(e);                                                 // nearer along the eye's ray, so nothing shifts
	VERTEX += e / d * max(d - 130.0, 0.0) * 0.025;
	up = (floor(mod(vec3(UV2.x, UV2.x / 256.0, UV2.x / 65536.0), 256.0)) - 128.0) / 127.0;
	NORMAL = up;
	tag = vec4(mod(UV2.y, 8.0), mod(floor(UV2.y / 8.0), 64.0), 0.5 * mod(floor(UV2.y / 512.0), 128.0), 0.5 * floor(UV2.y / 65536.0));
}

float line(float x, float w, float px) {    // how much of a pixel px metres wide a line w wide at distance x covers
	return clamp((0.5 * w - abs(x)) / px + 0.5, 0.0, 1.0) * min(w / px, 1.0);
}

float dash(float s, float on, float every, float px) {
	float a = abs(mod(s, every) - 0.5 * every);
	return mix(clamp((0.5 * on - a) / px + 0.5, 0.0, 1.0), on / every, smoothstep(0.3 * every, every, px));
}

void fragment() {
	int layer = int(tag.x + 0.5);
	vec2 m = tile_m[layer];
	vec2 uv = layer == 0 ? at.xz / m.x : vec2(UV.y / m.y, 1.0 - UV.x / m.x);
	vec3 col = texture(tiles, vec3(uv, float(layer))).rgb;
	if (layer == 0) {
		float wide = noise(at.xz * 0.11) + 0.5 * noise(at.xz * 0.37 + 31.0);
		col *= 0.80 + 0.26 * wide;                                       // newer and older stretches
		int f = int(tag.y + 0.5);
		if ((f & 32) == 0) {                                             // a road, not a crossing
			int kind = f & 3;
			float hw = 0.5 * width[kind];
			float x = UV.x;
			float s = UV.y;
			float a = tag.z;
			float b = tag.w;
			float px = max(fwidth(x), 0.004);
			float ps = max(fwidth(s), 0.004);
			float yellow = 0.0;
			float white = line(abs(x) - hw + 0.32, 0.11, px);
			float lane;                                                   // metres from the middle of the lane one is in
			if (kind == 0) {
				float o = abs(x) - 0.80;                                  // past the median
				yellow = line(o - 0.28, 0.12, px);
				white += line(o - 3.1, 0.12, px) * dash(s, 3.0, 9.0, ps);
				lane = min(abs(o - 1.72), abs(o - 4.45));
			} else {
				bool pass = (f & 16) != 0;
				yellow = pass ? line(x, 0.12, px) * dash(s, 3.0, 9.0, ps) : line(abs(x) - 0.14, 0.11, px);
				lane = abs(abs(x) - 0.5 * (hw - 0.3));
			}
			if ((f & 8) != 0 && x > 0.15 && x < hw - 0.38) {              // where one gives way: a bar across one's lane
				white += line(b - 0.75, 0.45, ps);
			}
			if ((f & 4) != 0 && x < -0.15 && x > -hw + 0.38) {
				white += line(a - 0.75, 0.45, ps);
			}
			float track = smoothstep(0.30, 0.0, abs(lane - 0.72));         // where the wheels run
			col *= 1.0 - 0.10 * track + 0.05 * smoothstep(0.5, 0.0, lane);
			col *= mix(0.90, 1.0, smoothstep(0.0, 0.5, hw - abs(x)));      // dust and leaves at the edge
			float worn = 0.62 + 0.38 * smoothstep(0.30, 0.62, noise(at.xz * 2.3) * 0.6 + noise(at.xz * 7.0) * 0.4) - 0.25 * track;
			col = mix(col, vec3(0.80, 0.55, 0.11), clamp(yellow, 0.0, 1.0) * worn);
			col = mix(col, vec3(0.80, 0.80, 0.76), clamp(white, 0.0, 1.0) * worn);
		}
	} else {
		col *= 0.90 + 0.20 * noise(at.xz * 0.35 + at.y);
	}
	vec2 g = (at.xz - grid.xy) / grid.z;
	col *= mix(1.0, texture(shade_tex, (g + 0.5) / vec2(size)).r, layer == 0 || layer == 2 || layer == 5 ? 0.8 : 0.3);
	ALBEDO = col;
	NORMAL = normalize((VIEW_MATRIX * vec4(normalize(up), 0.0)).xyz);
	ROUGHNESS = 1.0;
}
