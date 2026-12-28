from __future__ import annotations

import json
from pathlib import Path

from tests.native.scenes import Scene, bg, comp, enter, kf, shape, text, tr

ROOT = Path(__file__).resolve().parents[2]
W, H = 480, 270
GRAD = {"type": "linear", "angle": 120, "stops": [[0, "#1d3557"], [1, "#6a1b4d"]]}
IMG = "input:c2v_test_image.png"


def fx(name, **p):
    return {"v": 1, "kind": "effect", "params": {"name": name, **p}}


def image(chain=(), w=0.55, h=0.6, **p):
    return {"v": 1, "kind": "image", "params": {"src": IMG, "width": w, "height": h, "fit": "fill", **p},
            "chain": list(chain)}


def group(children, chain=(), **kw):
    return {"v": 1, "kind": "group", "params": {}, "chain": list(chain), "children": children, **kw}


def catalogue() -> dict:
    return json.loads((ROOT / "web" / "runtime" / "effects.json").read_text("utf-8"))["effects"]


def gl_transitions() -> dict:
    t = json.loads((ROOT / "web" / "runtime" / "presets.json").read_text("utf-8"))["transitions"]
    return {k: v for k, v in t.items() if v.get("glsl")}


OVERRIDES = {
    "colorMatrix": {"matrix": [0.393, 0.769, 0.189, 0, 0.1, 0.349, 0.686, 0.168, 0, 0, 0.272, 0.534, 0.131, 0, 0,
                               0, 0, 0, 1, 0]},
    "colorCorrection": {"exposure": 0.4, "contrast": 0.2, "saturation": 0.4, "temperature": 0.3},
    "liftGammaGain": {"lift": [0.05, 0, 0.1], "gain": [1.2, 1.0, 0.8]},
    "curves": {"master": [[0, 0], [0.4, 0.25], [0.7, 0.85], [1, 1]], "blue": [[0, 0.2], [1, 0.8]]},
    "lut": {"image": "input:c2v_test_lut.png", "intensity": 0.8},
}
NOISE = {"filmGrain", "scatter", "sliceGlitch", "digitalBlocks", "datamoshSmear", "vhsDistortion", "rgbSplit"}
NOISE_TRANSITIONS = {"glitchResolve"}


def fx_scene(name):
    def build(media):
        return comp([bg(GRAD), shape([tr(x=0.2, y=0.25)], shape="ellipse", width=0.12, height=0.2, fill="#ffd166"),
                     image([tr(x=0.5, y=0.5), fx(name, **OVERRIDES.get(name, {}))])], duration=1.0, w=W, h=H)
    return build


def scene_a():
    return group([bg({"type": "linear", "angle": 90, "stops": [[0, "#e63946"], [1, "#f4a261"]]}),
                  image([tr(x=0.5, y=0.5)])], duration=1.0)


def scene_b():
    return group([bg({"type": "radial", "cx": 0.5, "cy": 0.5, "stops": [[0, "#457b9d"], [1, "#0b132b"]]}),
                  shape([tr(x=0.5, y=0.5)], shape="star", width=0.35, height=0.6, fill="#ffffff")], duration=1.0)


def tr_scene(name):
    def build(media):
        return comp([bg("#000000"), {"v": 1, "kind": "sequence", "params": {"transitions": [
            {"preset": name, "duration": 0.6}]}, "children": [scene_a(), scene_b()]}], duration=1.4, w=W, h=H)
    return build


def fx_order(media):
    return comp([bg(GRAD),
                 image([tr(x=0.3, y=0.5, rotation=-8), fx("dropShadow", x=0.02, y=0.02, blur=0.02),
                        fx("glow", color="#00e5ff"), fx("hueRotate", angle=60), fx("chromaticAberration", intensity=0.01),
                        fx("saturate", amount=1.6)], w=0.4, h=0.5),
                 shape([tr(x=0.75, y=0.5), fx("blur", radius=kf((0, 0.0, None), (1, 0.02, None))),
                        fx("glow", radius=0.03, color="#ff006e")], shape="star", width=0.3, height=0.5, fill="#ffffff")],
                duration=1.0, w=W, h=H)


def fx_svg(media):
    return comp([bg(GRAD),
                 image([tr(x=0.25, y=0.5), fx("colorMatrix", **OVERRIDES["colorMatrix"])], w=0.4, h=0.6),
                 image([tr(x=0.75, y=0.5), fx("turbulentDisplace", amount=0.04, frequency=6, octaves=3)], w=0.4,
                       h=0.6)], duration=1.0, w=W, h=H)


def fx_hold(media):
    return comp([bg("#0b132b"),
                 image([tr(x=0.5, y=0.5), fx("sliceGlitch", hold=4, offset_amount=kf((0, 0.0, None), (1, 0.1, None))),
                        fx("filmGrain", hold=4, amount=0.4)])], duration=1.0, w=W, h=H)


CUSTOM = {
    "glsl": ("// two passes: a horizontal smear, then a mix back with the input and a picture\r\n"
             "vec4 effect(sampler2D tex, vec2 uv, vec2 res) {\r\n"
             "  vec4 s = vec4(0.0);\r\n"
             "  for (int i = -4; i <= 4; i++) s += texture2D(tex, uv + vec2(float(i) * u_amount / res.x, 0.0));\r\n"
             "  return s / 9.0;\r\n"
             "}\r\n"
             "// @pass original\r\n"
             "vec4 effect(sampler2D tex, vec2 uv, vec2 res) {\r\n"
             "  vec4 o = texture2D(u_originalTexture, uv);\r\n"
             "  vec4 p = texture2D(u_picture, uv * 2.0);\r\n"
             "  return mix(texture2D(tex, uv), o, 0.5 + 0.5 * sin(u_time * 3.0)) * u_tint + p * 0.25 * o.a;\r\n"
             "}\r\n"),
    "params": {"amount": {"type": "number", "default": 0.01, "unit": "h"},
               "tint": {"type": "color", "default": "#ffffff"},
               "picture": {"type": "image"}},
    "pad": {"amount": 4},
}


def fx_custom(media):
    return comp([bg(GRAD),
                 shape([tr(x=0.3, y=0.5), {"v": 1, "kind": "effect", "params": {
                     "name": "custom", "shader": CUSTOM, "amount": kf((0, 0.005, None), (1, 0.02, None)),
                     "tint": "#ffd0a0", "picture": IMG}}], shape="star", width=0.3, height=0.55, fill="#ffffff"),
                 image([tr(x=0.72, y=0.5), fx("pixelate"), {"v": 1, "kind": "effect", "params": {
                     "name": "custom", "shader": {"glsl": "vec4 effect(sampler2D t, vec2 uv, vec2 r) {"
                                                          " vec4 c = texture2D(t, uv); return vec4(c.bgr, c.a); }"}}}],
                       w=0.4, h=0.5)], duration=1.0, w=W, h=H)


def adjust(chain, start=None, duration=None):
    out = {"v": 1, "kind": "adjustment", "params": {}, "chain": chain}
    if start is not None:
        out["start"] = start
    if duration is not None:
        out["duration"] = duration
    return out


def adjust_css(media):
    return comp([bg(GRAD), image([tr(x=0.3, y=0.5)], w=0.4, h=0.5),
                 shape([tr(x=0.55, y=0.5, blend="screen")], shape="ellipse", width=0.25, height=0.45, fill="#2a9d8f"),
                 adjust([fx("grayscale"), fx("contrast", amount=1.3)], start=0.3, duration=0.5),
                 shape([tr(x=0.8, y=0.5)], shape="star", width=0.2, height=0.4, fill="#ffd166")],
                duration=1.0, w=W, h=H)


def adjust_masked(media):
    mk = lambda **p: {"v": 1, "kind": "mask", "params": p}  # noqa: E731
    card = shape([tr(x=kf((0, 0.62, None), (1, 0.78, "easeInOutSine")), y=0.6)], shape="rect", width=0.3,
                 height=0.3, radius=0.03, fill="#ffffff")
    return comp([bg(GRAD), image([tr(x=0.35, y=0.5)], w=0.6, h=0.8),
                 text("BEHIND", [tr(x=0.55, y=0.3)], font="Inter", size=0.12, weight=900, color="#ffd166"),
                 adjust([fx("blur", radius=0.02), fx("brightness", amount=1.3),
                         mk(shape="roundedRect", x=0.3, y=0.35, width=0.3, height=0.3, radius=0.03)]),
                 adjust([fx("blur", radius=0.015), mk(mode="layer", source=card)])], duration=1.0, w=W, h=H)


def adjust_gl(media):
    return comp([bg(GRAD),
                 group([image([tr(x=0.3, y=0.5)], w=0.4, h=0.5),
                        adjust([fx("blur", radius=0.004), fx("vignette", intensity=0.9), fx("hueRotate", angle=90)]),
                        shape([tr(x=0.55, y=0.5)], shape="ellipse", width=0.2, height=0.4, fill="#2a9d8f")]),
                 shape([tr(x=0.8, y=0.5)], shape="star", width=0.2, height=0.4, fill="#ffd166"),
                 adjust([fx("sepia", amount=0.6)], start=0.5)], duration=1.0, w=W, h=H)


CODE = ("#version 300 es\nprecision highp float;\nuniform sampler2D u_image0;\nuniform float u_time;\n"
        "uniform float u_wave;\nuniform vec3 u_tint; // default \"#ffc0a0\"\nin vec2 v_texCoord;\nout vec4 fragColor0;\n"
        "void main() {\n  vec2 uv = v_texCoord;\n  uv.x += sin(uv.y * 18.0 + u_time * 4.0) * 0.03 * u_wave;\n"
        "  vec4 c = texture(u_image0, uv);\n  fragColor0 = vec4(c.rgb * u_tint, c.a);\n}\n")
TOY = ("void mainImage(out vec4 fragColor, in vec2 fragCoord) {\n  vec2 uv = fragCoord / iResolution.xy - 0.5;\n"
       "  float r = length(uv);\n  float ring = smoothstep(0.03, 0.0, abs(r - 0.3 - 0.1 * sin(iTime * 3.0)));\n"
       "  fragColor = vec4(vec3(1.0, 0.8, 0.2) * ring, ring);\n}\n")


def shader_layer(name="shader", **p):
    return {"v": 1, "kind": "shader", "params": p, "chain": []}


def shaders(media):
    L = [bg("#000000")]
    for i, pre in enumerate(["gradientFlow", "grid", "noise", "starfield"]):
        s = shader_layer(preset=pre, width=116 / W, height=0.4)
        s["chain"] = [tr(x=0.125 + i * 0.25, y=0.3)]
        L.append(s)
    s = shader_layer(code=CODE, images=[IMG], uniforms={"wave": kf((0, 0, None), (1, 1, "easeInOutSine"))},
                     width=0.35, height=0.4)
    s["chain"] = [tr(x=0.3, y=0.7)]
    t = shader_layer(code=TOY, width=0.3, height=0.4)
    t["chain"] = [tr(x=0.75, y=0.7), fx("glow", color="#ff8800")]
    return comp(L + [s, t], duration=1.0, w=W, h=H)


def sequence_mixed(media):
    a, b = scene_a(), scene_b()
    c = group([bg("#2a9d8f"), text("THREE", [tr(x=0.5, y=0.5), enter("pop", 0.5)], font="Inter", size=0.2,
                                   weight=900)], duration=1.0)
    b["chain"] = [fx("vignette", intensity=0.8)]
    return comp([bg("#000000"), {"v": 1, "kind": "sequence", "params": {"transitions": [
        {"preset": "crossfade", "duration": 0.4}, {"preset": "doorway", "duration": 0.5, "easing": "easeInOutCubic"}]},
        "children": [a, b, c]}], duration=2.1, w=W, h=H)


OWN_TESTS = True
SCENES: dict[str, Scene] = {
    "fx_order": Scene(fx_order, [0.0, 0.6], "effects"),
    "fx_svg": Scene(fx_svg, [0.0], "effects"),
    "fx_hold": Scene(fx_hold, [0.1, 0.5], "effects-noise"),
    "fx_custom": Scene(fx_custom, [0.0, 0.5], "effects"),
    "adjust_css": Scene(adjust_css, [0.1, 0.5], "effects"),
    "adjust_gl": Scene(adjust_gl, [0.2, 0.7], "effects"),
    "adjust_masked": Scene(adjust_masked, [0.0, 0.6], "effects"),
    "shader_layers": Scene(shaders, [0.0, 0.6], "effects"),
    "sequence_mixed": Scene(sequence_mixed, [0.5, 0.8, 1.3, 1.5, 1.9], "transition"),
}
for _n in catalogue():
    SCENES[f"fx_{_n}"] = Scene(fx_scene(_n), [0.5], "effects-noise" if _n in NOISE else "effects")
for _n in gl_transitions():
    SCENES[f"tr_{_n}"] = Scene(tr_scene(_n), [0.55, 0.85], "effects" if _n in NOISE_TRANSITIONS else "transition")

PARITY = {
    "custom_effect": ([0.0, 0.7, 1.4], "effects"),
    "adjustment_grade": ([0.5, 1.5], "effects"),
    "three_scenes_grade": ([0.5, 1.7, 2.2, 3.0, 4.0], "effects"),
    "shader": ([0.0, 1.0, 2.0], "effects"),
    "motion_blur": ([0.5, 1.0], "effects"),
    "bench/b09_glitch_title": ([0.5, 1.5, 2.5, 4.62], "effects-noise"),
}
