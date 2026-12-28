// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_channel_blur', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  if (u_dimensions == 2) return texture2D(tex, uv);
  vec3 r = vec3(u_red, u_green, u_blue) * 0.5; vec4 s = vec4(0.0); vec4 ws = vec4(0.0);
  for (int i = -24; i <= 24; i++) {
    float t = float(i) / 24.0 * 3.0;
    vec4 c = texture2D(tex, uv + vec2(t * max(max(r.r, r.g), r.b) / res.x, 0.0));
    vec3 x = t * max(max(r.r, r.g), r.b) / max(r, vec3(1e-3));
    vec3 w = exp(-0.5 * x * x);
    s += vec4(c.rgb * w, c.a * max(max(w.r, w.g), w.b)); ws += vec4(w, max(max(w.r, w.g), w.b));
  }
  return s / max(ws, vec4(1e-4));
}
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  if (u_dimensions == 1) return texture2D(tex, uv);
  vec3 r = vec3(u_red, u_green, u_blue) * 0.5; vec4 s = vec4(0.0); vec4 ws = vec4(0.0);
  for (int i = -24; i <= 24; i++) {
    float t = float(i) / 24.0 * 3.0;
    vec4 c = texture2D(tex, uv + vec2(0.0, t * max(max(r.r, r.g), r.b) / res.y));
    vec3 x = t * max(max(r.r, r.g), r.b) / max(r, vec3(1e-3));
    vec3 w = exp(-0.5 * x * x);
    s += vec4(c.rgb * w, c.a * max(max(w.r, w.g), w.b)); ws += vec4(w, max(max(w.r, w.g), w.b));
  }
  return s / max(ws, vec4(1e-4));
}
