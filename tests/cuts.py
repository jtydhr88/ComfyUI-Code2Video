import numpy as np

from tests.native.scenes import comp, kf, shape, tr
from tests.native.scenes_3d import anim, o, s3d

BLURS = {"default": {}, "open for the whole frame": {"shutter": 360, "phase": 0}, "open after the frame": {"shutter": 180, "phase": 180}}
AROUND_THE_CUT = [13 / 30, 14 / 30, 15 / 30, 16 / 30]


def side(x, chain=()):
    return o("camera", chain, position=[x, 0, 5], target=[x, 0, 0], fov=35)


def cards(moving=()):
    return [o("primitive", moving, shape="plane", size=[1.5, 1.5, 1], material="basic", color="#ff0000"),
            o("primitive", shape="plane", size=[1.5, 1.5, 1], position=[20, 0, 0], material="basic", color="#0000ff")]


def scene(objects, chain=(), engine="pygfx", **p):
    return s3d(objects, chain, engine=engine, samples=8, tone_mapping="none", **p)


def two_cameras(at, chain=(), engine="pygfx"):
    return scene([*cards(), side(0), side(20)], chain, engine, camera=kf((0, 0, "hold"), (at, 1, "hold")))


def animated_camera(at, chain=(), engine="pygfx"):
    return scene([*cards(), side(0), side(20)], [*chain, anim("params.camera", kf((0, 0, "hold"), (at, 1, "hold")))], engine)


def two_scenes(at, chain=(), engine="pygfx"):
    shots = [{**scene([*cards(), side(x)], chain, engine), "duration": at} for x in (0, 20)]
    return {"v": 1, "kind": "sequence", "params": {}, "children": shots}


def twice_as_fast(layer):
    return {"v": 1, "kind": "group", "params": {}, "children": [layer], "chain": [{"v": 1, "kind": "timeRemap", "params": {"speed": 2}}]}


def cut_out(layer, chain=()):
    mask = {"v": 1, "kind": "mask", "params": {"mode": "layer", "source": layer, "matte": "luma"}}
    return [shape(shape="rect", width=1, height=1, fill="#0000ff"), shape([*chain, mask], shape="rect", width=1, height=1, fill="#ff0000")]


def matte(at, chain=(), engine="pygfx"):
    white = o("primitive", shape="plane", size=[1.5, 1.5, 1], material="basic", color="#ffffff")
    return cut_out(scene([white, side(0), side(20)], (), engine, camera=kf((0, 0, "hold"), (at, 1, "hold"))), chain)


CUTS = {"two cameras": lambda *a: [two_cameras(0.5, *a)], "animated camera": lambda *a: [animated_camera(0.5, *a)],
        "two scenes": lambda *a: [two_scenes(0.5, *a)], "matte": lambda *a: matte(0.5, *a),
        "cameras in a faster group": lambda *a: [twice_as_fast(two_cameras(1.0, *a))],
        "scenes in a faster group": lambda *a: [twice_as_fast(two_scenes(1.0, *a))]}
SWITCHES = {"whole film": [], "this layer": [tr(motion_blur=True)]}


def pictures(layers, times, blur, backend="native"):
    from code2video.render import render_frames
    c = comp(layers, w=160, h=90, duration=1.0, motion_blur={"samples": 4, **blur})
    return [np.asarray(i, int)[..., :3] for i in render_frames(c, times, backend=backend).images]


def one_shot_each(images):
    before, last, first, after = images
    assert before[45, 80, 0] > 200 and after[45, 80, 2] > 200
    assert np.abs(last - before).max() <= 2 and np.abs(first - after).max() <= 2


def edge_of_a_moving_card(engine="pygfx", backend="native"):
    fast = anim("x", kf((0, -10, "linear"), (1, 10, "linear")))
    film = scene([*cards([fast]), side(20), side(0)], engine=engine, camera=kf((0, 0, "hold"), (0.5, 1, "hold")))
    edge = pictures([film], [0.5], {}, backend)[0][45, :, 0]
    return ((edge > 20) & (edge < 235)).sum()
