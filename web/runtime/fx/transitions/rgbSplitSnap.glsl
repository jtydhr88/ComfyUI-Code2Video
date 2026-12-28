// Seam version of VideoFlow's 'rgbSplitSnap' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'rgbSplit' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float amount;
uniform int axis;
vec4 split(vec2 uv, vec2 d, bool to) {
  vec4 r = to ? getToColor(uv + d) : getFromColor(uv + d), g = to ? getToColor(uv) : getFromColor(uv), b = to ? getToColor(uv - d) : getFromColor(uv - d);
  return vec4(r.r, g.g, b.b, max(max(r.a, g.a), b.a));
}
vec4 transition(vec2 uv) {
  float k = sin(3.14159265 * progress);
  vec2 d = (axis == 0 ? vec2(1.0, 0.0) : axis == 1 ? vec2(0.0, 1.0) : vec2(0.7071)) * amount * k;
  float s = mix(1.0, 1.06, k);
  vec2 q = (uv - 0.5) / s + 0.5;
  return mix(split(q, d, false), split(q, d, true), smoothstep(0.35, 0.65, progress));
}
