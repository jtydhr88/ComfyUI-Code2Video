// Parameters and ranges from OpenKatana (https://github.com/rk0neki/OpenKatana, 3f82379), effect 'local_curves', Apache License 2.0;
// shader written for Code2Video (GPL-3.0).
float curveAt(vec2 pts[8], int n, float x) {
  float y = pts[0].y;
  for (int i = 1; i < 8; i++) {
    if (i >= n) break;
    vec2 a = pts[i - 1], b2 = pts[i];
    if (x >= a.x) y = b2.x > a.x ? mix(a.y, b2.y, clamp((x - a.x) / (b2.x - a.x), 0.0, 1.0)) : b2.y;
  }
  return clamp(y, 0.0, 1.0);
}
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec3 m = vec3(curveAt(u_master, u_masterCount, c.r), curveAt(u_master, u_masterCount, c.g), curveAt(u_master, u_masterCount, c.b));
  vec3 y = vec3(curveAt(u_red, u_redCount, m.r), curveAt(u_green, u_greenCount, m.g), curveAt(u_blue, u_blueCount, m.b));
  return premul(vec4(mix(c.rgb, y, u_mix), c.a));
}
