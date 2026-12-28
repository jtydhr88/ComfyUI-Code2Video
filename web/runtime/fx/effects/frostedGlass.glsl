// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'frostedGlass'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 dUv = uv;
  if (u_distortion > 0.0) {
    vec2 nd = vec2(fbm(uv * 30.0), fbm(uv * 30.0 + vec2(13.7, 91.3)));
    dUv += (nd - 0.5) * u_distortion * 0.05;
  }
  float radius = max(u_blur_radius, 0.0);
  if (radius < 0.5) return texture2D(tex, clamp(dUv, 0.0, 1.0));
  vec2 step = vec2(1.0 / resolution.x, 0.0) * radius;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = -8; i <= 8; i++) {
    float t = float(i) / 8.0;
    float w = exp(-2.5 * t * t);
    sum += texture2D(tex, clamp(dUv + step * t, 0.0, 1.0)) * w;
    wSum += w;
  }
  return sum / wSum;
}
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float radius = max(u_blur_radius, 0.0);
  vec4 blurred;
  if (radius < 0.5) {
    blurred = texture2D(tex, uv);
  } else {
    vec2 step = vec2(0.0, 1.0 / resolution.y) * radius;
    vec4 sum = vec4(0.0);
    float wSum = 0.0;
    for (int i = -8; i <= 8; i++) {
      float t = float(i) / 8.0;
      float w = exp(-2.5 * t * t);
      sum += texture2D(tex, clamp(uv + step * t, 0.0, 1.0)) * w;
      wSum += w;
    }
    blurred = sum / wSum;
  }
  vec3 baseRgb = blurred.a > 0.0001 ? blurred.rgb / blurred.a : blurred.rgb;
  vec3 tinted = mix(baseRgb, u_tint_color.rgb, u_tint_amount * u_tint_color.a);
  // Per-frame seed makes the frost speckle alive (the underlying blur and
  // fbm highlight stay frozen because they should scroll with the layer).
  float tFrame = floor(u_time * 60.0);
  vec2 tOff = tFrame * vec2(53.0, 71.0);
  float frost = u_frost_amount * (hash21(floor(uv * resolution) + tOff) * 0.2 - 0.1);
  tinted += vec3(frost);
  float h = fbm(uv * 8.0);
  float highlight = u_highlight_amount * smoothstep(0.55, 0.95, h);
  tinted += vec3(highlight);
  // Clamp to [0,1] before re-premultiplying. frost/highlight can push tinted
  // slightly above 1, and for semi-transparent layers tinted * blurred.a
  // would then exceed blurred.a — invalid premultiplied alpha that the 2D
  // canvas source-over composite reads as over-bright fringe artefacts.
  tinted = clamp(tinted, 0.0, 1.0);
  return vec4(tinted * blurred.a, blurred.a);
}
