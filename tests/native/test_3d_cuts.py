import json
from pathlib import Path

import numpy as np
import pytest

from tests.cuts import AROUND_THE_CUT, BLURS, CUTS, SWITCHES, cards, edge_of_a_moving_card, one_shot_each, pictures, side
from tests.native.scenes import kf
from tests.native.test_blender_scene import close_workers, needs_blender  # noqa: F401
from tests.prompts import composition, register_nodes

pytestmark = pytest.mark.native_only
EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "api" / "3d_camera_cuts.json"


@pytest.fixture(scope="module")
def film():
    return composition(json.loads(EXAMPLE.read_text(encoding="utf-8")))


def eye(session, frame):
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call

    def state():
        (it,) = evaluate_frame(session, session.roots, float(frame))
        return it.node.cache["scene3d"].state(it.st.ct, 64, 36, False)["camera"]
    return np.reshape(call(state)["matrix"], (4, 4))[:3, 3]


@pytest.mark.parametrize("engine", ["pygfx", "raycast", "blender"])
def test_hold_keys_on_the_scenes_camera_cut_to_the_connected_camera(film, engine):
    from code2video.render import prepare
    from code2video.render.backend import drawn_with
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    s = call(NativeSession, prepare(drawn_with(film, engine)))
    try:
        seen = [eye(s, f).round(3).tolist() for f in (0, 89, 90, 179, 180, 269)]
    finally:
        call(s.close)
    assert seen[0] == seen[1] == [0, 2.2, 8] and seen[4] == seen[5] == [1.4, 1, 2.9]
    assert seen[2] == [-3.6, 0.35, 3] and np.abs(np.subtract(seen[3], [-2.2, 0.35, 3.8])).max() < 0.02


def test_a_cut_changes_the_picture_from_one_frame_to_the_next(film):
    from code2video.render import render_frames
    try:
        pictures = [np.asarray(i, int) for i in render_frames(film, [2.9, 2.967, 3.0, 5.967, 6.0], backend="native").images]
    finally:
        from code2video.render.native.three_d.client import POOL3D
        POOL3D.stop()
    apart = [np.abs(a - b).mean() for a, b in zip(pictures, pictures[1:])]
    assert max(apart[0], 0.5) * 5 < min(apart[1], apart[3])


def test_an_agent_that_looks_for_cuts_finds_the_example(film):
    from code2video.mcp.nodes import nodes
    for words in ("cut between cameras", "several cameras in one scene"):
        assert "3D Camera Cuts" in nodes(search=words)["examples"]


@pytest.mark.parametrize("engine", ["pygfx", "raycast", pytest.param("blender", marks=needs_blender)])
@pytest.mark.parametrize("blur", BLURS)
@pytest.mark.parametrize("switch", SWITCHES)
@pytest.mark.parametrize("cut", CUTS)
def test_a_cut_under_motion_blur_keeps_every_frame_in_one_shot(cut, switch, blur, engine):
    one_shot_each(pictures(CUTS[cut](SWITCHES[switch], engine), AROUND_THE_CUT, BLURS[blur]))


@pytest.mark.parametrize("engine", ["pygfx", "raycast", pytest.param("blender", marks=needs_blender)])
def test_a_scene_with_a_reflection_is_cut_with_its_reflection(engine):
    register_nodes()
    from code2video.nodes.animation import Animate
    from code2video.nodes.three_d import Scene3D
    objects = {f"object{i}": x for i, x in enumerate([*cards(), side(0), side(20)])}
    scene = Scene3D.execute(objects, tone_mapping="none", engine=engine, samples=8, reflection=0.8, reflection_y=-0.75).result[0]
    film = Animate.execute(scene, "params.camera", kf((0, 0, "hold"), (0.5, 1, "hold"))).result[0]
    before, after = pictures([film], [14 / 30, 15 / 30], {})
    assert before[45, 80, 0] > 200 and before[79, 80, 0] > 100 and max(before[45, 80, 2], before[79, 80, 2]) < 60
    assert after[45, 80, 2] > 200 and after[79, 80, 2] > 100 and max(after[45, 80, 0], after[79, 80, 0]) < 60


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_what_moves_is_still_blurred_on_the_frame_of_a_cut(engine):
    assert edge_of_a_moving_card(engine) > 6
