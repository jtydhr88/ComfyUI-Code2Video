// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'lightRays'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  vec2 center = vec2(u_center_x, u_center_y);
  float threshold = u_threshold;
  float length_ = u_length;
  float intensity = u_intensity;
  int n = int(clamp(u_samples, 4.0, 64.0));
  vec2 d = uv - center;
  vec3 rays = vec3(0.0);
  for (int i = 0; i < 64; i++) {
    if (i >= n) break;
    float t = float(i) / float(n);
    vec2 sUv = uv - d * t * length_;
    vec4 s = texture2D(tex, clamp(sUv, 0.0, 1.0));
    float lum = luminance(s.rgb);
    float bright = max(0.0, lum - threshold);
    rays += s.rgb * bright * (1.0 - t);
  }
  rays *= intensity / float(n);
  rays *= u_color.rgb * u_color.a;
  return vec4(c.rgb + rays, c.a);
}
