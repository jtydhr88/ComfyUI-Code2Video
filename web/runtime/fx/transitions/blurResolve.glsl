// Seam version of VideoFlow's 'blurResolve' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'gaussianBlur' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float amount;
vec4 blurAt(vec2 uv, float r, bool to) {
  vec4 s = vec4(0.0);
  for (int i = 0; i < 32; i++) {
    float f = float(i) + 0.5, a = f * 2.39996323;
    vec2 o = vec2(cos(a) / ratio, sin(a)) * sqrt(f / 32.0) * r;
    s += to ? getToColor(uv + o) : getFromColor(uv + o);
  }
  return s / 32.0;
}
vec4 transition(vec2 uv) {
  float r = amount * sin(3.14159265 * progress);
  float m = smoothstep(0.25, 0.75, progress);
  return mix(blurAt(uv, r, false), blurAt(uv, r, true), m);
}
