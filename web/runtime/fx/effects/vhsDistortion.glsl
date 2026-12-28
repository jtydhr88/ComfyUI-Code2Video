// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'vhsDistortion'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; random values from a hash of whole numbers.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 sUv = uv;
  // Per-frame seed reshapes tracking jitter, tear positions and noise speckle
  // so the VHS artifacts breathe instead of looking like a single still frame.
  float tFrame = floor(u_time * 60.0);
  float rowNoise = (valueNoise(vec2(uv.y * 80.0 + tFrame * 17.3, tFrame * 0.27)) - 0.5) * 2.0;
  sUv.x += rowNoise * u_tracking_amount * 0.02;
  float tearKey = floor(uv.y / max(u_tear_size, 0.0001));
  float tearBand = step(1.0 - clamp(u_tear_amount, 0.0, 1.0), hash21(vec2(tearKey, tFrame + 0.25)));
  sUv.x += tearBand * u_tear_amount * 0.1;
  float bleed = u_color_bleed * 0.004;
  float r = texture2D(tex, clamp(sUv + vec2(bleed, 0.0), 0.0, 1.0)).r;
  float g = texture2D(tex, clamp(sUv, 0.0, 1.0)).g;
  float b = texture2D(tex, clamp(sUv - vec2(bleed, 0.0), 0.0, 1.0)).b;
  float a = texture2D(tex, clamp(sUv, 0.0, 1.0)).a;
  float scan = 0.5 + 0.5 * cos(uv.y * resolution.y * 3.1415926);
  vec3 col = vec3(r, g, b) * mix(1.0, scan, clamp(u_scanline_intensity, 0.0, 1.0));
  vec2 nOff = tFrame * vec2(53.0, 71.0);
  float n = (hash21(floor(uv * resolution) + nOff) - 0.5) * 2.0;
  col += vec3(n) * u_noise_amount * 0.1 * a;
  return vec4(col, a);
}
