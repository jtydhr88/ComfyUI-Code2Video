// Seam version of VideoFlow's 'burnDissolve' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'burnDissolve' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float noise_scale;
uniform float edge_width;
uniform float softness;
uniform vec4 burn_color;
uniform vec4 hot_color;
float fbm2(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 4; i++) { vec2 q = floor(p), f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  float h00 = hash21(q), h10 = hash21(q + vec2(1.0, 0.0)), h01 = hash21(q + vec2(0.0, 1.0)), h11 = hash21(q + 1.0);
  v += a * mix(mix(h00, h10, u.x), mix(h01, h11, u.x), u.y); p *= 2.02; a *= 0.5; } return v; }
vec4 transition(vec2 uv) {
  vec4 c = getFromColor(uv);
  float k = 1.0 - progress * (1.0 + edge_width + softness) + softness;
  float diff = fbm2(uv * noise_scale) - (1.0 - k);
  float alphaMask = smoothstep(-softness, softness, diff);
  float edgeT = clamp(diff / edge_width, 0.0, 1.0);
  vec3 ember = mix(hot_color.rgb, burn_color.rgb, edgeT);
  vec4 burnt = vec4(mix(ember * c.a, c.rgb, edgeT) * alphaMask, c.a * alphaMask);
  return burnt + getToColor(uv) * (1.0 - burnt.a);
}
