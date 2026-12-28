import numpy as np
import pytest

from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d

pytestmark = pytest.mark.native_only
LIGHTS = {"directional": 3, "spot": 60, "point": 60}


@pytest.fixture(autouse=True, scope="module")
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


def draw(kind="directional", floor="standard", radius=0, objects=True, backend="native", **params):
    from code2video.render import render_frames
    d = 1 if kind == "directional" else 1.6
    things = [o("primitive", shape="cylinder", size=[1, 1.3, 1], color="#000000", roughness=1, segments=96,
                position=[0, 0.65, 0]),
              o("primitive", shape="box", size=[0.5, 0.5, 0.5], color="#000000", roughness=1, position=[-1.2, 0.25, 0.3],
                rotation=[0, 30, 0])] if objects else []
    c = comp([s3d([
        *things,
        o("primitive", shape="plane", size=[12, 12, 1], rotation=[-90, 0, 0], color="#ffffff", roughness=1,
          material=floor),
        o("camera", position=[-1.6, 1.8, 4.2], target=[-0.1, 0.35, 0], fov=30),
        o("lights", lights=[{"type": kind, "intensity": LIGHTS[kind], "position": {"x": -3 * d, "y": 4 * d, "z": -2.5 * d},
                             "radius": radius}], environment={"color": "#ffffff", "intensity": 1})],
        tone_mapping="none", shadows="pcf", **params)], w=640, h=360, duration=1.0)
    c["canvas"]["background"] = "#ffffff"
    return render_frames(c, [0], backend=backend).images[0][..., 1].astype(int)


def lit_inside_shadow(img, exact, bare):
    from scipy.ndimage import binary_erosion
    shadow = binary_erosion(exact < bare - 40, iterations=2)
    assert shadow.sum() > 5000
    return int((shadow & (img > exact + 40)).sum())


@pytest.mark.parametrize("kind", LIGHTS)
@pytest.mark.parametrize("radius", [0, 0.2])
def test_shadow_maps_close_at_the_foot_of_an_object(kind, radius):
    exact, bare = draw(kind, engine="raycast"), draw(kind, objects=False)
    assert lit_inside_shadow(draw(kind, radius=radius), exact, bare) == 0


@pytest.mark.parametrize("floor", ["standard", "shadow"])
def test_ray_traced_shadows_reach_every_floor(floor):
    exact, bare = draw(floor=floor, engine="raycast"), draw(floor=floor, objects=False)
    assert lit_inside_shadow(draw(floor=floor, ray_traced_shadows="on"), exact, bare) == 0


def test_a_lit_smooth_low_poly_ball_has_no_shadow_facets():
    from code2video.render import render_frames
    c = lambda **p: comp([s3d([  # noqa: E731
        o("primitive", shape="sphere", size=[2, 2, 2], segments=10, color="#c0c0c0", roughness=1),
        o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=30),
        o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 3, "y": 4, "z": 3}}])],
        tone_mapping="none", **p)], w=320, h=320, duration=1.0)
    mapped, plain = (render_frames(c(shadows=s), [0], backend="native").images[0][..., 1].astype(int) for s in ("pcf", "off"))
    assert int((mapped < plain - 25).sum()) < 200


@pytest.mark.chrome_only
@pytest.mark.parametrize("kind", LIGHTS)
def test_chrome_closes_the_shadow_too(kind):
    exact, bare = draw(kind, engine="raycast"), draw(kind, objects=False)
    assert lit_inside_shadow(draw(kind, backend="chrome"), exact, bare) < 100


@pytest.mark.parametrize("tone", ["none", "neutral"])
def test_no_colour_of_a_light_where_every_light_is_ray_shadowed(tone):
    from code2video.render import render_frames
    light = lambda kind, x, power, color: {  # noqa: E731
        "type": kind, "color": color, "intensity": power, "position": {"x": x, "y": 5, "z": 3}, "outer_cone_angle": 50}

    def shot(**p):
        c = comp([s3d([
            o("primitive", shape="box", size=[1, 0.2, 1], color="#404040", position=[0, 1, 0]),
            o("primitive", shape="plane", size=[12, 12, 1], rotation=[-90, 0, 0], color="#dddddd", roughness=1),
            o("camera", position=[0, 3, 6], target=[0, 0, 0], fov=35),
            o("lights", lights=[light("directional", 0.5, 3, "#ffffff"), light("spot", -0.5, 300, "#ffb070")],
              environment={"color": "#ffffff", "intensity": 0.6})], shadows="pcf", tone_mapping=tone, **p)], w=320, h=180)
        return render_frames(c, [0], backend="native").images[0][..., :3].astype(int)
    exact, rays, maps = shot(engine="raycast"), shot(ray_traced_shadows="on"), shot(ray_traced_shadows="off")
    both = (np.ptp(exact, axis=-1) < 6) & (exact.max(-1) < 140) & (np.abs(exact - maps).max(-1) < 6)
    assert both.sum() > 800
    assert np.percentile(np.abs(rays - exact).max(-1)[both], 95) <= 4


def slab(size, backend="native", **params):
    from code2video.render import render_frames
    v = lambda *a: [x * size for x in a]  # noqa: E731
    c = comp([s3d([
        o("primitive", shape="box", size=v(1.6, 0.06, 0.6), color="#ffffff", roughness=1, position=v(0, 0.03, 0)),
        o("primitive", shape="plane", size=v(12, 12, 1), rotation=[-90, 0, 0], color="#ffffff", roughness=1),
        o("camera", position=v(-1.2, 1.2, 0.8), target=v(-0.8, 0, 0), fov=30, near=0.05 * size, far=50 * size),
        o("lights", lights=[{"type": "directional", "intensity": 3, "position": dict(zip("xyz", v(3, 4, 2))), "shadow_area": 10 * size}],
          environment={"color": "#ffffff", "intensity": 0.6})], tone_mapping="none", shadows="pcf", **params)], w=640, h=360, duration=1.0)
    return int((render_frames(c, [0], backend=backend).images[0][..., 1] < 140).sum())


@pytest.mark.parametrize("params", [{"ray_traced_shadows": "off"}, {"ray_traced_shadows": "on"}, {"engine": "raycast"},
                                    pytest.param({"backend": "chrome"}, marks=pytest.mark.chrome_only)], ids=["map", "rays", "raycast", "chrome"])
def test_a_thin_slab_casts_its_shadow_in_a_small_scene(params):
    exact = slab(1, engine="raycast")
    assert exact > 1000
    assert slab(0.02, **params) == pytest.approx(exact, rel=0.25)
