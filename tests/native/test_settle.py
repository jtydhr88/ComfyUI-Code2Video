from __future__ import annotations

import copy

import numpy as np
import pytest

from code2video.media import MediaResolver
from code2video.render import render_frames, reuse
from code2video.render.settle import settled
from code2video.schema.build import append, composition, keyframes, layer

W, H, FPS = 160, 90, 10
pytestmark = pytest.mark.native_only


@pytest.fixture
def resolver(tmp_path):
    return MediaResolver(roots={k: tmp_path for k in ("input", "output", "temp")}, allow_files=False)


def dots(**kw):
    return layer("particles", {"preset": "none", "seed": 3, "emitter": "box", "emitter_width": 1, "emitter_height": 1, "rate": 20, "lifetime": 3,
                               "prewarm": 3, "size": 0.04, "colors": ["#ffffff"]}, **kw)


def box(x, **kw):
    return append(layer("shape", {"shape": "rect", "width": 0.2, "height": 0.4, "fill": "#ff8800"}, **kw), "transform", {"x": x, "y": 0.5})


def part(shared, length, offset, own, params=None):
    return composition([append(shared, "timeRemap", {"offset": offset}), own], width=W, height=H, fps=FPS, duration=length, params=params)


def film(total, marks, title="A"):
    shared = layer("group", duration=total, children=[dots(), *(box(0.2, start=t, duration=2) for t in marks)])
    fields = {"a": {"type": "string", "default": title}, "b": {"type": "color", "default": "#00ff00"}}
    return [part(shared, 3, 0, layer("text", {"text": "{{a}}", "size": 0.3}), fields),
            part(shared, 4, 3, append(layer("shape", {"shape": "ellipse", "width": 0.3, "height": 0.3, "fill": "{{b}}"}, duration=20), "exit",
                                      {"preset": "fade", "duration": 1}), fields)]


def keys(comps, resolver):
    return [reuse.key(settled(c, None, resolver), resolver) for c in comps]


def test_a_longer_film_a_later_mark_and_the_words_of_another_section_keep_a_sections_key(resolver, monkeypatch):
    monkeypatch.setattr(reuse, "renderer", list)
    first = keys(film(7, [1]), resolver)
    assert keys(film(30, [1]), resolver) == first
    assert keys(film(30, [1, 12, 20]), resolver) == first
    one, two = keys(film(7, [1], title="B"), resolver)
    assert one != first[0] and two == first[1]
    one, two = keys(film(7, [1, 5]), resolver)
    assert one == first[0] and two != first[1]


CASES = {
    "shared": lambda: film(30, [1, 5, 20])[1],
    "exit past the end": lambda: composition([append(box(0.5, duration=9), "exit", {"preset": "fade", "duration": 1})], width=W, height=H, fps=FPS,
                                             duration=2),
    "exit at the end": lambda: composition([append(layer("group", children=[box(0.4), box(0.7, start=1, duration=8), box(0.1, start=6, duration=1)]),
                                                   "exit", {"preset": "fade", "duration": 1})], width=W, height=H, fps=FPS, duration=2),
    "children end first": lambda: composition([append(layer("group", children=[box(0.4, duration=1), box(0.7, start=8)]), "exit",
                                                      {"preset": "fade", "duration": 0.5})], width=W, height=H, fps=FPS, duration=3),
    "reverse": lambda: composition([append(layer("group", duration=9, children=[append(box(0.4), "animate", {
        "property": "x", "value": keyframes((0, 0.1), (3, 0.9))}), box(0.7, start=7)]), "timeRemap", {"reverse": True})], width=W, height=H,
        fps=FPS, duration=3),
    "reverse with an end": lambda: composition([append(layer("group", children=[append(box(0.4, duration=6), "animate", {
        "property": "x", "value": keyframes((0, 0.1), (6, 0.9))}), append(box(0.7, duration=4), "exit", {"preset": "fade", "duration": 2})]),
        "timeRemap", {"speed": 2, "offset": 0.5})], width=W, height=H, fps=FPS, duration=2),
    "curve": lambda: composition([append(layer("group", children=[dots(), box(0.6, start=1.5), box(0.2, start=30)]), "timeRemap", {
        "curve": keyframes((0, 0), (1, 2.5), (3, 1))})], width=W, height=H, fps=FPS, duration=3),
    "sequence": lambda: composition([layer("sequence", {"transitions": [{"preset": "crossfade", "duration": 0.5}]}, children=[
        layer("group", duration=1.5, children=[box(0.3), box(0.6, duration=9), box(0.8, start=5)]),
        layer("group", duration=9, children=[box(0.5), dots(start=0.2, duration=20)])])], width=W, height=H, fps=FPS, duration=4),
    "nested": lambda: composition([layer("precomp", {"composition": composition([box(0.5, duration=20), box(0.2, start=8), dots()], width=W,
                                                                               height=H, fps=FPS, duration=10,
                                                                               params={"x": {"type": "string", "default": "no"}}),
                                                     "values": {"x": "yes"}})], width=W, height=H, fps=FPS, duration=2),
    "rows": lambda: composition([layer("group", {"layout": "row"}, children=[box(0.5), box(0.5, start=6), box(0.5)])], width=W, height=H, fps=FPS,
                                duration=2),
}


@pytest.mark.parametrize("name", CASES)
def test_a_settled_composition_draws_the_same_pictures(name, resolver):
    comp = CASES[name]()
    before = copy.deepcopy(comp)
    times = [k / FPS for k in range(round(comp["canvas"]["duration"] * FPS))]
    plain = render_frames(comp, times, resolver=resolver).images
    out = settled(comp, None, resolver)
    assert comp == before and len(np.unique(plain)) > 1
    assert all(np.array_equal(a, b) for a, b in zip(plain, render_frames(out, times, resolver=resolver).images))
