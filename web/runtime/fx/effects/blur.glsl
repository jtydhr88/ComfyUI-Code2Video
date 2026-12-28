// Code2Video (GPL-3.0).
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
