from fractions import Fraction

import av
import numpy as np
import pytest
from PIL import Image

from code2video.render import render_frames
from code2video.schema.build import composition, entry, keyframes, layer

BOTH_BACKENDS = True
W, H, FPS, BAR = 320, 180, 30, 20
TIMES = [0.0, 0.5, 1.0, 1.5, 1.9]
WHITE = {"fill": "#ffffff"}
BOX = {"width": 1.0, "height": 1.0}
MOVE = "vec4 effect(sampler2D tex, vec2 uv, vec2 res) { return texture2D(tex, uv - vec2(0.1 * texture2D(u_map, uv).r, 0.0)); }"


def bars(path, step, alpha=False, n=60):
    with av.open(str(path), "w") as c:
        s = c.add_stream("prores_ks" if alpha else "libx264", rate=Fraction(FPS))
        s.width, s.height, s.pix_fmt = W, H, "yuva444p10le" if alpha else "yuv420p"
        s.options = {"profile": "4444"} if alpha else {"crf": "4"}
        for i in range(n):
            a = np.full((H, W, 4), 255, np.uint8)
            a[..., 3 if alpha else slice(3)] = 0
            a[:, i * step:i * step + BAR] = 255
            f = av.VideoFrame.from_ndarray(a if alpha else a[..., :3].copy(), format="rgba" if alpha else "rgb24")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


@pytest.fixture
def media(resolver):
    root = resolver.roots["input"]
    bars(root / "bar.mp4", 4)
    bars(root / "slow.mp4", 2)
    bars(root / "short.mp4", 4, n=30)
    bars(root / "alpha.mov", 4, alpha=True)
    still = np.zeros((H, W, 4), np.uint8)
    still[:, 160:180] = 255
    Image.fromarray(still).save(root / "still.png")
    Image.new("RGB", (W, H), "white").save(root / "white.png")
    return resolver


def video(name="bar.mp4", chain=(), start=0.0, duration=None, **p):
    return layer("video", {"src": f"input:{name}", **BOX, **p}, chain=list(chain), start=start, duration=duration)


def by(source, matte="luma", invert=False):
    return entry("mask", {"mode": "layer", "source": source, "matte": matte, "invert": invert})


def white(*chain, **kw):
    return layer("background", WHITE, chain=list(chain), **kw)


def film(*layers, duration=2.0):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=W, height=H, fps=FPS, duration=duration)


def group(*kids, chain=(), **kw):
    return layer("group", children=list(kids), chain=list(chain), **kw)


def speed(x):
    return entry("timeRemap", {"speed": x})


def scene():
    plane = {"shape": "plane", "size": [2 * W / H, 2, 1], "material": "basic", "video": "input:bar.mp4", "video_loop": False}
    eye = {"projection": "orthographic", "ortho_height": 2, "position": [0, 0, 3]}
    return layer("scene3d", {"objects": [entry("primitive", plane), entry("camera", eye)], "tone_mapping": "none"})


def seen(comp, resolver, dark=False):
    out = []
    for im in render_frames(comp, TIMES, resolver=resolver).images:
        row = np.asarray(im)[H // 2, :, 1].astype(int)
        on = np.flatnonzero((255 - row if dark else row) > 128)
        out.append(None if len(on) < 5 else round((on.mean() - (BAR - 1) / 2) / 4, 1))
    return out


def same(got, want):
    assert [x is None for x in got] == [x is None for x in want], (got, want)
    assert [x for x in got if x is not None] == pytest.approx([x for x in want if x is not None], abs=0.5), (got, want)


PLAIN = [0, 15, 30, 45, 57]
CASES = {
    "alpha": (lambda: white(by(video("alpha.mov"), "alpha")), PLAIN),
    "luma": (lambda: white(by(video())), PLAIN),
    "in a group": (lambda: white(by(group(video(), start=0.5))), [None, 0, 15, 30, 42]),
    "in a precomp": (lambda: white(by(layer("precomp", {"composition": film(video())}))), PLAIN),
    "in the second shot": (lambda: layer("sequence", children=[
        group(white(by(video())), duration=1.0), group(white(by(video(trim_start=0.5))), duration=1.0)]), [0, 15, 15, 30, 42]),
    "masked layer starts later": (lambda: white(by(video()), start=1.0), [None, None, 30, 45, 57]),
    "speed on the source": (lambda: white(by(video("slow.mp4", chain=[speed(2.0)], duration=2.0))), [0, 15, 29.5, 29.5, 29.5]),
    "curve on the source": (lambda: white(by(video(chain=[entry("timeRemap", {"curve": keyframes(
        (0, 1.0, "linear"), (2, 2.0, "linear"))})], duration=2.0))), [30, 37, 45, 52, 58]),
    "speed on the masked layer": (lambda: white(speed(2.0), by(video()), duration=0.9), [0, 30, None, None, None]),
    "speed on the group around": (lambda: group(white(by(video())), chain=[speed(2.0)], duration=0.9), [0, 30, None, None, None]),
    "looped": (lambda: white(by(video("short.mp4", loop=True))), [0, 15, 0, 15, 27]),
    "ends with its file": (lambda: white(by(video("short.mp4"))), [0, 15, None, None, None]),
    "two mattes": (lambda: white(by(video("alpha.mov"), "alpha"), by(video("slow.mp4"), invert=True)), [None, 15, 30, 45, 57]),
    "matte of a matte": (lambda: white(by(white(by(video())), "alpha")), PLAIN),
    "with a video matte": (lambda: white(by(video(chain=[entry("videoMatte", {"src": "input:bar.mp4"})]), "alpha")), PLAIN),
    "with an effect that reads a picture": (lambda: white(by(video(chain=[entry("effect", {"name": "custom", "map": "input:white.png", "shader": {
        "glsl": MOVE, "params": {"map": {"type": "image"}}}})]))), [4, 23, 38, 53, 65]),
    "on an adjustment layer": (lambda: layer("adjustment", chain=[entry("effect", {"name": "invert"}), by(video())]), PLAIN),
    "video in a 3D scene": (lambda: white(by(scene())), PLAIN),
    "picture in a precomp": (lambda: white(by(layer("precomp", {"composition": film(layer("image", {"src": "input:still.png", **BOX}))}))), [40] * 5),
}


@pytest.mark.parametrize("name", CASES)
def test_a_matte_source_shows_the_right_frame(media, name):
    made, want = CASES[name]
    same(seen(film(made()), media), want)


def test_an_inverted_video_matte_cuts_the_bar_out(media):
    same(seen(film(white(by(video(), invert=True))), media, dark=True), PLAIN)
    same(seen(film(white(by(video("alpha.mov"), "alpha", invert=True))), media, dark=True), PLAIN)


@pytest.mark.parametrize("first", ["mask", "repeater"])
def test_copies_of_a_masked_layer_keep_their_matte(media, first):
    chain = [by(video()), entry("repeater", {"copies": 2, "delay": 0.5, "x": 0.0})]
    lyr = white(*(chain if first == "mask" else chain[::-1]), start=0.5)
    same(seen(film(lyr), media), [None, 15, 22.5, 37.5, 49.5])
