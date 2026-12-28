// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_lens_flare', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 asp = vec2(res.x / res.y, 1.0);
  vec2 lp = vec2(u_position_x, u_position_y), q = (uv - lp) * asp;
  float b = u_brightness / 100.0;
  float core = exp(-dot(q, q) * 400.0) * 2.0 + exp(-length(q) * 12.0) * 0.6;
  float ring = exp(-pow((length(q) - 0.18) * 30.0, 2.0)) * 0.15;
  float streak = exp(-abs(q.y) * 220.0) * exp(-abs(q.x) * 3.0) * u_streak;
  vec3 col = u_tint.rgb * (core + ring + streak);
  vec2 axis = vec2(0.5) - lp;
  for (int i = 1; i <= 8; i++) {
    if (i > u_ghosts) break;
    float fi = float(i);
    vec2 g = (uv - (lp + axis * (fi * 0.45))) * asp;
    float s = 0.02 + 0.015 * mod(fi * 3.0, 4.0);
    col += mix(vec3(0.4, 0.6, 1.0), u_tint.rgb, fract(fi * 0.37)) * smoothstep(s, s * 0.6, length(g)) * 0.12;
  }
  vec4 o = texture2D(tex, uv);
  vec3 add = col * b;
  return vec4(o.rgb + add * (1.0 - o.rgb), max(o.a, clamp(max(max(add.r, add.g), add.b), 0.0, 1.0)));
}
