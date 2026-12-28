// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'duotone'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  if (c.a < 0.0001) return c;
  vec3 base = c.rgb / c.a;
  float lum = luminance(base);
  lum = (lum - 0.5) * (1.0 + u_contrast) + 0.5 + u_brightness;
  float biased = pow(clamp(lum, 0.0, 1.0), exp(-u_midtone_bias * 2.0));
  vec3 duo = mix(u_shadow_color.rgb, u_highlight_color.rgb, biased);
  vec3 result = mix(base, duo, clamp(u_mix, 0.0, 1.0));
  return vec4(result * c.a, c.a);
}
