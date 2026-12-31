import json

import numpy as np
import pytest

from code2video import surface3d
from code2video.kinds.core_3d import ENV_FOLDER, ENV_PRESETS, FINISH
from code2video.render import render_frames
from code2video.render.native.three_d import environment, finish, radiance
from code2video.schema.validate import validate
from tests import fixtures_3d as F3
from tests.native.scenes import comp, kf
from tests.native.scenes_3d import anim, o, s3d
from tests.native.test_blender_scene import FRONT, close_workers, drawn, layer, linear, needs_blender  # noqa: F401

pytestmark = pytest.mark.native_only
WINDOW = str(ENV_FOLDER / "window.hdr")
KEY = {"type": "directional", "intensity": 2.5, "position": {"x": 1, "y": 5, "z": 4}, "target": {"x": 0, "y": 0, "z": 0}}
ROOM = o("lights", lights=[KEY], env_map=WINDOW)
BODY = dict(color="#3a2018", roughness=0.7)


def ball(**kw):
    return o("primitive", shape="sphere", size=[2.6] * 3, segments=96, **{**BODY, **kw})


def change(a, b):
    return np.abs(linear(a) - linear(b)).mean(-1)[(a[..., 3] > 250) & (b[..., 3] > 250)]


@pytest.fixture(scope="module")
def plain():
    return drawn("blender", [ball(), FRONT, ROOM])


@needs_blender
@pytest.mark.parametrize("what", [
    {"clearcoat": 1.0}, {"subsurface": 1.0, "subsurface_radius": 0.6}, {"sheen": 1.0, "sheen_color": "#80a0ff"}, {"dust": 1.0}, {"marks": 1.0},
    {"roughness_variation": 1.0}], ids=lambda x: next(iter(x)))
def test_each_finish_shows_and_grows_with_its_strength(plain, what):
    name, full = next(iter(what)), drawn("blender", [ball(**what), FRONT, ROOM])
    half = drawn("blender", [ball(**{**what, next(iter(what)): 0.4}), FRONT, ROOM])
    assert change(plain, full).mean() > 1.2 * change(plain, half).mean() > 0.0004, name


@needs_blender
def test_brushed_highlights_turn_with_their_direction():
    metal = dict(color="#c0c0c0", metalness=1.0, roughness=0.35, anisotropy=0.95)
    for engine in ("blender", "pygfx"):
        a, b = (linear(drawn(engine, [ball(**metal, anisotropy_rotation=r), FRONT, ROOM])).mean(-1)[28:108, 80:160] for r in (0, 90))
        across, along = (np.abs(np.diff(i, axis=1)).mean() / np.abs(np.diff(i, axis=0)).mean() for i in (a, b))
        assert along > 1.3 * across, engine


@needs_blender
def test_edges_chip_then_wear_in_a_broken_line_then_spread_onto_the_faces():
    box = lambda **kw: o("primitive", size=[2, 2, 2], rotation=[0, 45, 0], color="#103020", roughness=0.5, **kw)  # noqa: E731
    view = o("camera", position=[0, 0, 6], fov=30)
    draw = lambda **kw: linear(drawn("blender", [box(**kw), view, ROOM], 400, 400)).mean(-1)  # noqa: E731
    plain = draw()
    low, middle, high = (draw(edge_wear=s) - plain > 0.02 for s in (0.25, 0.6, 1.0))
    edge, face = np.s_[100:300, 194:206], np.s_[100:300, 130:190]
    chips, line = (m[edge].any(1) for m in (low, middle))
    assert 0.05 < chips.mean() < 0.6 and np.count_nonzero(np.diff(chips.astype(int)) == 1) >= 4
    assert chips.mean() + 0.2 < line.mean() < 1
    assert low[face].mean() < 0.005 and middle[face].mean() < 0.005 and high[face].mean() > 0.03


@needs_blender
def test_dust_lies_on_top():
    a, b = (linear(drawn("blender", [ball(**kw), FRONT, ROOM])) for kw in ({}, {"dust": 1.0}))
    d = np.abs(a - b).mean(-1)[:, 120]
    assert d[20:40].mean() > 5 * d[80:110].mean()


@needs_blender
def test_displacement_moves_the_outline(tmp_path):
    maps = {k: str(p) for k, p in surface3d.ensure("concrete", 1.0, tmp_path).items() if k != "normal_map"}
    flat, raised = (drawn("blender", [ball(surface="concrete", **maps, **kw), FRONT, ROOM], 480, 272) for kw in ({}, {"displacement": 0.5}))
    assert ((flat[..., 3] > 127) != (raised[..., 3] > 127)).sum() > 400
    box = drawn("blender", [o("primitive", size=[2, 2, 2], rotation=[20, 30, 0], surface="concrete", displacement=0.1, **maps), FRONT, ROOM], 480, 272)
    assert (box[110:160, 200:280, 3] == 255).all(), "the faces of a box stay joined"



@needs_blender
@pytest.mark.parametrize("part", [False, True])
def test_relief_near_the_camera_shows_no_squares_of_its_map(tmp_path, part):
    maps = {k: str(p) for k, p in surface3d.ensure("noise", 1.0, tmp_path).items() if k != "normal_map"}
    if part:
        pos, nrm, idx = F3.sphere(96, 48)
        F3.write_glb(tmp_path / "p.glb", [{"pos": pos, "nrm": nrm, "idx": idx, "color": (1, 1, 1, 1)}])
        thing = o("model", src=str(tmp_path / "p.glb"), fit=2.6, parts=[{"name": "*", "color": "#b9a48c", "surface": "noise", "surface_maps": maps, "surface_repeat": 0.4, "displacement": 0.1}])
    else:
        thing = ball(color="#b9a48c", surface="noise", texture_repeat=[1, 0.5], displacement=0.1, **maps)
    a = linear(drawn("blender", [thing, o("camera", position=[0, 0, 2.2], fov=20), ROOM], 480, 272)).mean(-1)
    step = np.abs(np.diff(a, axis=1))
    assert np.percentile(step, 99) < 11 * np.median(step)


@needs_blender
def test_a_part_of_a_model_takes_them_all(tmp_path):
    F3.product_glb(tmp_path / "p.glb")
    maps = {k: str(p) for k, p in surface3d.ensure("concrete", 1.0, tmp_path).items() if k != "normal_map"}
    model = lambda **kw: o("model", src=str(tmp_path / "p.glb"), fit=3.0, parts=[{"name": "*", **kw}])  # noqa: E731
    base = drawn("blender", [model(), FRONT, ROOM])
    for kw in ({"clearcoat": 1.0, "roughness": 0.8}, {"subsurface": 1.0, "subsurface_radius": 0.5}, {"sheen": 1.0}, {"anisotropy": 1.0}, {"edge_wear": 1.0},
               {"dust": 1.0}, {"marks": 1.0}, {"surface": "concrete", "surface_maps": maps, "surface_repeat": 2}, {"surface": "concrete", "surface_maps": maps, "displacement": 0.2}):
        assert change(base, drawn("blender", [model(**kw), FRONT, ROOM])).mean() > 0.0008, kw


@needs_blender
def test_animated_wear_starts_from_none():
    lay = layer("blender", [ball(dust=kf((0, 0.0, None), (1, 1.0, None))), FRONT, ROOM])
    a, b = lay.frame(0, 120, 68), lay.frame(1, 120, 68)
    assert change(a, b).mean() > 0.002
    lay = layer("blender", [o("primitive", [anim("clearcoat", kf((0, 0.0, None), (1, 1.0, None)))], shape="sphere", size=[2.6] * 3, **BODY), FRONT, ROOM])
    assert change(lay.frame(0, 120, 68), lay.frame(1, 120, 68)).mean() > 0.0005


@pytest.mark.parametrize("what", [{"clearcoat": 1.0}, {"sheen": 1.0}, {"anisotropy": 1.0, "metalness": 1.0}], ids=lambda x: next(iter(x)))
def test_pygfx_draws_the_coats_on_primitives_and_parts(what, tmp_path):
    F3.product_glb(tmp_path / "p.glb")
    for make in (ball, lambda **kw: o("model", src=str(tmp_path / "p.glb"), fit=3.0, parts=[{"name": "*", "roughness": 0.5, **kw}])):
        bare = {k: v for k, v in what.items() if k == "metalness"}
        a, b = (drawn("pygfx", [make(**kw), FRONT, ROOM]) for kw in (bare, what))
        assert change(a, b).mean() > 0.001
    moving = layer("pygfx", [ball(clearcoat=kf((0, 0.0, None), (1, 1.0, None))), FRONT, ROOM])
    assert change(moving.frame(0, 240, 136), moving.frame(1, 240, 136)).mean() > 0.001


PANEL = {"type": "rectArea", "intensity": 9, "width": 2, "height": 2, "position": {"x": -3, "y": 4, "z": 4}, "target": {"x": 0, "y": 0, "z": 0}}


@needs_blender
def test_pygfx_mirrors_a_rect_lamp_in_the_coat_as_blender_does():
    lamp, coat = o("lights", lights=[PANEL]), dict(clearcoat=1.0, clearcoat_roughness=0.05)
    spots = []
    for engine in ("pygfx", "blender"):
        a, b = (linear(drawn(engine, [ball(**kw), FRONT, lamp])).mean(-1) for kw in ({}, coat))
        ys, xs = np.nonzero(b - a > 0.15)
        assert 30 < len(xs) < 2000, engine
        spots.append((xs.mean(), ys.mean(), np.sqrt(len(xs)), (b - a)[ys, xs].mean() * 20))
    assert np.ptp(spots, axis=0).max() < 2, "the same lamp at the same place"


def test_the_coat_of_a_coloured_metal_shines_white_on_pygfx():
    metal = dict(color="#a01008", metalness=1.0, roughness=0.6)
    a, b = (linear(drawn("pygfx", [ball(**metal, **kw), FRONT, o("lights", lights=[KEY])])) for kw in ({}, {"clearcoat": 1.0, "clearcoat_roughness": 0.2}))
    gain = (b - a).reshape(-1, 3)
    red, _, blue = gain[gain[:, 2].argmax()]
    assert blue > 0.02 and blue > 0.6 * red


def test_a_coated_surface_takes_an_outline():
    a, b = (drawn("pygfx", [ball(clearcoat=1.0, anisotropy=0.5, **kw), FRONT, ROOM]) for kw in ({}, {"outline_width": 0.02, "outline_color": "#ff0000"}))
    red = (b[..., 0] > 200) & (b[..., 1] < 40)
    assert red.sum() > 100 and change(a, b).mean() < 0.02


def test_each_engine_says_which_finish_it_leaves_out():
    objects = [o("primitive", clearcoat=1.0, dust=0.5, subsurface=1.0), FRONT]
    assert layer("pygfx", objects).warnings == ["3D: subsurface, dust: drawn by engine blender only"]
    lit = [o("primitive", sheen=1.0), FRONT, o("lights", lights=[PANEL])]
    assert layer("pygfx", lit).warnings == ["3D: sheen under rectArea lamps: drawn by engine blender only"]
    assert layer("pygfx", [*lit[:2], o("lights", lights=[KEY])]).warnings == []
    assert layer("raycast", objects).warnings[-2:] == ["3D: subsurface, dust: drawn by engine blender only", "3D: clearcoat: drawn by the pygfx and blender engines, not by raycast"]


def test_plans_find_the_parts_that_wear(tmp_path):
    from code2video.render.native.three_d import parts
    F3.product_glb(tmp_path / "p.glb")
    inf = parts.info(str(tmp_path / "p.glb"))
    entry = {"name": "*", "dust": 0.0}
    chained = o("model", [anim("params.parts.0.dust", 1.0)], parts=[entry])
    keyed = o("model", parts=kf((0, [entry], None), (1, [{**entry, "dust": 1.0}], None)))
    for obj in (chained, keyed):
        plans = finish.part_plans(inf, obj, None, [])
        assert plans and all(p["wear"] == ["dust"] for p in plans.values())
    assert finish.part_plans(inf, o("model", parts=[{"name": "*", "color": "#fff"}]), None, []) == {}


@pytest.mark.parametrize("preset", ENV_PRESETS[2:])
def test_the_presets_light_a_scene(preset):
    img = radiance.load(str(ENV_FOLDER / f"{preset}.hdr"))
    assert img.shape == (512, 1024, 3) and np.isfinite(img).all() and 0.3 < img.mean() < 2
    irr = environment.env_irradiance(environment.load_env(str(ENV_FOLDER / f"{preset}.hdr")), 0)
    assert (irr[:, 0] >= np.linalg.norm(irr[:, 1:], axis=1) - 1e-6).all(), "no side is lit less than not at all"


def test_radiance_pictures_without_run_lengths(tmp_path):
    rgbe = np.array([[[128, 64, 32, 129], [0, 0, 0, 0]], [[255, 255, 255, 128], [1, 2, 3, 136]]], np.uint8)
    (tmp_path / "a.hdr").write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 2 +X 2\n" + rgbe.tobytes())
    assert np.allclose(radiance.load(str(tmp_path / "a.hdr")), [[[1, 0.5, 0.25], [0, 0, 0]], [[255 / 256] * 3, [1, 2, 3]]])
    (tmp_path / "b.hdr").write_bytes(b"no picture")
    with pytest.raises(ValueError, match="b.hdr is not a Radiance picture"):
        radiance.load(str(tmp_path / "b.hdr"))


def film(engine, **kw):
    return comp([s3d([o("primitive", shape="sphere", size=[2.6] * 3, **BODY, **kw), FRONT, o("lights", lights=[KEY], env_preset="sunset")], engine=engine, samples=16)])


@needs_blender
def test_a_whole_film_takes_a_preset_and_a_raised_surface(resolver):
    a, b = (render_frames(film("blender", surface="concrete", **kw), [0], resolver=resolver).images[0] for kw in ({}, {"displacement": 0.4}))
    assert np.abs(a.astype(int) - b).mean() > 0.5


@pytest.mark.parametrize("fields, said", [({"displacement": 0.1}, "surface is none"), ({"surface": "rust"}, "surface must be one of"), ({"clearcoat": 1.0, "dust": 0.5}, None),
                                          ({"surface": "noise", "displacement": 0.1, "surface_repeat": 3}, None)])
def test_the_check_reads_the_finish_of_parts(fields, said):
    issues = [i.message for i in validate(comp([s3d([o("model", src="input:a.glb", parts=[{"name": "Lid", **fields}])])])).issues if "not found" not in i.message]
    assert len(issues) == (said is not None) and all(said in i for i in issues), issues


def test_every_finish_of_a_primitive_is_a_field_of_a_part():
    from code2video.schema.validate import fields_of
    assert set(FINISH) <= set(fields_of("model", "parts"))
    assert json.loads(json.dumps(FINISH)) == FINISH
