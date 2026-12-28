// Author: OllyOllyOlly
// License: MIT
// Description: Zooms fast into the outgoing image and out of the incoming one, crossfading at the closest point (changed: up to 4x)
// Tags: zoom, blur

vec2 zoom(vec2 uv, float amount) {
  return 0.5 + ((uv - 0.5) * (1.0 - amount));
}

vec4 transition (vec2 uv) {
  float zoomFrom = 0.75 * smoothstep(0.0, 1.0, progress * 2.0);
  float zoomTo = 0.75 * smoothstep(0.0, 1.0, (1.0 - progress) * 2.0);
  float crossfade = smoothstep(0.4, 0.6, progress);
  return mix(
    getFromColor(zoom(uv, zoomFrom)),
    getToColor(zoom(uv, zoomTo)),
    crossfade
  );
}
