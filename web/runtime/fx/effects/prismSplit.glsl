// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'prismSplit'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = u_amount;
  float angle = radians(u_angle);
  float spectrumWidth = u_spectrum_width;
  vec2 center = vec2(u_center_x, u_center_y);
  float falloff = max(u_falloff, 0.0);
  vec2 dir = vec2(cos(angle), sin(angle));
  vec2 d = uv - center;
  float dist = length(d);
  float fall = pow(dist, falloff);
  float spread = amount * fall;
  float r = texture2D(tex, clamp(uv + dir * spread, 0.0, 1.0)).r;
  float g = texture2D(tex, uv).g;
  float b = texture2D(tex, clamp(uv - dir * spread, 0.0, 1.0)).b;
  float a = texture2D(tex, uv).a;
  vec3 col = vec3(r, g, b);
  if (spectrumWidth > 0.0) {
    float sp = clamp(spread / max(amount, 0.0001), 0.0, 1.0);
    vec3 rainbow = vec3(
      0.5 + 0.5 * cos(sp * 6.2832 + 0.0),
      0.5 + 0.5 * cos(sp * 6.2832 + 2.094),
      0.5 + 0.5 * cos(sp * 6.2832 + 4.188)
    );
    col = mix(col, col + (rainbow - 0.5) * 0.4 * a, spectrumWidth * fall);
  }
  return vec4(col, a);
}
