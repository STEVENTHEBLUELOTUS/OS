// The island's height grid for every shader that needs the ground (terrain, water, grass).
uniform highp sampler2D height_tex : filter_nearest, repeat_disable;
uniform vec4 grid;                 // x0, z0, cell, sea level
uniform ivec2 size;

float point(ivec2 p) {
	return texelFetch(height_tex, clamp(p, ivec2(0), size - 1), 0).r;
}

float ground(vec2 g) {             // g in cells: on the triangles the physics uses
	ivec2 i = ivec2(floor(g));
	vec2 f = g - vec2(i);
	float b = point(i + ivec2(1, 0));
	float c = point(i + ivec2(0, 1));
	if (f.x + f.y <= 1.0) {
		float a = point(i);
		return a + f.x * (b - a) + f.y * (c - a);
	}
	float d = point(i + ivec2(1, 1));
	return d + (1.0 - f.x) * (c - d) + (1.0 - f.y) * (b - d);
}

float hash(vec2 p) {
	p = fract(p * vec2(0.1031, 0.1030));
	p += dot(p, p.yx + 33.33);
	return fract((p.x + p.y) * p.x);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

float dither(vec2 px) {            // interleaved gradient noise: a fade without blending
	return fract(52.9829189 * fract(dot(floor(px), vec2(0.06711056, 0.00583715))));
}
