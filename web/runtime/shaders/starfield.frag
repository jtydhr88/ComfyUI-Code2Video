#version 300 es
// Stars flying toward the viewer, in layers of depth.
precision highp float;
precision highp int;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_background; // default "#02030a"
uniform vec3 u_star; // default "#ffffff"
uniform float u_speed; // default 0.35
uniform float u_density; // default 1.0
in vec2 v_texCoord;
out vec4 fragColor0;

float hash(vec2 p, float layer) {
    uvec3 v = uvec3(ivec3(p, layer)) * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return float(v.x >> 8u) / 16777216.0;
}

float layer(vec2 uv, float seed) {
    vec2 gv = fract(uv) - 0.5, id = floor(uv);
    float s = 0.0;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        vec2 o = vec2(x, y);
        float n = hash(id + o, seed);
        if (n > 0.35 * u_density + 0.3) continue;
        vec2 p = o + vec2(n, fract(n * 34.0)) - 0.5;
        float d = length(gv - p);
        float size = fract(n * 345.32) * 0.06 + 0.01;
        s += smoothstep(size, 0.0, d) * (0.4 + 0.6 * fract(n * 71.0));
    }
    return s;
}

void main() {
    vec2 uv = (v_texCoord - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0);
    vec3 col = u_background;
    float t = u_time * u_speed;
    for (int i = 0; i < 4; i++) {
        float depth = fract(float(i) / 4.0 + t);
        float scale = mix(18.0, 0.6, depth);
        float fade = depth * smoothstep(1.0, 0.85, depth);
        col += u_star * layer(uv * scale + float(i) * 17.3, float(i)) * fade;
    }
    fragColor0 = vec4(col, 1.0);
}
