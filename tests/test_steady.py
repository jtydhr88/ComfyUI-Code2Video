from __future__ import annotations

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from code2video.agent.steady import Expected
from code2video.agent.video import inspect
from code2video.render.encode import VideoWriter
from code2video.schema.build import composition, keyframes, layer

pytestmark = pytest.mark.neutral
W, H, FPS = 960, 540, 24


def picture(seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    soft = gaussian_filter(rng.normal(size=(H, W, 3)).astype(np.float32), (30, 30, 0))
    return 120 + 40 * soft / soft.std()


def write(path, images, **kw):
    w = VideoWriter(path, W, H, FPS, **kw)
    for img in images:
        w.write(np.clip(np.rint(img), 0, 255).astype(np.uint8))
    w.close()
    return path


def noisy(base, amount, frames=30):
    rng = np.random.default_rng(0)
    for _ in range(frames):
        n = gaussian_filter(rng.normal(size=(H, W)).astype(np.float32), 3)
        yield base + amount * (n / n.std())[..., None]


def film(*layers, duration=2.0):
    return composition(list(layers), width=W, height=H, fps=FPS, duration=duration)


def card(**kw):
    return layer("shape", {"shape": "rect", "width": 0.5, "height": 0.5}, **kw)


def shifted(base, x):
    return np.roll(base, round(x), 1)


@pytest.mark.parametrize("quality", [{"crf": 18}, {"crf": 23, "preset": "veryfast"}])
def test_noise_of_every_frame_is_flicker_and_a_still_picture_is_not(tmp_path, quality):
    rep = inspect(write(tmp_path / "n.mp4", noisy(picture(), 2.0), **quality), expected=Expected.of([(film(card()), None)]))
    (a, b), = rep["flicker_s"]
    assert a < 0.1 and b >= 1.0 and "more samples" in rep["problems"][0] and rep["jumps_s"] == []
    still = inspect(write(tmp_path / "s.mp4", [picture()] * 30, **quality), expected=Expected.of([(film(card()), None)]))
    assert still["flicker_s"] == still["jumps_s"] == still["problems"] == []


def test_light_that_wavers_and_a_camera_that_moves_are_not_flicker(tmp_path):
    base, rng = picture(), np.random.default_rng(1)
    fire = [base * (1 + 0.02 * rng.normal()) for _ in range(30)]
    assert inspect(write(tmp_path / "f.mp4", fire))["flicker_s"] == []
    fine = base + 30 * gaussian_filter(rng.normal(size=(H, W, 1)).astype(np.float32), (2, 2, 0)) / 0.14
    assert inspect(write(tmp_path / "m.mp4", [shifted(fine, 3 * i) for i in range(30)]))["flicker_s"] == []


def test_grain_that_the_film_asks_for_is_no_flicker(tmp_path):
    path = write(tmp_path / "g.mp4", noisy(picture(), 2.0))
    grain = card(chain=[{"v": 1, "kind": "effect", "params": {"name": "filmGrain"}}])
    assert inspect(path, expected=Expected.of([(film(grain), None)]))["flicker_s"] == []
    unknown = inspect(path)
    assert unknown["flicker_s"] and unknown["problems"] == []


def test_a_wrong_frame_is_a_jump(tmp_path):
    base = picture()
    for speed in (0, 4):
        frames = [shifted(base, speed * i) for i in range(40)]
        frames[20] = shifted(base, 300)
        rep = inspect(write(tmp_path / f"{speed}.mp4", frames), expected=Expected.of([(film(card()), None)]))
        assert rep["jumps_s"][0] == round(20 / FPS, 2) and "jumps" in rep["problems"][0]
    assert inspect(write(tmp_path / "ok.mp4", [shifted(base, 4 * i) for i in range(40)]))["jumps_s"] == []


def test_a_cut_of_the_film_is_no_jump_and_a_step_elsewhere_is(tmp_path):
    a, b = picture(1), picture(2)
    path = write(tmp_path / "c.mp4", [a] * 24 + [b] * 24)
    cut = film(card(duration=1.0), card(start=1.0))
    camera = film(layer("scene3d", {"objects": [], "camera": keyframes((0, 0, "hold"), (1.0, 1, "hold"))}))
    smooth = film(card(chain=[{"v": 1, "kind": "transform", "params": {"x": keyframes((0, 0.2), (2, 0.8))}}]))
    for known, jumps in ((cut, []), (camera, []), (smooth, [1.0])):
        assert inspect(path, expected=Expected.of([(known, None)]))["jumps_s"] == jumps
    assert inspect(path)["jumps_s"] == []
    halves = [(film(card(), duration=1.0), None)] * 2
    assert inspect(path, expected=Expected.of(halves))["jumps_s"] == []


def test_the_times_a_film_changes_at_once():
    def covered(comp, *times, values=None):
        ex = Expected.of([(comp, values)])
        return [ex.covers(t, 1 / FPS) for t in times]
    entered = card(chain=[{"v": 1, "kind": "enter", "params": {"preset": "pop", "duration": 0.4}}], start=0.5)
    assert covered(film(entered), 0.5, 0.8, 1.2) == [True, True, False]
    scenes = layer("sequence", {"transitions": [{"preset": "cut", "duration": 0}]}, children=[card(duration=0.7), card(duration=1.0)])
    assert covered(film(scenes), 0.7, 1.2) == [True, False]
    words = layer("text", {"text": keyframes((0, "one"), (1.2, "two"))})
    assert covered(film(words), 1.2) == [True]
    inner = film(card(duration=0.5), card(start=0.5), duration=1.0)
    slow = layer("precomp", {"composition": inner}, duration=2.0, chain=[{"v": 1, "kind": "timeRemap", "params": {"speed": 0.5}}])
    assert covered(film(slow), 0.5, 1.0) == [False, True]
    late = {**film(card(chain=[{"v": 1, "kind": "transform", "params": {"x": {"$param": "way"}}}])),
            "params": {"way": {"type": "json", "default": keyframes((0, 0), (0.6, 1, "hold"), (1.5, 0))}}}
    assert covered(late, 0.3, 1.5) == [False, True]
    assert covered(film(layer("code", {"code": "x"})), 1.3) == [True]
