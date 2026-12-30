// The light of a city (island_casas.py suelo()): the sun stands still, so a place is in the shade when it lies under the height
// its shadow has there. daylight() is all the light there is on a face, as the renderer itself would mix it (it adds light in
// linear values; checked to 1% on five faces): sky, sun, and what sunlit walls throw back into a street. The materials that
// use it are unshaded: no light pass for them.
uniform sampler2D plan : filter_linear_mipmap, repeat_disable;          // b: the open sky over the ground
uniform sampler2D shadow : filter_linear, repeat_disable;               // r: the shadow's height over the plate, metres (-1: none), g: the open sky 3 m up
uniform vec4 frame;                // world x, z of the plan's corner and its size
uniform vec4 frame_s;              // the shadow's
uniform float floor_y;             // the city's level
const vec3 SUN = vec3(-0.412, 0.743, 0.527);
const vec3 SKY = vec3(0.244, 0.334, 0.464);          // isla.gd's ambient light and sun, linear
const vec3 RAY = vec3(1.25, 1.109, 0.893);
const vec3 BACK = vec3(0.40, 0.325, 0.235);          // off the walls and the ground across the street

vec3 daylight(vec3 p, vec3 n) {
	vec2 q = p.xz + n.xz * 0.45;                    // before the wall, where the picture knows the street
	float y = p.y - floor_y;
	vec2 s = texture(shadow, (q - frame_s.xy) / frame_s.zw).rg;
	float low = texture(plan, (q - frame.xy) / frame.zw).b;
	float open_ = clamp(mix(low, s.g, y / 3.0), 0.0, 1.0);
	open_ = mix(open_, min(open_ * 1.7, 1.0), 1.0 - abs(n.y));            // a wall's own half of the sky is not lost to it
	float sun = smoothstep(-0.25, 0.25, y + 0.12 - s.r);
	vec3 lit = SKY * (0.40 + 0.60 * open_) + BACK * (1.0 - open_) + RAY * max(dot(n, SUN), 0.0) * sun;
	return pow(lit, vec3(0.4545));
}
