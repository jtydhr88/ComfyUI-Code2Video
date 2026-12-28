// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'zoomBlur'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 center = vec2(u_center_x, u_center_y);
  float amount = u_amount;
  int mode = int(u_mode);
  // Auto-derived sample count from zoom amount — wider stretches need more taps.
  int n = int(clamp(amount * 50.0 + 12.0, 12.0, 48.0));
  float falloff = max(u_falloff, 0.0);
  vec2 d = uv - center;
  float scale = (mode == 1) ? amount : -amount;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = 0; i < 64; i++) {
    if (i >= n) break;
    float t = float(i) / max(float(n - 1), 1.0);
    float w = pow(1.0 - t, falloff);
    vec2 sUv = center + d * (1.0 + scale * t);
    sum += texture2D(tex, clamp(sUv, 0.0, 1.0)) * w;
    wSum += w;
  }
  return sum / max(wSum, 0.0001);
}
