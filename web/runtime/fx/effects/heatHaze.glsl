// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'heatHaze'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float intensity = u_intensity;
  float waveScale = max(u_wave_scale, 0.001);
  float waveAngle = radians(u_wave_angle);
  float noiseAmount = u_noise_amount;
  float verticalFalloff = clamp(u_vertical_falloff, 0.0, 1.0);
  float vF = mix(1.0, smoothstep(0.0, 1.0, 1.0 - uv.y), verticalFalloff);
  vec2 dir = vec2(cos(waveAngle), sin(waveAngle));
  vec2 perp = vec2(-dir.y, dir.x);
  // Continuous time drives the wave and noise field so the haze shimmers
  // every frame instead of looking like a frozen still.
  float t = u_time;
  vec2 disp = vec2(0.0);
  disp += dir * sin(dot(uv, perp) * waveScale * 20.0 + t * 4.7) * 0.5;
  disp += perp * sin(dot(uv, dir) * waveScale * 17.0 + 1.0 + t * 3.9) * 0.3;
  vec2 nd = vec2(
    fbm(uv * waveScale * 3.0 + vec2(t * 0.6, -t * 0.4)),
    fbm(uv * waveScale * 3.0 + vec2(31.7 - t * 0.5, 23.1 + t * 0.7))
  );
  disp += (nd - 0.5) * 2.0 * noiseAmount;
  disp *= intensity * vF * 0.01;
  return texture2D(tex, clamp(uv + disp, 0.0, 1.0));
}
