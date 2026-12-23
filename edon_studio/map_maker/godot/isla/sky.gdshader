shader_type sky;
// The island's sky: blue overhead to haze at the horizon, trade-wind clouds that drift, the sun.
uniform vec3 top : source_color = vec3(0.20, 0.46, 0.80);
uniform vec3 haze : source_color = vec3(0.70, 0.82, 0.92);
uniform vec3 cloud : source_color = vec3(1.0, 0.99, 0.97);
uniform vec3 cloud_dark : source_color = vec3(0.70, 0.77, 0.86);
uniform float cover = 0.46;        // 0 clear .. 1 overcast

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

float puffs(vec2 p) {
	return noise(p) * 0.50 + noise(p * 2.1 + 3.7) * 0.27 + noise(p * 4.3 + 9.1) * 0.15 + noise(p * 8.9 + 1.3) * 0.08;
}

void sky() {
	float h = EYEDIR.y;
	vec3 col = mix(haze, top, pow(clamp(h, 0.0, 1.0), 0.45));
	if (h > 0.0) {
		vec2 p = EYEDIR.xz / (h + 0.16) * 1.9 + vec2(TIME * 0.006, TIME * 0.002);
		float c = puffs(p);
		float d = smoothstep(1.0 - cover, 1.0 - cover + 0.20, c);
		float up = smoothstep(0.0, 0.25, c - puffs(p + LIGHT0_DIRECTION.xz * 0.22) + 0.10);       // lit towards the sun
		col = mix(col, mix(cloud_dark, cloud, up), d * smoothstep(0.03, 0.20, h) * 0.92);
	}
	if (LIGHT0_ENABLED) {
		float s = dot(EYEDIR, LIGHT0_DIRECTION);
		col += LIGHT0_COLOR * (smoothstep(0.9994, 0.9998, s) + 0.18 * pow(max(s, 0.0), 220.0));
	}
	COLOR = col;
}
