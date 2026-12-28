// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'vignette'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  vec2 center = vec2(u_center_x, u_center_y);
  int shape = int(u_shape);
  vec2 d = uv - center;
  float dist;
  if (shape == 0) {
    d.x *= resolution.x / resolution.y;
    dist = length(d) * 2.0;
  } else if (shape == 1) {
    dist = length(d * 2.0);
  } else {
    dist = max(abs(d.x), abs(d.y)) * 2.0;
  }
  float falloff = smoothstep(u_radius - u_softness, u_radius + u_softness, dist);
  vec3 result = mix(c.rgb, u_color.rgb * c.a, falloff * u_intensity * u_color.a);
  return vec4(result, c.a);
}
