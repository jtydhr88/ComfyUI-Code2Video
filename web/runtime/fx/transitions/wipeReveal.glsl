// Seam version of VideoFlow's 'wipeReveal' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'wipeMask' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float angle;
uniform float softness;
uniform float edge_width;
uniform vec4 edge_color;
vec4 transition(vec2 uv) {
  float a = radians(angle);
  vec2 dir = vec2(cos(a), -sin(a));
  vec2 ext = abs(dir) * 0.5;
  float along = (dot(uv - 0.5, dir) + ext.x + ext.y) / (2.0 * (ext.x + ext.y));
  float diff = progress * (1.0 + softness) - softness * 0.5 - along;
  float mask = smoothstep(-softness * 0.5, softness * 0.5, diff);
  float edge = edge_width > 0.0 ? exp(-pow(diff / edge_width, 2.0)) * edge_color.a * step(0.001, progress) * step(progress, 0.999) : 0.0;
  vec4 c = mix(getFromColor(uv), getToColor(uv), mask);
  return vec4(mix(c.rgb, edge_color.rgb * c.a, edge), c.a);
}
