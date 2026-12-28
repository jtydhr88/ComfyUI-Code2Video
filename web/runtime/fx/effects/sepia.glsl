// Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec3 x = c.rgb;
  vec3 sp = mat3(0.393, 0.349, 0.272, 0.769, 0.686, 0.534, 0.189, 0.168, 0.131) * x;
  x = mix(x, sp, u_amount);
  return premul(vec4(clamp(x, 0.0, 1.0), c.a));
}
