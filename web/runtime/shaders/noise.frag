#version 300 es
// Drifting fractal value noise between two colours.
precision highp float;
precision highp int;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_color0; // default "#05070d"
uniform vec3 u_color1; // default "#7fe9ff"
uniform float u_speed; // default 0.15
uniform float u_scale; // default 3.0
uniform float u_contrast; // default 1.4
in vec2 v_texCoord;
out vec4 fragColor0;

float hash(vec3 p) {
    uvec3 v = uvec3(ivec3(p)) * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return float(v.x >> 8u) / 16777216.0;
}

float noise(vec3 x) {
    vec3 i = floor(x), f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
               mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

void main() {
    vec2 p = v_texCoord * vec2(u_resolution.x / u_resolution.y, 1.0) * u_scale;
    vec3 q = vec3(p, u_time * u_speed);
    float v = 0.0, amp = 0.5;
    for (int i = 0; i < 5; i++) {
        v += amp * noise(q);
        q = q * 2.03 + vec3(1.7, 9.2, 0.0);
        amp *= 0.5;
    }
    v = clamp((v - 0.5) * u_contrast + 0.5, 0.0, 1.0);
    fragColor0 = vec4(mix(u_color0, u_color1, v), 1.0);
}
