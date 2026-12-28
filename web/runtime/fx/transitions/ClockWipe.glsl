// Author: Fernando Kuteken
// License: MIT
// Description: A wipe that sweeps around the center from a starting angle
// Tags: wipe, radial, clock
// Changed for Code2Video: smoothness, the soft edge of gl-transitions RadialWipe by Xaychru (License: MIT)

#define PI 3.141592653589

// @range(0, 360) Angle where the wipe starts, in degrees
uniform float starting_angle; // = 90
uniform float smoothness; // = 0

vec4 transition (vec2 uv) {
  
  float offset = starting_angle * PI / 180.0;
  float angle = atan(uv.y - 0.5, uv.x - 0.5) + offset;
  float normalizedAngle = (angle + PI) / (2.0 * PI);
  
  normalizedAngle = normalizedAngle - floor(normalizedAngle);

  if (smoothness > 0.0) {
    return mix(
      getToColor(uv),
      getFromColor(uv),
      smoothstep(0.0, smoothness, normalizedAngle * 2.0 * PI + smoothness - progress * (2.0 * PI + smoothness))
      );
  }

  return mix(
    getFromColor(uv),
    getToColor(uv),
    step(normalizedAngle, progress)
    );
}
