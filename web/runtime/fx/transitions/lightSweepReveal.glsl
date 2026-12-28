// Seam version of VideoFlow's 'lightSweepReveal' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'wipeMask + lightSweep' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float angle;
uniform float band_width;
uniform vec4 sweep_color;
uniform float intensity;
vec4 transition(vec2 uv) {
  float a = radians(angle);
  vec2 dir = vec2(cos(a), -sin(a));
  vec2 ext = abs(dir) * 0.5;
  float along = (dot(uv - 0.5, dir) + ext.x + ext.y) / (2.0 * (ext.x + ext.y));
  float p = progress * (1.0 + band_width) - band_width * 0.5;
  float mask = smoothstep(p + 0.03, p - 0.03, along);
  vec4 c = mix(getFromColor(uv), getToColor(uv), mask);
  float band = (1.0 - smoothstep(0.0, band_width * 0.5, abs(along - p))) * sin(3.14159265 * progress);
  vec3 add = sweep_color.rgb * band * intensity * c.a;
  return vec4(c.rgb + add * (1.0 - c.rgb), c.a);
}
