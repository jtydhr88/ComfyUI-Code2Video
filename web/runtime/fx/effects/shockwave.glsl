// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'shockwave'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 center = vec2(u_center_x, u_center_y);
  float aspect = resolution.x / resolution.y;
  vec2 d = uv - center;
  d.x *= aspect;
  float r = length(d);
  float progress = u_progress;
  float strength = u_strength;
  float width = max(u_width, 0.0001);
  float softness = max(u_softness, 0.0001);
  bool invert = u_invert;
  float dist = r - progress;
  float band = exp(-pow(dist / width, 2.0));
  float bandPos = clamp(dist / width, -1.0, 1.0);
  float profile = sin(bandPos * 3.1415926);
  vec2 dir = (r > 0.0) ? (d / r) : vec2(0.0);
  dir.x /= aspect;
  float push = profile * band * strength * (invert ? -1.0 : 1.0);
  vec2 offset = dir * push;
  return texture2D(tex, clamp(uv + offset, 0.0, 1.0));
}
