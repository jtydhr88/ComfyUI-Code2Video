// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_four_color_gradient', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = uv * res;
  float k = 2.0 * 100.0 / u_blend;
  vec2 q1 = vec2(u_point1_x, u_point1_y) * res, q2 = vec2(u_point2_x, u_point2_y) * res, q3 = vec2(u_point3_x, u_point3_y) * res, q4 = vec2(u_point4_x, u_point4_y) * res;
  float w1 = pow(1.0 / max(distance(p, q1), 1.0), k), w2 = pow(1.0 / max(distance(p, q2), 1.0), k);
  float w3 = pow(1.0 / max(distance(p, q3), 1.0), k), w4 = pow(1.0 / max(distance(p, q4), 1.0), k);
  vec4 c = (premul(u_color1) * w1 + premul(u_color2) * w2 + premul(u_color3) * w3 + premul(u_color4) * w4) / (w1 + w2 + w3 + w4);
  c.rgb += (hash21(floor(p)) - 0.5) * u_jitter * 0.04;
  return u_keep_alpha ? c * texture2D(tex, uv).a : c;
}
