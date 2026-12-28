// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_gradient_ramp', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = uv * res, a = vec2(u_start_x, u_start_y) * res, e = vec2(u_end_x, u_end_y) * res;
  float t = u_shape == 0 ? dot(p - a, e - a) / max(dot(e - a, e - a), 1e-4) : length(p - a) / max(length(e - a), 1e-4);
  t = clamp(t + (hash21(floor(p)) - 0.5) * u_scatter * 0.05, 0.0, 1.0);
  vec4 c = mix(premul(u_start_color), premul(u_end_color), t);
  return u_keep_alpha ? c * texture2D(tex, uv).a : c;
}
