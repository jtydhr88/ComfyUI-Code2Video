// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'spinBlur'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  float amount = radians(u_amount);
  if (abs(amount) < 0.001) return texture2D(tex, uv);
  vec2 center = vec2(u_center_x, u_center_y);
  int n = int(clamp(u_samples, 2.0, 64.0));
  float radiusFalloff = max(u_radius_falloff, 0.0);
  int dir = int(u_direction);
  float aspect = resolution.x / resolution.y;
  vec2 d = uv - center;
  d.x *= aspect;
  float r = length(d);
  float intensity = pow(clamp(r * 2.0, 0.0, 1.0), radiusFalloff);
  float maxAngle = amount * intensity * (dir == 0 ? 1.0 : -1.0);
  vec4 sum = vec4(0.0);
  float wSum = 0.0;
  for (int i = 0; i < 64; i++) {
    if (i >= n) break;
    float t = (float(i) + 0.5) / float(n) - 0.5;
    float a = maxAngle * t;
    mat2 rot = rotate2d(a);
    vec2 rotated = rot * d;
    rotated.x /= aspect;
    sum += texture2D(tex, clamp(center + rotated, 0.0, 1.0));
    wSum += 1.0;
  }
  return sum / wSum;
}
