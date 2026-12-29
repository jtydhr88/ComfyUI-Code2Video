import numpy as np
import pytest

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import render_range
from code2video.render.native.three_d import radiance
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_reuse import frames  # noqa: F401
from tests.native.test_blender_scene import FLOOR, FRONT, close_workers, linear, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = [pytest.mark.native_only, needs_blender]
KEYS = [{"t": 0, "src": "input:a.hdr"}, {"t": 0.4, "src": "input:b.hdr"}, {"t": 0.8, "src": "input:c.hdr"}]


def paint(folder, **skies):
    for name, colour in skies.items():
        (folder / f"{name}.hdr").write_bytes(radiance.encoded(np.linspace(1.5, 0, 16)[:, None, None] * np.broadcast_to(colour, (16, 32, 3))))


def film(samples=8, **sky):
    ball = o("primitive", shape="sphere", size=[2.4] * 3, color="#808080", roughness=1.0)
    c = comp([s3d([ball, FRONT, o("lights", lights=[], env_background=True, **sky)], engine="blender", samples=samples, tone_mapping="none")], w=64, h=36, duration=1.0)
    c["canvas"]["fps"] = 10
    return c


@pytest.fixture
def drawn(tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    paint(folder, a=[0.6, 0.2, 0.1], b=[0.1, 0.5, 0.2], c=[0.1, 0.2, 0.6])

    def draw(c, at=range(10), store="layers"):
        r = MediaResolver(roots={"input": folder}, store=tmp_path / "media")
        return render_range(c, list(at), transparent=False, resolver=r, store=store and tmp_path / store, backend="native").images
    draw.folder = folder
    return draw


def test_the_sky_goes_over_from_one_map_to_the_next_as_light(drawn):
    alone = [linear(drawn(film(256, env_map=k["src"]), [0], None)[0]) for k in KEYS]
    moving = drawn(film(256, env_maps=KEYS), [0, 1, 4, 6, 9], None)
    for img, want in zip(moving, (alone[0], alone[0] * 0.75 + alone[1] * 0.25, alone[1], (alone[1] + alone[2]) / 2, alone[2])):
        assert np.abs(linear(img) - want).max() < 0.03


def test_another_map_draws_the_frames_it_lights_and_no_others(drawn, frames):  # noqa: F811
    before = drawn(film(env_maps=KEYS))
    assert len(frames) == 9
    drawn(film(env_maps=KEYS))
    assert len(frames) == 9
    paint(drawn.folder, c=[0.9, 0.9, 0.1])
    after = drawn(film(env_maps=KEYS))
    assert len(frames) == 9 + 4
    assert [np.array_equal(a, b) for a, b in zip(before, after)] == [True] * 5 + [False] * 5
