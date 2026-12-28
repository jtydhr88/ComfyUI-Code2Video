// Seam version of VideoFlow's 'glitchResolve' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'digitalBlocks + rgbSplit' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float intensity;
uniform float block_size;
vec4 transition(vec2 uv) {
  float k = sin(3.14159265 * progress) * intensity;
  float step8 = floor(progress * 24.0);
  vec2 cell = floor(uv * vec2(ratio, 1.0) / block_size);
  vec3 r = c2vHash(cell + step8 * vec2(53.0, 71.0));
  vec2 off = vec2((r.y - 0.5) * 0.1 * k * step(1.0 - 0.5 * k, r.x), 0.0);
  float band = floor(uv.y * 18.0 + step8 * 3.0);
  float split = (hash21(vec2(band, step8 + 0.5)) - 0.5) * 0.024 * k;
  float pick = step(r.z * 0.6 + 0.2, progress);
  vec2 q = clamp(uv + off, 0.0, 1.0);
  vec4 fr = vec4(getFromColor(q + vec2(split, 0.0)).r, getFromColor(q).g, getFromColor(q - vec2(split, 0.0)).b, getFromColor(q).a);
  vec4 to = vec4(getToColor(q + vec2(split, 0.0)).r, getToColor(q).g, getToColor(q - vec2(split, 0.0)).b, getToColor(q).a);
  return mix(fr, to, pick);
}
