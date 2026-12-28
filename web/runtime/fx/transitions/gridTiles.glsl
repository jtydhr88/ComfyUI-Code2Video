// Description: Square tiles of mixed sizes wipe in from random sides in random order until they cover the frame in one gradient, hold, then wipe away in another random order over the next scene
// Tags: grid, tiles, mosaic, cover

// @param Tile groups across the frame (each group is one big tile or four small ones)
uniform float columns; // = 5.0
// @range(0, 1) Share of groups split into four small tiles
uniform float split; // = 0.7
// @range(0, 0.9) Share of the transition with the frame fully covered
uniform float cover; // = 0.22
// @param Random seed
uniform float seed; // = 3.0
// @color Gradient colour at the top left
uniform vec4 color_a; // = vec4(0.07, 0.07, 0.09, 1.0)
// @color Gradient colour at the bottom right
uniform vec4 color_b; // = vec4(0.25, 0.25, 0.3, 1.0)

float hash(vec2 p) {
  return hash21(p + c2vSeed(seed));
}

float easeOut(float x) {
  float u = 1.0 - clamp(x, 0.0, 1.0);
  return 1.0 - u * u * u;
}

vec4 transition(vec2 uv) {
  vec2 q = vec2(uv.x, 1.0 - uv.y);
  float gw = 1.0 / columns;
  vec2 cell = vec2(gw, gw * ratio);
  vec2 g = floor(q / cell);
  vec2 l = fract(q / cell);
  vec2 id = g * 4.0;
  vec2 c = l - 0.5;
  float n = 1.0;
  if (hash(g) < split) {
    vec2 s = floor(l * 2.0);
    id += s + 1.0;
    c = fract(l * 2.0) - 0.5;
    n = 2.0;
  }
  float hf = (1.0 - cover) * 0.5;
  float w = 0.6 * hf;
  float a = hash(id + 17.0) * (hf - w);
  float b = 1.0 - hf + hash(id + 53.0) * (hf - w);
  float k = progress < 0.5 ? easeOut((progress - a) / w) : 1.0 - easeOut((progress - b) / w);
  float side = floor(hash(id + (progress < 0.5 ? 91.0 : 29.0)) * 4.0);
  vec2 dir = side < 1.0 ? vec2(1.0, 0.0) : side < 2.0 ? vec2(-1.0, 0.0) : side < 3.0 ? vec2(0.0, 1.0) : vec2(0.0, -1.0);
  float u = dot(c, dir) + 0.5;
  float aa = 0.0015 * columns * n;
  float inside = k >= 1.0 ? 1.0 : clamp((k - u) / aa + 0.5, 0.0, 1.0);
  vec4 scene = progress < 0.5 ? getFromColor(uv) : getToColor(uv);
  float t = clamp(dot(q, vec2(0.6, 0.4)), 0.0, 1.0);
  vec4 tile = mix(color_a, color_b, t);
  tile = vec4(tile.rgb * tile.a, tile.a);
  return mix(scene, tile, inside);
}
