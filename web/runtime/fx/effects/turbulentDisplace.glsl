// Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = uv * res / res.y * u_frequency + float(u_seed) * 0.137;
  vec2 n = vec2(fbm(p), fbm(p + 19.7)) - 0.5;
  return texture2D(tex, uv + n * u_amount / res);
}
