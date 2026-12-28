import numpy as np
import pytest

from code2video.schema.build import entry, keyframes
from tests.native import harness as Hn
from tests.native.fixtures_3d_gaps import H, W, cam, close_worker, media, obj, scene, shots  # noqa: F401

pytestmark = pytest.mark.native_only


def soft_scene(radius=0.0, ao=0.0, moving=False, light="directional", shadows="pcf", rays="auto"):
    floor = obj("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], color="#ffffff", roughness=0.9)
    pole = obj("primitive", shape="box", size=[0.3, 2.0, 0.3], position=[0, 1.0, 0], color="#ffffff", roughness=0.9,
               chain=[entry("animate", {"property": "x", "value": keyframes((0, -1), (1, 1))})] if moving else None)
    if light == "spot":
        L = {"type": "spot", "intensity": 120, "position": {"x": 2, "y": 4, "z": 2}, "outer_cone_angle": 50,
             "inner_cone_angle": 40, "radius": radius}
    else:
        L = {"type": "directional", "intensity": 3, "position": {"x": 3, "y": 5, "z": 2}, "radius": radius}
    lit = obj("lights", lights=[L, {"type": "ambient", "intensity": 0.6}])
    view = cam(position=[0, 3.5, 6], target=[0, 0.6, 0])
    return scene(floor, pole, view, lit, bg="#d0d0d0", shadows=shadows, ambient_occlusion=ao, ao_radius=0.5,
                 ray_traced_shadows=rays)


def softening(open_, hard, soft):
    shade = open_[..., 0].astype(int) - hard[..., 0] > 30
    ys, xs = np.nonzero(shade)
    d = np.abs(hard[..., 0].astype(int) - soft[..., 0])

    def box(m):
        return d[ys[m].min() - 3:ys[m].max() + 4, xs[m].min() - 3:xs[m].max() + 4].mean()
    return box(xs < xs.min() + 6), box(xs > xs.max() - 6), int((d > 10).sum())


@pytest.mark.parametrize("engine", [None, "raycast"])
@pytest.mark.parametrize("light", ["directional", "spot"])
def test_light_radius_softens_shadows_away_from_the_contact(media, engine, light):
    r = 0.8 if light == "spot" else 4
    open_, hard, soft = (shots(soft_scene(x, light=light, shadows=s), [0], media, engine)[0]
                         for x, s in ((0, "off"), (0, "pcf"), (r, "pcf")))
    far, near, changed = softening(open_, hard, soft)
    assert changed > 40 and far > 2 * near, (far, near, changed)


@pytest.mark.parametrize("engine", [None, "raycast"])
def test_ambient_occlusion_darkens_the_contact_only(media, engine):
    off, on = (shots(soft_scene(ao=a), [0], media, engine)[0] for a in (0.0, 1.0))
    d = off[..., :3].astype(int) - on[..., :3]
    assert d.min() >= -2
    assert d[int(H * 0.58):int(H * 0.68), W // 2 - 20:W // 2 + 20].max() > 15
    assert np.abs(d[int(H * 0.9):, :]).max() <= 2 and np.abs(d[:int(H * 0.2), :20]).max() == 0


@pytest.mark.parametrize("engine", [None, "raycast"])
def test_soft_shadow_and_ao_follow_a_moving_object(media, engine):
    a, b = shots(soft_scene(4, 1.0, moving=True), [0, 0.9], media, engine)
    a2 = shots(soft_scene(4, 1.0, moving=True), [0], media, engine)[0]
    assert np.array_equal(a, a2)

    def dark(img):
        return np.nonzero((img[int(H * 0.55):, :, 0] < 150).any(0))[0].mean()
    assert dark(b) - dark(a) > 40


def test_soft_shadow_of_skinned_casters_comes_from_rays(media):
    open_, hard, soft = (shots(soft_scene(x, shadows=s, rays="on"), [0], media)[0] for x, s in ((0, "off"), (0, "pcf"),
                                                                                       (4, "pcf")))
    far, near, changed = softening(open_, hard, soft)
    assert changed > 40 and far > 2 * near, (far, near, changed)


@pytest.mark.parametrize("engine", [None, "raycast"])
@pytest.mark.parametrize("moving", [False, True])
def test_soft_shadow_and_ao_golden(media, engine, moving):
    name = f"i5_soft_ao{'_moving' if moving else ''}{'_raycast' if engine else ''}"
    times = [0, 0.9] if moving else [0]
    bad = [str(r) for t, img in zip(times, shots(soft_scene(4, 1.0, moving=moving), times, media, engine))
           if not (r := Hn.golden(name, int(t * 30), img)).ok]
    assert not bad, bad
