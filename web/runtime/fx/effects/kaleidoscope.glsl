// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_kaleidoscope', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 c = vec2(u_center_x, u_center_y) * res, d = uv * res - c;
  d.y = -d.y;
  float n = float(u_segments), S = 6.2831853 / n, rot = radians(u_rotation);
  float base = rot - S / 2.0 - 1.5707963;
  float a0 = atan(d.y, d.x) + 1.5707963 + S / 2.0;
  float a = a0 - 6.2831853 * floor(a0 / 6.2831853);
  float r = length(d);
  float i = min(n - 1.0, floor(a / S)), f = a - i * S;
  if (u_mirroring && mod(i, 2.0) > 0.5) f = S - f;
  float k = floor(r / u_size); r -= k * u_size; if (mod(k, 2.0) > 0.5) r = u_size - r;
  vec2 p = vec2(r * cos(f + base), r * sin(f + base));
  p.y = -p.y;
  return sampleEdge(tex, (c + p) / res, 2);
}
