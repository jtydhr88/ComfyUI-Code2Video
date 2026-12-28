// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'rgbSplit'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  int axis = int(u_axis);
  float bandSize = max(u_band_size, 0.0001);
  float bandOffset = u_band_offset;
  float randomness = clamp(u_randomness, 0.0, 1.0);
  bool preserveLuma = u_preserve_luminance;

  float band = (axis == 1) ? floor(uv.x / bandSize) : floor(uv.y / bandSize);
  // Reseed each band every frame so the glitch pulses temporally rather
  // than printing one fixed band layout for the whole clip.
  float tFrame = floor(u_time * 60.0);
  float bRand = hash21(vec2(band, tFrame + 0.5));
  float pulse = mix(0.0, (bRand - 0.5) * 2.0, randomness);
  float bandShift = bandOffset * pulse;

  vec2 baseDir = vec2(0.0);
  if (axis == 0 || axis == 2) baseDir.x = 1.0;
  if (axis == 1 || axis == 2) baseDir.y = 1.0;
  vec2 offset = baseDir * (amount + bandShift);

  float r = texture2D(tex, clamp(uv + offset, 0.0, 1.0)).r;
  float g = texture2D(tex, uv).g;
  float b = texture2D(tex, clamp(uv - offset, 0.0, 1.0)).b;
  float a = texture2D(tex, uv).a;
  vec3 result = vec3(r, g, b);
  if (preserveLuma) {
    float origLum = luminance(texture2D(tex, uv).rgb);
    float newLum = max(luminance(result), 0.0001);
    result *= origLum / newLum;
  }
  return vec4(result, a);
}
