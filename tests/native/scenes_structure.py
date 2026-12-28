from __future__ import annotations

from tests.native.scenes import GRAD, Scene, anim, bg, comp, enter, kf, shape, text, tr

IMG = "input:c2v_test_image.png"
VID = "input:c2v_test_video.mp4"


def e(kind, **p):
    return {"v": 1, "kind": kind, "params": p}


def ref(layer, measure, **p):
    return {"v": 1, "kind": "ref", "params": {"layer": layer, "measure": measure, **p}}


def group(children, chain=(), **p):
    return {"v": 1, "kind": "group", "params": p, "children": children, "chain": list(chain)}


def ided(layer, i):
    return {**layer, "id": i}


def particles(**p):
    return {"v": 1, "kind": "particles", "params": p}


def anchors(media):
    return comp([
        bg("#0b132b"),
        shape([anim("params.width", ref("title", "width")), anim("x", ref("title", "centerX")),
               anim("y", ref("title", "bottom", offset=0.03))], shape="rect", fill="#5bc0be", height=0.012),
        ided(text("Anchored", [tr(x=0.3, y=0.2)], size=0.1, font="Inter", weight=800), "title"),
        shape([anim("x", ref("title", "right", anchor="last", offset=0.02)),
               anim("y", ref("title", "bottom", anchor="last", offset=-0.025))], shape="ellipse", fill="#f25f5c",
              width=0.02, height=0.036),
        group([ided(shape([tr(x=0.3, y=0.4)], shape="rect", width=0.25, height=0.18, fill="#1c2541", radius=0.02),
                    "plate"),
               shape([anim("x", ref("plate", "left", offset=0.01)), anim("y", ref("plate", "top", offset=0.01)),
                      anim("params.width", ref("plate", "width", scale=0.5)), tr(anchor=[0, 0])], shape="rect",
                     height=0.03, fill="#ffd166")],
              [tr(x=0.55, y=0.6, rotation=-12, scale=0.8)]),
        ided(shape([tr(y=0.85), anim("x", kf((0, 0.6, "easeInOutSine"), (2, 0.9, None)))], shape="ellipse",
                   width=0.04, height=0.07, fill="#e9c46a"), "ball"),
        shape([tr(rotation=180),
               anim("x", kf((0, ref("ball", "x"), None), (1, ref("ball", "x"), "easeInOutCubic"), (2, 0.5, None))),
               anim("y", ref("ball", "top", offset=-0.03))], shape="polygon", sides=3, width=0.03, height=0.04,
              fill="#ffffff"),
        ided(shape([anim("x", ref("b", "right", offset=0.03)), tr(y=0.1)], shape="rect", width=0.04, height=0.04,
                   fill="#06d6a0"), "c"),
        ided(shape([anim("x", ref("a", "right", offset=0.03)), tr(y=0.1)], shape="rect", width=0.04, height=0.04,
                   fill="#118ab2"), "b"),
        ided(shape([tr(x=0.7, y=0.1), anim("rotation", kf((0, 0, None), (2, 90, None)))], shape="rect", width=0.04,
                   height=0.04, fill="#ef476f"), "a"),
    ], duration=2.0)


def layout_grid(media):
    inner = comp([bg("#264653"), shape([tr(x=0.5, y=0.5)], shape="star", width=0.5, height=0.7, fill="#e9c46a")],
                 w=320, h=240, duration=2.0)
    return comp([
        bg("#fdf0d5"),
        group([shape([enter("pop", 0.5)], shape="rect", fill=c, radius=0.02)
               for c in ("#c1121f", "#780000", "#003049")] +
              [{"v": 1, "kind": "image", "params": {"src": IMG, "fit": "cover"}}],
              layout="grid", columns=2, gap=0.025, area=[0.025, 0.05, 285 / 640, 325 / 360], fill=True),
        group([shape([], shape="ellipse", fill="#669bbc"),
               {"v": 1, "kind": "precomp", "params": {"composition": inner, "fit": "contain"}},
               text("CELL", font="Inter", size=0.06, weight=800, color="#003049"),
               shape([], shape="rect", fill="#c1121f", width=0.1, height=0.1)],
              layout="split4", gap=0.025, area=[0.525, 0.05, 289 / 640, 325 / 360], align="end"),
    ], duration=2.0)


def layout_stack(media):
    def chip(c, w):
        return shape([enter("slideUp", 0.4)], shape="rect", width=w, height=0.1, fill=c, radius=0.01)
    rows = []
    for k, j in enumerate(("start", "center", "spaceBetween", "spaceEvenly")):
        rows.append(group([chip("#ef476f", 0.08), chip("#ffd166", 0.14), chip("#06d6a0", 0.05)],
                          layout="row", gap=0.02, area=[0.05, 0.05 + k * 0.13, 0.55, 0.1], justify=j,
                          align=("start", "center", "end", "center")[k]))
    col = group([text("Revenue", font="Inter", size=0.07, weight=800, color="#ffffff"),
                 text("up 24% this quarter", [enter("fade", 0.3)], font="Inter", size=0.045, color="#8ecae6"),
                 {**text("late line", [enter("slideUp", 0.5)], font="Inter", size=0.045, color="#ffb703"),
                  "start": 0.6},
                 shape([tr(x=0.95)], shape="rect", width=0.05, height=0.03, fill="#fb8500")],
                layout="column", gap=0.03, area=[0.65, 0.05, 0.3, 0.6], align="start", justify="center")
    cam = group([shape([tr(depth=d)], shape="ellipse", width=0.06, height=0.1, fill=c)
                 for d, c in ((0, "#e63946"), (1, "#a8dadc"), (3, "#457b9d"))],
                [e("camera", preset="panRight", amount=0.3, parallax=True)],
                layout="row", gap=0.04, area=[0.05, 0.62, 0.9, 0.3], justify="center")
    return comp([bg("#1d3557"), *rows, col, cam], duration=2.0)


def camera_shake(media):
    hit = kf((0, 0, None), (0.4, 0, "easeOutCubic"), (0.5, 0.04, "easeOutCubic"), (1.4, 0, None))
    cam = group([shape([tr(x=0.3 + 0.2 * i, y=0.5)], shape="rect", width=0.12, height=0.3, fill=c)
                 for i, c in enumerate(("#e63946", "#f1faee", "#a8dadc"))],
                [e("camera", shake=hit, shake_rotation=kf((0.4, 0, None), (0.5, 4, None), (1.4, 0, None)),
                   shake_frequency=12, seed=3)])
    return comp([bg("#1d3557"), cam], duration=2.0)


def repeater(media):
    return comp([
        bg("#14110f"),
        shape([tr(x=0.2, y=0.25), enter("scale", 0.4),
               e("repeater", copies=10, mode="radial", center=[0.2, 0.45], delay=0.06,
                 vary=[{"property": "params.fill", "from": "#f4a261", "to": "#e76f51", "mode": "pingpong"}])],
              shape="ellipse", fill="#f4a261", width=0.02, height=0.08),
        group([shape([anim("rotation", kf((0, 0, None), (2, 180, None)))], shape="rect", fill="#2a9d8f",
                     width=0.05, height=0.089, radius=0.01)],
              [tr(x=0.45 - 0.5, y=0.2 - 0.5), e("repeater", copies=9, mode="grid", x=0.07, y=0.15, delay=0.1,
                                                columns=3, end_opacity=0.35, stack="below")]),
        shape([tr(x=0.72, y=0.15), e("repeater", copies=6, x=0.0, y=0.12, rotation=15, scale=0.9,
                                     vary=[{"property": "params.fill", "from": "#ffffff", "to": "#ff006e",
                                            "mode": "random", "seed": 4},
                                           {"property": "x", "from": 0.7, "to": 0.9, "mode": "linear"}])],
              shape="star", width=0.06, height=0.1, fill="#ffffff"),
        {"v": 1, "kind": "video", "params": {"src": VID, "width": 0.16, "height": 0.16},
         "chain": [tr(x=0.12, y=0.82), e("repeater", copies=3, x=0.18, delay=0.5)]},
    ], duration=2.0)


def echo(media):
    return comp([
        bg("#0d1b2a"),
        shape([e("motionPath", points=[[0.1, 0.8], [0.35, 0.2], [0.6, 0.8]], smooth=True, easing="easeInOutSine"),
               e("echo", count=8, time=-0.04, intensity=0.7, decay=0.75)],
              shape="ellipse", fill="#e9c46a", width=0.05, height=0.09),
        shape([tr(x=0.8, y=0.5), anim("rotation", kf((0, 0, "easeInOutCubic"), (2, 270, None))),
               e("echo", count=5, time=-0.06, intensity=0.8, decay=0.6, blend="screen")],
              shape="rect", width=0.2, height=0.05, fill=GRAD),
        text("ECHO", [tr(x=0.5, y=0.15), anim("x", kf((0, 0.3, None), (2, 0.7, None))),
                      e("echo", count=3, time=0.1, intensity=0.5, decay=0.5, stack="above")],
             font="Inter", size=0.08, weight=900, color="#ffffff"),
    ], duration=2.0)


def particle_presets(media):
    return comp([
        bg({"type": "radial", "cx": 0.5, "cy": 0.4, "stops": [[0, "#1b2a55"], [1, "#05070f"]]}),
        particles(preset="bokeh", seed=2),
        particles(preset="snow", seed=5, rate=40),
        particles(preset="sparks", seed=3, x=0.2, y=0.95, colors=["#ffffff", "#7fe9ff", "#3a86ff"], emit_end=1.5),
        particles(preset="confettiBurst", seed=9, x=0.6, y=0.5, bursts=[[0.4, 90]]),
        particles(preset="embers", seed=6, x=0.8),
    ], duration=2.0)


def particle_twinkle(media):
    return comp([
        bg("#0b0d1a"),
        particles(preset="twinkle", seed=4, rate=60),
        particles(preset="burst", seed=7, x=0.5, y=0.5, bursts=[[0.3, 90]]),
    ], duration=2.0)


def particle_emitters(media):
    return comp([
        bg("#101418"),
        ided(shape([tr(x=0.25, y=0.3)], shape="line", width=0.35, height=0.1, stroke_width=0.006,
                   stroke_color="#8ecae6"), "wire"),
        particles(emitter="layer", emitter_layer="wire", rate=300, lifetime=0.6, speed=0.1, spread=360,
                  sprite="glow", softness=0.4, size=0.012, colors=["#8ecae6", "#ffffff"], blend="add", seed=3),
        particles(emitter="ring", x=0.25, y=0.75, emitter_width=0.2, emitter_height=0.3, radial=True, rate=120,
                  speed=0.15, lifetime=0.8, sprite="square", aspect=0.5, spin=200, flip=1.0, size=0.02,
                  colors=["#ef476f", "#06d6a0", "#118ab2"], seed=5),
        particles(emitter="point", x=0.7, y=0.8, sprite="image", sprite_image=IMG, rate=20, lifetime=1.2,
                  speed=0.25, size=0.05, aspect=1.4, rotation_var=40, spin=60, seed=6),
        {**particles(emitter="box", x=0.5, y=0.5, emitter_width=0.9, emitter_height=0.1, rate=0, lifetime=1.5,
                     sprite="dot", size=0.015, color_mode="life", colors=["#ffffff", "#ff006e", "#3a86ff"], seed=7,
                     opacity_end=0.2, size_end=0.004, turbulence=0.04),
         "chain": [anim("params.rate", kf((0, 0, None), (0.6, 200, None), (1.2, 0, None)))]},
    ], duration=2.0)


def particle_image(media):
    return comp([bg("#101418"),
                 particles(emitter="image", emitter_image=IMG, x=0.5, y=0.5, emitter_width=0.6, emitter_height=0.8,
                           rate=600, lifetime=1.0, speed=0.02, size=0.008, colors=["#ffd166"], seed=4)],
                duration=2.0)


SCENES: dict[str, Scene] = {
    "h_anchors": Scene(anchors, [0.0, 0.7, 1.4, 1.95], "text"),
    "h_layout_grid": Scene(layout_grid, [0.1, 0.3, 1.5], "geometry"),
    "h_layout_stack": Scene(layout_stack, [0.2, 0.9, 1.9], "text"),
    "h_repeater": Scene(repeater, [0.05, 0.4, 1.0, 1.9], "geometry"),
    "h_camera_shake": Scene(camera_shake, [0.2, 0.55, 0.8, 1.9], "geometry"),
    "h_echo": Scene(echo, [0.1, 0.7, 1.3, 1.9], "text"),
    "h_particles": Scene(particle_presets, [0.3, 0.6, 1.2, 1.9], "geometry"),
    "h_particles_twinkle": Scene(particle_twinkle, [0.25, 0.45, 0.9, 1.6], "geometry"),
    "h_particle_emitters": Scene(particle_emitters, [0.3, 0.9, 1.6], "geometry"),
    "h_particle_image": Scene(particle_image, [0.5, 1.5], "geometry", parity=False,
                              why="the emitter image is resampled to 256 px by PIL here and by Chrome's canvas there: "
                                  "the opaque edge cells differ, so the birth places are drawn from slightly "
                                  "different lists (the same shape, other particles)"),
}

PARITY = {
    "shapes_layout": ([0.1, 0.4, 1.0, 2.9], "text"),
    "shapes_repeater_echo": ([0.1, 0.8, 1.5, 2.9], "geometry"),
    "particles": ([0.5, 1.2, 2.0, 2.9], "geometry"),
}
