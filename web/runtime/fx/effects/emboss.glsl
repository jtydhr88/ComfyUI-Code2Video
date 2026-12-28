// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_emboss', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  float a = radians(u_direction);
  vec2 dir = vec2(sin(a), cos(a)) * max(u_relief, 0.5) / res;
  vec4 o = texture2D(tex, uv);
  float h1 = luminance(texture2D(tex, uv + dir).rgb), h0 = luminance(texture2D(tex, uv - dir).rgb);
  float v = clamp(0.5 + (h1 - h0) * u_contrast / 100.0, 0.0, 1.0);
  return vec4(mix(vec3(v) * o.a, o.rgb, u_blend), o.a);
}
