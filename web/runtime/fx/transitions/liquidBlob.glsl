// Description: A round, wobbling blob of two colours swells from the centre until it fills the frame, then breaks open from the centre onto the next scene
// Tags: liquid, blob, shape, fill, reveal

// @color Colour of the leading outer layer
uniform vec4 color_a; // = vec4(1.0, 0.82, 0.4, 1.0)
// @color Colour of the inner layer that follows it
uniform vec4 color_b; // = vec4(0.1, 0.1, 0.14, 1.0)
// @param Centre of the blob (0-1, from the top left)
uniform vec2 center; // = vec2(0.5, 0.5)
// @range(0, 0.5) How much the outline wobbles
uniform float wobble; // = 0.12
// @param Random seed
uniform float seed; // = 1.0

float outline(float th, float r, float ph) {
  float s = sin(3.0 * th + seed + ph) * 0.5 + sin(5.0 * th - 1.7 * seed + 2.0 * ph) * 0.3 + sin(2.0 * th + 4.1 + ph) * 0.2;
  return r * (1.0 + wobble * s * (1.0 - smoothstep(0.85, 1.0, r / 1.25)));
}

float grow(float x) {
  float u = clamp(x, 0.0, 1.0);
  return u < 0.5 ? 4.0 * u * u * u : 1.0 - pow(-2.0 * u + 2.0, 3.0) / 2.0;
}

float inside(vec2 d, float r, float ph) {
  float th = atan(d.y, d.x);
  return clamp((outline(th, r, ph) - length(d)) / 0.003 + 0.5, 0.0, 1.0);
}

vec4 premul(vec4 c) {
  return vec4(c.rgb * c.a, c.a);
}

vec4 transition(vec2 uv) {
  vec2 d = (vec2(uv.x, 1.0 - uv.y) - center) * vec2(ratio, 1.0);
  float R = 1.35 * length(vec2(max(center.x, 1.0 - center.x) * ratio, max(center.y, 1.0 - center.y)));
  float p = progress;
  float ph = p * 6.0;
  if (p < 0.5) {
    float a = inside(d, R * grow(p / 0.45), ph);
    float b = inside(d, R * grow((p - 0.06) / 0.42), ph + 1.3);
    vec4 col = mix(getFromColor(uv), premul(color_a), a);
    return mix(col, premul(color_b), b);
  }
  float ha = inside(d, R * grow((p - 0.5) / 0.38), ph + 2.1);
  float hb = inside(d, R * grow((p - 0.56) / 0.44), ph + 0.4);
  vec4 col = mix(premul(color_b), premul(color_a), ha);
  return mix(col, getToColor(uv), hb);
}
