// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'invert'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  if (c.a < 0.0001) return c;
  vec3 base = c.rgb / c.a;
  return vec4(mix(base, vec3(1.0) - base, u_amount) * c.a, c.a);
}
