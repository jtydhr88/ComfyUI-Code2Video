// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_grid', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 p = uv * res - vec2(u_anchor_x, u_anchor_y) * res;
  vec2 cell = vec2(u_width, u_height);
  vec2 d = abs(p - cell * floor(p / cell + 0.5));
  float dist = min(d.x, d.y) - u_border * 0.5;
  float line = 1.0 - smoothstep(-u_feather * 0.5 - 0.5, u_feather * 0.5 + 0.5, dist);
  if (u_invert) line = 1.0 - line;
  vec4 o = texture2D(tex, uv), g = premul(u_color) * line;
  return g + o * (1.0 - g.a);
}
