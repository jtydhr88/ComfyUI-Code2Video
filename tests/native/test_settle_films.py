from __future__ import annotations

import random

import numpy as np
import pytest

from code2video.media import MediaResolver
from code2video.render import render_frames, settle
from code2video.render.audio import mix, plan
from code2video.render.native.evaluate import Ctx
from code2video.schema.build import append, audio_track, composition, entry, keyframes, layer
from tests.media_fixtures import make_video

W, H, FPS = 160, 90, 10
pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def resolver(tmp_path_factory):
    folder = tmp_path_factory.mktemp("settle")
    make_video(folder / "clip.mp4", fps=10, seconds=4.0, w=160, h=90)
    return MediaResolver(roots={k: folder for k in ("input", "output", "temp")}, allow_files=False)


class Films:
    def __init__(self, seed: int):
        self.r = random.Random(seed)

    def some(self, *values):
        return self.r.choice(values)

    def color(self):
        return "#" + "".join(self.some("44", "88", "cc", "ff") for _ in range(3))

    def remap(self, length: float) -> dict:
        kind = self.some("offset", "offset", "speed", "reverse", "curve", "curve", "hold")
        if kind == "curve":
            ts = sorted({0.0, *(round(self.r.uniform(0.2, length), 1) for _ in range(self.some(1, 2, 3)))})
            return {"curve": keyframes(*((t, round(self.r.uniform(0, 2.5 * length), 2)) for t in ts))}
        if kind == "hold":
            return {"curve": round(self.r.uniform(0, length), 2)}
        return {"offset": self.some(0, 0.5, 3, -0.5), "speed": self.some(1, 1, 0.5, 2, 3) if kind != "offset" else 1,
                "reverse": kind == "reverse", "posterize": self.some(0, 0, 0, 4)}

    def chain(self, target: dict, length: float) -> dict:
        def add(kind, params):
            nonlocal target
            target = append(target, kind, params)
        if target["kind"] not in ("group", "sequence", "precomp", "background"):
            add("transform", {"x": round(self.r.uniform(0.1, 0.9), 2), "y": round(self.r.uniform(0.2, 0.8), 2)})
        for kind in self.r.sample(("enter", "exit", "exit", "animate", "effect", "echo", "repeater", "camera", "blur", "mask", "path"), self.some(0, 1, 1, 2)):
            if kind in ("enter", "exit"):
                add(kind, {"preset": self.some("fade", "slideLeft"), "duration": self.some(0.3, 1, 2, 4)})
            elif kind == "animate":
                add(kind, {"property": self.some("rotation", "opacity"), "value": keyframes((0, 0.2), (length * 1.5, 1.0))})
            elif kind == "effect":
                add(kind, {"name": "vignette", "hold": self.some(0, 5)})
            elif kind == "echo":
                add(kind, {"count": 2, "time": self.some(0.1, 0.35)})
            elif kind == "repeater":
                add(kind, {"copies": 3, "x": 0.15, "delay": self.some(0, 0.25, 1)})
            elif kind == "camera":
                add(kind, {"preset": "pushIn", "amount": 0.4})
            elif kind == "blur":
                add("transform", {"motion_blur": True})
            elif kind == "path":
                add("motionPath", {"points": [[0.2, 0.2], [0.8, 0.7]]})
            else:
                add(kind, {"mode": "layer", "source": self.leaf(length, self.some("shape", "typed", "counter"))})
        return target

    def leaf(self, length: float, kind: str | None = None) -> dict:
        kind = kind or self.some("shape", "shape", "text", "typed", "counter", "whole", "particles", "background", "video")
        timing = {"start": self.some(0, 0, 0.4, 1.5, 6, length, 2 * length), "duration": self.some(None, None, 0.7, 2, length, 7, 20)}
        if kind == "text" or kind == "typed":
            out = layer("text", {"text": self.some("Tide", "Ebb 12"), "size": 0.3, "color": self.color()}, **timing)
            return append(out, "textAnimator", {"preset": "fade", "split": "char", "mode": "out", "duration": 0.5}) if kind == "typed" else out
        if kind in ("counter", "whole"):
            return layer("counter", {"from": 0, "to": 90, "size": 0.3, "color": self.color(), "count_duration": 1.2 if kind == "counter" else 0}, **timing)
        if kind == "particles":
            return layer(kind, {"preset": "none", "seed": 3, "emitter": "box", "emitter_width": 1, "emitter_height": 1, "rate": 12, "lifetime": 2,
                                "size": 0.05, "colors": [self.color()]}, **timing)
        if kind == "background":
            return layer(kind, {"fill": self.color()}, **timing)
        if kind == "video":
            return layer(kind, {"src": "input:clip.mp4", "audio": True, "loop": self.some(True, False), "width": 0.4}, **timing)
        return layer("shape", {"shape": self.some("rect", "ellipse"), "width": 0.3, "height": 0.4, "fill": self.color()}, **timing)

    def layer(self, length: float, depth: int) -> dict:
        kind = self.some("leaf", "group", "group", "sequence", "precomp") if depth else "leaf"
        if kind == "leaf":
            return self.chain(self.leaf(length), length)
        timing = {"start": self.some(0, 0, 0, 0.5, 5), "duration": self.some(None, None, 1.7, length, 20)}
        if kind == "sequence":
            parts = [{**self.layer(length, depth - 1), "duration": self.some(0.8, 1.5, 9)} for _ in range(3)]
            joins = [{"preset": self.some("cut", "crossfade", "slideLeft"), "duration": self.some(0.3, 0.6)} for _ in range(2)]
            out = layer(kind, {"transitions": joins}, children=parts, **timing)
        else:
            kids = [self.layer(length, depth - 1) for _ in range(self.some(1, 2, 3))]
            if kind == "group":
                out = layer(kind, {"layout": self.some("none", "none", "none", "row", "grid")}, children=kids, **timing)
            else:
                out = layer(kind, {"composition": composition(kids, width=W, height=H, fps=FPS, duration=self.some(1, length, 12), audio=self.audio())}, **timing)
        out = self.chain(out, length)
        for _ in range(self.some(0, 1, 1, 1, 2)):
            out = append(out, "timeRemap", self.remap(length))
        return out

    def audio(self) -> list | None:
        return self.some(None, [audio_track("input:clip.mp4", start=self.some(0, 1), duration=self.some(0, 2, 9), loop=self.some(True, False), fade_in=0.2,
                                            fade_out=self.some(0, 1))])

    def film(self) -> dict:
        length = self.some(1.2, 2, 3)
        return composition([layer("background", {"fill": "#102030"}), *(self.layer(length, 2) for _ in range(self.some(1, 2, 3)))], width=W, height=H, fps=FPS,
                           duration=length, audio=self.audio())


def drawn(comp, resolver):
    n = round(comp["canvas"]["duration"] * FPS)
    return render_frames(comp, [k / FPS for k in range(n)], resolver=resolver).images, mix(plan(comp, resolver), n / FPS)[0]


def same(comp, resolver) -> dict:
    out = settle.settled(comp, None, resolver)
    (a, x), (b, y) = drawn(comp, resolver), drawn(out, resolver)
    assert [i for i, (p, q) in enumerate(zip(a, b)) if not np.array_equal(p, q)] == [] and np.array_equal(x, y)
    return out


@pytest.mark.parametrize("seed", range(60))
def test_a_settled_film_is_the_film(seed, resolver):
    same(Films(seed).film(), resolver)


def test_a_curve_past_the_window_keeps_an_exit_that_is_never_reached(resolver):
    kids = [layer("shape", {"shape": "rect", "width": 0.2, "height": 0.4, "fill": "#ff8800"}, chain=[entry("transform", {"x": 0.2, "y": 0.5})]),
            layer("shape", {"shape": "rect", "width": 0.2, "height": 0.4, "fill": "#ffffff"}, duration=20,
                  chain=[entry("transform", {"x": 0.6, "y": 0.5}), entry("exit", {"preset": "fade", "duration": 2})])]
    same(composition([layer("group", children=kids, chain=[entry("timeRemap", {"curve": keyframes((0, 0), (1, 5), (3, 1))})])], width=W, height=H, fps=FPS,
                     duration=3), resolver)


def test_the_plain_film_is_kept_when_the_settled_one_is_placed_differently(resolver, monkeypatch):
    comp = composition([layer("shape", {"shape": "rect"}, duration=9, chain=[entry("exit", {"preset": "fade", "duration": 2})])], width=W, height=H, fps=FPS,
                       duration=3)
    assert settle.settled(comp, None, resolver)["layers"][0]["duration"] < 4
    monkeypatch.setattr(settle.Placed, "reach", lambda self, node, until: 2.5)
    assert settle.settled(comp, None, resolver)["layers"][0]["duration"] == 9


ENDLESS = {
    "background": {"fill": "#ff8800"}, "shape": {"shape": "rect"}, "text": {"text": "Tide"}, "counter": {"to": 9}, "image": {"src": "input:still.png"},
    "video": {"src": "input:clip.mp4"}, "group": {}, "chart": {"data": {"labels": ["a", "b"], "series": [{"name": "n", "values": [2, 3]}]}},
    "captions": {"words": [{"text": "Tide", "start": 0.0, "end": 1.0}]},
}


def test_the_kinds_that_say_they_do_not_read_their_end_never_ask_for_it(resolver, monkeypatch):
    from code2video.render.native.registry import CHAINS, LAYERS
    from tests.media_fixtures import make_image
    make_image(resolver.roots["input"] / "still.png")
    assert {k for k, v in LAYERS.items() if not v.reads_end({"params": {}})} == set(ENDLESS)
    assert {k for k, v in CHAINS.items() if not v.ends} == {"transform", "animate", "enter", "effect", "lensFilm"}
    asked = []
    monkeypatch.setattr(Ctx, "duration", property(lambda self: asked.append(self.node.kind) or self.node.end - self.node.start))
    chain = [entry("transform", {"opacity": 0.9}), entry("animate", {"property": "opacity", "value": keyframes((0, 0), (1, 1))}),
             entry("enter", {"preset": "fade", "duration": 0.5}), entry("effect", {"name": "vignette"}),
             entry("lensFilm", {"glare": 0.1, "softness": 0.01, "halation": 0.1, "distortion": 0.1, "grain": 0.1})]
    layers = [layer(k, p, chain=chain, **({"children": [layer("shape", {"shape": "rect"})]} if k == "group" else {})) for k, p in ENDLESS.items()]
    render_frames(composition(layers, width=W, height=H, fps=FPS, duration=2), [0, 0.5, 1.5], resolver=resolver)
    assert asked == []
