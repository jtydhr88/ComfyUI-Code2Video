// Seam version of VideoFlow's 'noiseDissolve' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'noiseDissolve' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float noise_scale;
uniform float edge_width;
uniform float softness;
uniform vec4 edge_color;
float fbm2(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 4; i++) { vec2 q = floor(p), f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  float h00 = hash21(q), h10 = hash21(q + vec2(1.0, 0.0)), h01 = hash21(q + vec2(0.0, 1.0)), h11 = hash21(q + 1.0);
  v += a * mix(mix(h00, h10, u.x), mix(h01, h11, u.x), u.y); p *= 2.02; a *= 0.5; } return v; }
vec4 transition(vec2 uv) {
  float diff = progress * (1.0 + softness) - fbm2(uv * noise_scale) - softness * 0.5;
  float mask = smoothstep(-softness * 0.5, softness * 0.5, diff);
  float edge = edge_width > 0.0 ? exp(-pow(diff / edge_width, 2.0)) * edge_color.a * (1.0 - abs(2.0 * progress - 1.0) * 0.0) : 0.0;
  edge *= step(0.001, progress) * step(progress, 0.999);
  vec4 c = mix(getFromColor(uv), getToColor(uv), mask);
  return vec4(mix(c.rgb, edge_color.rgb * c.a, edge), c.a);
}
