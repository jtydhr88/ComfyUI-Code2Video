// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_bulge', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 c = vec2(u_center_x, u_center_y) * res, d = uv * res - c;
  vec2 R = vec2(u_horizontal_radius, u_vertical_radius);
  float r2 = dot(d / R, d / R);
  if (r2 >= 1.0 || abs(u_height) < 1e-6) return texture2D(tex, uv);
  float ex = 1.0 + 2.0 * u_taper;
  float f;
  if (u_height > 0.0) f = 1.0 / (1.0 + u_height * pow(1.0 - r2, ex));
  else {
    float rho = sqrt(r2), s = rho;
    for (int i = 0; i < 12; i++) {
      float g = s / (1.0 - u_height * pow(max(1.0 - s * s, 0.0), ex));
      float dg = (g - rho);
      s = clamp(s - dg * 0.8, 0.0, 1.0);
    }
    f = rho > 0.0 ? s / rho : 1.0 - u_height;
  }
  return texture2D(tex, (c + d * f) / res);
}
