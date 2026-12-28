// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'scanReveal'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float angle = radians(u_angle);
  vec2 dir = vec2(cos(angle), sin(angle));
  float along = dot(uv - 0.5, dir) + 0.5;
  float progress = u_progress;
  bool invert = u_invert;
  float bandDist = abs(along - progress);
  float band = 1.0 - smoothstep(u_band_width * 0.5, u_band_width * 0.5 + u_softness, bandDist);
  vec2 perp = vec2(-dir.y, dir.x);
  // Reseed the edge-distortion noise each frame so the scan band scintillates.
  float tFrame = floor(u_time * 60.0);
  vec2 tOff = tFrame * vec2(53.0, 71.0);
  vec2 distort = perp * u_edge_distortion * band * (hash21(floor(uv * resolution) + tOff) - 0.5) * 2.0;
  vec4 c = texture2D(tex, clamp(uv + distort, 0.0, 1.0));
  float reveal = invert ? step(progress, along) : step(along, progress);
  float softReveal = invert
    ? smoothstep(progress - u_softness, progress + u_softness, along)
    : smoothstep(progress + u_softness, progress - u_softness, along);
  // Gate the additive glow by c.a so transparent regions don't pick up white
  // edge contributions with alpha=0 (invalid premultiplied → visible blobs).
  vec3 result = c.rgb + vec3(1.0) * u_edge_glow * band * c.a;
  // Premultiplied alpha — see radialReveal: rgb must be scaled with alpha or
  // the un-revealed region composites additively instead of hiding.
  return vec4(result * softReveal, c.a * softReveal);
}
