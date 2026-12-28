import json
from pathlib import Path

import pytest

from code2video.agent.workflow import problems


def text_film(**inputs):
    return {"t": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1, "color": "#ffffff", **inputs}}}


@pytest.mark.parametrize("font, ref", [("input:kits/tea/kai.ttf", "input:kits/tea/kai.ttf"), ("kai.ttf [input]", "input:kai.ttf"),
                                       ("fonts/kai.otf", "input:fonts/kai.otf"), ("C:\\Windows\\Fonts\\kai.ttf", "input:kai.ttf")])
def test_a_font_file_as_font_says_where_it_goes(font, ref):
    (f,) = problems(text_film(font=font))
    assert f.where == "node t (C2V_TextLayer)" and "is not an option" in f.problem
    assert "font_css" in f.fix and f'"{ref}", sans-serif' in f.fix
    assert problems(text_film(font_css=f'"{ref}", sans-serif')) == []


def test_every_wrong_option_has_a_fix():
    (f,) = problems(text_film(align="centre"))
    assert f.fix == "set align to one of the options"


def checks(prompt):
    from tests.prompts import register_nodes
    register_nodes()
    from code2video.preview.describe import describe_checked
    return [c for c in describe_checked(prompt, "comp", thumbnail=False)["checks"] if c["level"] == "error"]


def scene_film(**more):
    def node(kind, **inputs):
        return {"class_type": f"C2V_{kind}", "inputs": inputs}
    return {"ball": node("3DPrimitive", shape="sphere", width=1, height=1, color="#808080", name="ball"), "sun": node("3DLights", light="directional", intensity=2),
            "k": node("Keyframes", keys="0: 0\n1: 2"), "scene": node("3DScene", **{"objects.object0": ["ball", 0], "objects.object1": ["sun", 0]}),
            "comp": node("Composition", width=320, height=180, fps=10, duration=1, background="#000000", **{"layers.layer0": ["scene", 0]}), **more}


def test_a_light_keyed_by_a_wrong_name_names_the_node_and_the_property():
    def film(prop):
        wf = scene_film(dim={"class_type": "C2V_Animate", "inputs": {"target": ["sun", 0], "property": prop, "value": ["k", 0]}})
        wf["scene"]["inputs"]["objects.object1"] = ["dim", 0]
        return wf
    (f,) = checks(film("params.width"))
    assert f["where"].startswith("node dim (C2V_Animate), ") and "params.lights.0.width" in f["fix"]
    assert checks(film("params.lights.0.intensity")) == checks(film("params.intensity")) == []


def test_a_marker_as_anchor_names_the_node_and_what_an_anchor_takes():
    def film(anchor):
        wf = scene_film(named={"class_type": "C2V_LayerId", "inputs": {"layer": ["scene", 0], "id": "room"}}, at={"class_type": "C2V_Anchor", "inputs": {"layer": ["named", 0], "measure": "point", "anchor": anchor}},
                        note={"class_type": "C2V_CalloutLayer", "inputs": {"text": "Hi", "style": "line", "target": "0.5, 0.5", "elbow": "0.7, 0.3", "size": 0.04, "target_anchor": ["at", 0]}})
        wf["comp"]["inputs"] |= {"layers.layer0": ["named", 0], "layers.layer1": ["note", 0]}
        return wf
    (f,) = checks(film("ball@screen"))
    assert f["where"].startswith("node at (C2V_Anchor), ") and "'screen'" in f["problem"] and "ball@0,1.5,0.1" in f["fix"]
    assert checks(film("ball@0,0.5,0")) == []


WRONG = {
    "3DEmitter": "color color_end", "3DModel": "shade_color rim_color outline_color", "3DPrimitive": "color emissive shade_color", "3DScene": "background fog",
    "Animate": "property", "BackgroundLayer": "fill", "CalloutLayer": "line_color color fill sub_color dim_color easing",
    "CaptionsLayer": "color highlight_color stroke_color shadow_color background",
    "ChartLayer": "text_color cell_color grid_color axis_color highlight_color tooltip_fill tooltip_color track_color easing",
    "Composition": "background", "CounterLayer": "color card_color easing", "CursorLayer": "color", "CustomEffect": "glsl", "DeviceMockup": "color",
    "Effect": "value_params", "Mask": "value_params", "MotionPath": "path", "ParticlesLayer": "colors", "RegionsLayer": "fill stroke_color",
    "RouteLayer": "marker_color line_color ghost_color stop_color label_color easing", "ShapeLayer": "fill stroke_color path font",
    "SpectrumLayer": "fill peak_color playhead_color", "TextLayer": "color stroke_color background caret_color path shadow_color"}


def test_a_mistake_that_stops_a_node_is_a_finding_that_names_it(monkeypatch, tmp_path):
    import asyncio
    import shutil
    import folder_paths
    import nodes
    from tests.prompts import register_nodes
    register_nodes()
    from code2video.preview.describe import describe_checked, outputs
    from code2video.preview.prompt import DescribeError
    examples = Path(__file__).parents[1] / "examples"
    shutil.copytree(examples / "media", tmp_path / "input")
    monkeypatch.setattr(folder_paths, "input_directory", str(tmp_path / "input"))
    if "LoadAudio" not in nodes.NODE_CLASS_MAPPINGS:
        asyncio.run(nodes.init_builtin_extra_nodes())
    left = {(f"C2V_{kind}", name) for kind, names in WRONG.items() for name in names.split()}
    for file in sorted((examples / "api").rglob("*.json")):
        prompt = json.loads(file.read_text(encoding="utf-8"))
        if any(n["class_type"] == "C2V_Transcribe" for n in prompt.values()):
            continue
        for node, n in prompt.items():
            for name in [i for c, i in sorted(left) if c == n["class_type"] and isinstance(n["inputs"].get(i), str)]:
                left.discard((n["class_type"], name))
                wrong = json.loads(json.dumps(prompt))
                wrong[node]["inputs"][name] = "wobble wrong"
                d = describe_checked(wrong, None, placeholders=False, thumbnail=False)
                found = [c for c in d["checks"] if c["level"] == "error"]
                assert not d["valid"] and found and all(c["where"].startswith(f"node {node} ({n['class_type']}), ") for c in found), (file.stem, name, found)
                assert {t["node"] for t in d["told"] if t["level"] == "error"} == {node}, (file.stem, name, d["told"])
                with pytest.raises(DescribeError) as stopped:
                    outputs(wrong, [[d["node"], 0]])
                assert f"node {node} (" in str(stopped.value) and found[0]["problem"] in str(stopped.value), (file.stem, name)
    assert not left
