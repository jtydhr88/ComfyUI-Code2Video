// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_cell_pattern', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
float okNoise(vec2 p, int kind) {
  if (kind == 0) return hash21(floor(p));
  vec2 i = floor(p), f = fract(p);
  vec2 u = kind == 1 ? f : (kind == 2 ? f * f * (3.0 - 2.0 * f) : f * f * f * (f * (f * 6.0 - 15.0) + 10.0));
  float a = hash21(i), b2 = hash21(i + vec2(1.0, 0.0)), c2 = hash21(i + vec2(0.0, 1.0)), d = hash21(i + vec2(1.0, 1.0));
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
  vec2 p = vec2(uv.x * res.x, (1.0 - uv.y) * res.y) / u_size;
  float ev = 6.2831853 * (u_evolution + u_speed * u_time);
  vec2 g = floor(p);
  float d1 = 1e9, d2 = 1e9; vec2 id = vec2(0.0);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec2 c = g + vec2(float(x), float(y));
    vec2 h = hash22(c + c2vSeed(float(u_seed)));
    vec2 pt = c + 0.5 + (h - 0.5) * u_disperse + 0.25 * u_disperse * vec2(cos(ev + h.x * 6.28), sin(ev + h.y * 6.28));
    float d = length(p - pt);
    if (d < d1) { d2 = d1; d1 = d; id = c; } else if (d < d2) d2 = d;
  }
  float v;
  if (u_pattern == 0) v = 1.0 - clamp(d1, 0.0, 1.0);
  else if (u_pattern == 1) v = clamp((d2 - d1) * 2.0, 0.0, 1.0);
  else if (u_pattern == 2) v = hash21(id + c2vSeed(float(u_seed) + 0.5));
  else v = 1.0 - clamp((d2 - d1) * 4.0, 0.0, 1.0);
  return tone(v, texture2D(tex, uv));
}
