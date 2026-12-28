// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'crtScanlines'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 sUv = uv;
  if (u_curvature > 0.0) {
    vec2 cv = uv - 0.5;
    float r2 = dot(cv, cv);
    sUv = 0.5 + cv * (1.0 + r2 * u_curvature);
    if (sUv.x < 0.0 || sUv.x > 1.0 || sUv.y < 0.0 || sUv.y > 1.0) return vec4(0.0);
  }
  vec4 c = texture2D(tex, sUv);
  float scan = 0.5 + 0.5 * cos(sUv.y * u_scanline_count * 6.2832);
  c.rgb *= mix(1.0, scan, clamp(u_scanline_intensity, 0.0, 1.0));
  float maskCol = mod(sUv.x * resolution.x / 3.0, 1.0) * 3.0;
  vec3 rgbMask;
  if (maskCol < 1.0) rgbMask = vec3(1.0, 0.6, 0.6);
  else if (maskCol < 2.0) rgbMask = vec3(0.6, 1.0, 0.6);
  else rgbMask = vec3(0.6, 0.6, 1.0);
  c.rgb *= mix(vec3(1.0), rgbMask, clamp(u_rgb_mask_amount, 0.0, 1.0));
  float vd = length(sUv - 0.5);
  float roll = 1.0 - u_brightness_roll_off * smoothstep(0.5, 0.95, vd);
  c.rgb *= roll;
  if (u_flicker) {
    float f = 0.93 + 0.07 * sin(sUv.y * 220.0);
    c.rgb *= f;
  }
  return c;
}
