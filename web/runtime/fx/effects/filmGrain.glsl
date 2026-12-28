// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'filmGrain'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json; noise from a filtered random lattice.
const vec2 GRAIN_MODULI = vec2(289.0, 509.0);
vec2 grainMod(vec2 h) { return h - floor((h + 0.5) / GRAIN_MODULI) * GRAIN_MODULI; }
vec2 grainMix(vec2 h) { return grainMod((h * vec2(34.0, 7.0) + vec2(1.0, 3.0)) * h); }
float grainHash(vec2 cell, float seed) {
  vec2 h = grainMix(grainMod(vec2(cell.x)));
  h = grainMix(grainMod(h + cell.y));
  h = grainMix(grainMod(h + seed));
  return fract(dot(h, 1.0 / GRAIN_MODULI));
}
float grainNoise(vec2 px, float size, float seed) {
  float pitch = max(size * 0.5, 1.0);
  float k = 4.5 * pitch * pitch / (size * size);
  vec2 q = px / pitch;
  vec2 cell = floor(q);
  float sum = 0.0;
  float power = 0.0;
  for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) {
    vec2 c = floor(cell + vec2(float(x), float(y)) + 0.5);
    vec2 d = c + 0.5 - q;
    float w = exp(-k * dot(d, d));
    sum += w * (grainHash(c, seed) * 2.0 - 1.0);
    power += w * w;
  }
  return sum / sqrt(power);
}
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float amount = u_amount;
  float grainSize = max(u_grain_size, 0.5);
  float lumResp = clamp(u_luminance_response, 0.0, 1.0);
  int blendMode = int(u_blend_mode);
  bool monochrome = u_monochrome;
  vec2 px = uv * resolution;
  float seed = u_frame * 3.0;
  float n = grainNoise(px, grainSize, seed);
  vec3 noise = monochrome
    ? vec3(n)
    : vec3(n, grainNoise(px, grainSize, seed + 1.0), grainNoise(px, grainSize, seed + 2.0));
  float lum = c.a > 0.0001 ? luminance(c.rgb / c.a) : 0.0;
  float resp = mix(1.0, 1.0 - abs(lum - 0.5) * 2.0, lumResp);
  noise *= amount * resp;
  vec3 base = c.a > 0.0001 ? c.rgb / c.a : c.rgb;
  vec3 result;
  if (blendMode == 2) {
    result = base + noise * 0.3;
  } else if (blendMode == 0) {
    vec3 g = noise * 0.5 + 0.5;
    vec3 lo = 2.0 * base * g;
    vec3 hi = 1.0 - 2.0 * (1.0 - base) * (1.0 - g);
    vec3 mask = step(vec3(0.5), base);
    result = mix(lo, hi, mask);
    result = mix(base, result, amount);
  } else {
    vec3 g = noise * 0.5 + 0.5;
    vec3 lo = 2.0 * base * g + base * base * (1.0 - 2.0 * g);
    vec3 hi = sqrt(max(base, 0.0)) * (2.0 * g - 1.0) + 2.0 * base * (1.0 - g);
    vec3 mask = step(vec3(0.5), g);
    result = mix(lo, hi, mask);
    result = mix(base, result, amount);
  }
  return vec4(clamp(result, 0.0, 1.0) * c.a, c.a);
}
