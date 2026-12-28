// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'liquidRipple'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 center = vec2(u_center_x, u_center_y);
  float aspect = resolution.x / resolution.y;
  vec2 d = uv - center;
  d.x *= aspect;
  float r = length(d);
  float radius = max(u_radius, 0.0001);
  if (r > radius) return texture2D(tex, uv);
  float wave = sin(r * u_frequency * 6.2832 - u_phase) * exp(-r * u_decay);
  float falloff = 1.0 - smoothstep(0.0, radius, r);
  vec2 dir = (r > 0.0) ? (d / r) : vec2(0.0);
  dir.x /= aspect;
  vec2 offset = dir * wave * u_amplitude * falloff;
  return texture2D(tex, clamp(uv + offset, 0.0, 1.0));
}
