// License: MIT
// Author: pthrasher
// Description: The incoming image appears through a crosshatch of lines spreading from the center
// Tags: pattern, lines, noise
// adapted by gre from https://gist.github.com/pthrasher/04fd9a7de4012cbb03f6

// @param Point the lines spread from
uniform vec2 center; // = vec2(0.5)
uniform float threshold; // = 3.0
uniform float fade_edge; // = 0.1

vec4 transition(vec2 p) {
  float dist = distance(center, p) / threshold;
  vec2 px = floor(p * u_resolution);
  float r = progress - min(hash21(vec2(px.y, 0.0)), hash21(vec2(0.5, px.x)));
  return mix(getFromColor(p), getToColor(p), mix(0.0, mix(step(dist, r), 1.0, smoothstep(1.0-fade_edge, 1.0, progress)), smoothstep(0.0, fade_edge, progress)));    
}
