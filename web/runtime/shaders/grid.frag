#version 300 es
// Retro perspective grid floor scrolling toward the viewer, with a glowing horizon.
precision highp float;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_sky; // default "#0b0420"
uniform vec3 u_line; // default "#ff2fd6"
uniform vec3 u_glow; // default "#ffb000"
uniform float u_speed; // default 0.6
uniform float u_density; // default 8.0
uniform float u_horizon; // default 0.42
in vec2 v_texCoord;
out vec4 fragColor0;

void main() {
    vec2 uv = v_texCoord;
    float aspect = u_resolution.x / u_resolution.y;
    vec3 col = u_sky * (0.6 + 0.8 * uv.y);
    float h = u_horizon;
    col += u_glow * exp(-abs(uv.y - h) * 18.0) * 0.8;
    if (uv.y < h) {
        float depth = h - uv.y;
        float z = 0.35 / max(depth, 1e-4);
        float x = (uv.x - 0.5) * aspect * z;
        vec2 g = vec2(x, z + u_time * u_speed) * u_density * 0.25;
        vec2 d = abs(fract(g) - 0.5) / fwidth(g);
        float line = 1.0 - clamp(min(d.x, d.y), 0.0, 1.0);
        float fade = smoothstep(0.0, 0.15, depth);
        col = mix(u_sky * 0.4, col, 0.3) + u_line * line * fade * 1.2;
    }
    fragColor0 = vec4(col, 1.0);
}
