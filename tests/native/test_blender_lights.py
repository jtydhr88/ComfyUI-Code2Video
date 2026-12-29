import sys

import numpy as np
import pytest

from code2video.schema.validate import validate
from code2video.render.native.three_d import light_path as LP
from code2video.render.native.three_d.scene import flatten
from tests import fixtures_3d as F3
from tests.comfy_server import COMFY
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_scene import DARK, FLOOR, close_workers, drawn, layer, linear, needs_blender  # noqa: F401

if str(COMFY) not in sys.path:
    sys.path.insert(0, str(COMFY))
pytestmark = pytest.mark.native_only
ABOVE = o("camera", position=[0, 6, 0.001], target=[0, 0, 0], fov=30)
SIDE = o("camera", position=[0, 0.5, 6], target=[0, 0.5, 0], fov=35)
GLASS = dict(shape="sphere", size=[1, 1, 1], position=[0, 1.2, 0], transmission=1.0, thickness=1.0, roughness=0.0, segments=96)
LAMP = {"type": "spot", "intensity": 120, "position": {"x": 0, "y": 6, "z": 0}, "target": {"x": 0, "y": 0, "z": 0}, "outer_cone_angle": 30}
PLAIN = {"shadows": "pcf", "w": 120, "h": 120}


@needs_blender
def test_light_gathers_behind_glass_when_lamp_glass_and_ground_say_so():
    def patch(lamp, glass, ground):
        img = linear(drawn("blender", [o("primitive", **{**FLOOR, "color": "#333333"}, receive_caustics=ground), o("primitive", **GLASS, cast_caustics=glass, seen_by_camera=False),
                                       ABOVE, o("lights", lights=[{**LAMP, "caustics": lamp}])], **PLAIN)).mean(-1)
        return img[59:61, 59:61].mean() / img[60, 10]
    whole = patch(True, True, True)
    assert whole > 1.5
    assert all(patch(*(k != out for k in range(3))) < 0.8 * whole for out in range(3))


@needs_blender
@pytest.mark.parametrize("kind", ["primitive", "instances", "model"])
def test_what_the_camera_does_not_see_still_casts_its_shadow(kind, tmp_path):
    F3.write_glb(tmp_path / "box.glb", [dict(zip(("pos", "nrm", "idx"), F3.box()), color=(1, 0, 0, 1))])
    box = dict(size=[1, 1, 1], color="#ff0000")

    def scene(seen):
        what = {"primitive": lambda: o("primitive", position=[0, 1, 0], seen_by_camera=seen, **box),
                "instances": lambda: o("instances", template=[o("primitive", seen_by_camera=seen, **box)], grid=[1, 1, 1], position=[0, 1, 0]),
                "model": lambda: o("model", src=str(tmp_path / "box.glb"), fit=1.73, position=[0, 1, 0], seen_by_camera=seen)}[kind]()
        sun = {"type": "directional", "intensity": 3, "position": {"x": 3, "y": 3, "z": 0}, "target": {"x": 0, "y": 0, "z": 0}}
        return drawn("blender", [o("primitive", **FLOOR), what, ABOVE, o("lights", lights=[sun], environment={"color": "#ffffff", "intensity": 0.3})], **PLAIN)
    there, gone = scene(True), scene(False)
    red = lambda i: (i[..., 0] > 100) & (i[..., 1] < 60)  # noqa: E731
    dark = lambda i: i[..., :3].max(-1) < 150  # noqa: E731
    assert red(there).sum() > 200 and red(gone).sum() == 0
    assert dark(gone).sum() > 200


@needs_blender
def test_a_lamp_lights_the_objects_and_groups_it_names():
    ball = lambda x, **kw: o("primitive", shape="sphere", size=[0.8] * 3, position=[x, 0.5, 0], roughness=1.0, **kw)  # noqa: E731
    front = {"type": "directional", "intensity": 3, "position": {"x": 0, "y": 0, "z": 5}, "target": {"x": 0, "y": 0, "z": 0}}
    lay = layer("blender", [ball(-1.5, name="pear"), o("group", name="crate", objects=[ball(0)]), ball(1.5, name="plum"), SIDE,
                            o("lights", lights=[{**front, "only": ["crate", "pl*"]}])])
    assert (lay.frame(0, 240, 136)[68, [66, 120, 173], 0] > 100).tolist() == [False, True, True]
    lay = layer("blender", [ball(-1.5, name="pear"), ball(1.5, name="plum"), SIDE, o("lights", lights=[{**front, "only": "pear"}])])
    assert (lay.frame(0, 240, 136)[68, [66, 173], 0] > 100).tolist() == [True, False]


@needs_blender
def test_stacked_glass_clears_with_bounces():
    panes = [o("primitive", size=[2, 2, 0.05], position=[0, 0.5, -0.3 * i], transmission=1.0, roughness=0.0, thickness=1.0) for i in range(6)]
    wall = o("primitive", shape="plane", size=[20, 20, 1], position=[0, 0, -4], material="basic", color="#ffffff")
    few, many = (drawn("blender", [*panes, wall, SIDE, DARK], bounces=n)[68, 120, 0] for n in (4, 40))
    assert few < 60 and many > 150


@needs_blender
def test_clamp_holds_back_bounced_light():
    lit = [o("primitive", **FLOOR), o("primitive", **GLASS), ABOVE, o("lights", lights=[{**LAMP, "intensity": 2000, "radius": 0.4}])]
    low, free = (linear(drawn("blender", lit, exposure=0.02, clamp=c, **PLAIN)) for c in (0.5, 0.0))
    assert free.mean() > 1.05 * low.mean()


def test_other_engines_say_what_blender_alone_draws():
    objects = [o("primitive", seen_by_camera=False), o("lights", lights=[{**LAMP, "only": ["x"], "caustics": True}]), SIDE]
    for engine in ("pygfx", "raycast"):
        said = [w for w in layer(engine, objects, bounces=30, volume_bounces=9, noise_threshold=0.0).warnings if "blender" in w]
        assert said == ["3D: caustics, only, seen_by_camera, bounces, volume_bounces, noise_threshold: drawn by engine blender only"]
        assert not [w for w in layer(engine, [o("primitive"), SIDE]).warnings if "blender" in w]
    assert layer("blender", objects, bounces=30).warnings == []


def test_names_reach_through_groups():
    flat = flatten([o("group", name="crate", objects=[o("primitive", name="pear"), o("primitive")]), o("primitive", name="plum")])
    assert LP.chosen(flat, "crate") == [0, 1, 2] and LP.chosen(flat, ["p*"]) == [1, 3]
    assert LP.chosen(flat, None) is None and LP.chosen(flat, " , ") is None


def test_an_unseen_object_hides_nothing_in_the_measures():
    from code2video.render.native.three_d.query import SceneQuery
    objects = [o("primitive", name="ball", shape="sphere"), o("primitive", name="blind", size=[3, 3, 0.1], position=[0, 0, 2], seen_by_camera=False),
               o("camera", position=[0, 0, 6])]
    made = {e: layer(e, objects) for e in ("pygfx", "blender")}
    for e, lay in made.items():
        lay.params = {**lay.params, "engine": e}
    seen = {e: SceneQuery(lay).at(0, 160, 90).view("ball")["visible"] for e, lay in made.items()}
    assert seen["pygfx"] == 0 and seen["blender"] > 0.95
    ids = {e: layer(e, objects).passes(0, 160, 90, ("object_id",))["object_id"][45, 80] for e in ("pygfx", "blender")}
    assert ids == {"pygfx": 1, "blender": 0}


@pytest.mark.parametrize("lamp, has, said", [
    ({"only": ["ghost"]}, {}, "no 3D object is named 'ghost'"), ({"only": "box, g*"}, {}, "no 3D object is named 'g*'"),
    ({"caustics": True}, {"cast_caustics": True}, "no object has receive_caustics"), ({"type": "ambient", "caustics": True}, {}, "caustics has no effect"),
    ({"caustics": True, "only": ["b*"]}, {"cast_caustics": True, "receive_caustics": True}, None)])
def test_the_check_tells_what_a_lamp_lacks(lamp, has, said):
    issues = [i.message for i in validate(comp([s3d([o("primitive", name="box", **has), o("lights", lights=[{**LAMP, **lamp}])])])).issues]
    assert len(issues) == (said is not None) and all(said in i for i in issues), issues


def test_the_nodes_pass_it_on():
    from code2video.nodes.three_d import Lights3D, Primitive3D, Scene3D
    box = Primitive3D.execute("box", 1, 1, "#ffffff", seen_by_camera=False, cast_caustics=True).result[0]
    assert box["params"]["seen_by_camera"] is False and box["params"]["cast_caustics"] is True and "receive_caustics" not in box["params"]
    lamp = Lights3D.execute("spot", caustics=True, only="box, lid*").result[0]["params"]["lights"][0]
    assert lamp["caustics"] is True and lamp["only"] == ["box", "lid*"]
    assert not {"caustics", "only"} & set(Lights3D.execute("ambient", caustics=True, only="box").result[0]["params"]["lights"][0])
    params = Scene3D.execute({"object0": box}, bounces=30, clamp=0.0, volume_bounces=9, noise_threshold=0.0).result[0]["params"]
    assert [params[k] for k in LP.LIMITS] == [30, 0.0, 9, 0.0]
    plain = Scene3D.execute({"object0": box}).result[0]["params"]
    assert [plain[k] for k in LP.LIMITS] == [*LP.LIMITS.values()]


def test_limits_keep_cycles_own_numbers_unless_told():
    assert LP.limits({}) == {"bounces": 12, "clamp": 10.0, "volume_bounces": 8, "noise_threshold": 0.015}
    assert np.allclose(list(LP.limits({"bounces": 3.0, "clamp": 0}).values()), [3, 0, 8, 0.015])
