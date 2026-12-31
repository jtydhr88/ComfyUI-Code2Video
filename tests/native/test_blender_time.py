import copy

import numpy as np
import pytest

from code2video.agent.seen import measure
from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import render_range
from code2video.render.blender.convert import converted
from code2video.render.blender.needed import blender_findings
from code2video.render.blender.timed_file import CLIP, opened
from code2video.render.native.values import kind_defaults
from code2video.render.prepare import prepare
from tests.native.harness import content_bbox
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_models import blender
from tests.native.test_blender_reuse import frames  # noqa: F401
from tests.native.test_blender_scene import DAY, close_workers, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = [pytest.mark.native_only, needs_blender]
ENGINES = ("pygfx", "raycast", "blender")
W, H = 200, 200
VIEW = o("camera", position=[0, 0, 12], target=[0, 0, 0], fov=36)


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("timed")
    blender("blender_timed.py", folder)
    return MediaResolver(roots={"input": folder}, store=tmp_path_factory.mktemp("store"))


def film(name, engine="pygfx", view=VIEW, **params):
    params = {"name": "it", **params}
    return comp([s3d([o("model", src=f"input:{name}", **params), view, DAY], engine=engine, samples=16, tone_mapping="none")], w=W, h=H, duration=2.0)


def scene(files, *args, **params):
    from code2video.render.native.three_d.blender_engine import BlenderLayer
    from code2video.render.native.three_d.client import Scene3DLayer
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    prep = prepare(film(*args, **params), resolver=files)
    p = {**kind_defaults("layer", "scene3d"), **prep.composition["layers"][0]["params"]}
    cls = {"blender": BlenderLayer, "pygfx": Scene3DLayer, "raycast": RaycastLayer}[p["engine"]]
    return cls(p, "3D", files.resolve, lambda *a: None, {}, "0"), prep.warnings


def tall(img) -> int:
    box = content_bbox(img)
    return box[3] - box[1]


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("name", ["bar.abc", "bar.usdc", "values.blend"])
def test_a_shape_that_changes_with_time_is_drawn_and_measured_as_it_is_then(files, name, engine):
    view = o("camera", position=[0, 0, 12], target=[0, 0, 0], fov=14)
    lay, warnings = scene(files, name, engine, view, parts=[{"name": n, "visible": False} for n in ("Lamp", "Mover")])
    part = "it/Bar" if name == "values.blend" else "it"
    seen = [tall(lay.frame(t, W, H)) for t in (0.0, 0.5, 0.999)]
    told = [lay.anchors(t, W, H)[part]["h"] for t in (0.0, 0.5, 0.999)]
    assert warnings == [] and seen[0] < 0.75 * seen[1] and seen[1] < 0.8 * seen[2]
    assert np.abs(np.subtract(seen, told)).max() <= 3


@pytest.mark.parametrize("engine", ENGINES)
def test_a_material_with_keys_changes(files, engine):
    view = o("camera", position=[3, 0, 5], target=[3, 0, 0], fov=14)
    lay, _ = scene(files, "values.blend", engine, view)
    colours = [int(np.argmax(lay.frame(t, W, H)[100, 100, :3])) for t in (0.0, 0.95)]
    assert colours == [0, 2]


def test_a_material_with_keys_changes_under_a_finish(files):
    view = o("camera", position=[3, 0, 5], target=[3, 0, 0], fov=14)
    lay, _ = scene(files, "values.blend", "blender", view, parts=[{"name": "Lamp", "marks": 0.2, "clearcoat": 0.2}])
    assert [int(np.argmax(lay.frame(t, W, H)[100, 100, :3])) for t in (0.0, 0.95)] == [0, 2]


@pytest.mark.parametrize("params, frame", [
    ({}, 12), ({"animation_speed": 0.5}, 6), ({"animation_offset": 0.25}, 18), ({"animation_offset": 0.75}, 5), ({"animation_offset": 0.5}, 24), ({"animation_offset": 0.5 + 0.5 / 24}, 24),
    ({"animation_offset": 0.5 + 1 / 24}, 0), ({"animation_offset": 0.5 + 51 / 24}, 0),
    ({"animation_offset": 0.75, "animation_loop": False}, 24), ({"animation_time": 0.125}, 3), ({"animation": "MoverAction"}, 11)])
def test_the_time_of_the_file_follows_the_animation_inputs(files, params, frame):
    lay, _ = scene(files, "values.blend", **params)
    assert lay.state(0.5, W, H)["objects"][0]["time"] == pytest.approx(frame, abs=0.01)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_loop_shows_every_frame_of_the_file_and_the_last_before_the_first(files, engine):
    lay, _ = scene(files, "values.blend", engine)
    times = [lay.state(n / 24, W, H)["objects"][0]["time"] for n in range(75)]
    assert times == [*range(25)] * 3
    a, b, again = (tall(lay.frame(n / 24, W, H)) for n in (23, 24, 25))
    assert b >= a and again < 0.6 * b
    height = [lay.anchors(n / 48, W, H)["it/Mover"]["y"] for n in (0, 47, 48, 49, 50)]
    assert height[2] == height[3] <= height[1] and height[4] == height[0]


def test_with_no_clip_named_everything_in_the_file_plays(files):
    lay, _ = scene(files, "values.blend")
    assert lay.objects[0]["params"]["animation"] == CLIP
    a, b = (lay.anchors(t, W, H)["it/Mover"]["y"] for t in (0.0, 0.9))
    assert a - b > 20


def facts(files, name, t):
    from code2video.render.native.three_d.query import SceneQuery
    return SceneQuery(scene(files, name)[0]).at(t, W, H).facts("it")


def test_copies_made_by_geometry_nodes_are_drawn_and_counted(files):
    assert [facts(files, "nodes.blend", t)["triangles"] for t in (0.25, 0.75)] == [12, 36]
    a, b = (scene(files, "nodes.blend", e)[0].frame(0.75, W, H) for e in ("pygfx", "blender"))
    assert np.abs(np.subtract(content_bbox(a), content_bbox(b))).max() <= 1


def test_a_baked_cloth_falls_where_the_scene_is_placed(files):
    a, b = (facts(files, "cloth.blend", t)["lowest"][1] for t in (0.0, 0.9))
    assert a == pytest.approx(2, abs=0.01) and b < 0.5
    for t in (0.0, 0.5):
        boxes = [content_bbox(scene(files, "cloth.blend", e, position=[0.5, -1, 0], rotation=[60, 0, 0])[0].frame(t, W, H)) for e in ENGINES]
        assert max(np.abs(np.subtract(boxes[0], x)).max() for x in boxes[1:]) <= 1


@pytest.mark.parametrize("name, part, pieces", [("cloth.blend", "Sheet", 1), ("nodes.blend", "Row", 3), ("values.blend", "Bar", 1)])
def test_a_shape_made_while_the_film_runs_is_seen_under_its_name(files, name, part, pieces):
    lay, _ = scene(files, name, "blender")
    r = measure(lay, 0.75, W, H, [0.7, 0.8])
    by = {x["name"]: x for x in r["objects"] if x["px"]}
    assert len(r["objects"]) == len({x["name"] for x in r["objects"]}) and sum(x["px"] for x in by.values()) + r["empty_px"] == W * H
    assert by[part]["px"] > 100 and by[part]["pieces"] == pieces and (name == "nodes.blend" or by[part]["moving_px"] == by[part]["px"])


def test_the_finishes_of_a_part_lie_on_a_cloth_and_fall_with_it(files):
    above = o("camera", position=[0, 9, 0.01], target=[0, 0, 0], projection="orthographic", ortho_height=2.4)
    at = lambda t, **kw: scene(files, "cloth.blend", "blender", above, parts=[{"name": "Sheet", "roughness": 0.6, **kw}])[0].frame(t, W, H).astype(int)  # noqa: E731
    for kw in ({"marks": 1.0}, {"dust": 1.0}, {"clearcoat": 1.0, "edge_wear": 1.0}):
        a, b, bare = at(0.1, **kw), at(0.6, **kw), at(0.6)
        inside = np.s_[30:170, 30:170]
        assert np.abs(b - bare)[inside].mean() > 10 * np.abs(a - b)[inside].mean(), kw


@pytest.mark.parametrize("name, words", [("loose.blend", ["Sheet: its cloth is not baked"]), ("scripted.blend", ["startup.py", "written in Python"]),
                                         ("smoke_001.vdb", ["drawn by the blender engine only"]), ("cloth.blend", [])])
def test_what_stands_still_is_told_by_the_check_and_the_render(files, name, words):
    found = [f.problem for f in blender_findings(film(name), files)]
    warned = [w for w in scene(files, name)[1]]
    assert len(found) == len(warned) == len(words) and all(w in x for w, x in zip(words, found))


def test_a_file_that_cannot_be_solved_stands_still(files):
    lay, _ = scene(files, "loose.blend", "blender")
    a, b = (lay.frame(t, W, H).astype(int) for t in (0.0, 0.9))
    assert np.abs(a - b).max() <= 2


def test_a_volume_sequence_is_drawn_by_blender(files):
    view = o("camera", position=[0.5, 1.5, 9], target=[0.5, 1.5, 0], fov=36)
    lay, warnings = scene(files, "smoke_001.vdb", "blender", view)
    a, b = (lay.frame(t, W, H)[..., 3].astype(int) for t in (0.0, 0.28))
    assert warnings == [] and (a > 40).any() and (b > 40).sum() > 3 * (a > 40).sum()
    assert lay.anchors(0.28, W, H)["it"]["h"] > 3 * lay.anchors(0.0, W, H)["it"]["h"]


def test_a_character_that_only_plays_its_clip_keeps_its_skin(files):
    made = opened(str(converted(files.resolve("input:rigged.blend"), files.cache / "blend")[2]))
    assert not made.moves and made.head["told"] == []


def blurred(files, name, store=None, **canvas):
    c = film(name, "blender", o("camera", position=[0, 0, 12], target=[0, 0, 0], fov=14), parts=[{"name": n, "visible": False} for n in ("Lamp", "Mover")])
    c["canvas"].update(fps=6, **canvas)
    return render_range(c, [3], transparent=True, resolver=files, store=store, backend="native").images[0][..., 3].astype(int)


def test_a_changing_shape_is_blurred_over_the_shutter(files, frames):  # noqa: F811
    sharp = blurred(files, "bar.abc")
    frames.clear()
    soft = blurred(files, "bar.abc", motion_blur={"samples": 8, "shutter": 360.0, "phase": -180.0})
    edge = [int(((x[:, 100] > 20) & (x[:, 100] < 235)).sum()) for x in (sharp, soft)]
    assert len(frames) == 1 and edge[0] <= 4 and edge[1] > edge[0] + 4



def test_an_alembic_file_with_one_sample_a_frame_moves_between_them(files):
    a, b = (tall(scene(files, "leap.abc", e)[0].frame(0.5 / 24, W, H)) for e in ("pygfx", "blender"))
    assert abs(a - b) <= 2
    c = film("leap.abc", "blender")
    c["canvas"].update(fps=48)
    sharp, soft = (render_range({**c, "canvas": {**c["canvas"], **more}}, [1], transparent=True, resolver=files, backend="native").images[0][:, 100, 3]
                   for more in ({}, {"motion_blur": {"samples": 8, "shutter": 180.0, "phase": -90.0}}))
    edge = [int(((x > 20) & (x < 235)).sum()) for x in (sharp, soft)]
    assert edge[0] <= 4 and edge[1] > edge[0] + 4



def test_a_shape_with_other_faces_and_as_many_points_is_not_torn_by_the_shutter(files):
    c = film("swap.abc", "blender")
    c["canvas"].update(fps=24)
    sharp, soft = (render_range({**c, "canvas": {**c["canvas"], **more}}, [2], transparent=True, resolver=files, backend="native").images[0][..., 3].astype(int)
                   for more in ({}, {"motion_blur": {"samples": 8, "shutter": 180.0, "phase": -90.0}}))
    assert (sharp > 235).sum() > 1000 and np.abs(sharp - soft).max() <= 20


def test_the_kept_frames_know_the_moment(files, frames, tmp_path):  # noqa: F811
    c = film("bar.abc", "blender")
    slow = copy.deepcopy(c)
    slow["layers"][0]["params"]["objects"][0]["params"]["animation_speed"] = 0.5
    counts = []
    for x in (c, c, slow):
        frames.clear()
        render_range(x, [0, 6, 12], transparent=False, resolver=files, store=tmp_path / "layers", backend="native")
        counts.append(len(frames))
    assert counts == [3, 0, 1]
