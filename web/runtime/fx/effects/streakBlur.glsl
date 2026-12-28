// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'streakBlur'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  if (amount < 0.5) return texture2D(tex, uv);
  float angle = radians(u_angle);
  int n = int(clamp(u_samples, 2.0, 64.0));
  float bias = max(u_highlight_bias, 0.0);
  float falloff = max(u_falloff, 0.0);
  int edgeMode = int(u_edge_mode);
  vec2 dir = vec2(cos(angle), sin(angle)) * amount / resolution;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = 0; i < 64; i++) {
    if (i >= n) break;
    float t = (float(i) + 0.5) / float(n) * 2.0 - 1.0;
    vec4 c = sampleEdge(tex, uv + dir * t, edgeMode);
    float lum = luminance(c.rgb);
    float w = pow(max(0.0, 1.0 - abs(t)), falloff) * (1.0 + bias * lum * lum);
    sum += c * w;
    wSum += w;
  }
  return sum / max(wSum, 0.0001);
}
