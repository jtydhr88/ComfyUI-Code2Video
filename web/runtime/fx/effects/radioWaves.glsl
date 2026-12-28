// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_radio_waves', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
float dShape(vec2 d) {
  if (u_shape == 1) return max(abs(d.x), abs(d.y));
  if (u_shape == 2) {
    float n = float(u_sides), a = atan(d.x, d.y), s = 6.2831853 / n;
    return length(d) * cos(s * floor(a / s + 0.5) - a) / cos(3.14159265 / n);
  }
  return length(d);
}
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 d = uv * res - vec2(u_producer_x, u_producer_y) * res;
  float r = dShape(d), period = 1.0 / u_frequency, a = 0.0;
  float newest = floor(u_time / period);
  for (int i = 0; i < 64; i++) {
    float born = (newest - float(i)) * period;
    float age = u_time - born;
    if (born < 0.0 || age > u_lifespan) continue;
    float k = age / u_lifespan;
    float w = mix(u_start_width, u_end_width, k);
    float f = min(1.0, age / max(u_fade_in, 1e-4)) * min(1.0, (u_lifespan - age) / max(u_fade_out, 1e-4));
    a = max(a, f * (1.0 - smoothstep(w * 0.5 - 0.75, w * 0.5 + 0.75, abs(r - age * u_expansion))));
  }
  vec4 o = texture2D(tex, uv), g = premul(u_color) * a;
  return g + o * (1.0 - g.a);
}
