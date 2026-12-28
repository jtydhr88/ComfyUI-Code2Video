import numpy as np
import pytest
from PIL import Image

from code2video.render.backend import blender_available
from code2video.render.blender import find
from code2video.render.blender.pool import BLENDER
from code2video.render.native.values import kind_defaults
from tests.native.harness import content_bbox
from tests.native.scenes import kf
from tests.native.scenes_3d import anim, o
from tests.native.fixtures_blender import nodes_music_box

pytestmark = pytest.mark.native_only
needs_blender = pytest.mark.skipif(not blender_available(), reason="no Blender 4.5 or newer on this machine")
W, H = 240, 136
UP = {"position": {"x": 0, "y": 2, "z": 0}, "target": {"x": 0, "y": 0, "z": 0}}
SUN = {"type": "directional", "intensity": 2.5, "position": {"x": 3, "y": 5, "z": 4}}
DAY = o("lights", lights=[SUN], environment={"color": "#ffffff", "ground_color": "#445566", "intensity": 1.0})
DARK = o("lights", lights=[])
FRONT = o("camera", position=[0, 0, 6], target=[0, 0, 0], fov=35)
FLOOR = dict(shape="plane", size=[6, 6, 1], rotation=[-90, 0, 0], color="#ffffff", roughness=1.0)


@pytest.fixture(scope="module", autouse=True)
def close_workers():
    from code2video.render.native.three_d.client import POOL3D
    yield
    BLENDER.stop()
    POOL3D.stop()


def layer(engine, objects, video=lambda *a: None, **kw):
    from code2video.render.native.three_d.blender_engine import BlenderLayer
    from code2video.render.native.three_d.client import Scene3DLayer
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    cls = {"blender": BlenderLayer, "pygfx": Scene3DLayer, "raycast": RaycastLayer}[engine]
    params = {**kind_defaults("layer", "scene3d"), "samples": 32, "tone_mapping": "none", **kw, "objects": objects}
    return cls(params, "3D", lambda ref: ref, video, {}, "0")


def drawn(engine, objects, w=W, h=H, **kw):
    lay = layer(engine, objects, **kw)
    img = lay.frame(0, w, h)
    assert lay.warnings == []
    return img


def linear(img):
    c = img[..., :3] / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


@needs_blender
@pytest.mark.parametrize("light", [
    {"type": "directional", "intensity": 1.5, **UP}, {"type": "point", "intensity": 6, **UP},
    {"type": "spot", "intensity": 6, "outer_cone_angle": 20, "inner_cone_angle": 8, **UP},
    {"type": "rectArea", "intensity": 9, "width": 1, "height": 0.5, **UP}, {"type": "ambient", "intensity": 1.5},
    {"type": "hemisphere", "intensity": 1.5, "color": "#ff8080", "ground_color": "#303060", "position": {"x": 1, "y": 1, "z": 0}}],
    ids=lambda x: x["type"])
def test_a_light_is_as_bright_as_on_the_pygfx_engine(light):
    ball = light["type"] == "hemisphere"
    what = o("primitive", shape="sphere", size=[1.6, 1.6, 1.6], roughness=1.0) if ball else o("primitive", **FLOOR)
    view = o("camera", position=[0, 0, 4] if ball else [0, 4, 0.001], target=[0, 0, 0], fov=30 if ball else 20)
    a, b = (linear(drawn(e, [what, view, o("lights", lights=[light])], 96, 96)) for e in ("pygfx", "blender"))
    assert a[48, 48].max() > 0.1
    inside = np.s_[24:72, 24:72]
    assert np.abs(a - b)[inside].max() < 0.02 + 0.03 * a[inside].max()


@needs_blender
def test_the_surroundings_are_mirrored_where_the_raycast_engine_mirrors_them(tmp_path):
    y, x = np.mgrid[0:128, 0:256]
    sky = np.dstack([x, 2 * y, np.full_like(x, 60)]).astype(np.uint8)
    Image.fromarray(sky).save(tmp_path / "sky.png")
    ball = o("primitive", shape="sphere", size=[2.4, 2.4, 2.4], metalness=1.0, roughness=0.05)
    around = o("lights", env_map=str(tmp_path / "sky.png"), env_rotation=70, env_background=True)
    a, b = (drawn(e, [ball, FRONT, around], tone_mapping="neutral", exposure=1.2).astype(int) for e in ("raycast", "blender"))
    assert (b[..., 3] == 255).all()
    assert np.abs(a - b)[4, :, :3].max() <= 3 and np.median(np.abs(a - b)[48:88, 100:140, :3]) <= 4


@needs_blender
def test_the_studio_preset_lights_metal():
    ball = o("primitive", shape="sphere", size=[2.4, 2.4, 2.4], metalness=1.0, roughness=0.1)
    a, b = (drawn(e, [ball, FRONT, o("lights", env_preset="studio", env_intensity=0.5, env_rotation=40)]) for e in ("raycast", "blender"))
    assert (b[48:88, 100:140, :3].max(-1) == 255).any()
    assert np.median(np.abs(a.astype(int) - b)[48:88, 100:140, :3]) <= 8


CAMERAS = {"perspective": dict(fov=36, roll=12), "orthographic": dict(projection="orthographic", ortho_height=4),
           "fisheye": dict(projection="fisheye", fov=120, image_circle=200)}


@needs_blender
@pytest.mark.parametrize("projection", CAMERAS)
def test_objects_stand_in_the_same_place_on_every_engine(projection):
    flat = dict(material="basic", shape="box")
    objects = [o("primitive", size=[0.7, 1.1, 0.5], position=[-1.2, -0.4, 0.4], rotation=[10, 25, 40], color="#ff0000", **flat),
               o("group", position=[0.4, 0.5, 0], rotation=[0, 0, 30],
                 objects=[o("primitive", size=[1, 0.4, 0.6], position=[0.3, 0, -1], rotation=[0, 50, 0], color="#00ff00", **flat)]),
               o("primitive", chain=[anim("y", -0.9)], size=[0.5, 0.5, 0.5], position=[1.1, 0, 0.8], pivot=[0.2, 0, 0],
                 rotation=[0, 0, 70], scale_xyz=[1.5, 1, 1], color="#0000ff", **flat)]
    view = o("camera", position=[1, 1.6, 5], target=[0, 0, 0], **CAMERAS[projection])
    made = {e: drawn(e, [*objects, view, DARK], 480, 270) for e in ("pygfx", "raycast", "blender")}
    for c in range(3):
        boxes = {e: content_bbox(np.repeat((i[..., c:c + 1] > 127) * np.uint8(255), 3, 2), 0) for e, i in made.items()}
        assert None not in boxes.values(), (c, boxes)
        assert np.abs(np.subtract(boxes["blender"], boxes["pygfx"])).max() <= 1, (c, boxes)
        assert np.abs(np.subtract(boxes["blender"], boxes["raycast"])).max() <= 1, (c, boxes)


@needs_blender
def test_fog_covers_by_distance_and_leaves_the_rest_clear():
    boxes = [o("primitive", position=[x, 0, z], color="#ff0000", material="basic") for x, z in ((-1.2, 1), (0, -4), (3, -14))]
    fog = dict(fog="#0000ff", fog_near=6, fog_far=18)
    a, b = (drawn(e, [*boxes, FRONT, DARK], **fog) for e in ("pygfx", "blender"))
    plain = drawn("blender", [*boxes, FRONT, DARK])
    assert np.abs(b[..., 3].astype(int) - plain[..., 3]).max() <= 2
    assert np.abs(linear(a) - linear(b))[(a[..., 3] == 255) & (b[..., 3] == 255)].max() < 0.04
    reds = [int(b[H // 2, x, 0]) for x in (66, 120, 154)]
    assert reds[0] > 240 > reds[1] > 60 > reds[2]
    edge = (b[..., 3] > 40) & (b[..., 3] < 215) & (np.arange(W) < 95)
    assert edge.any() and (b[edge][:, 2] < 25).all(), "the outline of a near object takes no fog"


@needs_blender
def test_bloom_glows_past_the_object_and_grows_with_its_radius():
    ball = o("primitive", shape="sphere", size=[0.8, 0.8, 0.8], color="#000000", emissive="#ff7a20", emissive_intensity=6)
    plain, small, wide = (drawn("blender", [ball, FRONT, DARK], **kw) for kw in ({}, dict(bloom=1.0, bloom_radius=0.04), dict(bloom=1.0, bloom_radius=0.12)))
    row = np.s_[H // 2, W // 2:]
    reach = [int((i[row][:, 3] > 8).sum()) for i in (plain, small, wide)]
    assert reach[0] + 3 < reach[1] < reach[2] - 3 and reach[2] < W // 2
    assert small[2, 2].tolist() == [0, 0, 0, 0]


@needs_blender
def test_the_ground_is_clear_or_the_scenes_background():
    box = o("primitive", color="#ff0000", material="basic")
    clear, half = drawn("blender", [box, FRONT, DARK]), drawn("blender", [box, FRONT, DARK], background="rgba(0,0,255,0.5)")
    assert clear[4, 4].tolist() == [0, 0, 0, 0] and half[4, 4].tolist() == [0, 0, 128, 128]
    assert clear[H // 2, W // 2].tolist() == half[H // 2, W // 2].tolist() == [255, 0, 0, 255]


@needs_blender
def test_a_shadow_surface_shows_only_the_shadow_at_its_opacity():
    box = o("primitive", shape="box", size=[0.8, 0.8, 0.8], color="#cc4444")
    view = o("camera", position=[0, 4, 4], target=[0, 0, 0], fov=35)
    sun = o("lights", lights=[SUN])
    full, part = (drawn("blender", [box, o("primitive", position=[0, -0.4, 0], opacity=a, **{**FLOOR, "material": "shadow"}), view, sun],
                        shadows="pcf") for a in (1.0, 0.4))
    dark = (full[..., :3].max(-1) < 3) & (full[..., 3] > 225)
    assert dark.sum() > 100
    assert abs(np.median(part[dark][:, 3]) - 102) <= 8 and part[dark][:, :3].max() < 6
    assert full[4, 4, 3] < 8 and part[4, 4, 3] < 4


@needs_blender
def test_a_single_sided_plane_is_open_from_behind():
    for side, alpha in (("front", 0), ("double", 255)):
        card = o("primitive", shape="plane", rotation=[0, 180, 0], material="basic", side=side)
        assert drawn("blender", [card, FRONT, DARK])[H // 2, W // 2, 3] == alpha


@needs_blender
def test_a_thin_pane_does_not_bend_what_is_behind_it():
    bars = [o("primitive", shape="box", size=[0.4, 3, 0.4], position=[x, 0, -2], color="#33cc66", material="basic") for x in (-1, 0, 1)]
    view = o("camera", position=[1, 0.5, 6], target=[0, 0, 0], fov=30)
    pane = o("primitive", shape="plane", size=[2.4, 1.6, 1], rotation=[0, 25, 0], transmission=1.0, roughness=0.02)
    a, b = (drawn("blender", [*bars, *more, view, DARK]) for more in ([], [pane]))
    assert (a[..., 3] > 127).any()
    assert ((a[..., 3] > 127) == (b[..., 3] > 127)).mean() > 0.995


@needs_blender
def test_a_frame_does_not_depend_on_the_frames_before_it(tmp_path):
    for i, c in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255))):
        Image.new("RGB", (32, 32), c).save(tmp_path / f"{i}.png")
    film = {"path": str(tmp_path / "{i}.png"), "fps": 10, "count": 3}
    objects = [o("primitive", shape="plane", video="film", material="basic", position=[-1, 0, 0]),
               o("primitive", [anim("size", kf((0, [0.5, 0.5, 0.5], None), (0.2, [1.5, 1.5, 0.5], None)))], shape="box", position=[1, 0, 0]),
               FRONT, DAY]
    lay = layer("blender", objects, video=lambda *a: film)
    there = [lay.frame(t, W, H) for t in (0, 0.1, 0.2)]
    assert [i[H // 2, 84, :3].tolist() for i in there] == [[255, 0, 0], [0, 255, 0], [0, 0, 255]]
    wide = [int((i[H // 2, W // 2:, 3] > 127).sum()) for i in there]
    assert wide[0] < wide[1] < wide[2]
    back = [lay.frame(t, W, H) for t in (0.2, 0.1, 0)][::-1]
    assert max(np.abs(a.astype(int) - b).max() for a, b in zip(there, back)) <= 1


@needs_blender
def test_what_the_engine_does_not_draw_is_said():
    lay = layer("blender", [o("primitive", outline_width=0.01, receive_shadow=False), FRONT, DAY], shadows="pcf")
    lay.frame(0, 96, 54)
    assert [w.split(":")[0] for w in lay.warnings] == ["3D", "3D"]
    assert "outlines" in lay.warnings[0] and "receive_shadow" in lay.warnings[1]


@needs_blender
def test_the_music_box_built_from_the_nodes_renders_as_a_layer():
    from code2video.render import render_frames
    from code2video.schema.build import composition
    scene = nodes_music_box(samples=16)
    assert scene["params"]["engine"] == "blender" and scene["params"]["samples"] == 16
    r = render_frames(composition([scene], width=320, height=180, fps=30, duration=1.0, background="#000000"), [0.0], backend="native")
    assert not [w for w in r.warnings if "3d scene" in w]
    img = np.asarray(r.images[0])[..., :3].astype(int)
    brass = img[40:80, 130:190].reshape(-1, 3).mean(0)
    assert brass[0] > brass[1] > brass[2] and brass[0] > 60


def test_without_blender_the_scene_says_so_and_no_other_engine_draws_it(monkeypatch):
    BLENDER.stop()
    monkeypatch.setattr(find, "candidates", lambda: [])
    with pytest.raises(FileNotFoundError, match="3D: Blender not found.*C2V_BLENDER"):
        layer("blender", [o("primitive"), FRONT, DAY]).frame(0, 32, 32)
