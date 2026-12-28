from __future__ import annotations

from code2video.fonts import font_css
from tests.native import scenes as _base
from tests.native.scenes import Scene, anim, bg, comp, enter, kf, shape, text, tr


def ta(**p):
    return {"v": 1, "kind": "textAnimator", "params": p}


def captions(words, **p):
    return {"v": 1, "kind": "captions", "params": {"words": words, **p}}


GRAD = {"type": "linear", "angle": 90, "stops": [[0, "#ff006e"], [0.5, "#ffbe0b"], [1, "#3a86ff"]]}


def text_scripts(media):
    L = [bg("#14161a")]
    rows = [
        ("Small 11px: Hamburgefonstiv 0123456789", {"font": "Inter", "size": 0.03}),
        ("Kerning AVATAR Ty To Wa", {"font": "Inter", "size": 0.06, "weight": 600}),
        ("Display", {"font": "Inter", "size": 0.2, "weight": 800, "letter_spacing": -0.02}),
        ("tnum 1,111,111 / 9,876,543", {"font": "Inter", "size": 0.045, "font_features": "tnum"}),
        ("Arial Black · Segoe UI", {"font": "Arial Black, Arial, sans-serif", "size": 0.05}),
    ]
    y = 0.08
    for t, p in rows:
        L.append(text(t, [tr(x=0.03, y=y, anchor=[0, 0])], align="left", **p))
        y += p["size"] * 1.35 + 0.02
    L.append(text("汉字排版 Latin 混排，标点「引号」与数字 2026 年。表情 👍🏽 🎉", [tr(x=0.03, y=0.72, anchor=[0, 0])],
                  font="\"Noto Sans SC\", sans-serif", size=0.045, max_width=0.55, align="left", line_height=1.5))
    L.append(text("小字 12px 中文", [tr(x=0.97, y=0.08, anchor=[1, 0])], size=0.033, font="sans-serif", align="right"))
    L.append(text("大字标题", [tr(x=0.97, y=0.2, anchor=[1, 0])], size=0.14, weight=900, font="sans-serif", align="right"))
    L.append(text("Wrapped text breaks at UAX #14 opportunities: e-mail, https://example.com/a/b and (brackets).",
                  [tr(x=0.97, y=0.62, anchor=[1, 0])], font="Inter", size=0.04, max_width=0.36, align="right"))
    return comp(L, duration=1.0)


def text_rtl(media):
    L = [bg("#101820")]
    rows = ["مرحبا بالعالم", "שלום עולם", "Hello عربي 123 world", "גרסה 2.5 של HTML", "(قوس) نص: 42%"]
    for i, t in enumerate(rows):
        L.append(text(t, [tr(x=0.5, y=0.14 + i * 0.17)], font="Segoe UI, sans-serif", size=0.075))
    return comp(L, duration=1.0)


def text_style(media):
    L = [bg("#0d1b2a")]
    L.append(text("GRADIENT", [tr(x=0.27, y=0.14)], font="Inter", size=0.12, weight=900, color=GRAD))
    L.append(text("Radial", [tr(x=0.75, y=0.14)], font="Inter", size=0.12, weight=800,
                  color={"type": "radial", "cx": 0.5, "cy": 0.5, "stops": [[0, "#ffffff"], [1, "#8338ec"]]},
                  background="#ffffff18", padding=0.015))
    L.append(text("HOLLOW", [tr(x=0.27, y=0.36)], font="Bebas Neue", size=0.14, color="transparent",
                  stroke_width=0.004, stroke_color="#e0e1dd", letter_spacing=0.05))
    L.append(text("Shadow", [tr(x=0.75, y=0.36)], font="Inter", size=0.1, weight=700, color=GRAD,
                  shadow_color="rgba(0,0,0,0.8)", shadow_blur=0.012, shadow_x=0.006, shadow_y=0.01))
    L.append(text("Variable weight", [tr(x=0.5, y=0.55), anim("params.variation", kf(
        (0, {"wght": 100}, "easeInOutSine"), (1, {"wght": 900}, "easeInOutSine"), (2, {"wght": 100}, None)))],
        font="Inter", size=0.08, color="#e0e1dd"))
    L.append(text("> render --final", [tr(x=0.05, y=0.72, anchor=[0, 0.5]), enter("typewriter", 1.0, delay=0.2)],
                  font="JetBrains Mono", size=0.06, color="#7fe9ff", caret="bar", caret_blink=0.5, align="left"))
    L.append(text("under_", [tr(x=0.6, y=0.72, anchor=[0, 0.5]), enter("typewriter", 0.8)], font="JetBrains Mono",
                  size=0.06, color="#ffd166", caret="underscore", caret_blink=0, align="left"))
    L.append(text("block", [tr(x=0.85, y=0.72, anchor=[0, 0.5])], font="JetBrains Mono", size=0.06,
                  color="#ef476f", caret="block", caret_color="#ffffff", caret_blink=1.0, align="left"))
    L.append(text("fit to 45% wide", [tr(x=0.27, y=0.9)], font="Inter", size=0.05, auto_fit="scale", fit_width=0.45,
                  weight=700))
    L.append(text("shrink only, never grows", [tr(x=0.76, y=0.9)], font="Inter", size=0.05, auto_fit="shrink",
                  fit_width=0.4))
    return comp(L, duration=2.0)


PATH = "M0.05 0.6 C0.3 0.1, 0.7 1.1, 0.95 0.5"


def text_path(media, color="#ff7b00"):
    L = [bg("#1b1b1e"),
         shape([tr(x=0.5, y=0.6)], shape="path", fill="", path="M0 0.5 C0.278 -0.5, 0.722 1.5, 1 0.5",
               width=0.9, height=0.2, stroke_width=0.002, stroke_color="#555555"),
         text("TEXT ON A PATH · ", [anim("params.path_offset", kf((0, 0, None), (2, 0.5, None)))], font="Inter",
              size=0.05, weight=800, color=color, align="left", path=PATH, path_loop=True),
         text("centred, shifted up", [], font="Inter", size=0.045, color="#7fe9ff", align="center",
              path="M0.1 0.25 Q0.5 0.0 0.9 0.25", path_offset=0.5, path_shift=0.3),
         text("右对齐中文路径", [], font="Noto Sans SC", size=0.05, color="#ffd166", align="right",
              path="M0.1 0.9 L0.9 0.8", path_offset=1.0)]
    return comp(L, duration=2.0)


def text_animator(media):
    L = [bg("#14213d")]
    presets = ["rise", "drop", "fade", "scale", "blur", "rotate", "flip", "wave", "typewriter", "scramble"]
    for i, pr in enumerate(presets):
        x, y = 0.25 + (i % 2) * 0.5, 0.1 + (i // 2) * 0.18
        mode = "loop" if pr == "wave" else "in"
        L.append(text(pr.upper() + " ANIM", [tr(x=x, y=y), ta(split="char", preset=pr, mode=mode, duration=0.5,
                                                              stagger=0.06, seed=3)],
                      font="Inter", size=0.07, weight=800, color="#ffffff"))
    return comp(L, duration=2.0)


def text_markup(media):
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.layers import highlight
    code, color, back = highlight("def area(r):\n    # circle\n    return 3.14 * r ** 2", "python", "github-dark", True)
    L = [bg("#141820")]
    L.append(text('Make <span color="#ffd166" weight="900">every</span> frame <i>count</i>, <u>always</u>',
                  [tr(x=0.5, y=0.12)], font="Inter", size=0.07, color="#e0e1dd", markup=True))
    L.append(text('<span background="#ef476f" color="#ffffff"> hot </span> words '
                  '<span font="Noto Serif SC" size="0.1" color="#7fe9ff">rise</span> in turn',
                  [tr(x=0.5, y=0.33), ta(split="word", preset="rise", duration=0.4, stagger=0.15)],
                  font="Inter", size=0.06, color="#ffffff", markup=True))
    L.append(text(code, [tr(x=0.05, y=0.72, anchor=[0, 0.5]), ta(split="line", preset="fade", duration=0.3,
                                                                  stagger=0.3)],
                  font="JetBrains Mono", size=0.045, color=color, background=back, padding=0.02, align="left",
                  line_height=1.5, markup=True))
    return comp(L, duration=2.0)


def text_animator_units(media):
    L = [bg("#1d1d2b")]
    L.append(text("words scale from the centre", [tr(x=0.5, y=0.12), ta(split="word", preset="scale",
                                                                          duration=0.5, stagger=0.12,
                                                                          order="center", easing="easeOutBack")],
                  font="Inter", size=0.06, color="#ffd166"))
    L.append(text("A long line that wraps into lines, each one sliding in on its own",
                  [tr(x=0.5, y=0.38), ta(split="line", preset="none", duration=0.6, stagger=0.3,
                                         properties={"dx": [-2, 0], "opacity": [0, 1]}, easing="easeOutCubic")],
                  font="Inter", size=0.05, color="#7fe9ff", max_width=0.6))
    L.append(text("HOLLOW", [tr(x=0.27, y=0.65), ta(split="char", preset="none", duration=0.15, stagger=0.08,
                                                     delay=0.3, properties={"fill_opacity": [1, 0]},
                                                     easing="linear")],
                  font="Bebas Neue", size=0.16, color="#ffffff", stroke_width=0.003, stroke_color="#ffffff"))
    L.append(text("Rand", [tr(x=0.73, y=0.65), ta(split="char", preset="none", duration=0.6, stagger=0.1,
                                                   order="random", seed=7, properties={
                                                       "dy": [[-2, 2], 0], "rotation": [[-90, 90], 0],
                                                       "opacity": [0, 1]})],
                  font="Inter", size=0.12, weight=900, color=GRAD))
    L.append(text("Gradient travels", [tr(x=0.5, y=0.88), ta(split="char", preset="rise", duration=0.5,
                                                               stagger=0.05, mode="loop")],
                  font="Inter", size=0.07, weight=800, color=GRAD))
    return comp(L, duration=2.0)


def text_animator_3d(media):
    L = [bg("#111111")]
    L.append(text("UNIT SPACE", [tr(x=0.5, y=0.2), ta(split="char", preset="flip", duration=0.8, stagger=0.08)],
                  font="Inter", size=0.11, weight=900, color="#ffffff"))
    L.append(text("翻转归位", [tr(x=0.5, y=0.5), ta(split="char", preset="none", duration=0.9, stagger=0.2,
                                                order="random", seed=3, easing="easeOutCubic", space="layer",
                                                perspective=8,
                                                properties={"rotation_y": [-180, 0], "z": [-3, 0],
                                                            "opacity": [0, 1]})],
                  font="Noto Sans SC", size=0.14, weight=700, color="#f5f5f5"))
    L.append(text("PATH WAVE · PATH WAVE · ", [ta(split="char", preset="wave", mode="loop", duration=0.4,
                                                   stagger=0.05)],
                  font="Inter", size=0.05, weight=700, color="#ffd166", align="left",
                  path="M0.05 0.85 Q0.5 0.65 0.95 0.85"))
    return comp(L, duration=2.0)


def captions_modes(media):
    words = [{"text": "Charts", "start": 0.1, "end": 0.5}, {"text": "that", "start": 0.5, "end": 0.7},
             {"text": "count", "start": 0.7, "end": 1.1}, {"text": "and", "start": 1.3, "end": 1.45},
             {"text": "captions", "start": 1.45, "end": 1.9}, {"text": "that", "start": 1.9, "end": 2.05},
             {"text": "follow", "start": 2.05, "end": 2.4}, {"text": "the", "start": 2.4, "end": 2.5},
             {"text": "voice", "start": 2.5, "end": 2.9}]
    cn = [{"text": "你好", "start": 0.2, "end": 0.8}, {"text": "字幕", "start": 0.8, "end": 1.4},
          {"text": "逐词", "start": 1.4, "end": 2.0}, {"text": "高亮", "start": 2.0, "end": 2.7}]
    return comp([
        bg("#141b24"),
        captions(words, font="Inter", size=0.07, color="#ffffff", highlight="karaoke", highlight_color="#ffd60a",
                 position="bottom", stroke_width=0.004, stroke_color="#000000", max_chars=20),
        captions(cn, font="Noto Sans SC", size=0.08, color="#e0e6ff", highlight="pop", highlight_color="#7fe9ff",
                 position="top", background="#00000099"),
        captions(words, font="Inter", size=0.045, weight=600, color="#bbbbbb", highlight="color",
                 highlight_color="#ff5a5f", position="center", uppercase=True, max_chars=0, max_width=0.4,
                 letter_spacing=0.05, align="left", background={"type": "linear", "angle": 90, "stops": [
                     [0, "#33415588"], [1, "#11182788"]]}, radius=0.02),
    ], duration=3.0)


def captions_marker(media):
    words = [{"text": "every", "start": 0.1, "end": 0.4}, {"text": "road", "start": 0.4, "end": 0.75},
             {"text": "leads", "start": 0.75, "end": 1.0}, {"text": "back", "start": 1.0, "end": 1.3},
             {"text": "to", "start": 1.3, "end": 1.45}, {"text": "you", "start": 1.45, "end": 1.9}]
    return comp([
        bg("#2b3440"),
        captions(words, font="Inter", size=0.09, weight=800, color="#ffffff", highlight="marker",
                 marker_colors=["#b44fe0", "#3fb8a0", "#d9c94a"], position="center", max_chars=14,
                 shadow_color="rgba(0,0,0,0.5)", shadow_blur=0.006),
        captions(words, font="Noto Sans SC", size=0.06, color="#1b1b1b", highlight="marker",
                 highlight_color="#ffd60a", position="bottom", max_chars=40, shadow_color=""),
    ], duration=2.0)


def captions_leave(media):
    words = [{"text": "let's", "start": 0.1, "end": 0.35}, {"text": "start", "start": 0.35, "end": 0.6},
             {"text": "creating", "start": 0.6, "end": 0.9}, {"text": "REELS", "start": 1.3, "end": 1.6}]
    return comp([
        bg("#2b3440"),
        captions(words[:3], font="Inter", size=0.09, weight=800, color="#ffffff", highlight="marker",
                 marker_colors=["#b44fe0", "#3fb8a0", "#d9c94a"], position="top", max_chars=14, linger=0.6,
                 leave="words", stroke_width=0.003, shadow_color="rgba(0,0,0,0.5)", shadow_blur=0.006),
        captions(words, font="Inter", size=0.1, weight=900, color="#ffffff", highlight="pop", highlight_color="#ffffff",
                 pop_from=0.6, pop_scale=1.0, max_chars=1, position="bottom", stroke_width=0.004, shadow_color=""),
    ], duration=2.0)


def text_morph(media):
    mm = lambda kind: {"v": 1, "kind": kind, "params": {"preset": "morph", "duration": 0.35}}  # noqa: E731
    a = {**text("Make it simple.", [tr(), mm("exit")], font="Nunito", size=0.15, weight=900, color="#0b0b0d"),
         "start": 0.0, "duration": 1.0}
    b = {**text("Ship it sooner.", [tr(), mm("enter")], font="Nunito", size=0.15, weight=900, color="#0b0b0d"),
         "start": 0.65}
    g = {"v": 1, "kind": "group", "params": {}, "children": [a, b], "chain": [
        {"v": 1, "kind": "effect", "params": {"name": "colorMatrix", "matrix": [1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0,
                                                                                  0, 0, 0, 30, -15]}}]}
    return comp([bg("#fdfdfc"), g], duration=1.5)


def text_perspective(media):
    turn = [anim("rotation_y", kf((0, -55, "easeInOutSine"), (2, 55, None)))]
    L = [bg("#10141c")]
    for i, (size, extra) in enumerate(((0.03, {}), (0.045, {"stroke_width": 0.002, "stroke_color": "#ff006e"}),
                                       (0.07, {"shadow_color": "rgba(0,0,0,0.9)", "shadow_blur": 0.01,
                                               "shadow_x": 0.005, "shadow_y": 0.008}))):
        L.append(text(f"Turning text {size} AVATAR 0123", [tr(x=0.5, y=0.2 + 0.28 * i, perspective=1.5)] + turn,
                      font="Inter", size=size, weight=600, **extra))
    L.append(text("tilt", [tr(x=0.85, y=0.5, perspective=1.2),
                           anim("rotation_x", kf((0, 60, None), (2, -60, None)))], font="Inter", size=0.05))
    return comp(L, duration=2.0)


KERN_WHY = ("characters as Text Animator units keep their kerning natively; Chrome drops it between inline blocks, "
            "so words differ by a few pixels in width (port plan 1.3); test_text.py compares with that allowance")
KERNING = {"text_animator": {"ssim": 0.94, "mean": 4.5}, "text_animator_3d": {"ssim": 0.955, "mean": 2.5}}
KERNING_CROSS = {"text_animator": {"ssim4": 0.96, "mean": 5.5}, "text_animator_3d": {"ssim4": 0.98, "mean": 2.5}}

def text_faces(media):
    L = [bg("#f4efe6")]
    rows = [("Ship Video From HTML", {"font": "EB Garamond", "weight": 600}),
            ("Built for what's next.", {"font": "Nunito", "weight": 900}),
            ("ENGAGING WORDS", {"font": "Montserrat", "weight": 900}),
            ("start creating", {"font": "Kaushan Script"})]
    for i, (t, p) in enumerate(rows):
        L.append(text(t, [tr(x=0.5, y=0.14 + i * 0.24)], size=0.1, color="#1d1a16", **{**p, "font": font_css(p["font"])}))
    return comp(L, duration=1.0)


SCENES = {
    "text_scripts": Scene(text_scripts, [0.0], "text", cross_skip="needs Arial Black, Segoe UI and Segoe UI Emoji, Windows system fonts"),
    "text_rtl": Scene(text_rtl, [0.0], "text", cross_skip="needs Segoe UI's Arabic and Hebrew; no bundled font covers them"),
    "text_style": Scene(text_style, [0.0, 0.7, 1.6], "text"),
    "text_path": Scene(text_path, [0.0, 1.0], "text"),
    "text_path_gradient": Scene(lambda media: text_path(media, GRAD), [0.0, 1.0], "text", parity=False,
                                why="Chrome draws a gradient on text on a path with stray unturned glyphs "
                                    "(background-clip: text on the element and on turned spans); native colours "
                                    "each glyph by its place"),
    "text_animator": Scene(text_animator, [0.15, 0.5, 1.5], "text", parity=False, why=KERN_WHY),
    "text_animator_units": Scene(text_animator_units, [0.3, 0.8, 1.9], "text"),
    "text_markup": Scene(text_markup, [0.3, 0.9, 1.9], "text"),
    "text_animator_3d": Scene(text_animator_3d, [0.3, 0.7, 1.9], "text", parity=False, why=KERN_WHY),
    "captions_modes": Scene(captions_modes, [0.3, 0.9, 1.6, 2.6], "text"),
    "captions_marker": Scene(captions_marker, [0.2, 0.5, 1.12, 1.95], "text"),
    "text_perspective": Scene(text_perspective, [0.0, 0.6, 1.0, 1.7], "text"),
    "text_faces": Scene(text_faces, [0.0], "text"),
    "text_morph": Scene(text_morph, [0.5, 0.74, 0.83, 0.9, 1.2], "text"),
    "captions_leave": Scene(captions_leave, [0.62, 1.0, 1.15, 1.33, 1.38], "text"),
}

PARITY = {"captions_karaoke": ([0.5, 1.0, 2.0, 2.8], "text"), "shapes_text_style": ([0.2, 0.8, 1.5, 2.9], "text")}
EXAMPLE_KERNING = {"anim_text_animator": {"times": [0.3, 1.0, 2.0, 2.9], "ssim": 0.95, "mean": 3.0}}
EXAMPLE_KERNING_CROSS = {"anim_text_animator": {"ssim4": 0.95, "mean": 4.5}}


def _refs() -> None:
    import subprocess
    import tempfile
    from pathlib import Path

    from code2video.render import render_frames
    from code2video.render.chrome import find_chrome
    from tests.comfy_server import ComfyServer
    from tests.native import harness as Hn
    from tests.native.api_frames import frames_via_prompt, upload_test_media
    from tests.native.scenes import media_dir, resolver_for
    root = Path(__file__).resolve().parents[2]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True,
                            text=True).stdout.strip()
    meta = {"commit": commit, "chrome": Path(find_chrome()).parent.name, "cls": "text"}
    tmp = Path(tempfile.mkdtemp(prefix="c2v-refs-"))
    media_dir(tmp)
    for name in KERNING:
        sc = SCENES[name]
        imgs = render_frames(sc.build(tmp), sc.times, backend="chrome", resolver=resolver_for(tmp)).images
        Hn.save_refs(name, sc.times, imgs, {**meta, "source": "tests/native/scenes_text.py"})
        print("refs", name)
    srv = ComfyServer(base=tmp / "comfy").start()
    try:
        upload_test_media(srv, tmp)
        for name, e in EXAMPLE_KERNING.items():
            imgs = frames_via_prompt(srv, name, e["times"], "chrome", tmp)
            Hn.save_refs(name, e["times"], imgs, {**meta, "source": f"examples/api/{name}.json"})
            print("refs", name)
    finally:
        srv.stop()


if __name__ == "__main__":
    _refs()
