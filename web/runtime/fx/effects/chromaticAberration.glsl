// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'chromaticAberration'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float intensity = u_intensity;
  bool radial = u_radial;
  vec2 center = vec2(u_center_x, u_center_y);
  vec2 fromCenter = uv - center;
  float dist = length(fromCenter * vec2(resolution.x / resolution.y, 1.0));
  float edgeMul = mix(1.0, dist * 2.0, clamp(u_edge_falloff, 0.0, 1.0));
  vec2 dir;
  if (radial) {
    dir = fromCenter;
  } else {
    float a = radians(u_angle);
    dir = vec2(cos(a), sin(a));
  }
  vec2 offset = dir * intensity * edgeMul;
  float r = texture2D(tex, clamp(uv + offset, 0.0, 1.0)).r;
  vec2 mid = uv;
  float g = texture2D(tex, mid).g;
  float b = texture2D(tex, clamp(uv - offset, 0.0, 1.0)).b;
  float a = texture2D(tex, mid).a;
  return vec4(r, g, b, a);
}
