// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_unsharp_mask', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float r = max(u_radius * 2.0, 0.0);
  if (r < 0.5) return texture2D(tex, uv);
  vec2 d = vec2(1.0, 0.0) / res;
  vec4 s = vec4(0.0); float ws = 0.0;
  for (int i = -24; i <= 24; i++) {
    float x = float(i) / 24.0 * r * 1.5;
    float w = exp(-0.5 * x * x / (r * r * 0.25));
    s += texture2D(tex, uv + d * x) * w; ws += w;
  }
  return s / ws;
}
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float r = max(u_radius * 2.0, 0.0);
  if (r < 0.5) return texture2D(tex, uv);
  vec2 d = vec2(0.0, 1.0) / res;
  vec4 s = vec4(0.0); float ws = 0.0;
  for (int i = -24; i <= 24; i++) {
    float x = float(i) / 24.0 * r * 1.5;
    float w = exp(-0.5 * x * x / (r * r * 0.25));
    s += texture2D(tex, uv + d * x) * w; ws += w;
  }
  return s / ws;
}
// @pass original
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 o = texture2D(u_originalTexture, uv), b = texture2D(tex, uv);
  vec4 d = o - b;
  vec4 keep = step(vec4(u_threshold / 255.0), abs(d));
  vec4 r = o + d * keep * u_amount / 100.0;
  return vec4(clamp(r.rgb, 0.0, r.a), o.a);
}
