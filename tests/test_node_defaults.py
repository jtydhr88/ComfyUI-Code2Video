from __future__ import annotations

import copy
import inspect
import json
import re

import pytest

from code2video.catalogue import _comfy_on_path
from code2video.schema.build import composition, entry, keyframes, layer

_comfy_on_path()

from code2video.nodes import all_nodes  # noqa: E402

pytestmark = pytest.mark.neutral

WIDGETS = {"FLOAT": 0.0, "INT": 0, "BOOLEAN": False, "STRING": ""}
TEXT = {**layer("text", {"text": "Hi", "size": 0.1, "color": "#ffffff"}, duration=2.0), "id": "t"}
BOX = {**entry("primitive", {"shape": "box", "size": [1, 1, 1], "color": "#ffffff"}), "chain": []}
LINKED = {"C2V_LAYER": TEXT, "C2V_OBJECT3D": BOX, "C2V_COMPOSITION": composition([TEXT], width=320, height=180, duration=2)}
GIVEN = {"C2V_CaptionsLayer": {"captions": "one two three", "duration": 2.0}, "C2V_MotionPath": {"points": "[[0, 0], [1, 1]]"},
         "C2V_Animate": {"value_json": "0.5"}, "C2V_Anchor": {"layer_id": "t"},
         "C2V_SpectrumLayer": {"levels_json": "[[0.1, 0.5], [0.2, 0.4]]"}, "C2V_WordTimings": {"timings": "one two three"}, "C2V_FormValue": {"params": {"word": {"default": "trick"}}, "name": "word"},
         "C2V_TileSplit": {"width": 0.5, "height": 0.5}, "C2V_BeatTime": {"beats": "[0, 0.5, 1]"}, "C2V_AudioDuck": {k: entry("track", {"src": "input:a.wav"}) for k in ("main", "ducked")}}
NEEDS_MEDIA = {"C2V_AudioTrack", "C2V_ImageLayer", "C2V_VideoLayer", "C2V_LottieLayer", "C2V_3DModel", "C2V_BatchToLayers", "C2V_DepthSplit",
               "C2V_LayersImport", "C2V_3DPasses", "C2V_AudioFeature", "C2V_AudioBands", "C2V_BeatGrid", "C2V_Transcribe",
               "C2V_MixAudio", "C2V_JSONToComposition", "C2V_RenderComposition", "C2V_RenderFrames", "C2V_RenderLayer",
               "C2V_CheckComposition", "C2V_RenderMesh"}
NODES = {n.define_schema().node_id: n for n in all_nodes()}


def widget_default(i):
    kind = i.get_io_type()
    if kind == "COMBO":
        return i.options[0] if i.default is None else i.default
    return WIDGETS[kind] if i.default is None else i.default


def inputs(node):
    given, optional = {}, {}
    for i in node.define_schema().inputs:
        kind = i.get_io_type()
        if "AUTOGROW" in kind:
            linked = LINKED.get(i.template.input.get_io_type())
            if linked and not i.optional:
                given[i.id] = {f"{i.template.prefix}{k}": linked for k in range(2)}
        elif kind in WIDGETS or kind == "COMBO":
            if not getattr(i, "force_input", None) and i.id != "editor":
                (optional if i.optional else given)[i.id] = widget_default(i)
        elif not i.optional:
            given[i.id] = LINKED.get(kind, TEXT)
    given |= GIVEN.get(node.define_schema().node_id, {})
    return given, {k: v for k, v in optional.items() if k not in given}


@pytest.mark.parametrize("name", sorted(set(NODES) - NEEDS_MEDIA - {"C2V_ParticlesLayer"}))
def test_an_optional_input_at_its_default_and_left_out_are_the_same(name):
    given, optional = inputs(NODES[name])
    if name == "C2V_Transform3D":
        given["target"] = BOX
    looks = next((i for i in NODES[name].define_schema().inputs if i.id in ("shape", "style", "preset", "light")
                  and i.get_io_type() == "COMBO" and not i.optional), None)
    for look in looks.options if looks else [None]:
        own = {**given, **({looks.id: look} if looks else {}), **({"text": "A", "path": "M0 0L1 0L1 1Z"} if name in ("C2V_3DPrimitive", "C2V_ShapeLayer") else {})}
        bare, full = (json.dumps(NODES[name].execute(**copy.deepcopy(kw)).args, sort_keys=True) for kw in (own, {**optional, **own}))
        assert bare == full, look


@pytest.mark.parametrize("name", sorted(NODES))
def test_input_names_are_snake_case(name):
    for i in NODES[name].define_schema().inputs:
        names = [i.id, i.template.prefix] if "AUTOGROW" in i.get_io_type() else [i.id]
        assert all(re.fullmatch(r"[a-z][a-z0-9]*(_[a-z0-9]+)*", n) for n in names), names


@pytest.mark.parametrize("name", sorted(NODES))
def test_what_a_node_takes_for_a_missing_input_is_its_widget_default(name):
    taken = inspect.signature(NODES[name].execute).parameters
    for i in NODES[name].define_schema().inputs:
        if i.optional and i.id in taken and i.get_io_type() in (*WIDGETS, "COMBO") and not getattr(i, "force_input", None):
            assert (i.id, taken[i.id].default) == (i.id, widget_default(i))


def test_connected_values_drive_the_params_named_for_them():
    def last(name, **kw):
        return NODES[name].execute(layer=TEXT, **kw).result[0]["chain"][-1]["params"]
    a, b = keyframes((0, 0.1), (1, 0.05)), keyframes((0, 0.3), (1, 0.4))
    glow = last("C2V_Effect", effect="glow", values={"value0": a, "value1": b}, value_params="radius, intensity")
    assert (glow["radius"], glow["intensity"]) == (a, b)
    assert last("C2V_Mask", values={"value0": b}, value_params="width")["width"] == b
    assert last("C2V_Echo", count=2, time=-0.1, intensity=0.5, decay=0.5, values={"value0": a}, value_params="decay")["decay"] == a
    with pytest.raises(ValueError, match="Effect: 1 value.*names 2"):
        last("C2V_Effect", values={"value0": a}, value_params="radius, intensity")


def test_cursor_path_goes_to_its_anchors():
    run = NODES["C2V_CursorLayer"].execute
    ref = {f"anchor{i}": entry("ref", {"layer": f"l{i}", "measure": "x"}) for i in (0, 11)}
    path = run(style="arrow", path="0: @0\n1: 0.5, 0.5\n2: @11", anchors=ref).result[0]["params"]["path"]
    assert [p[1]["params"]["layer"] for p in (path[0], path[2])] == ["l0", "l11"]
    with pytest.raises(ValueError, match="anchor1, which is not connected"):
        run(style="arrow", path="0: @1", anchors=ref)


@pytest.mark.parametrize("text", ["keys: 0: 0.2; 2: 0.8 easeOutCubic", "keys: 0: 0.2\n2: 0.8 easeOutCubic", '"keys: 0: 0.2; 2: 0.8 easeOutCubic"'])
def test_keyframes_are_written_into_value_json(text):
    from code2video.nodes.animation import Animate
    value = Animate.execute(TEXT, "x", value_json=text).result[0]["chain"][-1]["params"]["value"]
    assert value["kind"] == "keyframes" and value["params"]["keys"] == [{"t": 0.0, "value": 0.2}, {"t": 2.0, "value": 0.8, "easing": "easeOutCubic"}]


@pytest.mark.parametrize("value", [{"keys": "0: 0.2\n2: 0.8"}, {"keyframes": [[0, 0.2], [2, 0.8]]}, [{"t": 0, "v": 0.2}, {"t": 2, "value": 0.8}], {"0": 0.2, "2": 0.8}])
def test_keyframes_in_another_form_are_told_the_form(value):
    from code2video.nodes.animation import Animate
    with pytest.raises(ValueError, match="keys: 0: 0.2; 2: 0.8 easeOutCubic"):
        Animate.execute(TEXT, "x", value_json=json.dumps(value))


def test_a_list_for_a_number_is_told_the_form_of_keyframes():
    from code2video.nodes.animation import Animate
    with pytest.raises(ValueError, match="'x' must be a number.*keys: 0: 0.2"):
        Animate.execute(TEXT, "x", value_json="[[0, 0.2], [2, 0.8]]")
    assert Animate.execute(TEXT, "x", value_json='{"$param": "q"}').result[0]["chain"][-1]["params"]["value"] == {"$param": "q"}
