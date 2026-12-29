import json

import numpy as np
import pytest

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import prepare, render_video
from code2video.render.native.code.store import unpacked
from code2video.render.native.three_d import radiance
from code2video.render.native.values import kind_defaults
from code2video.render.shots import RECORD
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_models import blender
from tests.native.test_blender_scene import FLOOR, close_workers, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = [pytest.mark.native_only, needs_blender]
W, H = 120, 120
VIEW = o("camera", position=[0, 0, 6], target=[0, 0, 0], fov=24)
SUN = o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 3, "z": 3}}])
SKY = np.array([0.2, 0.4, 0.6], np.float32)
IN, OUT = np.s_[56:64, 56:64], np.s_[:3, :3]


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("haze")
    blender("blender_haze.py", folder)
    (folder / "sky.hdr").write_bytes(radiance.encoded(np.broadcast_to(SKY, (16, 32, 3))))
    return MediaResolver(roots={"input": folder}, store=tmp_path_factory.mktemp("store"))


def film(file, *more, lamp=SUN, **kw):
    params = {"samples": 64, "tone_mapping": "none", "engine": "blender", **kw}
    return comp([s3d([*([o("model", src=f"input:{file}")] if file else []), *more, VIEW, lamp], **params)], w=W, h=H, duration=0.1)


def layer(files, *args, **kw):
    from code2video.render.native.three_d.blender_engine import BlenderLayer
    prep = prepare(film(*args, **kw), resolver=files)
    p = {**kind_defaults("layer", "scene3d"), **prep.composition["layers"][0]["params"]}
    return BlenderLayer(p, "3D", files.resolve, lambda *a: None, {}, "0"), prep.warnings


def lights(files, *args, **kw):
    lay, _ = layer(files, *args, **kw)
    return lay.drawn("frame", 1 + bool(lay.state(0, W, H, False)["haze"]), 0, W, H, None)[..., :3]


def test_light_goes_on_inside_a_volume(files):
    none, own, many = (lights(files, "cloud.blend", **kw)[0][IN].mean() for kw in ({"volume_bounces": 0}, {}, {"volume_bounces": 32}))
    assert none < 0.85 * own < own < 1.02 * many and own > 0.8 * many


def test_the_layer_of_a_volume_is_what_it_adds_to_the_frame(files):
    wall = o("primitive", **{**FLOOR, "rotation": [0, 0, 0], "position": [0, 0, -1.5]})
    alone, kept = lights(files, "cloud.blend")
    assert np.abs(alone - kept).mean() < 0.01 * alone.mean()
    whole, kept = lights(files, "tint.blend", wall)
    plain = lights(files, "", wall)[0]
    through = ((whole - kept) / np.maximum(plain, 1e-6))[IN].mean((0, 1))
    assert (np.abs(kept[OUT]) < 1e-3).all() and through[0] > through[1] > through[2] > 0.2


@pytest.mark.parametrize("file, more", [("tint.blend", ()), ("cloud.blend", (o("primitive", **{**FLOOR, "position": [0, -5, 0]}, material="shadow"),))],
                         ids=["one picture", "two pictures"])
def test_the_sky_shines_through_a_haze_as_light(files, file, more):
    dark = o("lights", lights=[], env_map="input:sky.hdr", env_background=True)
    lay, _ = layer(files, file, *more, lamp=dark, volume_bounces=64)
    lay.form = "open"
    img = lay.frame(0, W, H).astype(np.float32)
    light = np.where(img <= 0.04045, img / 12.92, ((img + 0.055) / 1.055) ** 2.4)[..., :3]
    assert np.allclose(light[OUT].mean((0, 1)), SKY, atol=0.01)
    assert np.allclose(light[IN].mean((0, 1)), SKY, atol=0.02)
    assert lay.state(0, W, H, False)["sky_inside"] is not bool(more)


def test_a_volume_leaves_the_fast_engines_the_view_behind_it_and_says_so(files):
    from code2video.render import render_frames
    ball = o("primitive", shape="sphere", size=[0.6, 0.6, 0.6], color="#ff0000")
    for engine in ("pygfx", "raycast"):
        r = render_frames(film("cloud.blend", ball, engine=engine), [0], backend="native", resolver=files)
        img = np.asarray(r.images[0]).astype(int)
        assert (img[60, 60, 0] > 100) and img[40, 40, :3].max() < 5
        assert sum("volumes are drawn by the blender engine only" in w for w in r.warnings) == 1


@pytest.mark.parametrize("file, haze", [("cloud.blend", "open"), ("milk.blend", "inside"), ("", "")])
def test_volume_bounces_belong_to_volumes(files, file, haze):
    lay, _ = layer(files, file, o("primitive", position=[0, 0, -3]), volume_bounces=9)
    st = lay.state(0, W, H, False)
    assert (st["haze"], st["paths"]["volume_bounces"]) == (haze, 9 if haze else 0)


def test_a_finished_shot_keeps_the_light_of_its_volume(files, tmp_path):
    shot = tmp_path / "output" / "shots" / "Fog"
    c = film("cloud.blend", samples=8)
    c["canvas"]["fps"] = 10
    render_video(c, tmp_path / "a.mp4", resolver=files, store=tmp_path / "layers", shot=shot, determinism=False, backend="native")
    record = json.loads((shot / "v1" / RECORD).read_text(encoding="utf-8"))
    assert [record["layers"][n] for n in record["frames"]["0"]] == ["frame", "volume"]
    front, volume = (unpacked(shot / "v1" / n, W, H)[1].astype(np.float32) for n in record["frames"]["0"])
    assert volume[60, 60, 0] > 0.05 and np.allclose(front[..., :3], volume[..., :3], atol=0.05)
