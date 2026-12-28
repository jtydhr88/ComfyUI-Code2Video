from __future__ import annotations

NEVER = 99999.0
SCHEMA_VERSION = 1
SUPPORTED_VERSIONS = (1,)

TYPE_COMPOSITION = "C2V_COMPOSITION"
TYPE_LAYER = "C2V_LAYER"
TYPE_ANIM_VALUE = "C2V_ANIM_VALUE"
TYPE_OBJECT3D = "C2V_OBJECT3D"
TYPE_AUDIO_TRACK = "C2V_AUDIO_TRACK"
TYPE_PARAMS = "C2V_PARAMS"

BLEND_MODES = (
    "normal", "multiply", "screen", "overlay", "darken", "lighten", "color-dodge", "color-burn", "hard-light",
    "soft-light", "difference", "exclusion", "linear-dodge", "linear-burn", "vivid-light", "pin-light",
    "linear-light", "hard-mix", "subtract", "divide", "grain-extract", "grain-merge", "hue", "saturation", "color",
    "luminosity",
)
BLEND_CSS = {m: m for m in BLEND_MODES[:12] + BLEND_MODES[22:]} | {"linear-dodge": "plus-lighter"}
HASH_GLSL = """
vec3 c2vHashWrap(vec3 v) { return v - floor(v * 0.000244140625) * 4096.0; }
vec3 c2vHashRound(vec3 v) {
  v = c2vHashWrap(v * vec3(1229.0, 2741.0, 3517.0) + 1013.0);
  v.x = c2vHashWrap(vec3(v.x + v.y * v.z)).x;
  v.y = c2vHashWrap(vec3(v.y + v.z * v.x)).x;
  v.z = c2vHashWrap(vec3(v.z + v.x * v.y)).x;
  vec3 h = floor(v * 0.015625);
  return h + (v - h * 64.0) * 64.0;
}
vec3 c2vHash(vec2 p) {
  vec2 k = floor(p * 4096.0 + 0.5);
  vec2 n = floor(k * 0.000244140625);
  vec2 m = floor(n * 0.000244140625);
  vec2 f = k - n * 4096.0, c = n - m * 4096.0;
  vec3 v = c2vHashRound(vec3(f, c.x));
  v = c2vHashRound(c2vHashRound(c2vHashWrap(v + c2vHashWrap(vec3(c.y, m)))));
  return (v * 4096.0 + v.yzx) * 0.000000059604644775390625;
}
float hash21(vec2 p) { return c2vHash(p).x; }
vec2 hash22(vec2 p) { return c2vHash(p).xy; }
vec2 c2vSeed(float seed) { return floor(hash22(vec2(seed, 0.0)) * 4096.0); }
"""
BLEND_GLSL = {
    "linear-burn": "return i + l - 1.0;",
    "vivid-light": "if (l <= 0.5) { if (i >= 1.0) return 1.0; if (2.0 * l <= 1e-6) return 0.0; "
                   "return max(1.0 - (1.0 - i) / (2.0 * l), 0.0); } "
                   "if (i <= 0.0) return 0.0; if (2.0 * (1.0 - l) <= 1e-6) return 1.0; "
                   "return min(i / (2.0 * (1.0 - l)), 1.0);",
    "pin-light": "return l > 0.5 ? max(i, 2.0 * (l - 0.5)) : min(i, 2.0 * l);",
    "linear-light": "return i + 2.0 * l - 1.0;",
    "hard-mix": "return i + l < 1.0 ? 0.0 : 1.0;",
    "subtract": "return max(i - l, 0.0);",
    "divide": "return clamp(i / max(l, 1e-6), 0.0, 1.0);",
    "grain-extract": "return i - l + 0.5;",
    "grain-merge": "return i + l - 0.5;",
}

_PENNER = ("Sine", "Quad", "Cubic", "Quart", "Quint", "Expo", "Circ", "Back", "Elastic", "Bounce")
EASINGS = ("linear", "hold", "step", "ease", "easeIn", "easeOut", "easeInOut") + tuple(
    f"ease{d}{n}" for n in _PENNER for d in ("In", "Out", "InOut"))

FIT_MODES = ("contain", "cover", "fill", "none")
PARAM_VALUE_TYPES = ("number", "int", "string", "color", "bool", "json")
TEXT_ALIGN = ("left", "center", "right")
SHAPES = ("rect", "ellipse", "polygon", "star", "line", "path", "text", "math")
