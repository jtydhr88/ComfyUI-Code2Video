// Code2Video (GPL-3.0).
vec3 lutTexel(float x, float y) {
  return texture2D(u_image, vec2((x + 0.5) / u_imageSize.x, 1.0 - (y + 0.5) / u_imageSize.y)).rgb;
}
vec3 lutAt(float r, float g, float b, float n, float cols) {
  float row = floor((b + 0.5) / cols);
  return lutTexel((b - row * cols) * n + r, row * n + g);
}
vec3 srgbDecode(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 srgbEncode(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  float w = u_imageSize.x, h = u_imageSize.y, n, cols;
  if (abs(w - h * h) < 0.5) { n = h; cols = h; }
  else if (abs(h - w * w) < 0.5) { n = w; cols = 1.0; }
  else { cols = floor(pow(w, 1.0 / 3.0) + 0.5); n = cols * cols; }
  vec3 lin = srgbDecode(clamp(c.rgb, 0.0, 1.0)) * exp2(u_exposure);
  vec3 x = u_space == 1 ? 0.244161 * log2(5.555556 * lin + 0.047996) * 0.30103 + 0.386036 : srgbEncode(min(lin, 1.0));
  x = clamp(x, 0.0, 1.0) * (n - 1.0);
  vec3 i0 = floor(x), f = x - i0, i1 = min(i0 + 1.0, n - 1.0);
  vec3 c00 = mix(lutAt(i0.r, i0.g, i0.b, n, cols), lutAt(i1.r, i0.g, i0.b, n, cols), f.r);
  vec3 c10 = mix(lutAt(i0.r, i1.g, i0.b, n, cols), lutAt(i1.r, i1.g, i0.b, n, cols), f.r);
  vec3 c01 = mix(lutAt(i0.r, i0.g, i1.b, n, cols), lutAt(i1.r, i0.g, i1.b, n, cols), f.r);
  vec3 c11 = mix(lutAt(i0.r, i1.g, i1.b, n, cols), lutAt(i1.r, i1.g, i1.b, n, cols), f.r);
  vec3 y = mix(mix(c00, c10, f.g), mix(c01, c11, f.g), f.b);
  return premul(vec4(mix(c.rgb, y, u_intensity), c.a));
}
