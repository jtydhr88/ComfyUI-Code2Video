from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from tests.native.scenes import GRAD, Scene, anim, bg, comp, enter, kf, shape, tr

IMG = "input:c2v_test_image.png"
VID = "input:c2v_test_video.mp4"
MATTE = "input:c2v_matte_video.mp4"


def e(kind, **p):
    return {"v": 1, "kind": kind, "params": p}


def image(chain=(), **p):
    return {"v": 1, "kind": "image", "params": {"src": IMG, **p}, "chain": list(chain)}


def video(chain=(), **p):
    return {"v": 1, "kind": "video", "params": {"src": VID, **p}, "chain": list(chain)}


def group(children, chain=(), **kw):
    return {"v": 1, "kind": "group", "params": {}, "children": children, "chain": list(chain), **kw}


def matte_video(root: Path) -> None:
    import av
    import numpy as np
    p = root / "input" / "c2v_matte_video.mp4"
    if p.exists():
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    w, h = 320, 180
    yy, xx = np.mgrid[0:h, 0:w]
    with av.open(str(p), "w") as c:
        s = c.add_stream("libx264", rate=Fraction(30))
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "4"}
        for i in range(90):
            r = 20 + i * 1.2
            img = np.where(((xx - w / 2) ** 2 + (yy - h / 2) ** 2) < r * r, 255, 0).astype(np.uint8)
            if i % 10 == 0:
                img[:, :30] = 255
            f = av.VideoFrame.from_ndarray(np.stack([img] * 3, -1), format="rgb24")
            f.pts = i
            for pk in s.encode(f):
                c.mux(pk)
        for pk in s.encode():
            c.mux(pk)


def masks(media):
    white = "#f1faee"
    return comp([
        bg(GRAD),
        shape([tr(x=0.15, y=0.3), e("mask", shape="ellipse", feather=0.02)], shape="rect", width=0.22, height=0.4,
              fill=white),
        shape([tr(x=0.38, y=0.3), e("mask", shape="roundedRect", radius=0.04, width=0.7, height=0.6, rotation=25)],
              shape="rect", width=0.18, height=0.4, fill="#ffd166"),
        shape([tr(x=0.62, y=0.3), e("mask", shape="path", path="M0.5 0 L1 0.8 L0 1 Z")], shape="rect",
              width=0.18, height=0.4, fill="#06d6a0"),
        shape([tr(x=0.85, y=0.3), e("mask", shape="path", path="M0 0.5 Q0.5 -0.2 1 0.5 Q0.5 1.2 0 0.5 Z",
                                    invert=True)], shape="rect", width=0.2, height=0.4, fill="#118ab2"),
        image([tr(x=0.2, y=0.75), e("mask", mode="image", src=IMG, matte="luma")], width=0.3, height=0.4,
              fit="cover"),
        shape([tr(x=0.55, y=0.75), anim("@grow.width", kf((0, 0.1, "easeOutCubic"), (1.5, 1, None)))],
              shape="ellipse", width=0.25, height=0.4, fill="#ef476f"),
        image([tr(x=0.85, y=0.75, rotation=-8), e("mask", shape="ellipse", width=0.8, height=0.8, invert=True,
                                                  feather=0.01)], width=0.22, height=0.35, fit="cover"),
    ], duration=1.5)


def masks_scene(media):
    c = masks(media)
    grow = c["layers"][6]
    grow["chain"].insert(1, {"v": 1, "kind": "mask", "id": "grow", "params": {"shape": "rect", "width": 0.1,
                                                                              "height": 1.0}})
    return c


def track_matte(media):
    star = shape([tr(x=kf((0, 0.3, "easeInOutSine"), (1.5, 0.7, None)), y=0.5,
                     rotation=kf((0, 0, None), (1.5, 90, None)))], shape="star", points=5, width=0.35, height=0.6,
                 fill="#ffffff")
    ramp = shape([tr(x=0.5, y=0.5)], shape="rect", width=1, height=1,
                 fill={"type": "linear", "angle": 90, "stops": [[0, "#000000"], [1, "#ffffff"]]})
    ring = shape([tr(x=0.5, y=0.5)], shape="ellipse", width=0.3, height=0.55, fill="#ffffff")
    return comp([
        bg("#14213d"),
        {**bg({"type": "linear", "angle": 45, "stops": [[0, "#ff006e"], [1, "#00f5d4"]]}),
         "chain": [e("mask", mode="layer", source=star)]},
        group([image([tr(x=0.5, y=0.5, rotation=10), e("mask", mode="layer", source=ring, invert=True)], width=0.5,
                     height=0.5, fit="cover")], [tr(x=0.25, y=0.25, scale=0.5)]),
        group([shape([tr(x=0.5, y=0.5), e("mask", mode="layer", source=ramp, matte="luma")], shape="rect", width=0.5,
                     height=0.5, fill="#ffd166")], [tr(x=0.75, y=0.75, scale=0.5)]),
    ], duration=1.5)


def video_matte(media):
    matte_video(media)
    return comp([
        bg("#ff00ff"),
        video([tr(x=0.3, y=0.5), e("videoMatte", src=MATTE)], width=0.5, height=0.6, fit="cover"),
        video([tr(x=0.75, y=0.5), e("videoMatte", src=MATTE, invert=True), e("timeRemap", reverse=True)],
              width=0.4, height=0.5, fit="contain"),
    ], duration=2.0)


def time_remap(media):
    inner = comp([bg("#264653"), shape([tr(x=kf((0, 0.15, None), (2, 0.85, None)), y=0.5)], shape="ellipse",
                                       width=0.2, height=0.35, fill="#e9c46a")], w=320, h=180, duration=2.0)
    return comp([
        bg("#000000"),
        video([tr(x=0.25, y=0.28), e("timeRemap", reverse=True)], width=0.5, height=0.5, fit="fill") | {"duration": 2.0},
        video([tr(x=0.75, y=0.28), e("timeRemap", speed=0.5, offset=0.4)], width=0.5, height=0.5,
              fit="fill") | {"duration": 2.0},
        group([shape([tr(y=0.8), anim("x", kf((0, 0.05, None), (3, 0.45, None)))], shape="rect", width=0.06,
                     height=0.1, fill="#ff00ff")],
              [e("timeRemap", curve=kf((0, 0, None), (1, 2.5, "easeOutCubic"), (2, 0.5, "easeInOutSine")))],
              duration=2.0),
        {"v": 1, "kind": "precomp", "params": {"composition": inner, "fit": "contain"}, "duration": 2.0,
         "chain": [tr(x=0.75, y=0.78, scale=0.4), e("timeRemap", curve=1.2)]},
    ], duration=2.0)


def posterize(media):
    return comp([
        bg("#1d3557"),
        group([shape([tr(y=0.35), anim("x", kf((0, 0.1, None), (2, 0.9, None)))], shape="ellipse", width=0.08,
                     height=0.14, fill="#f1faee")], [e("timeRemap", posterize=12)], duration=2.0),
        group([shape([tr(y=0.7), anim("x", kf((0, 0.1, None), (2, 0.9, None)))], shape="rect", width=0.08,
                     height=0.14, fill="#e63946")], [e("timeRemap", speed=0.5, posterize=6)], duration=2.0),
    ], duration=2.0)


def motion_path(media):
    arrow = shape([e("motionPath", path="M 0.1 0.8 C 0.3 0.05, 0.7 0.05, 0.9 0.8", auto_orient=True,
                     easing="easeInOutSine")], shape="path", path="M 0 0.2 L 1 0.5 L 0 0.8 L 0.25 0.5 Z",
                  fill="#ff9f1c", width=0.09, height=0.12)
    loop = shape([e("motionPath", points=[[0.15, 0.3], [0.5, 0.15], [0.85, 0.3], [0.5, 0.55]], smooth=True,
                    closed=True, loop=True, progress=kf((0, 0, None), (2, 1.3, None)))], shape="ellipse",
                 fill="#2ec4b6", width=0.06, height=0.1)
    zig = shape([e("motionPath", points=[[0.05, 0.95], [0.3, 0.7], [0.55, 0.95], [0.8, 0.7]], smooth=False,
                   auto_orient=True, orient_offset=90, progress=kf((0, 0.1, None), (1.8, 1, None)))], shape="rect", fill="#e71d36", width=0.03,
                height=0.08)
    return comp([bg({"type": "linear", "angle": 160, "stops": [[0, "#14213d"], [1, "#2a1a4a"]]}), arrow, loop, zig],
                duration=2.0)


def camera(media):
    def kids():
        return [bg({"type": "linear", "angle": 160, "stops": [[0, "#14213d"], [1, "#2a1a4a"]]}),
                shape([tr(x=0.5, y=0.82, depth=3)], shape="rect", fill="#3a0ca3", width=0.54, height=0.9),
                shape([tr(x=0.25, y=0.5, depth=0)], shape="ellipse", fill="#f72585", width=0.108, height=0.18),
                shape([tr(x=0.5, y=0.45, depth=1)], shape="ellipse", fill="#4361ee", width=0.09, height=0.15),
                image([tr(x=0.78, y=0.55, depth=0.5)], width=0.18, height=0.25)]
    def quad(cam, x, y):
        inner = comp([group(kids(), [cam])], w=320, h=180, duration=2.0)
        return {"v": 1, "kind": "precomp", "params": {"composition": inner}, "chain": [tr(x=x, y=y, scale=0.5)]}
    return comp([
        quad(e("camera", preset="panRight", amount=0.25, parallax=True, shake=0.004, shake_frequency=4, seed=5),
             0.25, 0.25),
        quad(e("camera", preset="kenBurns", amount=0.3, rotation=8), 0.75, 0.25),
        quad(e("camera", preset="pullOut", amount=0.4, x=0.6, zoom=1.2, parallax=True, shake_rotation=3,
               shake_frequency=2), 0.25, 0.75),
        quad(e("camera", preset="panDown", amount=0.3, preset_easing="linear"), 0.75, 0.75),
    ], duration=2.0)


def dolly_zoom(media):
    def kids():
        return [bg("#0e1528"),
                shape([tr(x=0.5, y=0.5, depth=4)], shape="rect", fill="rgba(0,0,0,0)", stroke_width=0.01,
                      stroke_color="#6f7fc0", width=0.5, height=0.5),
                shape([tr(x=0.5, y=0.52, depth=2)], shape="rect", fill="#cfe2ff", width=0.3, height=0.45),
                image([tr(x=0.7, y=0.4, depth=1)], width=0.18, height=0.25),
                shape([tr(x=0.5, y=0.6, depth=0)], shape="ellipse", fill="#f2b134", width=0.12, height=0.3)]
    def quad(cam, x, y):
        inner = comp([group(kids(), [cam])], w=320, h=180, duration=2.0)
        return {"v": 1, "kind": "precomp", "params": {"composition": inner}, "chain": [tr(x=x, y=y, scale=0.5)]}
    return comp([
        quad(e("camera", preset="dollyZoom", amount=-0.5, parallax=True), 0.25, 0.25),
        quad(e("camera", preset="dollyZoom", amount=0.6, parallax=True, preset_easing="linear"), 0.75, 0.25),
        quad(e("camera", zoom=1.4, lens=0.8, x=0.45, parallax=True), 0.25, 0.75),
        quad(e("camera", zoom=0.7, lens=kf((0, 1.0, None), (2, 1.6, None))), 0.75, 0.75),
    ], duration=2.0)


def stagger(media):
    order = [2, 1, 0, 1, 2]
    bars = [{**shape([tr(x=0.12 + 0.12 * i, y=0.3), enter("slideUp", 0.5)], shape="rect", fill=c, width=0.08,
                     height=0.3, radius=0.02), "start": order[i] * 0.25}
            for i, c in enumerate(("#ef476f", "#ffd166", "#06d6a0", "#118ab2", "#9b5de5"))]
    slides = {"v": 1, "kind": "sequence", "params": {"transitions": [{"preset": "crossfade", "duration": 0.4}] * 2},
              "chain": [tr(x=0.8, y=0.3)],
              "children": [{**image(fit=f, width=0.3, height=0.4), "duration": 0.9} for f in ("cover", "contain",
                                                                                                "fill")]}
    depth = group([image([tr(depth=round(2 - i, 3), scale=1.08)], width=1, height=1, fit="cover")
                   for i in range(3)], [e("camera", preset="panRight", amount=0.2, parallax=True),
                                        tr(x=0.5, y=0.78, scale=0.4)])
    return comp([bg("#1b263b"), group(bars), slides, depth], duration=2.0)


def motion_blur_path(media):
    dot = shape([e("motionPath", points=[[0.1, 0.5], [0.5, 0.2], [0.9, 0.5]], smooth=True, auto_orient=True,
                   easing="linear")], shape="rect", width=0.08, height=0.05, fill="#ffffff")
    vid = video([tr(x=0.5, y=0.8), e("timeRemap", speed=3)], width=0.3, height=0.3, fit="fill") | {"duration": 1.0}
    return comp([bg("#101010"), dot, vid], duration=1.0, fps=10, motion_blur={"samples": 8, "shutter": 180})


def layer_motion_blur(media):
    dot = shape([e("motionPath", points=[[0.1, 0.3], [0.5, 0.1], [0.9, 0.3]], smooth=True, auto_orient=True,
                   easing="linear"), tr(motion_blur=True)], shape="rect", width=0.08, height=0.05, fill="#ffffff")
    rig = group([shape([tr(y=0.6, motion_blur=True), anim("rotation", kf((0, 0, None), (1, 180, None)))],
                       shape="rect", width=0.04, height=0.2, fill="#ffd166"),
                 shape([tr(x=0.5, y=0.85)], shape="rect", width=0.3, height=0.04, fill="#06d6a0")],
                [anim("x", kf((0, 0.2, None), (1, 0.8, None)))])
    late = shape([tr(x=0.85, y=0.85, motion_blur=True), anim("y", kf((0, 0.95, None), (0.3, 0.55, None)))],
                 shape="ellipse", width=0.06, height=0.1, fill="#ef476f") | {"start": 0.5, "duration": 0.4}
    title = shape([tr(x=0.5, y=0.45)], shape="rect", width=0.5, height=0.08, fill="#118ab2")
    return comp([bg("#101010"), dot, rig, late, title], duration=1.0, fps=10, motion_blur={"samples": 8, "shutter": 180})


def mask_effect_order(media):
    m = e("mask", shape="ellipse", width=0.7, height=0.7)
    blur = e("effect", name="blur", radius=0.03)
    box = dict(shape="rect", width=0.28, height=0.5, fill=GRAD)
    return comp([
        bg("#202020"),
        shape([tr(x=0.18, y=0.5), m, blur], **box),
        shape([tr(x=0.5, y=0.5), blur, m], **box),
        shape([tr(x=0.82, y=0.5), e("effect", name="pixelate", pixel_size=0.02), m, e("effect", name="vignette",
                                                                                 intensity=1.0)], **box),
    ], duration=1.0)


SCENES = {
    "c_masks": Scene(masks_scene, [0.0, 0.6, 1.4], "geometry"),
    "c_track_matte": Scene(track_matte, [0.0, 0.7, 1.4], "geometry"),
    "c_video_matte": Scene(video_matte, [0.0, 0.5, 1.0, 1.9], "geometry"),
    "c_time_remap": Scene(time_remap, [0.0, 0.5, 1.0, 1.5, 1.95], "geometry"),
    "c_posterize": Scene(posterize, [0.0, 0.1, 0.2, 0.55, 1.37, 1.9], "geometry"),
    "c_motion_path": Scene(motion_path, [0.0, 0.5, 1.0, 1.9], "geometry"),
    "c_camera": Scene(camera, [0.0, 0.7, 1.4, 1.95], "geometry"),
    "c_dolly_zoom": Scene(dolly_zoom, [0.0, 0.7, 1.4, 1.95], "geometry"),
    "c_stagger": Scene(stagger, [0.1, 0.45, 0.8, 1.2, 1.9], "geometry"),
    "c_motion_blur": Scene(motion_blur_path, [0.3, 0.6], "geometry"),
    "c_layer_motion_blur": Scene(layer_motion_blur, [0.0, 0.3, 0.5, 0.6, 0.9], "geometry"),
    "c_mask_effect_order": Scene(mask_effect_order, [0.0], "effects"),
}

PARITY = {
    "masks": ([0.0, 0.7, 1.4, 1.95], "text"),
    "anim_time_remap": ([0.0, 0.8, 1.5, 2.2, 2.95], "geometry"),
    "anim_motion_path": ([0.0, 0.9, 1.6, 2.95], "geometry"),
    "anim_camera": ([0.5, 1.0, 2.0, 2.95], "geometry"),
    "anim_stagger": ([0.3, 0.9, 1.7, 2.5], "text"),
    "layers_import": ([0.1, 0.4, 1.9], "geometry"),
}
