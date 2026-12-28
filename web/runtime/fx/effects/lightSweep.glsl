// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'lightSweep'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float angle = radians(u_angle);
  vec2 dir = vec2(cos(angle), sin(angle));
  float along = dot(uv - 0.5, dir) + 0.5;
  float progress = mix(-0.3, 1.3, u_progress);
  float dist = abs(along - progress);
  float band = 1.0 - smoothstep(u_width * 0.5 - u_softness, u_width * 0.5 + u_softness, dist);
  band *= u_intensity * u_color.a;
  int blendMode = int(u_blend_mode);
  vec3 added = u_color.rgb * band;
  vec3 result;
  if (blendMode == 0) result = c.rgb + added * c.a;
  else if (blendMode == 1) result = c.rgb + added * c.a - c.rgb * added;
  else result = mix(c.rgb, u_color.rgb * c.a, band);
  return vec4(result, c.a);
}
