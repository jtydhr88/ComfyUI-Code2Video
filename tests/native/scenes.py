from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

W, H = 640, 360


def comp(layers, duration=2.0, w=W, h=H, background="#000000", **kw) -> dict:
    return {"v": 1, "kind": "composition", "canvas": {"width": w, "height": h, "fps": 30, "duration": duration,
                                                        "background": background, **kw}, "params": {}, "layers": layers}


def tr(**p):
    return {"v": 1, "kind": "transform", "params": p}


def anim(prop, value):
    return {"v": 1, "kind": "animate", "params": {"property": prop, "value": value}}


def kf(*keys):
    return {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": t, "value": v, **({"easing": e} if e else {})}
                                                             for t, v, e in keys]}}


def enter(preset, duration=0.8, **p):
    return {"v": 1, "kind": "enter", "params": {"preset": preset, "duration": duration, **p}}


def exit_(preset, duration=0.8, **p):
    return {"v": 1, "kind": "exit", "params": {"preset": preset, "duration": duration, **p}}


def shape(chain=(), **p):
    return {"v": 1, "kind": "shape", "params": p, "chain": list(chain)}


def text(t, chain=(), **p):
    return {"v": 1, "kind": "text", "params": {"text": t, **p}, "chain": list(chain)}


def bg(fill):
    return {"v": 1, "kind": "background", "params": {"fill": fill}}


GRAD = {"type": "linear", "angle": 60, "stops": [[0, "#ff006e"], [1, "#3a86ff"]]}


def shapes(media):
    return comp([
        bg({"type": "linear", "angle": 135, "stops": [[0, "#1b263b"], [1, "#3d1b2b"]]}),
        shape([tr(x=0.15, y=0.3)], shape="rect", width=0.18, height=0.3, radius=0.03, fill="#ffd166",
              stroke_width=0.008, stroke_color="#073b4c"),
        shape([tr(x=0.38, y=0.3)], shape="ellipse", width=0.18, height=0.3, fill=GRAD),
        shape([tr(x=0.62, y=0.3)], shape="polygon", sides=6, width=0.16, height=0.3, fill="#06d6a0"),
        shape([tr(x=0.85, y=0.3)], shape="star", points=5, inner_radius=0.45, width=0.18, height=0.32,
              fill="#ef476f", stroke_width=0.006, stroke_color="#ffffff"),
        shape([tr(x=0.25, y=0.75)], shape="line", width=0.3, height=0.1, stroke_width=0.012, stroke_color="#8ecae6"),
        shape([tr(x=0.6, y=0.75)], shape="path", path="M0,1 C0.2,0 0.8,0 1,1 Q0.5,0.6 0,1 Z", width=0.25,
              height=0.25, fill={"type": "radial", "cx": 0.5, "cy": 0.8, "stops": [[0, "#ffffff"], [1, "#8338ec"]]}),
        shape([tr(x=0.88, y=0.75, rotation=20, opacity=0.6)], shape="rect", width=0.15, height=0.2, fill="#ffbe0b"),
    ], duration=1.0)


def transform(media):
    return comp([
        bg({"type": "radial", "cx": 0.3, "cy": 0.4, "stops": [[0, "#22304a"], [1, "#05070c"]]}),
        shape([tr(x=0.2, y=0.3, perspective=2), anim("rotation_y", kf((0, -60, "easeInOutCubic"), (2, 60, None)))],
              shape="rect", width=0.22, height=0.3, radius=0.03, fill=GRAD),
        shape([tr(x=0.5, y=0.3, perspective=1.5), anim("rotation_x", kf((0, 50, "easeInOutSine"), (2, -50, None))),
               anim("rotation", kf((0, 0, None), (2, 30, None)))],
              shape="rect", width=0.22, height=0.3, fill="#ffd166", stroke_width=0.006, stroke_color="#073b4c"),
        shape([tr(x=0.8, y=0.3, anchor=[0, 0]), anim("scale", kf((0, 0.6, "easeOutBack"), (1.5, 1.1, None))),
               anim("params.fill", kf((0, "#06d6a0", None), (2, "rgba(239,71,111,0.6)", None)))],
              shape="star", width=0.12, height=0.2),
        shape([tr(x=0.2, y=0.75, scale=[1.42373, 0.711864], perspective=3)], shape="ellipse", width=0.15,
              height=0.2, fill="#118ab2"),
        shape([tr(x=0.5, y=0.75), anim("x", {"v": 1, "kind": "oscillator", "params": {"frequency": 0.5,
                                                                                    "amplitude": 0.1, "offset": 0.5}}),
               anim("opacity", {"v": 1, "kind": "spring", "params": {"from": 0.2, "to": 1, "stiffness": 120}})],
              shape="rect", width=0.1, height=0.18, fill="#ffffff"),
        shape([tr(x=0.8, y=0.75), anim("rotation", {"v": 1, "kind": "math", "params": {
            "op": "multiply", "a": kf((0, 0, None), (2, 1, None)), "b": 90}})],
              shape="polygon", sides=3, width=0.15, height=0.25, fill="#fb8500"),
    ])


def text_basic(media):
    L = [bg("#101418")]
    rows = [
        ("Inter 400: The quick brown fox jumps", {"font": "Inter", "size": 0.05}),
        ("DISPLAY 900", {"font": "Inter", "size": 0.11, "weight": 900, "color": "#ffd166"}),
        ("BEBAS LETTER SPACED", {"font": "Bebas Neue", "size": 0.08, "letter_spacing": 0.15}),
        ("let x = 42; // -> !=", {"font": "JetBrains Mono", "size": 0.05, "color": "#7fe9ff"}),
    ]
    for i, (t, p) in enumerate(rows):
        L.append(text(t, [tr(x=0.03, y=0.1 + i * 0.13, anchor=[0, 0.5])], align="left", **p))
    L.append(text("中文排版测试：标点挤压，行首行尾禁则。混合 English 与数字 2026。", [tr(x=0.03, y=0.82, anchor=[0, 0.5])],
                  font="\"Noto Sans SC\", sans-serif", size=0.045, max_width=0.5, align="left", line_height=1.4))
    L.append(text("Stroke + Shadow", [tr(x=0.77, y=0.62)], font="Inter", size=0.07, weight=800, color="#ffd166",
                  stroke_width=0.006, stroke_color="#3a0ca3", shadow_color="rgba(0,0,0,0.7)", shadow_blur=0.01,
                  shadow_x=0.006, shadow_y=0.008))
    L.append(text("Right aligned\nsecond line", [tr(x=0.97, y=0.85, anchor=[1, 0.5])], font="Inter", size=0.04,
                  align="right", background="#ffffff22", padding=0.01))
    L.append(text("TYPEWRITER", [tr(x=0.77, y=0.4), enter("typewriter", 1.0)], font="Inter", size=0.06, weight=700))
    return comp(L)


def presets(media):
    names = ["fade", "slideUp", "slideDown", "slideLeft", "slideRight", "scale", "pop", "blurIn", "wipeRight",
             "wipeLeft", "wipeUp", "wipeDown"]
    L = [bg("#14213d")]
    for i, n in enumerate(names):
        x, y = 0.12 + (i % 6) * 0.15, 0.3 + (i // 6) * 0.4
        L.append(shape([tr(x=x, y=y), enter(n, 1.0), exit_(n, 0.6)], shape="rect", width=0.11, height=0.2,
                       fill=GRAD))
    return comp(L)


def media_scene(media):
    return comp([
        bg("#202020"),
        {"v": 1, "kind": "image", "params": {"src": "input:c2v_test_image.png", "width": 0.4, "height": 0.5,
                                            "fit": "cover", "radius": 0.03}, "chain": [tr(x=0.25, y=0.6)]},
        {"v": 1, "kind": "video", "params": {"src": "input:c2v_test_video.mp4", "width": 0.5, "height": 0.5},
         "chain": [tr(x=0.72, y=0.6, rotation=-4)]},
        {"v": 1, "kind": "image", "params": {"src": "input:c2v_test_image.png", "width": 0.2, "height": 0.25,
                                            "fit": "contain"}, "chain": [tr(x=0.5, y=0.15, rotation_y=30,
                                                                            perspective=2)]},
    ], duration=1.5)


def groups(media):
    inner = comp([bg("#264653"), shape([tr(x=0.5, y=0.5), anim("rotation", kf((0, 0, None), (2, 90, None)))],
                                        shape="star", width=0.5, height=0.7, fill="#e9c46a"),
                  text("{{label}}", [tr(x=0.5, y=0.85)], font="Inter", size=0.12, weight=700)],
                 w=320, h=240, duration=2.0)
    inner["params"] = {"label": {"type": "string", "default": "PRE"}}
    return comp([
        bg("#000000"),
        {"v": 1, "kind": "group", "params": {}, "chain": [tr(opacity=0.85), anim("x", kf((0, 0.45, None),
                                                                                         (2, 0.55, None)))],
         "children": [
             shape([tr(x=0.32, y=0.4)], shape="ellipse", width=0.2, height=0.36, fill="#ef476f"),
             shape([tr(x=0.42, y=0.4, blend="screen")], shape="ellipse", width=0.2, height=0.36, fill="#118ab2"),
             shape([tr(x=0.37, y=0.28, blend="multiply")], shape="ellipse", width=0.2, height=0.36,
                   fill="#ffd166")]},
        {"v": 1, "kind": "precomp", "params": {"composition": inner, "values": {"label": "A"}, "fit": "contain"},
         "chain": [tr(x=0.8, y=0.3, scale=0.35)]},
        {"v": 1, "kind": "precomp", "params": {"composition": inner, "fit": "cover"},
         "chain": [tr(x=0.8, y=0.75, scale=0.35, rotation=10), enter("pop", 0.8)]},
    ])


def sequence_presets(media):
    kids = [{**shape([tr(x=0.5, y=0.5)], shape="rect", width=0.6, height=0.6, fill=c), "duration": 1.0}
            for c in ("#e63946", "#2a9d8f", "#e9c46a", "#457b9d")]
    trs = [{"preset": "crossfade", "duration": 0.4}, {"preset": "slideLeft", "duration": 0.4},
           {"preset": "zoom", "duration": 0.4}]
    return comp([bg("#111111"), {"v": 1, "kind": "sequence", "params": {"transitions": trs}, "children": kids}],
                duration=3.0)


def sequence_gl(media):
    kids = [comp_layer(c) for c in ("#e63946", "#2a9d8f")]
    return comp([bg("#111111"), {"v": 1, "kind": "sequence", "params": {"transitions": [
        {"preset": "circleOpen", "duration": 0.8}]}, "children": kids}], duration=1.6)


def comp_layer(color):
    return {"v": 1, "kind": "group", "params": {}, "duration": 1.2, "children": [
        bg(color), shape([tr(x=0.5, y=0.5)], shape="star", width=0.4, height=0.6, fill="#ffffff")]}


def effects_basic(media):
    return comp([
        bg("#1d3557"),
        text("BLUR", [tr(x=0.2, y=0.3), {"v": 1, "kind": "effect", "params": {"name": "blur", "radius": 0.006}}],
             font="Inter", size=0.1, weight=800),
        shape([tr(x=0.5, y=0.3), {"v": 1, "kind": "effect", "params": {"name": "dropShadow"}}], shape="star",
              width=0.15, height=0.25, fill="#ffd166"),
        shape([tr(x=0.8, y=0.3), {"v": 1, "kind": "effect", "params": {"name": "hueRotate", "angle": 120}}],
              shape="rect", width=0.2, height=0.25, fill=GRAD),
        text("GLOW", [tr(x=0.3, y=0.75), {"v": 1, "kind": "effect", "params": {"name": "glow"}}], font="Inter",
             size=0.12, weight=900, color="#ff006e"),
        shape([tr(x=0.75, y=0.75), {"v": 1, "kind": "effect", "params": {"name": "chromaticAberration"}}],
              shape="ellipse", width=0.2, height=0.3, fill="#ffffff"),
    ], duration=1.0)


CSS_BLENDS = ["normal", "multiply", "screen", "overlay", "darken", "lighten", "color-dodge", "color-burn",
              "hard-light", "soft-light", "difference", "exclusion", "linear-dodge", "hue", "saturation", "color",
              "luminosity"]
EXTRA_BLENDS = ["linear-burn", "vivid-light", "pin-light", "linear-light", "hard-mix", "subtract", "divide",
                "grain-extract", "grain-merge"]


def _blends(modes, cols):
    L = [bg({"type": "linear", "angle": 90, "stops": [[0, "#000000"], [0.5, "#808080"], [1, "#ffffff"]]})]
    for i, m in enumerate(modes):
        x, y = 0.08 + (i % cols) * (0.84 / (cols - 1)), 0.2 + (i // cols) * 0.3
        L.append(shape([tr(x=x, y=y, blend=m)], shape="ellipse", width=0.1, height=0.22,
                       fill={"type": "linear", "angle": 0, "stops": [[0, "#ff3b30"], [0.5, "#34c759"],
                                                                      [1, "#0a84ff80"]]}))
    return comp(L, duration=1.0)


def blends_css(media):
    return _blends(CSS_BLENDS, 6)


def blends_extra(media):
    return _blends(EXTRA_BLENDS, 5)


def hold(media):
    return comp([bg("#0b132b"),
                 text("STATIC", [tr(x=0.25, y=0.5)], font="Inter", size=0.1, weight=800),
                 shape([tr(x=0.75, y=0.5), anim("rotation", kf((0, 0, "easeInOutCubic"), (1, 180, None)))],
                       shape="star", width=0.2, height=0.35, fill=GRAD)], duration=2.0)


@dataclass
class Scene:
    build: Callable[[Path], dict]
    times: list[float]
    cls: str
    parity: bool = True
    why: str = ""
    cross_skip: str = ""


SCENES: dict[str, Scene] = {
    "shapes": Scene(shapes, [0.0], "geometry"),
    "transform": Scene(transform, [0.0, 0.5, 1.5], "geometry"),
    "text_basic": Scene(text_basic, [0.3, 1.5], "text"),
    "presets": Scene(presets, [0.3, 0.6, 1.0, 1.7], "geometry"),
    "media": Scene(media_scene, [0.0, 0.5, 1.2], "geometry"),
    "groups": Scene(groups, [0.2, 1.0, 1.9], "geometry"),
    "sequence_presets": Scene(sequence_presets, [0.5, 0.75, 1.5, 2.2], "geometry"),
    "sequence_gl": Scene(sequence_gl, [0.5, 0.8, 1.0], "transition"),
    "effects_basic": Scene(effects_basic, [0.0, 0.5], "effects"),
    "blends_css": Scene(blends_css, [0.0], "geometry"),
    "blends_extra": Scene(blends_extra, [0.0], "geometry"),
    "hold": Scene(hold, [0.0, 1.0, 1.5], "text"),
}


SOURCE: dict[str, str] = {name: "tests/native/scenes.py" for name in SCENES}
OWN_TESTS: set[str] = set()


def _package_scenes() -> None:
    import importlib
    for f in sorted(Path(__file__).parent.glob("scenes_*.py")):
        mod = importlib.import_module(f"tests.native.{f.stem}")
        for name, sc in getattr(mod, "SCENES", {}).items():
            assert name not in SOURCE, f"scene {name} in {f.name} and {SOURCE[name]}"
            SCENES[name] = sc
            SOURCE[name] = f"tests/native/{f.name}"
            if getattr(mod, "OWN_TESTS", False):
                OWN_TESTS.add(name)


_package_scenes()


def media_dir(root: Path) -> Path:
    from tests.media_fixtures import make_image, make_lut, make_video, tint_lut
    d = root / "input"
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "c2v_test_image.png").exists():
        make_image(d / "c2v_test_image.png")
    if not (d / "c2v_test_lut.png").exists():
        make_lut(d / "c2v_test_lut.png", 16, tint_lut)
    if not (d / "c2v_test_video.mp4").exists():
        make_video(d / "c2v_test_video.mp4")
    return d


def resolver_for(root: Path):
    from code2video.media import MediaResolver
    roots = {k: root / k for k in ("input", "output", "temp")}
    for p in roots.values():
        p.mkdir(parents=True, exist_ok=True)
    return MediaResolver(roots, store=root / "store")
