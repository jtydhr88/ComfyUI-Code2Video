// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_find_edges', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 d = 1.0 / res;
  vec3 tl = texture2D(tex, uv + d * vec2(-1, 1)).rgb, tc = texture2D(tex, uv + d * vec2(0, 1)).rgb, tr = texture2D(tex, uv + d * vec2(1, 1)).rgb;
  vec3 ml = texture2D(tex, uv + d * vec2(-1, 0)).rgb, mr = texture2D(tex, uv + d * vec2(1, 0)).rgb;
  vec3 bl = texture2D(tex, uv + d * vec2(-1, -1)).rgb, bc = texture2D(tex, uv + d * vec2(0, -1)).rgb, br = texture2D(tex, uv + d * vec2(1, -1)).rgb;
  vec3 gx = (tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl), gy = (tl + 2.0 * tc + tr) - (bl + 2.0 * bc + br);
  vec3 g = clamp(sqrt(gx * gx + gy * gy) / 4.0, 0.0, 1.0);
  vec4 o = texture2D(tex, uv);
  vec3 e = u_invert ? g : 1.0 - g;
  return vec4(mix(e * o.a, o.rgb, u_blend), o.a);
}
