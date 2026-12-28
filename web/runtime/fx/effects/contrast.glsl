// Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec3 x = c.rgb;
  x = (x - 0.5) * u_amount + 0.5;
  return premul(vec4(clamp(x, 0.0, 1.0), c.a));
}
