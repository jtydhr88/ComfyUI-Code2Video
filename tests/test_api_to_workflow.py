from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from code2video.agent import api_to_workflow as a2w
from code2video.agent import workflow_to_api as w2a
from code2video.agent.layout import NODE_TITLE

pytestmark = pytest.mark.api

ROOT = Path(__file__).resolve().parents[1]

EXAMPLES = [(ROOT / "examples" / "api" / f"{api}.json", name)
            for api, name in json.loads((ROOT / "tests" / "example_names.json").read_text(encoding="utf-8")).items()]


@pytest.fixture(scope="module")
def object_info(comfy_session):
    info = comfy_session.get_json("/object_info")
    info["C2V_Transcribe"]["input"]["required"]["model"][1]["options"] = ["base", "small"]
    return info


def _rects(wf: dict) -> dict[int, list[float]]:
    return {n["id"]: [n["pos"][0], n["pos"][1] - NODE_TITLE, n["size"][0], n["size"][1] + NODE_TITLE]
            for n in wf["nodes"]}


def _hit(a: list[float], b: list[float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _layout_problems(wf: dict) -> list[str]:
    rects, out = _rects(wf), []
    ids = sorted(rects)
    out += [f"nodes {a} and {b} overlap" for i, a in enumerate(ids) for b in ids[i + 1:] if _hit(rects[a], rects[b])]
    groups = [g["bounding"] for g in wf["groups"]]
    out += [f"groups {i} and {j} overlap" for i in range(len(groups)) for j in range(i + 1, len(groups))
            if _hit(groups[i], groups[j])]
    for i, (gx, gy, gw, gh) in enumerate(groups):
        for k, (x, y, w, h) in rects.items():
            inside = x >= gx and y >= gy and x + w <= gx + gw and y + h <= gy + gh
            if not inside and _hit([x, y, w, h], [gx, gy, gw, gh]):
                out.append(f"node {k} straddles group {i}")
    return out


@pytest.mark.parametrize("path,name", EXAMPLES, ids=[n for _, n in EXAMPLES])
def test_prompt_fits_schema(path, name, object_info):
    out = []
    for nid, n in json.loads(path.read_text(encoding="utf-8")).items():
        info = object_info[n["class_type"]]
        required = info["input"].get("required", {})
        given = {k.split(".")[0] for k in n["inputs"]}
        out += [f"{nid}.{k}: missing" for k in required if k not in given]
        for k, v in n["inputs"].items():
            spec = a2w._input_spec(info, k, n["inputs"])
            if spec is None and k.split(".")[0] in {**required, **info["input"].get("optional", {})}:
                continue
            if spec is None:
                out.append(f"{nid}.{k}: no such input")
            elif not isinstance(v, list) and a2w._is_widget(spec) and not w2a._fits(v, spec):
                out.append(f"{nid}.{k}: {v!r} does not fit {a2w._spec_type(spec)}")
    assert out == []


def test_a_core_node_without_a_measured_size_is_laid_out(object_info):
    src = {"1": {"class_type": "EmptyImage", "inputs": {"width": 64, "height": 64, "batch_size": 1, "color": 255}},
           "2": {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}}}
    assert "EmptyImage" not in a2w.SIZES["nodes"]
    wf = a2w.convert(src, object_info)
    assert w2a.compare_prompts(src, w2a.workflow_to_api(wf, object_info), object_info) == [] and _layout_problems(wf) == []


def test_a_node_is_open_only_where_an_advanced_input_is_set(object_info):
    shape = lambda **inputs: a2w.convert({"1": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", **inputs}}}, object_info)["nodes"][0]
    plain, same, wide = shape(), shape(hatch_angle=45.0), shape(dash="[0.1, 0.1]")
    assert "showAdvanced" not in plain and "showAdvanced" not in same and plain["size"] == same["size"] and plain["size"][1] < 400
    assert wide["showAdvanced"] is True and wide["size"][1] > 700


def test_a_node_has_the_size_of_what_it_shows(object_info):
    comp = {"1": {"class_type": "C2V_Composition", "inputs": {"duration": 1}}}
    size = lambda **kw: a2w.convert(comp, object_info, **kw)["nodes"][0]["size"]
    assert size()[1] < 300 and size(editors=frozenset(["C2V_COMPOSITION_EDITOR"]))[1] > 650 and size(editors=frozenset(["C2V_FILL"])) == size()


def _apart(boxes) -> bool:
    return not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[i + 1:])


def test_a_template_has_room_for_the_editors_and_for_the_pictures_of_a_part(object_info):
    image = {"class_type": "LoadImage", "_meta": {"part": "Card"}, "inputs": {"image": "c2v_coast.jpg"}}
    src = {"t": _part("", "C2V_TextLayer", text="Hi"), "i": image, "l": _part("Card", "C2V_ImageLayer", image=["i", 0]), "u": _part("Sign", "C2V_TextLayer", text="Yo"),
           "c": _part("", "C2V_Composition", duration=1, **{"layers.layer0": ["t", 0], "layers.layer1": ["l", 0], "layers.layer2": ["u", 0]}),
           "r": _part("", "C2V_RenderComposition", composition=["c", 0], filename_prefix="x")}
    small, large = a2w.convert(src, object_info), a2w.convert(src, object_info, editors=frozenset(["C2V_COMPOSITION_EDITOR"]))
    shown = {n["id"]: n["size"] for n in large["nodes"]}
    assert _apart([(x, y - 30, x + w, y + h) for n in small["nodes"] for (x, y), (w, h) in [(n["pos"], [max(*a) for a in zip(n["size"], shown[n["id"]])])]])
    assert {n["title"]: n["size"] for n in small["nodes"] if "title" in n} == {"Card": [300, 290], "Sign": [300, 62]}


def test_the_frame_round_a_layers_nodes_has_the_layers_name(object_info):
    src = {f"{k}{i}": n for i in (1, 2) for k, n in (("t", {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi"}}),
                                                      ("m", {"class_type": "C2V_Transform", "inputs": {"target": [f"t{i}", 0], "y": 0.2 * i}}))}
    src["t1"]["_meta"] = {"title": "Headline"}
    src["c"] = {"class_type": "C2V_Composition", "inputs": {"layers.layer0": ["m1", 0], "layers.layer1": ["m2", 0]}}
    assert [g["title"] for g in a2w.convert(src, object_info)["groups"]] == ["Headline", "layer1: Text Layer"]


def test_a_node_drawn_larger_gets_its_size_and_its_room(object_info):
    src = {str(i): {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi"}} for i in (1, 2, 3)}
    src["4"] = {"class_type": "C2V_Composition", "inputs": {f"layers.layer{i}": [str(i + 1), 0] for i in range(3)}}
    wf = a2w.convert(src, object_info, drawn={"2": [500, 1700]})
    assert {n["id"]: n["size"] for n in wf["nodes"]}[2] == [500, 1700] and _layout_problems(wf) == []


@pytest.mark.parametrize("fed, drawn", [("l", 58), ("lll", 98), ("n", 82), ("nn", 102), ("nnnnnn", 182), ("t", 124), ("tt", 190), ("ttt", 256),
                                        ("ln", 82), ("llln", 122), ("llnnt", 186), ("lllttn", 252)])
def test_a_part_is_as_high_as_the_page_draws_it(object_info, fed, drawn):
    gives = {"l": ("C2V_TextLayer", {"text": "a"}), "n": ("PrimitiveFloat", {"value": 0.3}), "t": ("PrimitiveString", {"value": "x"})}
    takes = {"l": ("C2V_Transform", "target"), "n": ("C2V_TextLayer", "size"), "t": ("C2V_TextLayer", "text")}
    src = {f"from{i}": _part("", gives[k][0], **gives[k][1]) for i, k in enumerate(fed)}
    src |= {f"in{i}": _part("Card", takes[k][0], **{"text": "a", takes[k][1]: [f"from{i}", 0]} if k != "l" else {"target": [f"from{i}", 0]}) for i, k in enumerate(fed)}
    src["all"] = _part("Card", "C2V_Group", **{f"layers.layer{i}": [f"in{i}", 0] for i in range(len(fed))})
    src["c"] = _part("", "C2V_Composition", duration=1, **{"layers.layer0": ["all", 0]})
    card = next(n for n in a2w.convert(src, object_info, editors=frozenset())["nodes"] if n.get("title") == "Card")
    assert drawn <= card["size"][1] <= drawn + 4


def test_every_measured_field_of_a_part_exists(object_info):
    for key in {**a2w.PART_FIELDS["fields"], **a2w.PART_FIELDS["editors"]}:
        cls, name = key.split(".", 1)
        assert a2w._is_widget(a2w._input_spec(object_info[cls], name, {})), key


def test_the_agents_prompt_is_written_as_the_page_writes_it(object_info):
    src = {"1": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0\n1: 1"}},
           "2": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1}},
           "3": {"class_type": "C2V_Animate", "inputs": {"target": ["2", 0], "property": "opacity", "value": ["1", 0]}},
           "4": {"class_type": "C2V_Composition", "inputs": {"layers.layer0": ["3", 0], "duration": 1}}}
    sent = a2w.as_the_page_sends(src, object_info)
    assert w2a.compare_prompts(src, sent, object_info) == [] and sent["2"]["inputs"]["align"] == "center" and sent["2"]["inputs"]["size"] == 0.1
    assert "editor" not in sent["4"]["inputs"] and sent["1"]["inputs"]["curve"]["__type__"] == "CURVE" and sent["3"]["inputs"]["target"] == ["2", 0]


def _part(path: str, class_type: str, **inputs) -> dict:
    return {"class_type": class_type, "_meta": {"part": path}, "inputs": inputs}


def test_parts_are_subgraphs_at_any_depth(object_info):
    comp = {"width": 640, "height": 360, "fps": 30, "duration": 2, "background": "#000000"}
    src = {**{f"label{i}": _part("", "C2V_TextLayer", text=f"label {i}", size=0.03) for i in range(6)},
           "size": _part("", "C2V_Keyframes", keys="0: 0\n1: 1"),
           "all": _part("One", "C2V_Group", **{f"layers.layer{i}": [f"label{i}", 0] for i in range(6)}),
           "icon": _part("One/Icon", "C2V_ShapeLayer", shape="rect"),
           "grown": _part("One/Icon", "C2V_Animate", target=["icon", 0], property="scale", value=["size", 0]),
           "back": _part("Two", "C2V_Transform", target=["all", 0], x=0.4),
           "card": _part("One", "C2V_Group", **{"layers.layer0": ["back", 0], "layers.layer1": ["grown", 0]}),
           "comp": _part("One", "C2V_Composition", **comp, **{"layers.layer0": ["card", 0]}),
           "out": _part("One", "C2V_RenderComposition", composition=["comp", 0], filename_prefix="s1"),
           "7": _part("", "SaveVideo", video=["out", 0], filename_prefix="film", format="mp4", **{"format.codec": "auto"})}
    wf = a2w.convert(src, object_info, "film")
    back = w2a.workflow_to_api(wf, object_info)
    assert w2a.compare_prompts(src, back, object_info) == [] and {k: n["_meta"] for k, n in back.items()} == {k: n["_meta"] for k, n in src.items()}
    subs = {d["name"]: d for d in wf["definitions"]["subgraphs"]}
    assert set(subs) == {"One", "Icon", "Two"} and len(wf["nodes"]) == 10
    assert [x["name"] for x in subs["Icon"]["inputs"]] == ["size"] and [x["name"] for x in subs["One"]["outputs"]] == ["all", "out"]
    ids = [n["id"] for g in (wf, *subs.values()) for n in g["nodes"]]
    assert len(set(ids)) == len(ids) and next(n["id"] for n in wf["nodes"] if n["type"] == "SaveVideo") == 7
    assert [_layout_problems(g) for g in (wf, *subs.values())] == [[]] * 4
    moved, num = {**src, "new": _part("One", "C2V_TextLayer", text="new")}, a2w.canvas_numbers(src)
    assert a2w.canvas_numbers(moved, num).items() >= num.items()
    again = a2w.convert(moved, object_info, "film", a2w.canvas_numbers(moved, num))
    assert {d["id"] for d in again["definitions"]["subgraphs"]} == {d["id"] for d in subs.values()}
    assert {d["id"] for d in a2w.convert(src, object_info, "other")["definitions"]["subgraphs"]}.isdisjoint(d["id"] for d in subs.values())


def test_a_params_node_is_as_high_as_its_form():
    params = {"title": {"type": "string", "default": "Hello"}, "accent": {"type": "color", "default": "#5fd4ff"},
              "size": {"type": "number", "default": 0.14}, "on": {"type": "bool", "default": True}, "rows": {"type": "json", "default": [1, 2]}}
    assert a2w.form_height(json.dumps(params)) == 206 and a2w.form_height("{}") == 150


def test_every_example_is_a_template_with_a_cover():
    apis = {p for p in (ROOT / "examples" / "api").rglob("*.json")}
    assert apis == {p for p, _ in EXAMPLES}
    for kind in ("json", "jpg"):
        assert {p.stem for p in (ROOT / "example_workflows").glob(f"*.{kind}")} == {name for _, name in EXAMPLES}
    for _, name in EXAMPLES:
        with Image.open(ROOT / "example_workflows" / f"{name}.jpg") as im:
            assert 180 <= min(im.size) <= 360 and np.asarray(im.convert("L"), np.float32).std() > 4, name


@pytest.mark.parametrize("path,name", EXAMPLES, ids=[n for _, n in EXAMPLES])
def test_round_trip(path, name, object_info):
    src = json.loads(path.read_text(encoding="utf-8"))
    wf = a2w.convert(src, object_info, name)
    assert w2a.compare_prompts(src, w2a.workflow_to_api(wf, object_info), object_info) == []
    assert w2a.widget_problems(wf, object_info) == []
    assert _layout_problems(wf) == []
    subs = {d["id"]: d for d in (wf.get("definitions") or {}).get("subgraphs") or []}
    assert {n["type"] for n in wf["nodes"]} <= set(object_info) | set(subs)
    for d in subs.values():
        assert {n["type"] for n in d["nodes"]} <= set(object_info) | set(subs)
        ids = {n["id"] for n in d["nodes"]}
        assert not ids & {n["id"] for n in wf["nodes"]}
        assert all(lk["origin_id"] in ids | {-10} and lk["target_id"] in ids | {-20} for lk in d["links"])
    links = {lk[0]: lk for lk in wf["links"]}
    for n in wf["nodes"]:
        for slot, i in enumerate(n["inputs"]):
            if i["link"] is not None:
                assert links[i["link"]][3:5] == [n["id"], slot]
        for slot, o in enumerate(n["outputs"]):
            for lid in o["links"] or []:
                assert links[lid][1:3] == [n["id"], slot]

    stored = json.loads((ROOT / "example_workflows" / f"{name}.json").read_text(encoding="utf-8"))
    assert w2a.compare_prompts(src, w2a.workflow_to_api(stored, object_info), object_info) == []
    assert w2a.widget_problems(stored, object_info) == []
    assert _layout_problems(stored) == []
