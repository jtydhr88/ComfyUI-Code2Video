// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'fisheye'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 center = vec2(u_center_x, u_center_y);
  float strength = clamp(u_strength, -1.5, 1.5);
  float radius = max(u_radius, 0.001);
  float zoom = max(u_zoom, 0.001);
  int edgeMode = int(u_edge_mode);
  vec2 d = uv - center;
  d.x *= resolution.x / resolution.y;
  float r = length(d) / radius;
  float remapped;
  if (strength >= 0.0) remapped = mix(r, sin(clamp(r, 0.0, 1.0) * 1.5707963), strength);
  else remapped = mix(r, r * r, -strength);
  vec2 newD = (r > 0.0) ? d * (remapped / r) : d;
  newD /= zoom;
  newD.x *= resolution.y / resolution.x;
  return sampleEdge(tex, center + newD, edgeMode);
}
