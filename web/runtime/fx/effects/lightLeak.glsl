// Ported from VideoFlow (https://github.com/ybouane/VideoFlow, d6d01b8),
// src/renderer-browser/effects/presets.ts, effect 'lightLeak'. Apache License 2.0, see THIRD_PARTY.md.
// Changes: one file per effect; parameters and units are declared in effects.json.
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec4 c = texture2D(tex, uv);
  float amount = u_amount;
  float scale = max(u_scale, 0.001);
  float softness = max(u_softness, 0.0001);
  float angle = radians(u_angle);
  vec2 pos = vec2(u_position_x, u_position_y);
  vec4 colorA = u_color_a;
  vec4 colorB = u_color_b;
  int blendMode = int(u_blend_mode);
  int shape = int(u_shape);
  float t;
  if (shape == 0) {
    vec2 dir = vec2(cos(angle), sin(angle));
    float along = dot(uv - pos, dir);
    t = smoothstep(-softness, softness, along) * (1.0 - smoothstep(scale * 0.5, scale * 0.5 + softness * 2.0, abs(along)));
  } else if (shape == 1) {
    float r = length(uv - pos);
    t = 1.0 - smoothstep(scale * 0.5, scale * 0.5 + softness, r);
  } else {
    float r = length(uv - pos);
    float n = fbm(uv * 4.0 + vec2(angle));
    t = (1.0 - smoothstep(scale * 0.5, scale * 0.5 + softness, r)) * (0.5 + 0.5 * n);
  }
  vec3 leak = mix(colorA.rgb, colorB.rgb, t);
  float leakA = mix(colorA.a, colorB.a, t);
  float amt = amount * t * leakA;
  vec3 result;
  if (blendMode == 0) {
    result = c.rgb + leak * amt - c.rgb * leak * amt;
  } else if (blendMode == 1) {
    result = c.rgb + leak * amt * c.a;
  } else {
    vec3 g = leak * amt * 0.5 + 0.5;
    vec3 base = c.a > 0.0001 ? c.rgb / c.a : c.rgb;
    vec3 lo = 2.0 * base * g + base * base * (1.0 - 2.0 * g);
    vec3 hi = sqrt(max(base, 0.0)) * (2.0 * g - 1.0) + 2.0 * base * (1.0 - g);
    vec3 mask = step(vec3(0.5), g);
    vec3 blended = mix(lo, hi, mask);
    result = mix(c.rgb, blended * c.a, amt);
  }
  return vec4(result, c.a);
}
