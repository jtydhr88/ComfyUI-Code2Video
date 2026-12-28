// Code2Video (GPL-3.0).
vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 c = unpremul(texture2D(tex, uv));
  vec4 o = vec4(
    u_matrix[0] * c.r + u_matrix[1] * c.g + u_matrix[2] * c.b + u_matrix[3] * c.a + u_matrix[4],
    u_matrix[5] * c.r + u_matrix[6] * c.g + u_matrix[7] * c.b + u_matrix[8] * c.a + u_matrix[9],
    u_matrix[10] * c.r + u_matrix[11] * c.g + u_matrix[12] * c.b + u_matrix[13] * c.a + u_matrix[14],
    u_matrix[15] * c.r + u_matrix[16] * c.g + u_matrix[17] * c.b + u_matrix[18] * c.a + u_matrix[19]);
  return premul(clamp(o, 0.0, 1.0));
}
