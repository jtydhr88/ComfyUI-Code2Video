// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'edgeGlow'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 step = vec2(max(u_sample_distance, 1.0)) / resolution;
  vec3 tl = texture2D(tex, uv + vec2(-step.x, -step.y)).rgb;
  vec3 tc = texture2D(tex, uv + vec2(0.0, -step.y)).rgb;
  vec3 tr = texture2D(tex, uv + vec2(step.x, -step.y)).rgb;
  vec3 ml = texture2D(tex, uv + vec2(-step.x, 0.0)).rgb;
  vec3 mr = texture2D(tex, uv + vec2(step.x, 0.0)).rgb;
  vec3 bl = texture2D(tex, uv + vec2(-step.x, step.y)).rgb;
  vec3 bc = texture2D(tex, uv + vec2(0.0, step.y)).rgb;
  vec3 br = texture2D(tex, uv + vec2(step.x, step.y)).rgb;
  vec3 sx = -tl - 2.0 * ml - bl + tr + 2.0 * mr + br;
  vec3 sy = -tl - 2.0 * tc - tr + bl + 2.0 * bc + br;
  float edge = length(vec2(luminance(sx), luminance(sy)));
  float mask = smoothstep(u_threshold, u_threshold + 0.15, edge);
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
  vec4 glow = texture2D(tex, uv) * u_strength;
  int blendMode = int(u_blend_mode);
  vec3 result;
  if (blendMode == 0) result = orig.rgb + glow.rgb;
  else if (blendMode == 1) result = orig.rgb + glow.rgb - orig.rgb * glow.rgb;
  else result = mix(orig.rgb, glow.rgb / max(glow.a, 0.001), clamp(glow.a, 0.0, 1.0));
  return vec4(result, max(orig.a, glow.a));
}
