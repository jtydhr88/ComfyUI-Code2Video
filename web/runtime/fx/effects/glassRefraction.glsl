// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'glassRefraction'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float refraction = u_refraction_amount;
  float roughness = u_roughness;
  float highlight = u_highlight_amount;
  float edgeStrength = u_edge_strength;
  float ior = max(u_ior, 0.5);
  vec2 e = vec2(0.002, 0.0);
  float h0 = fbm(uv * 6.0);
  float hx = fbm((uv + e.xy) * 6.0);
  float hy = fbm((uv + e.yx) * 6.0);
  vec2 normal = vec2(hx - h0, hy - h0) / e.x;
  if (roughness > 0.0) {
    float r0 = fbm(uv * 30.0);
    float rx = fbm((uv + e.xy) * 30.0);
    float ry = fbm((uv + e.yx) * 30.0);
    normal += vec2(rx - r0, ry - r0) / e.x * roughness * 0.5;
  }
  vec2 offset = normal * refraction * 0.005 * (ior - 0.5);
  vec4 c = texture2D(tex, clamp(uv + offset, 0.0, 1.0));
  float specBase = max(0.0, dot(normalize(vec2(0.7, 0.7)), normal * 0.005));
  c.rgb += vec3(pow(specBase, 2.0) * highlight * c.a);
  float edgeMag = length(normal) * 0.001;
  c.rgb += vec3(smoothstep(0.5, 1.0, edgeMag) * edgeStrength * c.a);
  return c;
}
