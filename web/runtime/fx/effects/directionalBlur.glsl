// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'motionBlur'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  if (amount < 0.5) return texture2D(tex, uv);
  float angle = radians(u_angle);
  // Auto-derived sample count from blur length — denser sampling for longer trails.
  int n = int(clamp(amount * 0.3 + 8.0, 8.0, 32.0));
  float bias = clamp(u_center_bias, 0.0, 1.0);
  int edgeMode = int(u_edge_mode);
  vec2 dir = vec2(cos(angle), sin(angle)) * amount / resolution;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = 0; i < 64; i++) {
    if (i >= n) break;
    float t = (float(i) + 0.5) / float(n) * 2.0 - 1.0;
    float w = mix(1.0, max(0.0, 1.0 - abs(t)), bias);
    sum += sampleEdge(tex, uv + dir * t, edgeMode) * w;
    wSum += w;
  }
  return sum / max(wSum, 0.0001);
}
