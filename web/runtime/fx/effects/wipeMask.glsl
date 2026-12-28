// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'wipeMask'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float progress = u_progress;
  float angle = radians(u_angle);
  float softness = max(u_softness, 0.0001);
  float edgeWidth = max(u_edge_width, 0.0);
  vec4 edgeColor = u_edge_color;
  bool invert = u_invert;
  vec2 dir = vec2(cos(angle), sin(angle));
  float along = dot(uv - 0.5, dir) + 0.5;
  float threshold = invert ? (1.0 - progress) : progress;
  float diff = invert ? (along - threshold) : (threshold - along);
  float mask = smoothstep(-softness * 0.5, softness * 0.5, diff);
  float edge = 0.0;
  if (edgeWidth > 0.0) {
    edge = exp(-pow(diff / edgeWidth, 2.0)) * edgeColor.a;
  }
  // Premultiply edge by c.a so the glow only paints where content exists —
  // otherwise transparent regions of the layer pick up white edge pixels
  // with alpha=0, which compositors render as visible white blobs.
  vec3 result = mix(c.rgb, edgeColor.rgb * c.a, edge);
  return vec4(result * mask, c.a * mask);
}
