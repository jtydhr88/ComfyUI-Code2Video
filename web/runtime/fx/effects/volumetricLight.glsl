// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'volumetricLight'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  vec2 center = vec2(u_center_x, u_center_y);
  float density = u_density;
  float decay = clamp(u_decay, 0.0, 1.0);
  float weight = u_weight;
  float intensity = u_intensity;
  int n = int(clamp(u_samples, 4.0, 100.0));
  vec2 deltaUv = (uv - center) * (density / float(n));
  vec3 rays = vec3(0.0);
  vec2 sampleUv = uv;
  float illum = 1.0;
  for (int i = 0; i < 100; i++) {
    if (i >= n) break;
    sampleUv -= deltaUv;
    vec3 s = texture2D(tex, clamp(sampleUv, 0.0, 1.0)).rgb;
    float lum = luminance(s);
    rays += s * lum * illum * weight;
    illum *= decay;
  }
  return vec4(c.rgb + rays * intensity / float(n), c.a);
}
