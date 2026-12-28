import pytest

from code2video.agent import work
from code2video.agent.workflow import render_engine
from code2video.render.blender import find
from tests.prompts import register_nodes
from tests.test_agent_fixes import scene_film

pytestmark = pytest.mark.neutral


def checked(resolver, render=None, model=None, **scene):
    register_nodes()
    wf = scene_film(render={"class_type": "C2V_RenderComposition", "inputs": {"composition": ["comp", 0], **(render or {})}})
    wf["scene"]["inputs"] |= scene
    if model:
        (resolver.roots["input"] / model).write_bytes(b"BLENDER")
        wf["robot"] = {"class_type": "C2V_3DModel", "inputs": {"src": model}}
        wf["scene"]["inputs"]["objects.object2"] = ["robot", 0]
    done = work.check(wf, work.Place(resolver, here=True), rendered=False)
    return [(f.where, f.problem, f.fix) for f in done.findings if f.level == "error"]


@pytest.fixture
def no_blender(monkeypatch, resolver):
    register_nodes()
    import folder_paths
    monkeypatch.setattr(folder_paths, "input_directory", str(resolver.roots["input"]))
    monkeypatch.setattr(find, "candidates", lambda: [])


def test_a_scene_that_blender_draws_needs_one(no_blender, resolver, monkeypatch):
    (one,) = checked(resolver, engine="blender")
    assert one[0] == "node scene (C2V_3DScene), layers[0].params.engine"
    assert one[1].startswith("engine blender cannot draw this 3D scene: Blender not found: install Blender 4.5 or newer")
    assert "engine_3d of Render Composition" in one[2]
    assert checked(resolver) == []
    monkeypatch.setattr(find, "candidates", lambda: [resolver.roots["input"]])
    monkeypatch.setattr(find, "_version", lambda path, changed: (5, 3, 0))
    assert checked(resolver, engine="blender") == []


def test_the_engine_of_the_render_is_the_one_that_counts(no_blender, resolver):
    assert [w for w, _, _ in checked(resolver, {"engine_3d": "blender"})] == ["node scene (C2V_3DScene), layers[0].params.engine"]
    assert checked(resolver, {"engine_3d": "pygfx"}, engine="blender") == []
    assert len(checked(resolver, {"engine_3d": "per_scene"}, engine="blender")) == 1


def test_a_blend_model_needs_blender_on_every_engine(no_blender, resolver):
    (one,) = checked(resolver, model="robot.blend")
    assert one[0].startswith("node robot (C2V_3DModel), layers[0].params.objects[2]") and "robot.blend" in one[1] and "Blender not found" in one[1] and "GLB" in one[2]


def test_the_engine_of_the_render_of_a_composition():
    def render(comp, **more):
        return {"class_type": "C2V_RenderComposition", "inputs": {"composition": [comp, 0], **more}}
    wf = {"a": render("one", engine_3d="raycast"), "b": render("two"), "c": render("three", engine_3d=["x", 0])}
    assert [render_engine(wf, c) for c in ("one", "two", "three", "four")] == ["raycast", None, None, None]
