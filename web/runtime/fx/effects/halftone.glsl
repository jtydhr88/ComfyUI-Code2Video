// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'halftone'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; dark dots on light paper.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float dotSize = max(u_dot_size, 0.001);
  float spacing = max(u_spacing, 2.0);
  float angle = radians(u_angle);
  float threshold = u_threshold;
  float softness = max(u_softness, 0.001);
  int colorMode = int(u_color_mode);
  vec2 cv = (uv - 0.5) * resolution;
  vec2 cvr = rotate2d(angle) * cv;
  vec2 grid = floor(cvr / spacing);
  vec2 cell = cvr - grid * spacing - spacing * 0.5;
  vec2 cellCenterRot = grid * spacing + spacing * 0.5;
  vec2 cellCenterUv = (rotate2d(-angle) * cellCenterRot) / resolution + 0.5;
  vec4 c = texture2D(tex, clamp(cellCenterUv, 0.0, 1.0));
  float lum = luminance(c.rgb);
  float fillNorm = clamp(1.0 - lum + threshold, 0.0, 1.0);
  float radius = sqrt(fillNorm) * spacing * 0.5 * dotSize;
  float d = length(cell);
  float dot_ = smoothstep(radius + softness, radius - softness, d);
  vec3 result;
  float alpha = c.a;
  if (colorMode == 0) {
    result = vec3(1.0 - dot_) * c.a;
  } else if (colorMode == 1) {
    vec3 dark = vec3(0.05, 0.07, 0.15);
    vec3 light = vec3(0.95, 0.95, 0.85);
    result = mix(light, dark, dot_) * c.a;
  } else {
    vec3 base = c.a > 0.0001 ? c.rgb / c.a : vec3(0.0);
    result = base * dot_ * c.a;
    alpha = dot_ * c.a;
  }
  return vec4(result, alpha);
}
