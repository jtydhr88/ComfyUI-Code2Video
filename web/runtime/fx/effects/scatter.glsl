// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_scatter', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = floor(uv * res);
  float s = float(u_seed) + (u_randomize_every_frame ? u_frame * 13.0 : 0.0);
  vec2 r = (hash22(p + c2vSeed(s)) * 2.0 - 1.0) * u_amount;
  if (u_grain == 1) r.y = 0.0; else if (u_grain == 2) r.x = 0.0;
  return texture2D(tex, clamp(uv + r / res, 0.5 / res, 1.0 - 0.5 / res));
}
