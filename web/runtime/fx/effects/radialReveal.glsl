// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'radialReveal'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  vec2 center = vec2(u_center_x, u_center_y);
  vec2 d = uv - center;
  d.x *= resolution.x / resolution.y;
  float dist = length(d);
  float maxX = max(center.x, 1.0 - center.x) * resolution.x / resolution.y;
  float maxY = max(center.y, 1.0 - center.y);
  float maxDist = length(vec2(maxX, maxY));
  float radius = u_progress * maxDist * 1.05;
  bool invert = u_invert;
  float diff = invert ? (dist - radius) : (radius - dist);
  float mask = smoothstep(-u_softness, u_softness, diff);
  float edge = exp(-pow((dist - radius) / max(u_softness * 1.5, 0.0001), 2.0));
  // Gate the additive glow by c.a so transparent regions don't pick up white
  // edge contributions with alpha=0 (invalid premultiplied → visible blobs).
  vec3 result = c.rgb + vec3(1.0) * u_edge_glow * edge * c.a;
  // PREMULTIPLIED alpha: rgb must be scaled by the same mask as alpha.
  // Returning full-brightness rgb with alpha 0 makes the compositor ADD
  // colour where the effect is meant to hide content — the masked region
  // glows instead of disappearing. (wipeMask has always done this correctly.)
  return vec4(result * mask, c.a * mask);
}
