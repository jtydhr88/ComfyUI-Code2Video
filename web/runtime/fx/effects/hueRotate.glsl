// Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec3 x = c.rgb;
  float a = radians(u_angle), co = cos(a), si = sin(a);
  mat3 m = mat3(0.213 + co * 0.787 - si * 0.213, 0.213 - co * 0.213 + si * 0.143, 0.213 - co * 0.213 - si * 0.787,
                0.715 - co * 0.715 - si * 0.715, 0.715 + co * 0.285 + si * 0.140, 0.715 - co * 0.715 + si * 0.715,
                0.072 - co * 0.072 + si * 0.928, 0.072 - co * 0.072 - si * 0.283, 0.072 + co * 0.928 + si * 0.072);
  x = m * x;
  return premul(vec4(clamp(x, 0.0, 1.0), c.a));
}
