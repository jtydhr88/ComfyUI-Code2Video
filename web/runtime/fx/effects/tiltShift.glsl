// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_tilt_shift', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
// @pass
float tsAmount(vec2 uv, vec2 res) {
  float a = radians(u_angle);
  vec2 p = (uv - vec2(0.5, u_center)) * res;
  float d = abs(dot(p, vec2(-sin(a), cos(a)))) / res.y;
  return clamp((d - u_band * 0.5) / max(u_feather, 1e-4), 0.0, 1.0);
}
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float r = tsAmount(uv, res) * u_radius * 0.5;
  if (r < 0.3) return texture2D(tex, uv);
  vec4 s = vec4(0.0); float ws = 0.0;
  for (int i = -16; i <= 16; i++) { float x = float(i) / 16.0 * 3.0; float w = exp(-0.5 * x * x); s += texture2D(tex, uv + vec2(x * r / res.x, 0.0)) * w; ws += w; }
  return s / ws;
}
// @pass
float tsAmount(vec2 uv, vec2 res) {
  float a = radians(u_angle);
  vec2 p = (uv - vec2(0.5, u_center)) * res;
  float d = abs(dot(p, vec2(-sin(a), cos(a)))) / res.y;
  return clamp((d - u_band * 0.5) / max(u_feather, 1e-4), 0.0, 1.0);
}
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float r = tsAmount(uv, res) * u_radius * 0.5;
  vec4 c = texture2D(tex, uv);
  if (r >= 0.3) {
    vec4 s = vec4(0.0); float ws = 0.0;
    for (int i = -16; i <= 16; i++) { float x = float(i) / 16.0 * 3.0; float w = exp(-0.5 * x * x); s += texture2D(tex, uv + vec2(0.0, x * r / res.y)) * w; ws += w; }
    c = s / ws;
  }
  vec4 u = unpremul(c);
  float l = luminance(u.rgb);
  return premul(vec4(clamp(mix(vec3(l), u.rgb, u_saturation), 0.0, 1.0), u.a));
}
