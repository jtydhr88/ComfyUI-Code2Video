from __future__ import annotations

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from code2video.agent.steady import Expected
from code2video.agent.video import decode, inspect
from code2video.kinds import load_all
from code2video.render import render_video
from code2video.render.encode import VideoWriter
from code2video.schema.build import composition, keyframes, layer
from tests import fixtures_3d as F3
from tests.scene_3d import cam, obj

load_all()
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


def scene(engine="blender", **kw):
    return layer("scene3d", {"objects": [], "engine": engine}, **kw)


def shifted(base, x):
    return np.roll(base, round(x), 1)


def one_wrong(at, frames=48, speed=0):
    base = picture()
    return [shifted(base, 300 if i == at else speed * i) for i in range(frames)]


def told(path, *comps):
    return inspect(path, expected=Expected.of(comps))


@pytest.mark.parametrize("quality", [{"crf": 18}, {"crf": 23, "preset": "veryfast"}])
def test_noise_of_a_scene_drawn_by_blender_is_measured_and_is_no_problem(tmp_path, quality):
    path = write(tmp_path / "n.mp4", noisy(picture(), 2.0), **quality)
    rep = told(path, (film(scene()),))
    (a, b, level), = rep["flicker_s"]
    assert a < 0.1 and b >= 1.0 and 0.4 < level < 4 and rep["jumps_s"] == rep["problems"] == []
    louder = told(write(tmp_path / "l.mp4", noisy(picture(), 3.0), **quality), (film(scene()),))
    assert louder["flicker_s"][0][2] > level
    still = told(write(tmp_path / "s.mp4", [picture()] * 30, **quality), (film(scene()),))
    assert still["flicker_s"] == still["jumps_s"] == still["problems"] == []
    unknown = inspect(path)
    assert "flicker_s" not in unknown and unknown["problems"] == []


@pytest.mark.parametrize("lay", [layer("video", {"src": "input:a.mp4"}), layer("shader", {"glsl": "x"}), layer("particles"), layer("code", {"code": "x"}),
                                 scene("pygfx"), scene("raycast")], ids=lambda x: x["params"].get("engine", x["kind"]))
def test_noise_without_a_scene_drawn_by_blender_is_not_measured(tmp_path, lay):
    rep = told(write(tmp_path / "n.mp4", noisy(picture(), 2.0)), (film(lay),))
    assert rep["flicker_s"] == rep["problems"] == []


def test_flicker_is_measured_while_the_scene_is_on_screen(tmp_path):
    path = write(tmp_path / "n.mp4", noisy(picture(), 2.0, frames=72))
    inner = layer("precomp", {"composition": film(scene(), duration=1)}, start=1.0)
    for lay in (scene(start=1.0, duration=1.0), inner):
        (a, b, _), = told(path, (film(lay, duration=3),))["flicker_s"]
        assert 1.0 <= a <= 1.1 and 1.5 <= b < 2.0
    mesh, traced = film(scene("pygfx"), duration=1.5), film(scene(), duration=1.5)
    (a, b, _), = told(path, (mesh, None, None), (mesh, None, "blender"))["flicker_s"]
    assert 1.5 <= a <= 1.6 and b > 2.0
    assert told(path, (mesh,), (traced, None, "raycast"))["flicker_s"] == []


def test_light_that_wavers_and_a_camera_that_moves_are_not_flicker(tmp_path):
    base, rng = picture(), np.random.default_rng(1)
    fire = [base * (1 + 0.02 * rng.normal()) for _ in range(30)]
    assert told(write(tmp_path / "f.mp4", fire), (film(scene()),))["flicker_s"] == []
    fine = base + 30 * gaussian_filter(rng.normal(size=(H, W, 1)).astype(np.float32), (2, 2, 0)) / 0.14
    assert told(write(tmp_path / "m.mp4", [shifted(fine, 3 * i) for i in range(30)]), (film(scene()),))["flicker_s"] == []


@pytest.mark.parametrize("speed", [0, 4])
def test_a_wrong_frame_is_a_jump(tmp_path, speed):
    path = write(tmp_path / "w.mp4", one_wrong(20, speed=speed))
    rep = told(path, (film(card()),))
    assert rep["jumps_s"] == [round(20 / FPS, 2)] and "one wrong frame" in rep["problems"][0]
    unknown = inspect(path)
    assert unknown["jumps_s"] == rep["jumps_s"] and unknown["problems"] == []
    assert told(write(tmp_path / "ok.mp4", one_wrong(-1, speed=speed)), (film(card()),))["jumps_s"] == []


def test_a_picture_that_changes_and_stays_is_no_jump(tmp_path):
    a, b = picture(1), picture(2)
    for n in (2, 24):
        path = write(tmp_path / f"{n}.mp4", [a] * 24 + [b] * n + [a] * (24 - n))
        assert told(path, (film(card()),))["jumps_s"] == inspect(path)["jumps_s"] == []


def test_a_wrong_frame_of_a_later_section_has_the_time_of_the_film(tmp_path):
    path = write(tmp_path / "w.mp4", one_wrong(36, frames=60))
    flash = card(start=0.5, duration=1 / FPS)
    one, two = film(card(), duration=1.0), film(card(), duration=1.5)
    assert told(path, (one,), (two,))["jumps_s"] == [1.5]
    assert told(path, (film(card(), flash, duration=1.0),), (two,))["jumps_s"] == [1.5]
    assert told(path, (one,), (film(card(), flash, duration=1.5),))["jumps_s"] == []
    ninth = Expected.of([(film(card(), duration=1.02),)] * 8 + [(film(card(), flash, duration=1.5),)])
    assert ninth.covers(8.5, 1 / FPS) and not ninth.covers(8.66, 1 / FPS)


def test_the_single_frames_a_film_asks_for():
    def covered(comp, *times):
        ex = Expected.of([(comp,)])
        return [ex.covers(t, 1 / FPS) for t in times]
    assert covered(film(card(start=0.5, duration=1 / FPS)), 0.5, 1.0) == [True, False]
    assert covered(film(card(start=0.5, duration=0.5)), 0.5, 1.0) == [False, False]
    assert covered(film(layer("video", {"src": "input:a.mp4"}, start=0.5, duration=0.5)), 0.2, 0.7, 1.3) == [False, True, False]
    for name, flashes in (("sliceGlitch", True), ("vhsDistortion", True), ("filmGrain", False), ("blur", False)):
        lay = card(chain=[{"v": 1, "kind": "effect", "params": {"name": name}}], start=0.5, duration=0.5)
        assert covered(film(lay), 0.2, 0.7) == [False, flashes], name
    for preset, seconds, there in (("cut", 0, [True, False, False]), ("circleIris", 0.4, [True, True, False])):
        seq = layer("sequence", {"transitions": [{"preset": preset, "duration": seconds}]}, start=0.2, children=[card(duration=0.8), card(duration=0.8)])
        joint = 1.0 - seconds
        assert covered(film(seq), joint, joint + 0.2, joint - 0.2) == there



def flash(a, b, at=1.0, **p):
    kf = keyframes((0, a, "hold"), (at, b, "hold"), (at + 0.04, a, "hold"))
    return {**kf, "params": {**kf["params"], **p}}


def test_a_frame_with_a_key_of_the_film_beside_it_is_no_jump():
    def covered(comp, *frames):
        ex = Expected.of([(film(card(), duration=1.02),), (comp,)])
        return [ex.covers((24 + n) / FPS, 1 / FPS) for n in frames]
    faded = lambda anim, **kw: card(chain=[{"v": 1, "kind": "transform", "params": {"opacity": anim}}], **kw)  # noqa: E731
    assert covered(film(faded(flash(0, 1))), 22, 23, 24, 25, 26) == [False, True, True, True, False]
    assert covered(film(faded(flash(0, 1, at=0.5), start=0.5)), 16, 24) == [False, True]
    assert covered(film(faded(flash(0, 1, clock="film"), start=0.5)), 12, 24, 36) == [False, True, False]
    assert covered(film(faded(flash(0, 1), duration=0.5)), 24) == [False]
    inner = film(faded(flash(0, 1, at=0.5)), duration=1.0)
    for speed, n in ((1.0, 12), (0.5, 24)):
        remap = {"v": 1, "kind": "timeRemap", "params": {"curve": keyframes((0, 0), (2, 2 * speed))}}
        for chain in ([{**remap, "params": {"speed": speed}}], [remap]):
            assert covered(film(layer("precomp", {"composition": inner}, duration=2.0, chain=chain)), n, n + 6) == [True, False]


@pytest.mark.native_only
@pytest.mark.parametrize("where", ["opacity", "colour", "effect"])
def test_a_flash_the_film_keys_itself_is_no_jump(tmp_path, where):
    def shot(high):
        fill = flash("#203040", "#f0f0f0") if high and where == "colour" else "#806040"
        chain = {"opacity": [{"v": 1, "kind": "transform", "params": {"opacity": flash(1, 0) if high else 1}}],
                 "effect": [{"v": 1, "kind": "effect", "params": {"name": "brightness", "amount": flash(1, 2) if high else 1}}]}.get(where)
        full = layer("shape", {"shape": "rect", "width": 1.0, "height": 1.0, "fill": fill}, chain=chain)
        return composition([layer("background", {"fill": "#ffffff"}), full], width=W // 3, height=H // 3, fps=FPS, duration=2)
    render_video(shot(True), tmp_path / "f.mp4", backend="native", determinism=False)
    assert told(tmp_path / "f.mp4", (shot(False),))["jumps_s"] == [1.0]
    rep = told(tmp_path / "f.mp4", (shot(True),))
    assert rep["jumps_s"] == rep["problems"] == []


SAID = [{"text": w, "start": t, "end": t + 0.3, "new_page": t == 1.2} for t, w in (
    (0.2, "Every film"), (0.6, "starts small"), (1.2, "then grows"), (1.6, "far bigger"))]
KINDS = {
    "captions": layer("captions", {"words": SAID, "size": 0.14, "max_chars": 24}),
    "counter": layer("counter", {"to": 100, "size": 0.6}),
    "chart": layer("chart", {"width": 0.8, "height": 0.8, "data": {"labels": ["a", "b"], "series": [{"values": [3, 7]}]}}),
    "cursor": layer("cursor", {"path": [[0, 0.2, 0.2], [1, 0.7, 0.6]], "clicks": [1.2], "size": 0.4}),
    "device": layer("device", {"device": "browser", "width": 0.8}, children=[layer("background", {"fill": "#e0e0e0"}, duration=1.0),
                                                                             layer("background", {"fill": "#40a060"}, start=1.0)]),
    "route": layer("route", {"points": [[2, 48], [5, 43], [8, 50]], "bounds": [-5, 41, 10, 52]}),
    "looping 3D": layer("scene3d", {"objects": [obj("model", src="input:arm.glb", animation="lift", animation_loop=True), cam(), obj("lights")]}),
}


@pytest.mark.native_only
@pytest.mark.parametrize("kind", KINDS)
def test_a_layer_that_changes_by_itself_does_not_jump(tmp_path, resolver, kind):
    F3.animated_glb(resolver.roots["input"] / "arm.glb")
    comp = composition([layer("background", {"fill": "#182030"}), KINDS[kind]], width=W // 2, height=H // 2, fps=FPS, duration=2.5)
    render_video(comp, tmp_path / "k.mp4", resolver=resolver, backend="native", determinism=False)
    rep = told(tmp_path / "k.mp4", (comp,))
    assert rep["jumps_s"] == rep["problems"] == []
    shown = [f.astype(int) for _, f in decode(tmp_path / "k.mp4")[0]]
    assert max(np.abs(a - b).mean() for a, b in zip(shown, shown[1:])) > 0.1
