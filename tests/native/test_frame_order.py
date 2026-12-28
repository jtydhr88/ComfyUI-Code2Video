import numpy as np
import pytest
from PIL import Image

from code2video.media import MediaResolver
from code2video.render import prepare
from code2video.render.native import NativeSession, thread
from code2video.schema.build import composition, entry, keyframes, layer
from tests.native.scenes import resolver_for

pytestmark = pytest.mark.native_only
SERIF = '"Noto Serif SC", serif'


def film(params, chain):
    return composition([layer("text", {"text": g, "font": SERIF, "weight": 700, "color": "#0a2744", **params},
                              start=i * 0.2, duration=0.2, chain=chain) for i, g in enumerate("春山夏水秋花冬雪")],
                       width=640, height=480, fps=30, duration=1.6, background="#dfe8f5")


def frames(comp, order, resolver=None):
    def go():
        s = NativeSession(prepare(comp, resolver=resolver or MediaResolver()))
        if s.raster.gr is not None:
            s.raster.gr.freeGpuResources()
        try:
            return {n: s.frame(n).copy() for n in order}
        finally:
            s.close()
    return thread.call(go)


@pytest.mark.parametrize("params, chain", [
    ({"size": 0.45}, [entry("enter", {"preset": "blurIn", "duration": 0.1})]),
    ({"size": 0.55, "stroke_width": 0.01, "stroke_color": "#ffffff"}, [entry("transform", {"rotation": 7})]),
    ({"size": 0.25}, [entry("textAnimator", {"preset": "flip", "split": "char", "duration": 0.4})]),
], ids=["large", "outlined", "perspective"])
def test_a_frame_alone_equals_the_frame_in_sequence(params, chain):
    comp = film(params, chain)
    film_frames = frames(comp, range(48))
    differ = [n for n in range(1, 48, 4) if not np.array_equal(frames(comp, [n])[n], film_frames[n])]
    assert differ == []


def test_large_text_in_a_code_layer_does_not_depend_on_the_frames_before():
    code = ("function renderAt(t) { const g = document.getElementById('stage').getContext('2d'); "
            "g.font = '700 230px \"Noto Serif SC\"'; g.fillStyle = '#0a2744'; "
            "g.fillText('春山夏水秋花冬雪'[Math.floor(t * 5 + 1e-6)], 100, 300); }")
    comp = composition([layer("code", {"code": code})], width=640, height=480, fps=5, duration=1.6)
    film_frames = frames(comp, range(8))
    assert [n for n in range(8) if not np.array_equal(frames(comp, [n])[n], film_frames[n])] == []


def test_a_picture_drawn_large_first_is_small_the_same(tmp_path):
    (tmp_path / "input").mkdir()
    noise = np.random.default_rng(0).integers(0, 256, (300, 400, 4), np.uint8)
    Image.fromarray(noise, "RGBA").save(tmp_path / "input" / "noise.png")
    shrink = [entry("transform", {"scale": keyframes((0, 1.5), (1, 0.3)), "rotation": 10})]
    comp = composition([layer("image", {"src": "input:noise.png", "width": 1.0, "height": 1.0}, chain=shrink)],
                       width=640, height=360, fps=30, duration=1.0)
    ahead = frames(comp, [0, 24, 29], resolver_for(tmp_path))
    for n in (24, 29):
        alone = frames(comp, [n], resolver_for(tmp_path))[n]
        assert np.array_equal(alone, ahead[n]), n
