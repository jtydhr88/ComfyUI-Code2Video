import copy

import pytest

from code2video.catalogue import _comfy_on_path, node_entries
from code2video.input_paths import LAYER_OF, OBJECT_OF
from code2video.schema import validate

_comfy_on_path()
from code2video.nodes import all_nodes  # noqa: E402
from code2video.nodes.animation import Animate  # noqa: E402

pytestmark = pytest.mark.neutral

ENTRIES = {e["id"]: e for e in node_entries()}
CLASSES = {n.GET_NODE_INFO_V1()["name"]: n for n in all_nodes()}
OBJECT = {"v": 1, "kind": "primitive", "params": {"shape": "box"}, "chain": []}
LAYER = {"v": 1, "kind": "shape", "params": {"shape": "rect"}, "start": 0.0, "duration": 2.0, "chain": []}


def made(node: str) -> dict:
    kind = OBJECT_OF.get(node) or LAYER_OF[node]
    layer = {"v": 1, "kind": kind, "params": {}, "chain": []}
    return layer if node in OBJECT_OF else {**layer, "start": 0.0}


def comp(node: str, entry: dict) -> dict:
    if node in OBJECT_OF:
        if OBJECT_OF[node] == "group":
            entry = {**entry, "params": {"objects": [OBJECT], **entry["params"]}}
        if OBJECT_OF[node] == "instances":
            entry = {**entry, "params": {"template": [OBJECT], **entry["params"]}}
        if OBJECT_OF[node] == "model":
            entry = {**entry, "params": {"src": "input:a.glb"}}
        entry = {"v": 1, "kind": "scene3d", "params": {"objects": [entry]}, "start": 0.0, "chain": []}
    return {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 2}, "layers": [entry]}


PATHS = [(e["id"], p) for e in ENTRIES.values() for p in e.get("animate", ())]


@pytest.mark.parametrize("node, path", PATHS)
def test_every_property_the_catalogue_names_is_accepted(node, path):
    moved = Animate.execute(made(node), path, value={"$param": "x"}).result[0]
    issues = validate(comp(node, moved)).issues
    assert [i for i in issues if i.path.endswith("params.property")] == []


@pytest.mark.parametrize("path", [p for n, p in PATHS if n == "C2V_3DScene"])
def test_every_property_of_a_scene_is_animated_in_the_scene_and_its_reflection(path):
    scene = CLASSES["C2V_3DScene"].execute({"object0": OBJECT}, reflection=0.5).result[0]
    moved = Animate.execute(scene, path, value={"$param": "x"}).result[0]
    assert [i for i in validate(comp("C2V_3DScene", moved)).issues if i.path.endswith("params.property")] == []
    assert moved["chain"] == [] and [c["chain"][-1]["params"] for c in moved["children"]] == [{"property": path, "value": {"$param": "x"}}] * 2


def test_the_place_of_a_scene_with_a_reflection_is_animated_as_one_layer():
    scene = CLASSES["C2V_3DScene"].execute({"object0": OBJECT}, reflection=0.5).result[0]
    moved = Animate.execute(scene, "opacity", value={"$param": "x"}).result[0]
    assert len(moved["chain"]) == 1 and moved["children"] == scene["children"]


def test_a_property_no_scene_has_is_a_mistake_of_the_scene():
    scene = CLASSES["C2V_3DScene"].execute({"object0": OBJECT}, reflection=0.5).result[0]
    with pytest.raises(ValueError, match="layer kind 'scene3d' has no param 'camrea'"):
        Animate.execute(scene, "params.camrea", value={"$param": "x"})


def defaults(node: str) -> dict:
    kw = {i["name"]: i.get("default", (i.get("options") or [""])[0]) for i in ENTRIES[node]["inputs"]
          if not i.get("link") and i["type"] != "autogrow"}
    return {**kw, **{i["name"]: {f"{i['prefix']}0": OBJECT if i["item_type"] == "C2V_OBJECT3D" else LAYER}
                     for i in ENTRIES[node]["inputs"] if i["type"] == "autogrow" and i.get("item_type") in ("C2V_OBJECT3D", "C2V_LAYER")},
            **{i["name"]: OBJECT for i in ENTRIES[node]["inputs"] if i["type"] == "C2V_OBJECT3D"}}


def changes(a, b, path=()):
    if a == b:
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in {**a, **b} for x in changes(a.get(k), b.get(k), (*path, k))]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for i, (p, q) in enumerate(zip(a, b)) for x in changes(p, q, (*path, str(i)))]
    return [path]


TEXT = {"shape": "text", "text": "a"}
NEEDS = {"extrude_depth": TEXT, "text_size": TEXT, "bevel": TEXT, "tube": {"shape": "torus"}, "env_intensity": {"env_preset": "studio"},
         "env_rotation": {"env_preset": "studio"}}
NUMBERS = [(n, i["name"]) for n in (*OBJECT_OF, "C2V_TextLayer", "C2V_ShapeLayer", "C2V_BackgroundLayer", "C2V_CounterLayer")
           for i in ENTRIES[n]["inputs"] if i["type"] == "FLOAT" and n not in ("C2V_3DModel", "C2V_3DScriptModel")]


@pytest.mark.parametrize("node, name", NUMBERS)
def test_an_animated_input_lands_where_the_node_puts_it(node, name):
    if f"params.{name}" not in ENTRIES[node]["animate"]:
        pytest.skip("not animated")
    kw = defaults(node) | NEEDS.get(name, {})
    spec = next(i for i in ENTRIES[node]["inputs"] if i["name"] == name)
    other = [spec["default"] + 0.5 if spec["default"] + 0.5 <= spec["max"] else spec["default"] - 0.5,
             spec["default"] + (0.25 if spec["default"] + 0.25 <= spec["max"] else -0.25)]
    if node == "C2V_3DLights":
        kw["light"] = next(k for k in ("spot", "rectArea") if changes(*(CLASSES[node].execute(**{**kw, "light": k, name: v}).result[0] for v in other)))
    a, b = (CLASSES[node].execute(**copy.deepcopy({**kw, name: v})).result[0] for v in other)
    prop = Animate.execute(a, f"params.{name}", value=1).result[0]["chain"][-1]["params"]["property"]
    assert ".".join(changes(a, b)[0]) == prop
