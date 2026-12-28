// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'mosaicReveal'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; top and bottom name the edge the cells start at.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float progress = u_progress;
  float cellSize = max(u_cell_size, 1.0);
  float randomness = clamp(u_randomness, 0.0, 1.0);
  float softness = max(u_softness, 0.0001);
  int direction = int(u_direction);
  bool invert = u_invert;
  vec2 blocks = resolution / cellSize;
  vec2 cell = floor(uv * blocks);
  float r = hash21(cell);
  float dirVal;
  if (direction == 0) dirVal = (cell.x + 0.5) / blocks.x;
  else if (direction == 1) dirVal = 1.0 - (cell.x + 0.5) / blocks.x;
  else if (direction == 2) dirVal = 1.0 - (cell.y + 0.5) / blocks.y;
  else if (direction == 3) dirVal = (cell.y + 0.5) / blocks.y;
  else dirVal = r;
  float threshold = mix(dirVal, r, randomness);
  float diff = invert ? (threshold - progress) : (progress - threshold);
  float mask = smoothstep(-softness, softness, diff);
  vec4 c = texture2D(tex, uv);
  return vec4(c.rgb * mask, c.a * mask);
}
