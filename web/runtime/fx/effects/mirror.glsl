// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_mirror', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float th = radians(u_angle);
  vec2 nn = vec2(cos(th), -sin(th));
  vec2 c = vec2(u_center_x, u_center_y) * res, p = uv * res;
  float q = dot(p - c, nn);
  if (q <= 0.0) return texture2D(tex, uv);
  return texture2D(tex, (p - 2.0 * q * nn) / res);
}
