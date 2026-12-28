from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from code2video.agent import build
from code2video.agent.build import Workflow
from tests.filled import filled
from tests.prompts import composition

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "api"


def canon(x) -> str:
    return json.dumps(x, sort_keys=True)


def test_nodes_know_the_part_they_are_made_in():
    wf = Workflow(320, 180)
    bg = wf.BackgroundLayer(fill="#000000")
    with wf.part("Card 1"):
        text = wf.TextLayer(text="Hi")
        with wf.part("Icon"):
            icon = wf.node("LoadImage", image="a.png")
        card = wf.group([text])
    wf.composition([bg, card], duration=1)
    assert {k: n.get("_meta") for k, n in wf.prompt().items()} == {
        bg.id: None, text.id: {"part": "Card 1"}, icon.id: {"part": "Card 1/Icon"}, card.id: {"part": "Card 1"}, "composition1": None, "render": None}


def test_ids_links_autogrow_and_outputs():
    wf = Workflow(1280, 720)
    with wf.scope("s1_"):
        t = wf.TextLayer(text="Hi", size=0.1).Transform(y=0.4).Enter(preset="fade")
        dot = wf.ShapeLayer(shape="ellipse", fill="#f00", _id="dot")
    comp = wf.composition([t, dot], duration=2)
    assert list(wf.nodes) == ["s1_text1", "s1_transform1", "s1_enter1", "dot", "composition1"]
    assert wf.nodes["s1_transform1"]["inputs"]["target"] == ["s1_text1", 0]
    c = wf.nodes[comp.id]["inputs"]
    assert c["layers.layer0"] == ["s1_enter1", 0] and c["layers.layer1"] == ["dot", 0]
    assert (c["width"], c["height"], c["fps"], c["duration"]) == (1280, 720, 30.0, 2)
    assert t.type == "C2V_LAYER" and wf.nodes["s1_transform1"]["class_type"] == "C2V_Transform"
    img = wf.LoadImage(image="a.png")
    assert img.out("MASK").link() == img[1].link() == [img.id, 1] and img[1].type == "MASK"
    m = wf.Mask(layer=wf.ImageLayer(image=img), mask=img.out("MASK"))
    assert wf.nodes[m.id]["inputs"]["mask"] == ["load_image1", 1]
    with pytest.raises(ValueError, match="no output"):
        img.out("nope")
    with pytest.raises(ValueError, match="expects MASK, got IMAGE"):
        wf.Mask(layer=wf.ImageLayer(image=img), mask=img)
    assert wf.keyframes([(0, 0), (1.5, [1, 2], "easeOutBack"), (2, "#ff0000")]) and \
        wf.nodes["keyframes1"]["inputs"]["keys"] == '0: 0\n1.5: [1, 2] easeOutBack\n2: #ff0000'


def test_validation_errors():
    wf = Workflow()
    with pytest.raises(ValueError, match="unknown node TextLayr .did you mean C2V_TextLayer"):
        wf.TextLayr(text="x")
    with pytest.raises(ValueError, match="no input 'colour'.*color"):
        wf.TextLayer(text="x", colour="#fff")
    with pytest.raises(ValueError, match="'squircle' is not an option.*options: rect, ellipse"):
        wf.ShapeLayer(shape="squircle")
    with pytest.raises(ValueError, match="'math' is not an option"):
        wf.ShapeLayer(shape="math")
    with pytest.raises(ValueError, match=r"opacity = 1.5 is outside 0..1"):
        wf.Transform(target=wf.TextLayer(text="x"), opacity=1.5)
    with pytest.raises(ValueError, match="takes a whole number"):
        wf.ShapeLayer(shape="polygon", sides=5.5)
    comp = wf.composition([wf.TextLayer(text="x")], duration=1)
    with pytest.raises(ValueError, match="expects C2V_LAYER, got C2V_COMPOSITION"):
        wf.group([comp])
    with pytest.raises(ValueError, match="expects C2V_COMPOSITION, got C2V_LAYER"):
        wf.RenderComposition(composition=wf.TextLayer(text="y"))
    with pytest.raises(ValueError, match="takes a link"):
        wf.Enter(layer="text1", preset="fade")
    wf2 = Workflow()
    wf2.Enter(preset="fade")
    with pytest.raises(ValueError, match="required input layer is missing"):
        wf2.save(Path("never-written.json"))
    assert not Path("never-written.json").exists()


def test_save_writes_the_plain_prompt(tmp_path):
    wf = Workflow(640, 360)
    t = wf.TextLayer(text="Hi", size=0.1).Transform(y=0.4)
    wf.composition([wf.BackgroundLayer(fill="#112233"), t], duration=2)
    p = wf.save(tmp_path / "workflow.json")
    assert json.loads(p.read_text(encoding="utf-8")) == {
        "text1": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1, "color": "#ffffff"}},
        "transform1": {"class_type": "C2V_Transform", "inputs": {"target": ["text1", 0], "y": 0.4}},
        "background1": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#112233"}},
        "composition1": {"class_type": "C2V_Composition", "inputs": {
            "layers.layer0": ["background1", 0], "layers.layer1": ["transform1", 0], "duration": 2,
            "background": "#000000", "width": 640, "height": 360, "fps": 30.0}},
        "render": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["composition1", 0]}}}


def test_file_inlining_in_save(tmp_path, monkeypatch):
    (tmp_path / "logo.svgpath").write_text("M0 0 L1 1", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    wf = Workflow()
    wf.composition([wf.ShapeLayer(shape="path", path="@file:logo.svgpath", fill="")], duration=1)
    saved = json.loads(wf.save("out/wf.json").read_text(encoding="utf-8"))
    assert saved["shape1"]["inputs"]["path"] == "M0 0 L1 1"


def _python(script: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, script.name], cwd=script.parent, env={**os.environ, "PYTHONPATH": str(ROOT)},
                          capture_output=True, text=True, timeout=120)


def test_a_build_script_runs_with_python(tmp_path):
    (tmp_path / "make.py").write_text(
        "from code2video.agent.build import Workflow\n"
        "wf = Workflow(1280, 720)\n"
        "title = wf.TextLayer(text='Ship it', size=0.1).Transform(y=0.62).Enter(preset='slideUp', delay=0.6)\n"
        "mark = wf.ShapeLayer(shape='path', path='M 0 0.6 L 0.35 0.95 L 1 0.1', fill='', stroke_width=0.02, width=0.12, height=0.2)\n"
        "wf.composition([wf.BackgroundLayer(fill='#101820'), mark, title], duration=3)\n"
        "wf.save('workflow.json')\n", encoding="utf-8")
    done = _python(tmp_path / "make.py")
    assert done.returncode == 0, done.stderr
    wf = json.loads((tmp_path / "workflow.json").read_text(encoding="utf-8"))
    assert any(n["class_type"] == "C2V_RenderComposition" for n in wf.values())
    (tmp_path / "bad.py").write_text("from code2video.agent.build import Workflow\nwf = Workflow()\n\n"
                                     "wf.TextLayer(txt='x')\n", encoding="utf-8")
    said = _python(tmp_path / "bad.py")
    assert said.returncode == 1 and 'bad.py", line 4' in said.stderr and "C2V_TextLayer has no input 'txt'" in said.stderr


def title_intro() -> dict:
    wf = Workflow(1280, 720)
    bg = wf.BackgroundLayer(fill={"type": "linear", "angle": 135, "stops": [[0, "#0b1026"], [1, "#2b1145"]]})
    bar = wf.ShapeLayer(shape="rect", fill="#7fe9ff", width=0.4, height=0.012)
    bar = bar.animate("params.width", [(0.3, 0), (1.1, 0.42)], "easeOutCubic").Transform(y=0.6)
    star = wf.ShapeLayer(shape="star", fill="#ffd166", width=0.09, height=0.16).Transform(x=0.2, y=0.3)
    star = star.animate("rotation", [(0, 0), (4, 360)], "linear").Enter(preset="pop", duration=0.7, delay=0.2)
    title = wf.TextLayer(text="CODE 2 VIDEO", size=0.13, color="#ffffff", weight=800, letter_spacing=0.08,
                         font="Inter").Transform(y=0.45)
    title = title.Enter(preset="typewriter", duration=1.0).Exit(preset="fade", duration=0.5)
    sub = wf.TextLayer(text="motion graphics from nodes", size=0.045, color="#c8d3ff", start=0.9).Transform(y=0.7)
    sub = sub.Enter(preset="slideUp", duration=0.6)
    orb = wf.ShapeLayer(shape="ellipse", width=0.25, height=0.44, stroke_width=0.004, stroke_color="#ffffff55",
                        fill={"type": "radial", "cx": 0.35, "cy": 0.35, "stops": [[0, "#ffffff"], [1, "#3a86ff"]]})
    orb = orb.Transform(x=0.82, y=0.7, opacity=0.8, blend="screen").animate(
        "scale", [(0, 0.8), (2, 1.15), (4, 0.8)], "easeInOutSine")
    wf.composition([bg, orb, bar, star, title, sub], duration=4)
    return wf.prompt()


def test_builder_matches_the_title_intro_example():
    ours = title_intro()
    example = json.loads((EXAMPLES / "title_intro.json").read_text(encoding="utf-8"))
    assert len(ours) == len(example) - 2, "the same nodes, without the example's form and Check Composition"
    assert canon(filled(composition(ours))) == canon(filled(composition(example)))


def test_unknown_inputs_of_pack_nodes_are_reported():
    wf = {"1": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "strat": 1.0}},
          "2": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["1", 0], "layers.layer100": ["1", 0],
                                                      "layers.item1": ["1", 0]}},
          "3": {"class_type": "LoadImage", "inputs": {"image": "a.png", "upload": "image"}}}
    bad = build.unknown_inputs(wf)
    assert len(bad) == 3 and "'strat'" in bad[0] and "start" in bad[0], bad
    assert all(not build.unknown_inputs(json.loads(p.read_text(encoding="utf-8")))
               for p in sorted(EXAMPLES.glob("*.json"))[:20])


def test_the_builder_names_the_comfyui_that_does_not_answer():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{s.getsockname()[1]}"
    with pytest.raises(RuntimeError, match=f"no ComfyUI answers at {url} "):
        Workflow(640, 360, url=url)


def test_3d_nodes_are_built_by_their_name():
    wf = Workflow(320, 180)
    box = wf.node("3DPrimitive", shape="box", color="#ff8800", _title="Crate")
    group = getattr(wf, "3DGroup")(objects=[box])
    scene = wf.node("C2V_3DScene", objects=[group, wf.node("3DCamera").animate("params.position_x", [(0, 0), (2, 3)])])
    wf.composition([scene], duration=2)
    assert wf.nodes[group.id]["inputs"]["objects.object0"] == [box.id, 0] and wf.nodes[box.id]["_meta"] == {"title": "Crate"}
    assert wf.nodes[box.id]["inputs"]["width"] == 1.0 and [n["class_type"] for n in wf.prompt().values()].count("C2V_3DPrimitive") == 1
    with pytest.raises(ValueError, match="C2V_3DPrimitive has no input 'colour'"):
        wf.node("3DPrimitive", colour="#fff")
    assert build.unknown_inputs({"g": {"class_type": "C2V_3DGroup", "inputs": {"objects": [["b", 0]]}}}) == [
        "node g (C2V_3DGroup): the links of 'objects' are numbered inputs, objects.object0, objects.object1, ...; 'objects' itself would be ignored"]


def test_every_output_of_a_core_node_links(monkeypatch):
    info = {"ComfyMathExpression": {"output": ["FLOAT", "INT", "BOOLEAN"], "output_name": ["FLOAT", "INT", "BOOL"]}}
    monkeypatch.setattr(build.Comfy, "get", lambda self, path: json.dumps(info if path.startswith("/object_info/") else {"nodes": build.node_entries()}))
    for wf in (Workflow(320, 180), Workflow(320, 180, url="http://there:1")):
        n = wf.node("ComfyMathExpression", expression="a", **{"values.a": 2})
        text = wf.TextLayer(text="a", size=n[0], start=n[0], weight=n[1], duration=[n.id, 0])
        inputs = wf.nodes[text.id]["inputs"]
        assert (inputs["weight"], inputs["duration"]) == ([n.id, 1], [n.id, 0])
        with pytest.raises(ValueError):
            n[-1]
    assert n.out("INT").index == 1 and n[1].type == "INT"
    with pytest.raises(ValueError, match="has outputs 0..2"):
        n[3]
    with pytest.raises(ValueError, match="expects FLOAT, got INT"):
        wf.TextLayer(text="a", size=n[1])
    with pytest.raises(ValueError, match="take one by its number, ref.1., or give Workflow the url"):
        Workflow().node("ComfyMathExpression").out("INT")


def test_a_value_made_by_a_node_is_animated():
    wf = Workflow(320, 180)
    track = wf.keyframes([(0, 0), (1, 1)])
    moved = wf.TextLayer(text="a").animate("x", track).animate("opacity", wf.Spring(to=1.0))
    assert wf.nodes[moved.id]["inputs"]["value"] == ["spring1", 0] and wf.nodes["animate1"]["inputs"]["value"] == [track.id, 0]
    with pytest.raises(ValueError, match="easing and times belong to the node that makes the value"):
        wf.TextLayer(text="a").animate("x", track, "linear")


def test_a_title_stands_beside_the_part():
    wf = Workflow(320, 180)
    with wf.part("Card"):
        text = wf.TextLayer(text="a", _title="Name")
        assert wf.nodes[text.Transform(y=0.4, _title="Name, higher").id]["_meta"] == {"part": "Card", "title": "Name, higher"}
        assert wf.nodes[wf.group([text], _title="Both").id]["_meta"] == {"part": "Card", "title": "Both"}
    assert wf.nodes[wf.LoadImage(image="a.png", _title="Your photo").id]["_meta"] == {"title": "Your photo"}
