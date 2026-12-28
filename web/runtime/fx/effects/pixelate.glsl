// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'pixelate'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float pixelSize = max(u_pixel_size, 1.0);
  float aspect = max(u_pixel_aspect, 0.001);
  float mixAmt = clamp(u_mix, 0.0, 1.0);
  bool snapInt = u_snap_to_integer_pixels;
  vec2 size = vec2(pixelSize, pixelSize / aspect);
  vec2 blocks = resolution / size;
  vec2 cell = floor(uv * blocks) + 0.5;
  if (snapInt) cell = floor(cell);
  vec2 sUv = cell / blocks;
  vec4 pix = texture2D(tex, clamp(sUv, 0.0, 1.0));
  vec4 orig = texture2D(tex, uv);
  return mix(orig, pix, mixAmt);
}
