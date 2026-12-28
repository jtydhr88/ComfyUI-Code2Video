import numpy as np
import pytest

from code2video.render.blender.pool import BLENDER
from tests import fixtures_3d as F3
from tests.native import fixtures_raycast as FR
from tests.native.scenes import comp, kf, tr
from tests.native.scenes_3d import anim, o, s3d
from tests.native.test_blender_scene import DARK, DAY, FRONT, close_workers, drawn, linear, needs_blender  # noqa: F401

pytestmark = [pytest.mark.native_only, needs_blender]
W, H = 320, 180
BALL = dict(shape="sphere", size=[0.8, 0.8, 0.8], material="basic", color="#ffffff")


@pytest.fixture
def frames(monkeypatch):
    asked, call = [], BLENDER.call

    def counted(op, args, *rest):
        if op == "frame":
            asked.append(args)
        return call(op, args, *rest)
    monkeypatch.setattr(BLENDER, "call", counted)
    return asked


def film(objects, ns, blur, chain=(), engine="blender", **kw):
    from code2video.render import render_frames
    c = comp([s3d(objects, chain, engine=engine, samples=64, tone_mapping="none", **kw)], w=W, h=H, duration=1.0, **({"motion_blur": blur} if blur else {}))
    return [np.asarray(i)[..., :3] for i in render_frames(c, ns, backend="native").images]


def across(*ends, over=1.0):
    return anim("x", kf((0, ends[0], None), (over, ends[1], None)))


def test_a_moving_object_is_blurred_by_one_render_per_frame(frames):
    ball = [o("primitive", [across(-3, 12)], **BALL), FRONT, DARK]
    sharp, blurred = film(ball, [0.2, 0.3], None), film(ball, [0.2, 0.3], {"samples": 16, "shutter": 360, "phase": 0})
    assert len(frames) == 4 and [bool(a["opened"]) for a in frames] == [False, False, True, True]
    other = film(ball, [0.2], {"samples": 64, "shutter": 360, "phase": 0}, engine="pygfx")[0]
    rows = [i[H // 2, :, 0] / 255 for i in (sharp[0], blurred[0], other)]
    wide = [int((r > 0.02).sum()) for r in rows]
    assert wide[1] > wide[0] + 15 and abs(wide[1] - wide[2]) <= 3
    assert rows[1].sum() == pytest.approx(rows[0].sum(), rel=0.05)
    assert np.abs(rows[1] - rows[2]).max() < 0.15 and np.abs(np.diff(rows[1])).max() < 0.25


@pytest.mark.parametrize("chain", [[tr(motion_blur=True)], [tr(motion_blur=True), anim("x", kf((0, 0.4, None), (1, 0.6, None)))]], ids=["still", "moving"])
def test_a_layer_with_its_own_motion_blur_is_rendered_once_per_frame_too(frames, chain):
    img = film([o("primitive", [across(-3, 12)], **BALL), FRONT, DARK], [0.2], None, chain)[0]
    assert len(frames) == 1 and frames[0]["opened"]
    assert (img[..., 0] > 127).any()


def test_a_cut_to_another_camera_is_not_smeared():
    other = o("camera", position=[6, 0, 0.01], target=[0, 0, 0], fov=20)
    shots = [o("primitive", **BALL), FRONT, other, DARK]
    cut = {"camera": kf((0, 0, "hold"), (0.2, 1, "hold"))}
    blur = {"samples": 8, "shutter": 180, "phase": -90}
    cutting, after = film(shots, [0.2, 0.3], blur, **cut)
    assert np.abs(cutting.astype(int) - after).max() <= 2


CASES = {"object": lambda d: [o("primitive", [across(-1, 1, over=0.2)], **BALL), FRONT],
         "turning": lambda d: [o("primitive", [anim("rotation", kf((0, 0, None), (0.2, 120, None)))], shape="box", size=[3, 0.2, 0.2], material="basic"), FRONT],
         "camera": lambda d: [o("primitive", position=[0, 0, 2], **BALL), o("camera", [across(-1, 1, over=0.2)], position=[0, 0, 6], target=[0, 0, 0], fov=35)],
         "node": lambda d: [o("model", src=f"file:{F3.animated_glb(d / 'a.glb')}", fit=2.4, animation="spin", animation_speed=6), FRONT],
         "bones": lambda d: [o("model", src=f"file:{F3.skinned_glb(d / 's.glb')}", fit=2.4, animation="bend", animation_speed=8), FRONT],
         "shape key": lambda d: [o("model", src=f"file:{FR.morph_glb(d / 'k.glb')}", fit=2.4, animation="lean", animation_speed=6), FRONT]}


@pytest.mark.parametrize("what", CASES)
def test_everything_that_is_placed_blurs_as_it_moves(what, tmp_path):
    objects = [*CASES[what](tmp_path), DAY]
    sharp, blurred = (film(objects, [0.1], b)[0] for b in (None, {"samples": 8, "shutter": 360, "phase": -180}))
    other = film(objects, [0.1], {"samples": 64, "shutter": 360, "phase": -180}, engine="pygfx")[0]
    apart = np.abs(sharp.astype(int) - blurred).max(-1) > 20
    assert apart.sum() > 60
    assert np.abs(blurred.astype(int) - other).mean() < 0.6 * np.abs(sharp.astype(int) - other).mean()


def radius(engine, depth, w=960, **cam):
    halves = [o("primitive", shape="plane", size=[60, 60, 1], position=[x, 0, -depth], color=c, material="basic") for x, c in ((-30, "#ffffff"), (30, "#000000"))]
    view = o("camera", position=[0, 0, 0], target=[0, 0, -1], dof=True, **{"fov": 35, **cam})
    row = linear(drawn(engine, [*halves, view, DARK], w, 270, samples=128))[..., 0].mean(0)
    spread, x = np.maximum(-np.diff(row), 0), np.arange(w - 1)
    spread[spread < 0.002 * spread.max()] = 0
    at = (spread * x).sum() / spread.sum()
    return 2 * max((spread * (x - at) ** 2).sum() / spread.sum() - 1 / 12, 0) ** 0.5


def test_focus_falls_off_at_the_same_rate_as_on_the_pygfx_engine():
    lens = dict(focus=3, aperture=0.02, max_blur=0.2)
    for depth in (2.5, 3.6):
        assert radius("blender", depth, **lens) == pytest.approx(radius("pygfx", depth, **lens) * 3 / depth, rel=0.1)
    lens = dict(focus=3, aperture=0.02, max_blur=0.2, projection="orthographic", ortho_height=2)
    assert radius("blender", 4, **lens) == pytest.approx(radius("pygfx", 4, **lens), rel=0.1)


def test_the_largest_blur_is_met_at_twice_the_focus_distance():
    lens = dict(focus=3, aperture=0.05, max_blur=0.02)
    capped = radius("pygfx", 6, **lens)
    assert capped == pytest.approx(0.4 * 0.02 * 960, rel=0.1)
    assert radius("blender", 6, **lens) == pytest.approx(capped, rel=0.1)
    assert all(0.45 < radius("blender", d, **lens) / capped < 2 for d in (4, 9, 24))
