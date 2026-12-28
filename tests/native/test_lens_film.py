import copy

import av
import numpy as np
import pytest

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import render_frames, render_video
from code2video.render.native.lens_film import developed
from code2video.render.native.values import kind_defaults
from tests.native.scenes import comp, kf, text, tr
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_reuse import frames  # noqa: F401
from tests.native.test_blender_scene import close_workers, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = pytest.mark.native_only
W, H = 160, 90
LAMP = o("primitive", shape="sphere", size=[0.5, 0.5, 0.5], color="#000000", emissive="#ffffff", emissive_intensity=20.0)
VIEW = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=36)
DARK = o("lights", lights=[], environment={"color": "#ffffff", "intensity": 0.05})


def film(**p):
    return {"v": 1, "kind": "lensFilm", "params": p}


def scene(engine="pygfx", chain=(), objects=(LAMP,), **kw):
    return s3d([*objects, VIEW, DARK], list(chain), engine=engine, samples=16, **{"background": "#101418", **kw})


def drawn(*layers, t=0.0, store=None, **canvas):
    c = comp(list(layers), w=W, h=H, duration=1.0)
    c["canvas"].update(canvas)
    return render_frames(c, [t], resolver=MediaResolver(), store=store, backend="native").images[0].astype(int)


def group(kids, *chain):
    return {"v": 1, "kind": "group", "children": list(kids), "chain": list(chain)}


def light(**p):
    return {**kind_defaults("chain", "lensFilm"), **p}


@pytest.mark.parametrize("engine", ["pygfx", "raycast", pytest.param("blender", marks=needs_blender)])
@pytest.mark.parametrize("tone", ["agx", "neutral"])
def test_nothing_set_leaves_the_picture_and_glare_sees_the_light_above_white(engine, tone):
    plain, same, glow = (drawn(scene(engine, x, tone_mapping=tone)) for x in ((), (film(),), (film(glare=0.3),)))
    assert np.abs(plain - same).max() <= (2 if engine == "blender" else 0)
    dim = drawn(scene(engine, (film(glare=0.3),), objects=[o("primitive", **{**LAMP["params"], "emissive_intensity": 1.0})], tone_mapping=tone))
    beside = np.s_[45, 94]
    assert glow[beside].sum() > plain[beside].sum() + 40 and glow[beside].sum() > dim[beside].sum() + 40


def between(img) -> int:
    return int(((img[..., 1] > 60) & (img[..., 1] < 235)).sum())


@pytest.mark.parametrize("engine", ["pygfx", "raycast", pytest.param("blender", marks=needs_blender)])
def test_the_edge_of_a_lamp_stays_smooth_through_the_lens(engine):
    plain = drawn(scene(engine, tone_mapping="none"))
    faint = drawn(scene(engine, (film(glare=1e-5),), tone_mapping="none"))
    assert between(plain) > 20 and np.abs(plain - faint).max() <= 3
    for p in ({"exposure": 1.5}, {"exposure": -3.0}, {"contrast": 1.5}, {"vignette": 1.0}, {"distortion": 0.5}, {"softness": 0.004}, {"softness": 0.01},
              {"halation": 0.2, "halation_color": "#ff0000"}):
        assert between(drawn(scene(engine, (film(**p),), tone_mapping="none"))) >= 0.7 * between(plain), p


def test_the_glow_reaches_the_edge_of_the_lamp_without_a_dark_ring():
    row = drawn(scene("pygfx", (film(glare=0.1, softness=0.008, chromatic_aberration=0.004),), tone_mapping="agx"))[45, 80:].sum(1)
    assert (np.diff(row) <= 6).all()


def test_text_over_a_lamp_and_blurred_layers_come_back_as_they_were():
    big = scene("pygfx", objects=[o("primitive", **{**LAMP["params"], "size": [2.6, 2.6, 2.6]})], tone_mapping="agx")
    kids = [big, text("Dusk", [tr(y=0.5, x=kf((0, 0.45, "linear"), (1, 0.7, "linear")), motion_blur=True)], size=0.3, color="#203040")]
    for canvas in ({}, {"motion_blur": {"samples": 8, "shutter": 180.0, "phase": -90.0}}):
        plain, same, faint = (drawn(group(kids, *x), t=0.5, **canvas) for x in ((), (film(),), (film(vignette=1e-5),)))
        assert np.array_equal(plain, same) and np.abs(plain - faint).max() <= 3


def test_other_layers_are_light_too_and_come_back_as_they_were():
    kids = [{"v": 1, "kind": "background", "params": {"fill": "#406080"}}, text("Dusk", [tr(y=0.5)], size=0.3)]
    assert np.abs(drawn(group(kids)) - drawn(group(kids, film()))).max() <= 1
    one, two = drawn(group(kids)), drawn(group(kids, film(exposure=1.0)))
    linear = lambda v: ((v / 255 + 0.055) / 1.055) ** 2.4  # noqa: E731
    assert linear(two[4, 4, 2]) == pytest.approx(2 * linear(one[4, 4, 2]), rel=0.02)


def test_each_value_does_what_it_says():
    y, x = np.mgrid[0:H, 0:W]
    grey = np.dstack([np.full((H, W, 3), 0.46), np.ones((H, W))]).astype(np.float32)
    lined = grey.copy()
    lined[:, 130:132, :3] = 1

    def made(img=grey, frame=0, **p):
        return developed(img, img, light(**p), H, frame, "none", "none").astype(float)
    corner, middle = made(vignette=1.0)[0, 0, 0], made(vignette=1.0)[45, 80, 0]
    assert middle == pytest.approx(0.46, abs=0.01) and ((corner + 0.055) / 1.055) ** 2.4 == pytest.approx(0.18 / 4, abs=0.01)
    assert made(contrast=1.5)[45, 80, 0] == pytest.approx(0.46, abs=0.01)
    assert made(0.3 * grey + [0, 0, 0, 0.7], shadows=1.0)[45, 80, 0] > 0.3 * 0.46 + 0.02
    fringed = made(lined, chromatic_aberration=0.04)
    red, blue = (np.argmax(fringed[45, 100:, c]) for c in (0, 2))
    assert red > blue
    bent = made(lined, distortion=0.8)
    assert np.argmax(bent[45, 100:, 0]) != np.argmax(bent[2, 100:, 0]) and (bent[..., 3] == 1).all()
    a, b, again = (made(grain=0.2, frame=f) for f in (1, 2, 1))
    assert np.array_equal(a, again) and not np.array_equal(a, b) and 0.01 < a[..., 0].std() < 0.1 and a[..., 0].mean() == pytest.approx(0.46, abs=0.02)
    assert made(lined, softness=0.02)[45, 128, 0] > 0.5


@pytest.mark.parametrize("name, on", [("glare_size", {"glare": 0.5}), ("halation_size", {"halation": 1.0}), ("softness", {}), ("chromatic_aberration", {}),
                                      ("grain_size", {"grain": 0.3})])
def test_a_size_far_beyond_the_picture_is_drawn(name, on):
    card = {"v": 1, "kind": "shape", "params": {"shape": "rect", "width": 0.2, "height": 0.3, "fill": "#ff8800"}}
    for made in (lambda *c: group([{"v": 1, "kind": "background", "params": {"fill": "#406080"}}, card], *c), lambda *c: {**card, "chain": list(c)}):
        large, larger = (drawn(made(film(**{name: v}, **on))) for v in (1e6, 1e15))
        assert np.abs(large - larger).max() <= 1 and 0 < larger[..., :3].max() and larger[..., :3].min() < 250


def test_a_see_through_layer_keeps_its_edges_and_glows_beyond_them():
    ball = scene("pygfx", (film(glare=0.4, glare_size=0.3),), [o("primitive", **{**LAMP["params"], "size": [2.6, 2.6, 2.6]})], background="", width=0.4, height=0.7)
    white = {"v": 1, "kind": "background", "params": {"fill": "#000000"}}
    img = drawn(white, ball)
    assert img[45, 80].min() > 240 and img[45, 44].max() > 0 and img[2, 2].max() == 0


@needs_blender
def test_changing_the_film_or_the_tone_curve_asks_blender_for_no_frame(tmp_path, frames):  # noqa: F811
    shots = [scene("blender", x, **kw) for x, kw in (((), {}), ((film(glare=0.2),), {}), ((film(glare=0.4, grain=0.1),), {}), ((), {"tone_mapping": "agx", "exposure": 1.4}))]
    pictures = [drawn(x, store=tmp_path / "layers") for x in shots]
    assert len(frames) == 1 and all(not np.array_equal(pictures[0], x) for x in pictures[1:])


def ramp(stops=("#141414", "#2c2c2c")):
    return {"v": 1, "kind": "background", "params": {"fill": {"type": "linear", "angle": 90, "stops": [[0, stops[0]], [1, stops[1]]]}}}


@pytest.mark.parametrize("name", ["gradient", "group", "effect", "scene"])
def test_the_masters_hold_more_than_eight_bits(tmp_path, name):
    wall = o("primitive", shape="plane", size=[12, 6, 1], roughness=1.0, color="#505050")
    lamp = o("lights", lights=[{"type": "point", "intensity": 5, "position": {"x": -4, "y": 0, "z": 3}}], environment={"color": "#000000", "intensity": 0})
    layer = {"gradient": ramp(), "group": group([ramp()], film(vignette=0.1)),
             "effect": {**ramp(), "chain": [{"v": 1, "kind": "effect", "params": {"name": "vignette", "intensity": 0.1}}]},
             "scene": s3d([wall, VIEW, lamp], [film()], tone_mapping="agx")}[name]
    c = comp([layer], w=1280, h=64, duration=1 / 30)
    render_video(copy.deepcopy(c), tmp_path / "a.mp4", resolver=MediaResolver(), master="png", determinism=False, backend="native")
    with av.open(str(next((tmp_path / "a").glob("*.png")))) as f:
        row = next(f.decode(video=0)).to_ndarray(format="rgb48le")[32, :, 1].astype(int)
    eight = (row.max() - row.min()) // 257 + 1
    assert len(np.unique(row)) > 6 * eight
