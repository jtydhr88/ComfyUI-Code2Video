// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'colorCorrection'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  if (c.a < 0.0001) return c;
  vec3 col = c.rgb / c.a;
  col *= pow(2.0, u_exposure);
  col = (col - 0.5) * (1.0 + u_contrast) + 0.5;
  col.r += u_temperature * 0.1;
  col.b -= u_temperature * 0.1;
  col.g -= u_tint * 0.1;
  float lum = luminance(col);
  col = mix(vec3(lum), col, 1.0 + u_saturation);
  col = pow(max(col, 0.0), vec3(1.0 / max(u_gamma, 0.0001)));
  return vec4(col * c.a, c.a);
}
