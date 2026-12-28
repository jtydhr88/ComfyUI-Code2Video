// Seam version of VideoFlow's 'scanReveal' transition preset (https://github.com/ybouane/VideoFlow, d6d01b8),
// using the mask of its 'scanReveal' effect shader. Apache License 2.0, see THIRD_PARTY.md.
uniform float angle;
uniform float band_width;
uniform float softness;
uniform float edge_glow;
uniform float edge_distortion;
vec4 transition(vec2 uv) {
  float a = radians(angle);
  vec2 dir = vec2(cos(a), -sin(a));
  vec2 ext = abs(dir) * 0.5;
  float along = (dot(uv - 0.5, dir) + ext.x + ext.y) / (2.0 * (ext.x + ext.y));
  float p = progress * (1.0 + band_width + 2.0 * softness) - band_width * 0.5 - softness;
  float band = (1.0 - smoothstep(band_width * 0.5, band_width * 0.5 + softness, abs(along - p))) * step(0.001, progress) * step(progress, 0.999);
  vec2 perp = vec2(-dir.y, dir.x);
  float n = hash21(floor(uv * 400.0) + floor(progress * 60.0) * vec2(53.0, 71.0));
  vec2 d = perp * edge_distortion * band * (n - 0.5) * 2.0;
  float reveal = smoothstep(p + softness, p - softness, along);
  vec4 c = mix(getFromColor(clamp(uv + d, 0.0, 1.0)), getToColor(clamp(uv + d, 0.0, 1.0)), reveal);
  return vec4(c.rgb + vec3(edge_glow) * band * c.a, c.a);
}
