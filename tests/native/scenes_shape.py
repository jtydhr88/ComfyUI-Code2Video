from __future__ import annotations

from tests.native.scenes import Scene, anim, bg, comp, enter, exit_, kf, shape, tr

OUT = dict(fill="", stroke_color="#ffffff")
SQUARE = "M0.1 0.1 L0.9 0.1 L0.9 0.9 L0.1 0.9 Z"
TRI = "M0.5 0.02 L0.98 0.92 L0.02 0.92 Z"
STAR = "M0.5 0 L0.62 0.36 L1 0.38 L0.7 0.6 L0.8 1 L0.5 0.76 L0.2 1 L0.3 0.6 L0 0.38 L0.38 0.36 Z"
CIRCLE = "M0.5 0 C0.78 0, 1 0.22, 1 0.5 C1 0.78, 0.78 1, 0.5 1 C0.22 1, 0 0.78, 0 0.5 C0 0.22, 0.22 0, 0.5 0 Z"
LOOP = ("M0.5 0.5 C0.9 0.62, 1.0 0.12, 0.72 0.06 C0.42 0.0, 0.3 0.5, 0.6 0.74 C0.82 0.92, 0.24 1.0, 0.12 0.72 "
        "C0.02 0.46, 0.3 0.44, 0.5 0.5 Z")
ROUNDTRI = "M0.3 0.22 Q0.3 0.1 0.4 0.16 L0.8 0.42 Q0.9 0.5 0.8 0.58 L0.4 0.84 Q0.3 0.9 0.3 0.78 Z"
DOT = ("M0.5 0.1 C0.72 0.1, 0.9 0.28, 0.9 0.5 C0.9 0.72, 0.72 0.9, 0.5 0.9 C0.28 0.9, 0.1 0.72, 0.1 0.5 "
       "C0.1 0.28, 0.28 0.1, 0.5 0.1 Z")


def lin(angle, *stops):
    return {"type": "linear", "angle": angle, "stops": [list(s) for s in stops]}


def shapes_trim(media):
    two = "M0 0.2 L1 0.2 M0 0.8 L1 0.8"
    return comp([
        bg("#101820"),
        shape([tr(x=0.15, y=0.25)], shape="rect", width=0.2, height=0.3, radius=0.04, stroke_width=0.014,
              trim_end=0.5, **OUT),
        shape([tr(x=0.38, y=0.25)], shape="ellipse", width=0.18, height=0.3, stroke_width=0.014, trim_start=0.8,
              trim_end=0.3, trim_offset=0.6, line_cap="round", fill="#ff006e55", stroke_color="#ffbe0b"),
        shape([tr(x=0.62, y=0.25)], shape="path", path=two, width=0.18, height=0.3, stroke_width=0.014, trim_end=0.6,
              **OUT),
        shape([tr(x=0.85, y=0.25)], shape="path", path=two, width=0.18, height=0.3, stroke_width=0.014, trim_end=0.6,
              trim_mode="simultaneous", line_cap="square", fill="", stroke_color="#8ecae6"),
        shape([tr(x=0.15, y=0.72)], shape="star", points=5, inner_radius=0.45, width=0.2, height=0.34,
              stroke_width=0.02, line_join="miter", **OUT),
        shape([tr(x=0.38, y=0.72)], shape="star", points=5, inner_radius=0.45, width=0.2, height=0.34,
              stroke_width=0.02, line_join="round", fill="", stroke_color="#06d6a0"),
        shape([tr(x=0.62, y=0.72)], shape="polygon", sides=6, width=0.2, height=0.34, stroke_width=0.016,
              line_join="bevel", dash=[0.04, 0.02, 0.01], dash_offset=0.01, line_cap="round", fill="",
              stroke_color="#ffd166"),
        shape([tr(x=0.85, y=0.72)], shape="path", path="M0 1 C0.2 -0.5, 0.8 1.5, 1 0", width=0.2, height=0.3,
              stroke_width=0.012, dash=[0.03, 0.015], line_cap="butt", trim_start=0.1, trim_end=0.9, **OUT),
    ], duration=1.0)


def shapes_trim_anim(media):
    return comp([
        bg("#111418"),
        shape([tr(x=0.27, y=0.3), anim("params.trim_end", kf((0.1, 0, "easeInOutCubic"), (1.6, 1, None)))],
              shape="path", path="M0 0.9 C0.25 -0.4, 0.75 1.4, 1 0.1", width=0.42, height=0.35, stroke_width=0.012,
              line_cap="round", fill="", stroke_color=lin(90, (0, "#ff5f6d"), (1, "#ffc371"))),
        shape([tr(x=0.75, y=0.3), anim("params.dash_offset", kf((0, 0, None), (2, -0.3, None))),
               enter("draw", 1.2)], shape="rect", width=0.28, height=0.4, radius=0.04, stroke_width=0.006,
              dash=[0.03, 0.015], line_cap="round", fill="", stroke_color="#7fe9ff"),
        shape([tr(x=0.27, y=0.75), anim("params.trim_offset", kf((0, 0, None), (2, 1.25, None)))],
              shape="ellipse", width=0.16, height=0.3, stroke_width=0.016, trim_end=0.3, line_cap="round", **OUT),
        shape([tr(x=0.75, y=0.75), enter("draw", 0.8, easing="linear"), exit_("draw", 0.6)], shape="star",
              points=6, inner_radius=0.5, width=0.2, height=0.34, stroke_width=0.01, fill="#3a86ff55",
              stroke_color="#3a86ff", line_join="round"),
    ], duration=2.0)


def shapes_morph(media):
    path_kf = kf((0.2, CIRCLE, "easeInOutCubic"), (0.9, TRI, "easeInOutCubic"), (1.6, STAR, None))
    loop_kf = kf((0.2, LOOP, "easeInOutCubic"), (1.0, ROUNDTRI, "easeInOutCubic"), (1.6, DOT, None))
    return comp([
        bg("#f2efe9"),
        shape([tr(x=0.27, y=0.5), anim("params.path", path_kf)], shape="path", path=CIRCLE, width=0.3,
              height=0.53, fill="#e63946", stroke_width=0.008, stroke_color="#1d3557", line_join="round"),
        shape([tr(x=0.72, y=0.5), anim("params.path", loop_kf),
               anim("params.fill", kf((0.4, "#11111100", None), (1.0, "#111111", None), (1.4, "#e63946", None))),
               anim("params.stroke_width", kf((1.0, 0.008, None), (1.4, 0, None)))],
              shape="path", path=LOOP, width=0.3, height=0.53, fill="#11111100", stroke_width=0.008,
              stroke_color="#111111", line_cap="round", line_join="round"),
    ], duration=2.0)


def shapes_gradients(media):
    conic = {"type": "conic", "angle": 30, "cx": 0.4, "cy": 0.6,
             "stops": [[0, "#ff0000"], [0.33, "#00ff00"], [0.66, "#0000ff"], [1, "#ff0000"]]}
    return comp([
        bg({"type": "conic", "angle": 0, "stops": [[0, "#1b263b"], [0.5, "#3d1b2b"], [1, "#1b263b"]]}),
        shape([tr(x=0.15, y=0.3)], shape="ellipse", width=0.2, height=0.36, fill=conic),
        shape([tr(x=0.4, y=0.3)], shape="ellipse", width=0.2, height=0.36, fill="", stroke_width=0.03,
              stroke_color={"type": "conic", "stops": [[0, "#ff0000"], [0.5, "#00ff00"], [1, "#ff0000"]]}),
        shape([tr(x=0.65, y=0.3)], shape="rect", width=0.2, height=0.36, radius=0.03, fill="", stroke_width=0.02,
              stroke_color={"type": "radial", "cx": 0.2, "cy": 0.2, "stops": [[0, "#ffffff"], [1, "#8338ec"]]}),
        shape([tr(x=0.88, y=0.3)], shape="star", points=5, width=0.2, height=0.36, fill=lin(
            0, (0, "#ffbe0b"), (0.5, "#fb5607"), (1, "#3a86ff80"))),
        shape([tr(x=0.25, y=0.75), anim("params.fill", kf((0, lin(0, (0, "#ff006e"), (1, "#3a86ff")), "linear"),
                                                         (2, lin(180, (0, "#06d6a0"), (1, "#ffd166")), None)))],
              shape="rect", width=0.35, height=0.36, radius=0.02, fill="#000"),
        shape([tr(x=0.72, y=0.75), anim("params.fill.angle", kf((0, 0, None), (2, 360, None))),
               anim("params.fill.stops.1.0", kf((0, 0.2, None), (2, 0.8, None)))],
              shape="ellipse", width=0.22, height=0.38, fill={"type": "conic", "angle": 0, "stops": [
                  [0, "#ffffff"], [0.5, "#ef476f"], [1, "#ffffff"]]}),
    ], duration=2.0)


def shapes_text(media):
    return comp([
        bg("#0b132b"),
        shape([tr(x=0.27, y=0.2)], shape="text", text="Fill", font="Inter", font_size=0.16, weight=800,
              fill=lin(90, (0, "#ff006e"), (1, "#ffbe0b"))),
        shape([tr(x=0.73, y=0.2)], shape="text", text="HOLLOW", font="Bebas Neue", font_size=0.18,
              letter_spacing=0.05, fill="", stroke_width=0.005, stroke_color="#7fe9ff"),
        shape([tr(x=0.5, y=0.5), anim("params.trim_end", kf((0, 0, None), (1.5, 1, None)))], shape="text",
              text="Write on", font="Inter", font_size=0.17, weight=700, fill="", stroke_width=0.004,
              stroke_color="#ffd166", line_join="round"),
        shape([tr(x=0.5, y=0.82), enter("draw", 1.6, easing="linear")], shape="text", text="Draw 2026",
              font="Inter", font_size=0.14, weight=700, fill="#ffffff22", stroke_width=0.003, stroke_color="#ffffff",
              line_join="round"),
    ], duration=2.0)


def shapes_math(media):
    eq = r"\sum_{n=1}^{\infty} \frac{1}{n^2} = \textcolor{#ffd166}{\frac{\pi^2}{6}}"
    mat = r"\class{m}{\begin{pmatrix} a & b \\ c & d \end{pmatrix}} \class{v}{\begin{pmatrix} x \\ y \end{pmatrix}}"
    return comp([
        bg("#0b132b"),
        shape([tr(x=0.27, y=0.3), enter("draw", 1.6, easing="linear")], shape="math", text=eq, font_size=0.1,
              fill="#ffffff", stroke_width=0.002, stroke_color="#ffffff"),
        shape([tr(x=0.74, y=0.3), enter("draw", 1.6, easing="linear")], shape="math",
              text=r"\int_0^1 x^2\,dx = \tfrac{1}{3}", font_size=0.1, fill="", stroke_width=0.003,
              stroke_color="#7fe9ff", line_join="round"),
        shape([tr(x=0.5, y=0.75)], shape="math", text=mat, part="m,rest", font_size=0.09, fill="#ffffff"),
        shape([tr(x=0.5, y=0.75), anim("params.trim_end", kf((0, 0, None), (1.5, 1, None)))], shape="math", text=mat,
              part="v", font_size=0.09, fill="#ef476f"),
    ], duration=2.0)


def shapes_sketch(media):
    ink = dict(fill="", stroke_width=0.006, stroke_color="#2b2b2b", line_cap="round", line_join="round")
    return comp([
        bg("#f4efe4"),
        shape([tr(x=0.2, y=0.32), enter("draw", 1.2, easing="linear")], shape="rect", width=0.24, height=0.36,
              radius=0.01, stroke_style="pencil", fill_style="crosshatch", **{**ink, "fill": "#6d6d6d"}),
        shape([tr(x=0.5, y=0.32), enter("draw", 1.2, easing="linear")], shape="ellipse", width=0.22, height=0.38,
              stroke_style="crayon", fill_style="hatch", hatch_angle=-30, hatch_gap=0.02, hatch_width=0.004, seed=7,
              **{**ink, "fill": "#e76f51", "stroke_color": "#9d0208"}),
        shape([tr(x=0.8, y=0.32), enter("draw", 1.2, easing="linear")], shape="path",
              path="M0 0.8 C0.3 0.2, 0.6 0.9, 0.95 0.25 M0.75 0.2 L0.95 0.25 L0.92 0.45", width=0.25, height=0.36,
              stroke_style="chalk", **{**ink, "stroke_color": "#264653", "stroke_width": 0.008}),
        shape([tr(x=0.5, y=0.78)], shape="text", text="Sketch", font="Kaushan Script", font_size=0.18,
              stroke_style="pencil", boil=4, **{**ink, "stroke_width": 0.004}),
    ], duration=2.0)


def b01_shapes(media):
    bounce = kf((0, 0.515, "easeOutQuad"), (0.2, 0.39, "easeInQuad"), (0.4, 0.515, "easeOutQuad"),
                (0.56, 0.44, "easeInQuad"), (0.72, 0.515, "easeOutQuad"), (0.84, 0.48, "easeInQuad"),
                (0.96, 0.515, None))
    squash = kf((0, [1, 1], None), (0.36, [1, 1], "easeOutQuad"), (0.4, [1.45, 0.6], "easeOutQuad"),
                (0.48, [1, 1], None), (0.68, [1, 1], "easeOutQuad"), (0.72, [1.3, 0.75], "easeOutQuad"),
                (0.79, [1, 1], None))
    mark = {**shape([tr(), anim("params.trim_end", kf((0, 0, [0.35, 0.45, 0.65, 1.0]), (1.8, 1, None))),
                     anim("params.path", kf((1.8, LOOP, "easeInOutCubic"), (2.6, ROUNDTRI, "easeInOutCubic"),
                                            (2.9, DOT, None))),
                     anim("params.fill", kf((2.15, "#11111100", "easeOutQuad"), (2.6, "#111111", None),
                                            (2.75, "#111111", None), (2.95, "#e63946", None))),
                     anim("params.stroke_width", kf((2.6, 0.006, None), (2.85, 0, None))),
                     anim("scale", kf((2.6, 1, "easeInCubic"), (3.0, 0.047, None)))],
                    shape="path", fill="#11111100", path=LOOP, width=0.3, height=0.5333, stroke_width=0.006,
                    stroke_color="#111111", line_cap="round", line_join="round"), "start": 1.2}
    dot = {**shape([tr(x=0.5, y=0.515, anchor=[0.5, 1.0]), anim("y", bounce), anim("scale", squash)], shape="ellipse",
                   fill="#111111", width=0.016875, height=0.03), "duration": 1.2}
    return comp([bg({"type": "radial", "cx": 0.5, "cy": 0.45, "stops": [[0, "#fbfbfb"], [1, "#e3e3e3"]]}), dot,
                 mark], duration=4.5, background="#eeeeee")


def gooey_shapes(media):
    path_kf = kf((0.3, CIRCLE, "easeInOutCubic"), (1.3, TRI, "easeInOutCubic"), (2.3, STAR, None))
    ell = lambda keys: shape([anim("x", kf(*keys))], shape="ellipse", fill="#1d3557", width=0.12,  # noqa: E731
                             height=0.213)
    return comp([
        bg("#f2efe9"),
        shape([tr(x=0.27, y=0.5), anim("params.path", path_kf)], shape="path", fill="#e63946", path=CIRCLE,
              width=0.22, height=0.39),
        {"v": 1, "kind": "group", "params": {}, "chain": [{"v": 1, "kind": "effect", "params": {
            "name": "blur", "radius": 0.025}}], "children": [
            ell(((0, 0.58, "easeInOutSine"), (1.5, 0.72, "easeInOutSine"), (3, 0.58, None))),
            ell(((0, 0.9, "easeInOutSine"), (1.5, 0.76, "easeInOutSine"), (3, 0.9, None)))]},
    ], duration=3.0)


OWN_TESTS = True
def shapes_taper(media):
    return comp([
        bg("#101820"),
        shape([tr(x=0.3, y=0.35), anim("params.trim_end", kf((0, 0.2, "easeInOutCubic"), (1.5, 1, None)))],
              shape="path", path="M0 0.9 C0.25 -0.4, 0.75 1.4, 1 0.1", width=0.45, height=0.45, stroke_width=0.04,
              taper_start=0.1, taper_end=0.15, taper_profile=[[0.45, 1.6]], line_cap="round", fill="",
              stroke_color=lin(90, (0, "#ff5f6d"), (1, "#ffc371"))),
        shape([tr(x=0.75, y=0.4), anim("params.trim_offset", kf((0, 0, None), (2, 0.5, None)))], shape="ellipse",
              width=0.25, height=0.45, stroke_width=0.03, trim_end=0.85, taper_start=0, taper_end=1, fill="#3a86ff44",
              stroke_color="#8ecae6"),
        shape([tr(x=0.5, y=0.85)], shape="line", width=0.6, height=0.05, stroke_width=0.03, taper_start=1.5,
              taper_end=0.05, fill="", stroke_color="#ffffff"),
    ], duration=2.0)


SCENES: dict[str, Scene] = {
    "shapes_trim": Scene(shapes_trim, [0.0], "geometry"),
    "shapes_trim_anim": Scene(shapes_trim_anim, [0.3, 0.8, 1.5, 1.9], "geometry"),
    "shapes_morph": Scene(shapes_morph, [0.0, 0.5, 0.9, 1.25, 1.8], "geometry"),
    "shapes_gradients": Scene(shapes_gradients, [0.0, 1.0], "geometry"),
    "shapes_text": Scene(shapes_text, [0.5, 1.9], "text"),
    "shapes_math": Scene(shapes_math, [0.4, 1.0, 1.9], "text"),
    "shapes_sketch": Scene(shapes_sketch, [0.6, 1.0, 1.9], "text"),
    "b01_shapes": Scene(b01_shapes, [0.3, 1.5, 2.8, 3.6, 4.15], "geometry"),
    "gooey_shapes": Scene(gooey_shapes, [0.0, 0.9, 2.0], "effects"),
    "shapes_taper": Scene(shapes_taper, [0.0, 0.7, 1.6], "geometry"),
}

PARITY: dict = {"shapes_trim_draw": ([0.0, 0.5, 1.0, 1.5, 2.9], "text")}
