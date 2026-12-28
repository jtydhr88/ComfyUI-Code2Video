// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_fractal_noise', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
float okNoise(vec2 p, int kind) {
  if (kind == 0) return hash21(floor(p));
  vec2 i = floor(p), f = fract(p);
  vec2 u = kind == 1 ? f : (kind == 2 ? f * f * (3.0 - 2.0 * f) : f * f * f * (f * (f * 6.0 - 15.0) + 10.0));
  float a = hash21(i), b2 = hash21(floor(i + vec2(1.5, 0.5))), c2 = hash21(floor(i + vec2(0.5, 1.5))), d = hash21(floor(i + 1.5));
  return mix(mix(a, b2, u.x), mix(c2, d, u.x), u.y);
}
float okNoise3(vec3 p, int kind) {
  float z = floor(p.z), f = fract(p.z);
  return mix(okNoise(p.xy + z * 17.13, kind), okNoise(p.xy + (z + 1.0) * 17.13, kind), f * f * (3.0 - 2.0 * f));
}
vec4 tone(float v, vec4 orig) {
  if (u_invert) v = 1.0 - v;
  v = (v - 0.5) * u_contrast / 100.0 + 0.5 + u_brightness / 100.0;
  if (u_overflow == 0) v = clamp(v, 0.0, 1.0);
  else if (u_overflow == 1) v = 1.0 / (1.0 + exp(-4.0 * (v - 0.5)));
  else v = fract(v);
  vec4 o = vec4(vec3(v), 1.0);
  return u_keep_alpha ? o * orig.a : o;
}
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = vec2(uv.x * res.x, (1.0 - uv.y) * res.y) - vec2(u_offset_x, u_offset_y);
  p = rotate2d(-radians(u_rotation)) * p / (res.y * u_scale / 100.0 * 100.0 / 1080.0);
  float ev = u_evolution + u_speed * u_time;
  float sum = 0.0, norm = 0.0, amp = 1.0;
  for (int i = 0; i < 20; i++) {
    float fi = float(i);
    if (fi >= u_complexity) break;
    float w = amp * min(1.0, u_complexity - fi);
    float v = okNoise3(vec3(p + fi * 7.31, ev * 2.0), u_noise_type);
    if (u_fractal_type == 1) v = abs(v * 2.0 - 1.0);
    else if (u_fractal_type == 2) { v = v * 2.0 - 1.0; v = sqrt(v * v + 0.01) - 0.1; }
    sum += v * w; norm += w;
    amp *= u_sub_influence / 100.0;
    p = rotate2d(0.5) * p * (100.0 / u_sub_scaling);
  }
  return tone(sum / max(norm, 1e-4), texture2D(tex, uv));
}
