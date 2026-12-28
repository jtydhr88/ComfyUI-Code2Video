// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'displacement'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  float scale = max(u_scale, 0.001);
  float angle = radians(u_angle);
  float noiseStr = u_noise_strength;
  int mode = int(u_mode);
  int axis = int(u_axis);
  vec2 disp = vec2(0.0);
  if (mode == 0) {
    // Slow continuous drift on the noise field so the displacement evolves
    // each frame instead of locking the same pattern for the whole clip.
    vec2 p = uv * scale + vec2(u_time * 0.35, -u_time * 0.27);
    disp = vec2(fbm(p) - 0.5, fbm(p + vec2(13.7, 91.3)) - 0.5) * 2.0 * noiseStr;
    if (angle != 0.0) disp = rotate2d(angle) * disp;
  } else if (mode == 1) {
    disp.x = sin((uv.y + sin(angle) * 0.5) * scale * 6.2832) * 0.5;
    disp.y = sin((uv.x + cos(angle) * 0.5) * scale * 6.2832 + 1.5708) * 0.5;
  } else {
    vec2 d = uv - 0.5;
    float r = length(d);
    float a = atan(d.y, d.x) + r * scale;
    vec2 swirled = 0.5 + r * vec2(cos(a), sin(a));
    disp = (swirled - uv) * 2.0;
  }
  if (axis == 0) disp.y = 0.0;
  else if (axis == 1) disp.x = 0.0;
  vec2 sUv = uv + disp * amount;
  return texture2D(tex, clamp(sUv, 0.0, 1.0));
}
