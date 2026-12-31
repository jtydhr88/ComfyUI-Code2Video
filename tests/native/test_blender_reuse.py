import copy
import json

import numpy as np
import psutil
import pytest

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import prepare, render_range, render_video, renderer, reuse, workers
from code2video.render.backend import PER_SCENE, drawn_with
from code2video.render.blender import find
from code2video.render.blender.pool import BLENDER
from code2video.render.native import NativeSession
from code2video.render.native.evaluate import evaluate_frame
from code2video.render.native.thread import call
from code2video.render.native.three_d import client
from code2video.render.workers import WorkerError
from tests.native.scenes import comp, kf, text, tr
from tests.native.scenes_3d import anim, o, s3d
from tests.native.test_blender_scene import DAY, close_workers, layer, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = pytest.mark.native_only
W, H = 192, 108
BOX = o("primitive", shape="box", size=[1.4, 1.4, 1.4], color="#e07a5f", roughness=0.4)


@pytest.fixture
def frames(monkeypatch):
    asked = []
    for pool in (BLENDER, client.POOL3D):
        def counted(op, args, *rest, pool=pool, call=pool.call):
            if op == "frame":
                asked.append(pool)
            return call(op, args, *rest)
        monkeypatch.setattr(pool, "call", counted)
    return asked


def camera(end=2.0, middle=1.0):
    return o("camera", [anim("x", kf((0, 0, "linear"), (0.5, middle, "linear"), (0.9, end, "linear")))], position=[0, 1, 5], target=[0, 0, 0], fov=35)


def film(title="One", view=None, under=(), **kw):
    c = comp([*under, s3d([BOX, view or camera(), DAY], engine="blender", samples=8), text(title, [tr(x=0.5, y=0.85)], size=0.1)], w=W, h=H, duration=1.0)
    c["canvas"].update(fps=10, **kw)
    return c


def drawn(c, store=None):
    return render_range(c, list(range(10)), transparent=False, store=store, backend="native").images


def same(a, b):
    return [np.array_equal(x, y) for x, y in zip(a, b)]


@needs_blender
def test_a_film_rendered_again_or_with_other_words_draws_no_frame_with_blender(tmp_path, frames):
    store, told = tmp_path / "layers", []
    render_video(film(), tmp_path / "a.mp4", store=store, progress=lambda i, n: told.append((i, n)))
    assert len(frames) == 10 and told == [(i, 10) for i in range(1, 11)]
    assert (render_video(film(), tmp_path / "b.mp4", store=store).frames, len(frames)) == (10, 10)
    again = drawn(film(), store)
    drawn(film("Two"), store)
    lower = drawn(film(under=[{"v": 1, "kind": "background", "params": {"fill": "#224466"}}]), store)
    assert len(frames) == 10 and not any(same(again, lower))
    assert all(same(again, drawn(film(), store)))


@needs_blender
def test_only_the_changed_end_of_a_camera_move_is_drawn_again(tmp_path, frames):
    before = drawn(film(), tmp_path)
    after = drawn(film(view=camera(end=2.7)), tmp_path)
    assert len(frames) == 14 and same(before, after) == [True] * 6 + [False] * 4


@needs_blender
@pytest.mark.parametrize("canvas", [{}, {"motion_blur": {"samples": 6, "shutter": 180, "phase": 0}}], ids=["sharp", "blur"])
def test_a_scene_moved_inside_its_film_finds_its_frames(tmp_path, frames, canvas):
    first = drawn(film(**canvas), tmp_path)
    c = film(**canvas)
    c["canvas"]["duration"] = 4.3
    c["layers"] = [{"v": 1, "kind": "group", "start": 3.3, "duration": 1.0, "params": {}, "children": c["layers"]}]
    moved = render_range(c, list(range(33, 43)), transparent=False, store=tmp_path, backend="native").images
    assert len(frames) == 10 and all(same(first, moved))


@pytest.mark.parametrize("fps", [24, 30, 60, 120])
def test_a_time_of_a_scene_is_the_same_wherever_it_starts_and_no_other_time(fps):
    lay = layer("blender", [BOX, camera(), DAY])

    def states(start, frames):
        c = comp([s3d([BOX])], w=W, h=H, duration=start + 1.0)
        c["canvas"]["fps"], c["layers"][0]["start"] = fps, start
        s = call(NativeSession, prepare(c))
        times = [call(evaluate_frame, s, s.roots, start * fps + f)[0].st.ct for f in frames]
        call(s.close)
        return [json.dumps(lay.state(t, W, H, False)) for t in times]
    whole, near = range(fps // 2), [5 + k / 1000 for k in range(20)]
    first, close = states(0, whole), states(0, near)
    assert first == [json.dumps(lay.state(n / fps, W, H, False)) for n in whole]
    assert len({*first, *close}) == len(whole) + len(near) - 1
    for start in (2, 5.5, 61.5, 3600):
        assert states(start, whole) == first and states(start, near) == close


@needs_blender
@pytest.mark.parametrize("change", [{"motion_blur": {"samples": 4, "shutter": 180, "phase": -90}}, {"width": 96, "height": 54}], ids=["blur", "size"])
def test_another_shutter_or_size_is_another_picture(tmp_path, frames, change):
    drawn(film(), tmp_path)
    drawn(film(**change), tmp_path)
    drawn(film(**change), tmp_path)
    assert len(frames) == 20


@needs_blender
def test_a_scene_that_stands_still_is_drawn_once(frames):
    drawn(film(view=o("camera", position=[0, 1, 5], target=[0, 0, 0])))
    assert len(frames) == 1


@needs_blender
def test_a_cancelled_render_ends_blender_and_the_next_one_starts_it_again(tmp_path, monkeypatch):
    from comfy.model_management import InterruptProcessingException
    pids, call = [], BLENDER.call

    def noted(op, args, *rest):
        if op == "frame":
            pids.append(BLENDER.worker.pid)
        return call(op, args, *rest)

    def cancel():
        if pids:
            raise InterruptProcessingException()
    monkeypatch.setattr(BLENDER, "call", noted)
    monkeypatch.setattr(workers, "SLOW", 0.0)
    with monkeypatch.context() as m:
        m.setattr(renderer, "_interrupted", cancel)
        with pytest.raises(InterruptProcessingException):
            render_video(film(), tmp_path / "a.mp4", store=tmp_path / "layers", determinism=False)
    assert len(pids) == 1 and not psutil.pid_exists(pids[0]) and not BLENDER.worker.alive() and not (tmp_path / "a.mp4").exists()
    assert render_video(film(), tmp_path / "a.mp4", store=tmp_path / "layers", determinism=False).frames == 10
    assert len(set(pids)) == 2


def two_scenes():
    c = comp([s3d([{**BOX, "params": {**BOX["params"], "color": c}}, camera(), DAY], engine=e, width=0.5, samples=8)
              for e, c in (("pygfx", "#e07a5f"), ("raycast", "#5f9ee0"))], w=W, h=H, duration=1.0)
    c["layers"][1] = {"v": 1, "kind": "precomp", "params": {"composition": {**c, "layers": [c["layers"][1]]}}}
    return c


def test_the_engine_of_a_render_goes_to_every_scene_and_leaves_the_film_as_it_is():
    film = two_scenes()
    kept = copy.deepcopy(film)
    over = drawn_with(film, "blender")
    assert film == kept and drawn_with(film, PER_SCENE) == kept
    assert json.dumps(over).count('"engine": "blender"') == 2 and json.dumps(over).count('"engine"') == 2


@needs_blender
def test_the_render_nodes_draw_every_scene_with_the_engine_they_name(tmp_path, monkeypatch, frames):
    from code2video.nodes import render as nodes
    monkeypatch.setattr(reuse, "layers", lambda: tmp_path)
    monkeypatch.setattr(nodes, "resolver", MediaResolver)
    film = two_scenes()
    kept = copy.deepcopy(film)
    for engine, by in ((PER_SCENE, [client.POOL3D]), ("blender", [BLENDER, BLENDER]), ("pygfx", [client.POOL3D] * 2), ("raycast", [])):
        frames.clear()
        nodes.RenderFrames.execute(film, "0", engine_3d=engine)
        assert frames == by and film == kept


def test_the_blender_version_is_part_of_what_a_render_is_kept_by(monkeypatch, resolver):
    keys = []
    for version in ((4, 5, 0), (5, 3, 1)):
        monkeypatch.setattr(reuse, "find_blender", lambda: find.Blender("blender", version))
        keys.append([reuse.key(c, resolver) for c in (film(), drawn_with(two_scenes(), "blender"), two_scenes(),
                                                       comp([s3d([o("model", src="input:a.blend")])]))])
    assert [a == b for a, b in zip(*keys)] == [False, False, True, False]


def test_a_machine_without_blender_is_told_which_scene_needs_it(monkeypatch):
    monkeypatch.setattr(find, "candidates", list)
    with pytest.raises(FileNotFoundError, match=r"3d scene layer layers\[0\].*: Blender not found: install Blender 4.5 or newer.*C2V_BLENDER"):
        drawn(film())


def test_a_full_graphics_card_is_named_with_the_scene():
    e = layer("blender", [BOX, DAY]).fault(WorkerError("c2v-blender: RuntimeError: Error: System is out of GPU and shared host memory\nError: again\n"))
    assert type(e) is WorkerError and "3D: the graphics card has no memory left for Blender" in str(e) and str(e).endswith("shared host memory)")
