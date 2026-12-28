// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_camera_lens_blur', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float r = u_radius;
  if (r < 0.5) return texture2D(tex, uv);
  vec4 s = vec4(0.0); float ws = 0.0;
  for (int i = 0; i < 96; i++) {
    float f = float(i) + 0.5;
    float a = f * 2.39996323;
    vec2 o = vec2(cos(a), sin(a)) * sqrt(f / 96.0) * r;
    vec4 c = texture2D(tex, uv + o / res);
    float l = luminance(c.a > 0.0 ? c.rgb / c.a : vec3(0.0));
    float w = 1.0 + u_highlight_gain * max(l - u_highlight_threshold / 255.0, 0.0) * 4.0;
    s += c * w; ws += w;
  }
  return s / ws;
}
