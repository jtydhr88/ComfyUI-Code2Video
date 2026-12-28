// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'datamoshSmear'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  float blockSize = max(u_block_size, 1.0);
  float angle = radians(u_angle);
  float smearLength = u_smear_length;
  float randomness = clamp(u_randomness, 0.0, 1.0);
  int mode = int(u_mode);
  vec2 dir = vec2(cos(angle), sin(angle)) / resolution;
  vec2 blocks = resolution / blockSize;
  vec2 blockUv = floor(uv * blocks);
  // Per-frame reseed lets blocks decide a fresh smear length each frame
  // rather than printing the same trail for the whole clip.
  float tFrame = floor(u_time * 60.0);
  vec2 tOff = tFrame * vec2(53.0, 71.0);
  float r = hash21(blockUv + tOff);
  float perSmear = mix(smearLength, smearLength * r, randomness);
  if (mode == 1) {
    vec2 snapped = blockUv / blocks + 0.5 / blocks;
    return texture2D(tex, clamp(snapped + dir * amount * perSmear, 0.0, 1.0));
  } else if (mode == 2) {
    vec4 sum = vec4(0.0);
    float wSum = 0.0;
    for (int i = 0; i < 16; i++) {
      float t = float(i) / 15.0;
      float w = 1.0 - t;
      sum += texture2D(tex, clamp(uv - dir * t * amount * perSmear, 0.0, 1.0)) * w;
      wSum += w;
    }
    return sum / wSum;
  }
  vec4 c = texture2D(tex, uv);
  vec4 off = texture2D(tex, clamp(uv - dir * amount * perSmear, 0.0, 1.0));
  return mix(c, off, randomness);
}
