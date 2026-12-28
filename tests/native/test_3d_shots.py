import json

import numpy as np
import pytest

from code2video.agent import scene
from code2video.agent.lit import MEANS
from code2video.agent.three_d import survey
from code2video.render import prepare
from code2video.render.native.three_d.focus import blur_radius
from tests.native.scenes import comp, kf
from tests.native.scenes_3d import anim, o, s3d
from tests.native.test_blender_lens import radius
from tests.native.test_blender_scene import SUN, close_workers, layer, needs_blender  # noqa: F401
from tests.native.test_3d_cuts import EXAMPLE
from tests.prompts import composition

pytestmark = pytest.mark.native_only
BALL = o("primitive", shape="sphere", size=[1, 1, 1], name="ball", roughness=1.0)
FLOOR = o("primitive", shape="plane", size=[6, 6, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0], name="floor")
LAMP = o("lights", lights=[SUN], environment={"color": "#ffffff", "ground_color": "#444444", "intensity": 0.4})
AREA = {"type": "rectArea", "intensity": 5, "width": 2, "height": 1, "position": {"x": 0, "y": 3, "z": 2}, "target": {"x": 0, "y": 0, "z": 0}}


def view(z=5, **kw):
    return o("camera", position=[0, 0.5, z], target=[0, 0, 0], fov=35, **kw)


def told(objects, override=None, span=None, blur=None, **params):
    c = comp([s3d(objects, **params)], w=320, h=180, duration=2.0, **({"motion_blur": blur} if blur else {}))
    prep = prepare(c)
    lo, hi = span or (0, round(2 * prep.composition["canvas"]["fps"]) - 1)
    facts, found = survey(prep, sorted({*range(lo, hi, 8), hi}), override, span is None)
    return facts, [f.problem for f in found if f.level == "warning"]


def test_the_shots_of_a_scene_are_told_to_the_frame():
    moving = view(keys=[{"t": 1, "position": [0, 0.5, 5], "easing": "linear"}, {"t": 2, "position": [3, 0.5, 5], "fov": 20}, ])
    (s,), found = told([BALL, FLOOR, view(), moving, LAMP], camera=kf((0, 0, "hold"), (1.1, 1, "hold"), (1.2, 0, "hold"), (1.5, 1, "hold")),
                       shadows="pcf", blur={"samples": 4, "shutter": 90})
    assert [(x["from"], x["to"], x["camera"]) for x in s["shots"]] == [(0, 1.1, 0), (1.1, 1.2, 1), (1.2, 1.5, 0), (1.5, 2, 1)]
    assert s["shots"][0]["position_travels"] == 0 and s["shots"][3]["position_travels"] == pytest.approx(1.4, abs=0.12) and s["shots"][3]["target_travels"] == 0
    assert s["scene"] == "layers[0]" and s["engine"] == "pygfx" and s["fill"] == 0.4 and s["surroundings"] is None
    assert s["lamps"] == [{"light": "directional", "intensity": 2.5, "color": "#ffffff", "casts_shadow": True}]
    assert s["motion_blur"] == {"of": "composition", "samples": 4, "shutter": 90} and found == []


def test_the_fills_of_every_light_node_and_the_surroundings_are_told():
    second = o("lights", [anim("params.lights.0.intensity", kf((0, 0, None), (2, 4, None)))], lights=[{**SUN, "color": "#ff0000", "cast_shadow": False}],
               environment={"color": "#ffffff", "intensity": 0.6}, env_preset="studio", env_intensity=0.3)
    (s,), _ = told([BALL, view(), LAMP, second])
    assert s["fill"] == 1.0 and s["surroundings"] == {"env": "studio", "env_intensity": 0.3}
    assert s["lamps"][1]["intensity"] == [0, pytest.approx(4, abs=0.1)] and s["lamps"][1]["color"] == "#ff0000"
    (bare,), _ = told([BALL, view()])
    assert bare["fill"] == 1.5 and [x["intensity"] for x in bare["lamps"]] == [2.5]


@pytest.mark.parametrize("engine", ["pygfx", "raycast", "blender"])
def test_focus_without_a_visible_blur_is_a_warning_and_a_visible_one_is_not(engine):
    objects = [BALL, FLOOR, view(dof=True, aperture=0.001, max_blur=0.006), LAMP]
    (s,), found = told(objects, engine)
    assert s["engine"] == engine and max(s["shots"][0]["blur_px"].values()) < 1
    assert len(found) == 1 and found[0].startswith("camera 0: depth of field is on; the largest blur in view is 0.") and found[0].endswith(f"engine {engine})")
    (s,), found = told([BALL, FLOOR, view(dof=True, aperture=0.05, max_blur=0.03), LAMP], engine)
    assert found == [] and max(s["shots"][0]["blur_px"].values()) > 2
    assert told(objects, engine, span=(0, 20))[1] == []


def test_the_told_blur_is_the_blur_pygfx_draws():
    lens = dict(focus=3, aperture=0.02, max_blur=0.02)
    for depth in (2.0, 3.5, 6.0):
        cam = {"ortho": None, "dof": {"focus": 3, "aperture": 0.02, "maxblur": 0.02}}
        assert blur_radius(cam, "pygfx", 960, depth) == pytest.approx(radius("pygfx", depth, **lens), rel=0.12, abs=0.4)


@needs_blender
def test_the_told_blur_is_the_blur_blender_draws():
    for depth, ortho in ((2.0, None), (4.0, None), (9.0, None), (4.0, 1.0)):
        cam = {"ortho": ortho, "dof": {"focus": 3, "aperture": 0.02, "maxblur": 0.04}}
        more = {"projection": "orthographic", "ortho_height": 2} if ortho else {}
        drawn = radius("blender", depth, focus=3, aperture=0.02, max_blur=0.04, **more)
        assert blur_radius(cam, "blender", 960, depth) == pytest.approx(drawn, rel=0.12, abs=0.4)


def test_a_camera_that_is_never_shown_is_a_warning():
    objects = [BALL, FLOOR, view(), view(4), LAMP]
    assert told(objects)[1] == ["camera 1 is connected and never shown"]
    assert told(objects, span=(0, 20))[1] == []
    glimpse = kf((0, 0, "hold"), (1.02, 1, "hold"), (1.06, 0, "hold"))
    assert told(objects, camera=glimpse)[1] == []
    c = comp([s3d(objects, [anim("params.camera", glimpse)])], w=320, h=180, duration=2.0)
    (s,), found = survey(prepare(c), [0, 59], None, True)
    assert [x["camera"] for x in s["shots"]] == [0, 1, 0] and found == []


def key(t, x, easing="linear", **kw):
    return {"t": t, "position": [x, 0.5, 5], "target": [x, 0, 0], "fov": 35, "easing": easing, **kw}


JUMPS = {
    "keys that hold": view(keys=[key(0, 0), key(0.7667, 1, "hold"), key(0.8, 5), key(1.4667, 6, "hold"), key(1.5, 6, fov=20)]),
    "two keys at one time": view(keys=[key(0, 0), key(0.8, 1), key(0.8, 5), key(1.5, 6), key(1.5, 6, fov=20)]),
    "an animated position and target": o("camera", [
        anim("params.position.0", kf((0, 0, "linear"), (0.7667, 1, "hold"), (0.8, 5, "linear"), (1.5, 6, "linear"))),
        anim("params.target", kf((0, [0, 0, 0], "hold"), (1.5, [3, 0, 0], "hold")))], position=[0, 0.5, 5], fov=35),
    "a move of its own": o("camera", [anim("x", kf((0, 0, "hold"), (0.8, 5, "hold"), (1.5, 6, "hold")))], position=[0, 0.5, 5], fov=35)}


@pytest.mark.parametrize("how", JUMPS)
@pytest.mark.parametrize("frames", [[*range(0, 60, 8), 59], [0, 59]])
def test_a_jump_of_the_shown_camera_is_a_cut(how, frames):
    (s,), found = survey(prepare(comp([s3d([BALL, FLOOR, JUMPS[how], LAMP])], w=320, h=180, duration=2.0)), frames, None, True)
    assert found == [] and [(x["from"], x["to"], x["camera"]) for x in s["shots"]] == [(0, 0.8, 0), (0.8, 1.5, 0), (1.5, 2, 0)]
    assert max(x["position_travels"] for x in s["shots"]) <= 1.1


def test_a_fast_move_and_a_hold_without_a_jump_are_no_cut():
    whip = view(keys=[key(0, 0, "hold"), key(0.5, 0), key(0.5333, 40), key(1, 40, "hold"), key(1.5, 40)])
    (s,), found = told([BALL, FLOOR, whip, LAMP])
    assert found == [] and [(x["from"], x["to"]) for x in s["shots"]] == [(0, 2)] and s["shots"][0]["position_travels"] == 40


def test_cuts_between_cameras_and_jumps_of_one_are_told_together():
    jumps = view(keys=[key(0, 0, "hold"), key(0.5, 3, "hold"), key(1.5, 6, "hold")])
    (s,), found = told([BALL, FLOOR, jumps, view(4), LAMP], camera=kf((0, 0, "hold"), (1, 1, "hold")))
    assert found == [] and [(x["from"], x["to"], x["camera"]) for x in s["shots"]] == [(0, 0.5, 0), (0.5, 1, 0), (1, 2, 1)]
    (s,), found = told([BALL, FLOOR, jumps, view(4), LAMP])
    assert len(s["shots"]) == 3 and found == ["camera 1 is connected and never shown"]


def test_a_camera_that_shows_another_scene_is_no_finding():
    objects = [BALL, FLOOR, view(), view(4), LAMP]
    c = comp([s3d(objects), s3d(objects, camera=1)], w=160, h=90, duration=1.0)
    assert survey(prepare(c), [0, 29], None, True)[1] == []


@pytest.mark.parametrize("engine, lights, warned", [
    ("pygfx", [AREA], True), ("raycast", [AREA], True), ("blender", [AREA], False), ("pygfx", [{**SUN, "cast_shadow": False}, AREA], True),
    ("blender", [{**SUN, "cast_shadow": False}], True), ("pygfx", [SUN, AREA], False), ("blender", [], False)])
def test_shadows_that_no_lamp_casts_are_a_warning(engine, lights, warned):
    objects = [BALL, FLOOR, view(), o("lights", lights=lights)]
    assert told(objects, engine, shadows="pcf")[1] == (["shadows are on and no lamp casts one"] if warned else [])
    assert told(objects, engine)[1] == []


def test_the_example_of_cuts_has_three_shots_and_no_finding():
    prep = prepare(composition(json.loads(EXAMPLE.read_text(encoding="utf-8"))))
    (s,), found = survey(prep, [*range(0, 270, 8), 269], None, True)
    assert found == [] and [(x["from"], x["to"], x["camera"]) for x in s["shots"]] == [(0, 3, 0), (3, 6, 1), (6, 9, 2)]
    assert s["shots"][1]["position_travels"] > 1 and max(s["shots"][2]["blur_px"].values()) > 5
    assert scene.check(prep.composition, prep, [0, 100, 200])[0] == []


def light(engine, power, **params):
    lamps = o("lights", lights=[{**SUN, "intensity": power}], environment={"color": "#ffffff", "intensity": 0.2})
    c = comp([s3d([BALL, o("primitive", shape="box", position=[40, 0, 0], name="aside"), view(3), lamps], engine=engine, samples=16, **params)], w=320, h=180)
    (row,) = scene.query([(c, 0.0, "")], "light", at=[0.0])
    return row["result"]


@pytest.mark.parametrize("engine", ["pygfx", "raycast", pytest.param("blender", marks=needs_blender)])
def test_the_light_on_an_object_is_measured_on_its_lit_and_shaded_side(engine):
    low, high = light(engine, 2.0), light(engine, 24.0)
    (ball,), (burnt,) = low["objects"], high["objects"]
    assert low["engine"] == engine and low["not_in_view"] == ["aside"] and ball["name"] == "ball" and 0.1 < ball["in_frame"] < 0.5
    assert ball["lit"]["scene"] == pytest.approx(2 / np.pi + 0.2 / np.pi, rel=0.2) and ball["shaded"]["scene"] == pytest.approx(0.2 / np.pi, rel=0.2)
    assert ball["lit"]["picture"] > ball["shaded"]["picture"] and ball["ratio"] == pytest.approx(ball["lit"]["scene"] / ball["shaded"]["scene"], rel=0.05)
    assert ball["at_white"] == 0 and burnt["at_white"] > 0.2 and high["at_white"] > low["at_white"]
    assert burnt["lit"]["scene"] == pytest.approx(24 / np.pi, rel=0.2) and burnt["shaded"]["scene"] == pytest.approx(ball["shaded"]["scene"], rel=0.1)


def test_light_names_the_objects_it_is_asked_for_and_steps_by_the_second():
    c = comp([s3d([BALL, FLOOR, view(), LAMP], background="#ffffff")], w=160, h=90, duration=3.0)
    rows = scene.query([(c, 0.0, "")], "light", ["floor"])
    assert [r["t"] for r in rows] == [0, 1, 2] and [x["name"] for x in rows[0]["result"]["objects"]] == ["floor"]
    assert rows[0]["result"]["behind_the_objects"]["picture"] == 1 and rows[0]["result"]["at_white"] > 0.3 and "lit, shaded" in MEANS
    with pytest.raises(ValueError, match="no 3D object named 'wall'; the scene has ball, floor"):
        scene.query([(c, 0.0, "")], "light", ["wall"])
