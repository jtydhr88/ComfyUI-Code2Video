// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_twirl', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 c = vec2(u_center_x, u_center_y) * res, p = uv * res - c;
  float R = u_radius * min(res.x, res.y), r = length(p);
  if (r >= R) return texture2D(tex, uv);
  float k = 1.0 - r / R;
  float a = radians(u_angle) * k * k;
  return texture2D(tex, (c + rotate2d(-a) * p) / res);
}
