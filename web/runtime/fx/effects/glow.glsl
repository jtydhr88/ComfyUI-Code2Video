// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'glow'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; without a colour the layer's own colours glow.
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  int source = int(u_source);
  float threshold = u_threshold;
  if (u_color == vec4(0.0)) return c * smoothstep(threshold, threshold + 0.1, max(c.r, max(c.g, c.b)));
  float mask;
  if (source == 0) {
    mask = c.a;
  } else {
    float lum = luminance(c.rgb);
    mask = smoothstep(threshold, threshold + 0.1, lum);
  }
  return vec4(u_color.rgb * u_color.a * mask, mask * u_color.a);
}
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float radius = max(u_radius, 0.0);
  if (radius < 0.5) return texture2D(tex, uv);
  vec2 step = vec2(1.0 / resolution.x, 0.0) * radius;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = -8; i <= 8; i++) {
    float t = float(i) / 8.0;
    float w = exp(-2.5 * t * t);
    sum += texture2D(tex, clamp(uv + step * t, 0.0, 1.0)) * w;
    wSum += w;
  }
  return sum / wSum;
}
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float radius = max(u_radius, 0.0);
  if (radius < 0.5) return texture2D(tex, uv);
  vec2 step = vec2(0.0, 1.0 / resolution.y) * radius;
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = -8; i <= 8; i++) {
    float t = float(i) / 8.0;
    float w = exp(-2.5 * t * t);
    sum += texture2D(tex, clamp(uv + step * t, 0.0, 1.0)) * w;
    wSum += w;
  }
  return sum / wSum;
}
// @pass original
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 orig = texture2D(u_originalTexture, uv);
  vec4 glow = texture2D(tex, uv) * u_intensity;
  int blendMode = int(u_blend_mode);
  vec3 result;
  if (blendMode == 0) result = orig.rgb + glow.rgb;
  else if (blendMode == 1) result = orig.rgb + glow.rgb - orig.rgb * glow.rgb;
  else result = mix(orig.rgb, glow.rgb / max(glow.a, 0.001), clamp(glow.a, 0.0, 1.0));
  return vec4(result, max(orig.a, glow.a));
}
