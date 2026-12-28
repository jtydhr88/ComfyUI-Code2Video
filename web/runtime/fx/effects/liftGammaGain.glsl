// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_lift_gamma_gain', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec3 x = c.rgb;
  vec3 y = pow(max(u_gain * (x + u_lift * (1.0 - x)), 0.0), 1.0 / max(u_gamma, vec3(1e-3)));
  float l = dot(y, vec3(0.2126, 0.7152, 0.0722));
  y = mix(vec3(l), y, u_saturation);
  return premul(vec4(clamp(mix(x, y, u_mix), 0.0, 1.0), c.a));
}
