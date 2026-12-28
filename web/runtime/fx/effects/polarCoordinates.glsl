// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_polar', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 q = vec2(uv.x, 1.0 - uv.y), s;
  if (u_conversion == 1) {
    float a = 6.2831853 * q.x, rho = q.y;
    s = vec2(0.5 + rho * sin(a) * 0.5, 0.5 - rho * cos(a) * 0.5);
  } else {
    vec2 nn = q * 2.0 - 1.0;
    float a = atan(nn.x, -nn.y) / 6.2831853;
    if (a < 0.0) a += 1.0;
    s = vec2(a, length(nn));
  }
  s = mix(q, s, u_interpolation);
  return sampleEdge(tex, vec2(s.x, 1.0 - s.y), 1);
}
