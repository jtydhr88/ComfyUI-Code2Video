import math

import numpy as np
import pytest

from code2video.schema import validate
from code2video.schema.build import composition, entry, layer
from tests.native.test_3d_query import snap

pytestmark = pytest.mark.native_only
SIZE = 400
FOV = 220
ANGLES = [(0, 0), (30, 0), (44, 20), (46, 70), (60, 135), (89, 200), (92, 290), (105, 45)]
COLORS = ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff", "#00ffff", "#ffffff", "#ff8000"]


@pytest.fixture(autouse=True)
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


def obj(kind, **params):
    return entry(kind, params)


def cam(**kw):
    return obj("camera", **{"position": [0, 0, 0], "target": [0, 0, -1], "fov": FOV, "projection": "fisheye", **kw})


def at(theta, phi, r=3.0):
    t, p = math.radians(theta), math.radians(phi)
    return [r * math.sin(t) * math.cos(p), r * math.sin(t) * math.sin(p), -r * math.cos(t)]


def pixel(theta, phi, fov=FOV, w=SIZE, h=SIZE):
    r, p = theta / fov * h, math.radians(phi)
    return w / 2 + r * math.cos(p), h / 2 - r * math.sin(p)


def balls(size=0.12):
    return [obj("primitive", shape="sphere", size=[size] * 3, position=at(*a), color=c, material="basic", name=f"b{i}")
            for i, (a, c) in enumerate(zip(ANGLES, COLORS))]


def scene(*objects, w=SIZE, h=SIZE, **params):
    return composition([layer("background", {"fill": "#404040"}),
                        layer("scene3d", {"objects": list(objects), "tone_mapping": "none", **params})],
                       width=w, height=h, duration=1.0)


def shot(comp):
    from code2video.render import render_frames
    return render_frames(comp, [0], backend="native").images[0][..., :3].astype(int)


def centre(img, color):
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    ys, xs = np.nonzero(np.abs(img - rgb).max(-1) < 60)
    return xs.mean() + 0.5, ys.mean() + 0.5


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_distance_from_the_centre_is_the_angle(engine):
    img = shot(scene(*balls(), cam(), engine=engine))
    for a, c in zip(ANGLES, COLORS):
        assert centre(img, c) == pytest.approx(pixel(*a), abs=0.8), a


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_the_image_circle_is_black_outside(engine):
    y, x = np.mgrid[:200, :360] + 0.5
    r = np.hypot(x - 180, y - 100)
    for kw, reach in ((dict(fov=180), 100), (dict(fov=100, image_circle=150), 150), (dict(fov=100, image_circle=360), 360)):
        img = shot(scene(obj("primitive", shape="box", position=[0, 0, -4]), cam(**kw), w=360, h=200, engine=engine))
        dark = img[r > reach + 1]
        assert not dark.size or dark.max() == 0
        assert img[r < reach - 1].min() > 20, "the layers below show inside the circle"


def test_both_engines_agree_across_the_seams_of_the_views():
    slabs = [obj("primitive", shape="box", size=[1.2, 1.2, 1.2], position=at(t, p, 2.5), rotation=[20, 30, 0], color="#c08040",
                 roughness=0.9) for t, p in ((45, 0), (45, 90), (50, 215), (90, 135))]
    sun = obj("lights", lights=[{"type": "ambient", "intensity": 1}, {"type": "directional", "intensity": 2}])
    a, b = (shot(scene(*slabs, sun, cam(), engine=e)) for e in ("pygfx", "raycast"))
    assert (np.abs(a - b).max(-1) > 24).mean() < 0.004


def test_passes_measure_the_distance_from_the_lens():
    from code2video.render.native.three_d.client import Scene3DLayer
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    params = {"objects": [*balls(0.4), cam(image_circle=180)]}
    got = []
    for cls in (Scene3DLayer, RaycastLayer):
        p = cls(params, "s", None, None, {}, "s").passes(0, SIZE, SIZE, ("depth", "normal", "object_id"), normal_space="view")
        for i, a in enumerate(ANGLES):
            x, y = (int(v) for v in pixel(*a))
            inside = a[0] < 90
            assert p["object_id"][y, x] == (i if inside else -1), a
            assert p["depth"][y, x] == (pytest.approx(2.8, abs=0.01) if inside else np.inf)
        assert p["normal"][SIZE // 2, SIZE // 2] == pytest.approx([0, 0, 1], abs=0.1)
        got.append(p["depth"])
    both = np.isfinite(got[0]) & np.isfinite(got[1])
    assert np.abs(got[0] - got[1])[both].max() < 0.05


def test_checks_see_the_scene_through_the_lens():
    sheet = obj("primitive", shape="plane", size=[1, 1, 1], position=[2.0, 0, -2.0], rotation=[0, -45, 0], name="sheet")
    s = snap([sheet, *balls(0.4)[5:7], cam(image_circle=180)])
    v = s.view("b5")
    x, y = pixel(*ANGLES[5])
    assert (v["box"]["x"], v["box"]["y"]) == (pytest.approx(0.5 + (x / SIZE - 0.5) * 9 / 16, abs=2e-3), pytest.approx(y / SIZE, abs=2e-3))
    assert v["visible"] > 0.3 and s.view("b6")["visible"] < 0.6
    p = s.view("sheet@0,0,0")
    assert p["depth"] == pytest.approx(math.sqrt(8), abs=1e-3) and p["visible"] == 1.0
    assert p["x"] == pytest.approx(0.5 + 45 / FOV * 9 / 16, abs=1e-3)
    c = s.camera()
    assert c["fov"] == FOV and c["nearest"]["depth"] == pytest.approx(2.8, abs=0.05) and c["clipped"] == 0


@pytest.mark.parametrize("fov, circle, w", [(120, 0, 360), (180, 0, 360), (220, 0, 360), (360, 0, 360), (100, 360, 640)])
def test_the_query_gives_the_box_of_what_the_lens_draws(fov, circle, w):
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    h, camera = 360, cam(fov=fov, image_circle=circle)
    for theta in (0, fov / 2 - 2, 88, 100, 120, 150, 178):
        for o in (obj("primitive", shape="sphere", size=[0.8] * 3, position=at(theta, 25), name="o"),
                  obj("primitive", shape="box", size=[2.4, 0.5, 0.5], position=at(theta, 25), name="o")):
            ids = RaycastLayer({"objects": [o, camera]}, "s", None, None, {}, "s").passes(0, w, h, ("object_id",))["object_id"]
            ys, xs = np.nonzero(ids == 0)
            s = snap([o, camera], w=w, h=h)
            v = s.view("o")
            assert v["in_front"] == bool(len(xs)), (theta, v)
            assert (s.camera()["nearest"] is not None) == bool(len(xs)), theta
            if not len(xs):
                assert v["box"] is None and v["visible"] == 0
                continue
            b, tol = v["box"], 3 / h
            got = [b["x"] - b["w"] / 2, b["x"] + b["w"] / 2, b["y"] - b["h"] / 2, b["y"] + b["h"] / 2]
            assert got == pytest.approx([xs.min() / w, (xs.max() + 1) / w, ys.min() / h, (ys.max() + 1) / h], abs=tol), (theta, v)
    behind = snap([obj("primitive", shape="sphere", position=at(178, 25), name="o"), camera], w=w, h=h).view("o@0,0,0")
    assert behind["in_front"] == (fov == 360)


def test_ray_traced_shadows_lie_flat_on_the_floor():
    floor = obj("primitive", shape="plane", size=[12, 12, 1], rotation=[-90, 0, 0], position=[0, -1, 0], color="#ffffff",
                roughness=1)
    sun = obj("lights", lights=[{"type": "directional", "position": {"x": 1, "y": 4, "z": 1}, "intensity": 2}])
    img = shot(scene(floor, obj("primitive", shape="sphere", position=[0, 0, -2]), sun, cam(fov=180), shadows="pcf",
                     ray_traced_shadows="on"))
    lit = img[SIZE * 5 // 8:SIZE - 40, SIZE // 4:SIZE * 3 // 8, 0]
    assert lit.min() > 100 and np.abs(np.diff(lit, axis=0)).max() < 12


def test_a_flat_picture_ends_at_179_degrees():
    wide = lambda **kw: validate(scene(cam(**kw)))  # noqa: E731
    assert wide(fov=300).ok and wide(keys=[{"t": 0, "fov": 200, "image_circle": 360}]).ok
    for kw in (dict(fov=300), dict(fov=50, keys=[{"t": 0, "fov": 200}])):
        assert any("set projection to fisheye" in i.message for i in wide(projection="perspective", **kw).errors)


def test_ray_traced_shadows_of_two_lights_fall_where_the_raycast_engine_has_them():
    floor = obj("primitive", shape="plane", size=[14, 14, 1], rotation=[-90, 0, 0], position=[0, -1, 0], color="#dddddd", roughness=1)
    slabs = [obj("primitive", shape="box", size=[1, 0.2, 1], position=[x, 0, z], color="#404040") for x, z in ((-1.6, -1.6), (1.6, -1.6), (0, -2.5))]
    sun = obj("lights", lights=[{"type": "directional", "position": {"x": x, "y": 4, "z": 1}, "intensity": 2, "color": c}
                                for x, c in ((1, "#ffffff"), (-1, "#ffb070"))], environment={"color": "#ffffff", "intensity": 0.6})
    a, b = (shot(scene(floor, *slabs, sun, cam(fov=180), shadows="pcf", **p)) for p in ({"ray_traced_shadows": "on"}, {"engine": "raycast"}))
    assert (np.abs(a - b).max(-1) > 24).mean() < 0.004
