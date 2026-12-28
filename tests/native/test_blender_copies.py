import time

import numpy as np
import pytest
from PIL import Image

from tests.native.scenes import kf
from tests.native.scenes_3d import anim, o
from tests.native.test_blender_scene import DARK, DAY, FRONT, H, W, close_workers, drawn, layer, linear, needs_blender  # noqa: F401

pytestmark = [pytest.mark.native_only, needs_blender]
BOX = dict(shape="box", size=[0.5, 0.8, 0.3], rotation=[0, 0, 20], material="basic")
SPARKS = dict(shape="box", extent=[3, 1.6, 0], rate=60, lifetime=4, prewarm=4, velocity=[0, 0, 0], size=0.2, softness=0.5, fade_in=0, fade_out=0,
              color="#ffa040", intensity=0.4)


def same(objects, apart=0.01, off=0.03, **kw):
    a, b = (drawn(e, [*objects, FRONT, DARK], **kw) for e in ("pygfx", "blender"))
    assert (a[..., 3] > 127).any()
    assert ((a[..., 3] > 127) != (b[..., 3] > 127)).mean() <= apart
    both = (a[..., 3] == 255) & (b[..., 3] == 255)
    assert np.percentile(np.abs(linear(a) - linear(b))[both], 95) < off


@pytest.mark.parametrize("more", [{}, {"reveal": 0.6, "reveal_order": "random"}, {"wave_amplitude": 0.5, "spin": 40.0}], ids=["whole", "partly", "wave"])
def test_copies_stand_and_are_coloured_as_on_the_pygfx_engine(more):
    same([o("instances", template=[o("primitive", color="#ffe0c0", **BOX)], layout="random", count=24, size=[5, 3, 2], seed=4, turn=[60, 90, 30],
            scale_range=[0.5, 1.2], colors=["#ff3030", "#30ff30", "#3030ff"], position=[0.2, 0, -1], rotation=[0, 20, 0], scale_xyz=[1, 1.3, 1], **more)])


def test_each_copy_shows_its_own_part_of_the_picture(tmp_path):
    tones = np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255]], [[255, 255, 0], [0, 255, 255], [255, 0, 255]]], np.uint8)
    Image.fromarray(np.repeat(np.repeat(tones, 64, 0), 64, 1)).save(tmp_path / "tiles.png")
    card = o("primitive", shape="plane", size=[0.9, 0.9, 1], material="basic", texture=str(tmp_path / "tiles.png"))
    same([o("instances", template=[card], grid=[3, 2, 1], tiles=[3, 2])])


def test_ten_thousand_copies_are_drawn_in_one_frame():
    field = o("instances", template=[o("primitive", shape="box", size=[0.1, 0.1, 0.1], roughness=0.4)], grid=[200, 1, 50], spacing=[0.16, 1, 0.16],
              turn=[0, 45, 0], colors=["#ff8040", "#4080ff", "#e0e0e0"], wave_amplitude=0.4, wave_length=6)
    view = o("camera", position=[0, 4, 9], target=[0, 0, 0], fov=45)
    lay, spent = layer("blender", [field, view, DAY], samples=64, shadows="pcf"), []
    for t in (0.0, 0.5):
        begun = time.monotonic()
        img = lay.frame(t, 1920, 1080)
        spent.append(round(time.monotonic() - begun, 2))
    print("10,000 copies at 1080p, first and second frame:", spent, "s")
    other = layer("pygfx", [field, view, DAY], shadows="pcf").frame(0.5, 1920, 1080)
    assert ((img[..., 3] > 127) != (other[..., 3] > 127)).mean() < 0.01
    assert max(spent) < 60


def test_sparks_are_hidden_by_what_stands_in_front_of_them_and_shine_before_it():
    wall = dict(shape="box", size=[2, 3, 0.1], color="#000000", material="basic")
    sparks = o("emitter", **SPARKS)
    bare, behind, before = (drawn("blender", [sparks, *more, FRONT, DARK], background="#000000")
                            for more in ([], [o("primitive", position=[1.1, 0, 1], **wall)], [o("primitive", position=[1.1, 0, -1], **wall)]))
    left, right = np.s_[20:-20, 60:112], np.s_[20:-20, 126:180]
    assert (bare[left][..., 0] > 60).any() and (bare[right][..., 0] > 60).any()
    assert behind[right][..., :3].max() == 0 and (behind[left][..., 0] > 60).any()
    assert np.abs(before.astype(int) - bare)[right].mean() < 2


def test_sparks_are_as_bright_as_on_the_pygfx_engine_and_light_what_is_near():
    a, b = (linear(drawn(e, [o("emitter", **SPARKS), FRONT, DARK], background="#000000")) for e in ("pygfx", "blender"))
    assert abs(b.sum() / a.sum() - 1) < 0.05 and np.abs(a - b).mean() < 0.01
    floor = o("primitive", shape="plane", size=[6, 6, 1], rotation=[-90, 0, 0], position=[0, -1, 0], roughness=1.0)
    view = o("camera", position=[0, 1, 6], target=[0, -0.5, 0], fov=35)
    lit = drawn("blender", [o("emitter", **{**SPARKS, "intensity": 20.0}), floor, view, DARK])
    assert lit[-20, W // 2, 0] > lit[-20, W // 2, 2] and lit[-20, W // 2, 0] > 40


def test_a_near_spark_keeps_its_light_before_a_wall_deep_in_fog():
    wall = o("primitive", shape="plane", size=[60, 60, 1], position=[0, 0, -20], color="#ff0000", material="basic")
    a, b = (linear(drawn(e, [o("emitter", **SPARKS), wall, FRONT, DARK], fog="#0000ff", fog_near=4, fog_far=16)) for e in ("pygfx", "blender"))
    assert a[..., 1].max() > 0.05 and np.abs(a - b).mean() < 0.02
    assert abs(b[..., 1].sum() / a[..., 1].sum() - 1) < 0.1 and np.median(b[..., 2]) > 0.97


def test_a_moving_crowd_does_not_depend_on_the_frames_before_it():
    crowd = o("instances", [anim("x", kf((0, 0, None), (1, 1, None)))], template=[o("primitive", **BOX)], grid=[4, 3, 1], wave_amplitude=0.6)
    lay = layer("blender", [crowd, o("emitter", **{**SPARKS, "velocity": [0, 1, 0]}), FRONT, DARK])
    there = [lay.frame(t, W, H) for t in (0, 0.3, 0.6)]
    back = [lay.frame(t, W, H) for t in (0.6, 0.3, 0)][::-1]
    assert np.abs(there[0].astype(int) - there[1]).max() > 50
    assert max(np.abs(a.astype(int) - b).max() for a, b in zip(there, back)) <= 1
