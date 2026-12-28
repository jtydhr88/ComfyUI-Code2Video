// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'waveWarp'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amplitude = u_amplitude;
  float frequency = max(u_frequency, 0.001);
  float angle = radians(u_angle);
  float phase = u_phase;
  float falloff = clamp(u_falloff, 0.0, 1.0);
  int axis = int(u_axis);
  vec2 dir = vec2(cos(angle), sin(angle));
  vec2 perp = vec2(-dir.y, dir.x);
  vec2 offset = vec2(0.0);
  if (axis == 0 || axis == 2) {
    float along = dot(uv - 0.5, perp);
    offset += dir * sin(along * frequency * 6.2832 + phase) * amplitude;
  }
  if (axis == 1 || axis == 2) {
    float along2 = dot(uv - 0.5, dir);
    offset += perp * sin(along2 * frequency * 6.2832 + phase + 1.5708) * amplitude;
  }
  float distFromCenter = length((uv - 0.5) * 2.0);
  float window = mix(1.0, max(0.0, 1.0 - distFromCenter), falloff);
  offset *= window;
  return texture2D(tex, clamp(uv + offset, 0.0, 1.0));
}
