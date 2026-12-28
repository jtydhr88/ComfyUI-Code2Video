#version 300 es
// Slowly flowing blend of three colours (domain-warped waves).
precision highp float;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_color0; // default "#0b1026"
uniform vec3 u_color1; // default "#3a0ca3"
uniform vec3 u_color2; // default "#4cc9f0"
uniform float u_speed; // default 0.25
uniform float u_scale; // default 1.6
in vec2 v_texCoord;
out vec4 fragColor0;

void main() {
    vec2 p = (v_texCoord - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0) * u_scale;
    float t = u_time * u_speed;
    for (int i = 1; i < 5; i++) {
        float fi = float(i);
        p += vec2(0.55 / fi * sin(fi * p.y + t + 0.3 * fi), 0.45 / fi * cos(fi * p.x + t * 1.3 + 0.7 * fi));
    }
    float a = 0.5 + 0.5 * sin(p.x + p.y);
    float b = 0.5 + 0.5 * cos(p.x * 0.8 - p.y * 1.2 + t);
    vec3 c = mix(u_color0, u_color1, smoothstep(0.0, 1.0, a));
    c = mix(c, u_color2, smoothstep(0.55, 1.0, b) * 0.85);
    fragColor0 = vec4(c, 1.0);
}
