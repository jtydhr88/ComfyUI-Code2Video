// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_motion_tile', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec2 out_ = vec2(u_output_width, u_output_height) / 100.0;
  if (any(greaterThan(abs(uv - 0.5), out_ * 0.5))) return vec4(0.0);
  vec2 t = vec2(u_tile_width, u_tile_height) / 100.0;
  vec2 q = (uv - vec2(u_tile_center_x, u_tile_center_y)) / t + 0.5;
  vec2 cell = floor(q);
  float ph = u_phase / 360.0;
  if (u_horizontal_phase_shift) q.x += mod(cell.y, 2.0) * ph; else q.y -= mod(cell.x, 2.0) * ph;
  cell = floor(q);
  vec2 f = fract(q);
  if (u_mirror_edges) f = mix(f, 1.0 - f, mod(cell, 2.0));
  return texture2D(tex, f);
}
