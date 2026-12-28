// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'burnDissolve'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; premultiplied output, ash that fades out with the layer.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float progress = u_progress;
  float scale = max(u_noise_scale, 0.001);
  float edgeWidth = max(u_edge_width, 0.0001);
  float softness = max(u_softness, 0.0001);
  float ashAmount = clamp(u_ash_amount, 0.0, 1.0);
  vec4 burnColor = u_burn_color;
  vec4 hotColor = u_hot_color;
  float n = fbm(uv * scale);
  float diff = n - (1.0 - progress);
  float alphaMask = smoothstep(-softness, softness, diff);
  float edgeT = clamp(diff / edgeWidth, 0.0, 1.0);
  vec3 ember = mix(hotColor.rgb, burnColor.rgb, edgeT);
  vec3 result = mix(ember * c.a, c.rgb, edgeT);
  // Gate ash by c.a so transparent regions of the layer don't pick up ash
  // pigment with alpha=0 (invalid premultiplied → visible blobs/banding).
  float ash = smoothstep(softness, -softness, diff) * ashAmount * c.a;
  float residue = ash * 0.4 * min(progress * 2.0, 1.0);
  vec4 burnt = vec4(result, c.a) * alphaMask;
  return burnt + vec4(0.04, 0.03, 0.03, 1.0) * residue * (1.0 - burnt.a);
}
