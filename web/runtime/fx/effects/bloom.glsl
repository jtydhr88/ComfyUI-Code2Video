// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'bloom'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
// @pass
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float lum = luminance(c.rgb);
  float t = u_threshold;
  float k = max(u_knee, 0.0001);
  float soft = smoothstep(t - k, t + k, lum);
  float bright = max(0.0, lum - t);
  float mul = soft * bright / max(lum, 0.0001);
  return vec4(c.rgb * mul, c.a * soft);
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
  vec4 bloom = texture2D(tex, uv) * u_intensity;
  int blendMode = int(u_blend_mode);
  vec3 result;
  if (blendMode == 1) result = orig.rgb + bloom.rgb - orig.rgb * bloom.rgb;
  else result = orig.rgb + bloom.rgb;
  return vec4(result, orig.a);
}
