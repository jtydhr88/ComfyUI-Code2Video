// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'digitalBlocks'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float blockSize = max(u_block_size, 1.0);
  float blockAmount = clamp(u_block_amount, 0.0, 1.0);
  float offsetAmount = u_offset_amount;
  float colorShift = u_color_shift;
  float randomness = clamp(u_randomness, 0.0, 1.0);
  bool hideBlocks = u_hide_blocks;
  vec2 blocks = resolution / blockSize;
  vec2 blockUv = floor(uv * blocks);
  // Reseed per frame so glitchy blocks change pattern rather than freeze.
  float tFrame = floor(u_time * 60.0);
  vec2 tOff1 = tFrame * vec2(53.0, 71.0);
  vec2 tOff2 = tFrame * vec2(59.0, 37.0) + 0.25;
  vec2 tOff3 = tFrame * vec2(43.0, 67.0) + 0.5;
  // Three independent hashes: gate, x-offset, y-offset. Reusing the gate
  // hash for x-offset biases visible blocks toward negative x (since the
  // gate keeps only blocks with r < blockAmount), producing the
  // vertical-stripe pattern.
  float gate = hash21(blockUv + tOff1);
  float r  = hash21(blockUv + tOff2);
  float r2 = hash21(blockUv + tOff3);
  if (gate >= blockAmount) return texture2D(tex, uv);
  if (hideBlocks && r2 < 0.3) return vec4(0.0);
  vec2 offset = (vec2(r, r2) - 0.5) * 2.0 * offsetAmount * randomness;
  vec2 sUv = uv + offset;
  float a = texture2D(tex, clamp(sUv, 0.0, 1.0)).a;
  float chR = texture2D(tex, clamp(sUv + vec2(colorShift, 0.0), 0.0, 1.0)).r;
  float chG = texture2D(tex, clamp(sUv, 0.0, 1.0)).g;
  float chB = texture2D(tex, clamp(sUv - vec2(colorShift, 0.0), 0.0, 1.0)).b;
  return vec4(chR, chG, chB, a);
}
