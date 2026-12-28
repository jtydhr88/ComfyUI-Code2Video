// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'sliceGlitch'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  int sliceCount = int(clamp(u_slice_count, 2.0, 256.0));
  float offsetAmount = u_offset_amount;
  float gap = clamp(u_gap, 0.0, 1.0);
  float randomness = clamp(u_randomness, 0.0, 1.0);
  int axis = int(u_axis);
  int edgeMode = int(u_edge_mode);
  float along = (axis == 0) ? uv.y : uv.x;
  float sliceFloat = along * float(sliceCount);
  float sliceIdx = floor(sliceFloat);
  // Reseed slice offsets every frame so the glitch dances rather than freezes.
  float tFrame = floor(u_time * 60.0);
  float r = hash21(vec2(sliceIdx, tFrame));
  float perSlice = mix(1.0, r * 2.0 - 1.0, randomness) * offsetAmount;
  float withinSlice = fract(sliceFloat);
  if (gap > 0.0 && (withinSlice < gap * 0.5 || withinSlice > 1.0 - gap * 0.5)) {
    return vec4(0.0);
  }
  vec2 sUv = uv;
  if (axis == 0) sUv.x += perSlice;
  else sUv.y += perSlice;
  return sampleEdge(tex, sUv, edgeMode);
}
