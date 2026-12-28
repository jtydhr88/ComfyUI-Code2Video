// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'lensDistortion'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 center = vec2(u_center_x, u_center_y);
  float distortion = u_distortion;
  float zoom = max(u_zoom, 0.001);
  float curve = max(u_curve, 0.001);
  int edgeMode = int(u_edge_mode);
  vec2 d = uv - center;
  d.x *= resolution.x / resolution.y;
  float r = length(d);
  float scale = 1.0 + distortion * pow(r, curve);
  vec2 newD = d * scale / zoom;
  newD.x *= resolution.y / resolution.x;
  return sampleEdge(tex, center + newD, edgeMode);
}
