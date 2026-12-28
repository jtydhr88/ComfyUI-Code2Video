import json

import numpy as np
import pytest
from scipy.ndimage import label

from code2video.agent.seen import measure
from code2video.render.blender.convert import converted
from tests.native.scenes import kf
from tests.native.scenes_3d import anim, o
from tests.native.test_blender_models import blender
from tests.native.test_blender_scene import DAY, close_workers, layer, needs_blender  # noqa: F401

pytestmark = [pytest.mark.native_only, needs_blender]
W, H = 960, 540
ABOVE = o("camera", position=[0.013, 9, 0.018], target=[0.013, 0, 0.017], fov=30)


@pytest.fixture(scope="module")
def tiles(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tiles")
    blender("blender_scatter.py", folder / "tiles.blend", 30, 16, 0.2)
    glb, blend = converted(folder / "tiles.blend", folder / "made")
    return {"src": str(glb), "blend_file": str(blend)}


def scene(*objects, engine="blender"):
    lay = layer("blender", [*objects, ABOVE, DAY], samples=8)
    lay.params["engine"] = engine
    return lay


def seen(lay, t=0.5, w=W, h=H, step=0.04):
    r = measure(lay, t, w, h, [t - step, t + step])
    assert sum(x["px"] for x in r["objects"]) + r["empty_px"] == w * h
    return r, {(x["object"], x["name"]): x for x in r["objects"]}


def test_every_instance_that_shows_is_a_piece(tiles):
    lay = scene(o("model", **tiles), o("primitive", name="crate", shape="box", size=[1, 1, 1], position=[-2, 0.5, 1]))
    _, by = seen(lay)
    drawn, things = lay.seen(0.5, W, H, [])
    apart, n = label(drawn[..., 3] == 1 + [name for _, name in things].index("tiles_one"))
    shown = int((np.bincount(apart.ravel())[1:] >= 4).sum())
    assert 400 < shown < 480 and by["objects[0]", "tiles_one"]["pieces"] == shown
    assert by["objects[1]", "crate"]["pieces"] == 1


def test_a_piece_has_the_same_share_of_a_larger_picture(tiles):
    small, large = (seen(scene(o("model", **tiles)), w=w, h=h) for w, h in ((W, H), (2 * W, 2 * H)))
    assert (small[0]["smallest_piece_px"], large[0]["smallest_piece_px"]) == (4, 16)
    for key, x in small[1].items():
        assert large[1][key]["pieces"] == x["pieces"] and large[1][key]["px"] == pytest.approx(4 * x["px"], rel=0.03, abs=8)


def test_a_mesh_without_a_material_is_counted(tiles):
    _, by = seen(scene(o("model", **tiles)))
    assert by["objects[0]", "mast_made"]["px"] > 2000 and by["objects[0]", "mast_made"]["pieces"] == 1


def test_what_is_out_of_frame_faded_or_only_a_shadow_is_not_seen(tiles):
    alone = seen(scene(o("model", **tiles)))[1]
    _, by = seen(scene(
        o("model", **tiles), o("model", **tiles, position=[60, 0, 0]), o("model", **tiles, position=[0.07, 1, 0.05], opacity=0.3),
        o("primitive", name="sheet", shape="plane", size=[9, 9, 1], rotation=[-90, 0, 0], position=[0, 2, 0], opacity=0),
        o("primitive", name="floor", shape="plane", size=[9, 9, 1], rotation=[-90, 0, 0], position=[0, 1, 0], material="shadow")))
    assert all(x["px"] == x["pieces"] == 0 for (at, _), x in by.items() if at != "objects[0]")
    assert {k: x["px"] for k, x in by.items() if k[0] == "objects[0]"} == {k: x["px"] for k, x in alone.items()}


def test_a_scene_with_everything_hidden_shows_nothing():
    r, by = seen(scene(o("primitive", name="crate", shape="box", visible=False)))
    assert r["empty_px"] == W * H and by["objects[0]", "crate"]["px"] == 0


def test_what_moves_is_told_from_what_stands(tiles):
    lay = scene(o("model", **tiles, animation="swing"), o("primitive", [anim("x", kf((0, -1, None), (1, 1, None)))], name="cart", shape="box", size=[0.5, 0.5, 0.5], position=[0, 1, 1]),
                o("primitive", name="post", shape="cylinder", size=[0.5, 1, 0.5], position=[2, 0, 1]))
    assert {name for (_, name), x in seen(lay)[1].items() if x["moving_px"]} == {"vane_arm", "cart"}
    assert not any(x["moving_px"] for x in seen(scene(o("model", **tiles), o("primitive", name="post", shape="cylinder")))[1].values())


def test_what_bends_with_a_rig_or_a_shape_key_moves(tmp_path):
    blender("blender_case.py", tmp_path / "case.blend")
    glb, blend = converted(tmp_path / "case.blend", tmp_path / "made")
    moves = {clip: {name for (_, name), x in seen(scene(o("model", src=str(glb), blend_file=str(blend), animation=clip)))[1].items() if x["moving_px"]}
             for clip in ("bend", "grow")}
    assert {"post", "flag"} <= moves["bend"] and not {"case", "drop"} & moves["bend"] and moves["grow"] == {"drop"}


def test_a_file_used_twice_is_told_apart_and_a_moving_scatter_moves(tiles):
    r, by = seen(scene(o("model", [anim("x", kf((0, 0, None), (1, 0.4, None)))], **tiles, position=[0, 0, -1]), o("model", **tiles, position=[0.05, 0, 3])))
    a, b = (by[f"objects[{i}]", "tiles_one"] for i in (0, 1))
    assert a["pieces"] > 200 and b["pieces"] > 100 and a["moving_px"] == a["px"] and b["moving_px"] == 0


@pytest.mark.parametrize("names", [("set/ball", "set/post"), ("set/ball4", "set/post254")], ids=["plain", "hashes_no_float_has"])
def test_the_object_layer_of_a_whole_render_is_a_cryptomatte(tmp_path, names):
    blender("blender_mattes.py", tmp_path / "shares.json", *names)
    r = json.loads((tmp_path / "shares.json").read_text(encoding="utf-8"))
    assert set(r["ids"]) >= {*names} and 0.999 < r["least"] <= r["most"] < 1.001 and r["mixed"] > 100
    assert {k: round(v, 3) for k, v in r["shares"].items()} == pytest.approx({k: v for k, v in r["alone"].items()}, abs=0.002)


def test_the_picture_after_a_count_is_the_picture_before(tiles):
    lay = scene(o("model", **tiles, animation="swing"), o("primitive", shape="box", position=[-2, 0.5, 1], material="basic", opacity=0.6))
    before = lay.render(0.5, W, H, None).astype(int)
    seen(lay)
    assert before.any() and np.abs(lay.render(0.5, W, H, None) - before).mean() < 0.02


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_another_engine_is_refused_with_the_reason(tiles, engine):
    with pytest.raises(ValueError, match=f"drawn by {engine}, .*instances.*engine_3d"):
        measure(scene(o("model", **tiles), engine=engine), 0.5, W, H, [])
