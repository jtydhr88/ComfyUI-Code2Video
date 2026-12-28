from __future__ import annotations

import json
import time

import numpy as np
import pytest

from code2video.preview.prompt import _ancestry, _target
from tests.native.api_frames import EXAMPLES
from tests.native.preview_client import comfy, describe, example, jreq, png, req  # noqa: F401
from tests.pass_nodes import PASSES_ON, passed

pytestmark = [pytest.mark.native_only, pytest.mark.api]
NAMES = [p.stem for p in sorted(EXAMPLES.glob("*.json")) if p.stem != "transcribe"]


def json_prompt(prompt: dict) -> dict:
    root, idx = _target(prompt, None)
    keep = {i: prompt[i] for i in _ancestry(prompt, root)}
    keep["9990"] = {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": [root, idx]}}
    return keep


def real_composition(srv, prompt) -> dict:
    h = srv.run(json_prompt(prompt))
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-2000:]
    return json.loads(h["outputs"]["9990"]["text"][0])


def canon(v) -> str:
    return json.dumps(v, sort_keys=True)


@pytest.mark.parametrize("name", NAMES)
def test_describe_matches_composition_to_json(comfy, name):
    from code2video.schema.timing import spans
    prompt = example(name)
    d = describe(comfy, prompt)
    real = real_composition(comfy, prompt)
    assert canon(d["composition"]) == canon(real)
    assert d["valid"] and d["id"] == d["hash"]
    given = next((n["inputs"].get("param_values") for n in prompt.values() if n["class_type"] == "C2V_RenderComposition"), "")
    st, s = jreq(comfy, "POST", "/code2video/preview/session", {"composition": real, "values": json.loads(given or "{}")})
    assert st == 200 and s["id"] == d["id"]
    assert [(x["path"], round(x["start"], 6), round(x["end"], 6)) for x in d["layers"]] == \
        [(x.path, round(x.start, 6), round(x.end, 6)) for x in spans(real)]
    assert d["stale"] == []
    assert all(x["source"] and x["source"]["node"] in prompt for x in d["layers"]), \
        [x["path"] for x in d["layers"] if not x["source"]]


def test_describe_shows_the_values_of_the_render_node(comfy):
    prompt = example("media_mix")
    for node in (None, "20", "21"):
        d = describe(comfy, prompt, node=node)
        assert [(f["value"], f["node"], f["input"]) for f in d["fields"] if f["name"] == "caption"] == [("Mixed media, frame-accurate", "21", "param_values")]
    laid = describe(comfy, prompt, values={"caption": "Other"})
    assert laid["fields"][0]["value"] == "Other" and laid["id"] != d["id"]
    del prompt["21"]["inputs"]["param_values"]
    assert describe(comfy, prompt, values={"caption": "Mixed media, frame-accurate"})["fields"][0]["node"] != "21"
    prompt["21"]["inputs"]["param_values"] = "{caption"
    st, d = jreq(comfy, "POST", "/code2video/describe", {"prompt": prompt})
    assert st == 400 and d["error"] == "bad_values" and "node 21" in d["message"]


@pytest.mark.parametrize("kind", PASSES_ON)
def test_describe_shows_the_values_of_the_render_node_a_composition_reaches(comfy, kind):
    prompt = example("media_mix")
    prompt.update(passed(kind, "20"))
    prompt["21"]["inputs"]["composition"] = [kind, 0]
    seen = [describe(comfy, prompt, node=n) for n in (None, "20", kind, "21")]
    assert [[(f["value"], f["node"]) for f in d["fields"] if f["name"] == "caption"] for d in seen] == [[("Mixed media, frame-accurate", "21")]] * 4
    assert len({d["id"] for d in seen[2:]}) == 1
    prompt["40"] = {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["20", 0], "param_values": '{"caption": "Near"}'}}
    prompt["41"] = {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["20", 0]}}
    assert [describe(comfy, prompt, node=n)["fields"][0]["value"] for n in ("20", kind, "21", "40", "41")] == [
        "Near", "Mixed media, frame-accurate", "Mixed media, frame-accurate", "Near", "Image + video + text"]


def _placed(name: str, form: str, outer: str, given: dict) -> dict:
    prompt = example(name)
    del prompt[outer]["inputs"]["params"]
    decl = json.loads(prompt[form]["inputs"]["params"])
    prompt[form]["inputs"]["params"] = json.dumps({k: decl[k] for k in next(iter(given.values()))})
    filled = {f"{{{{{k}}}}}": d["default"] for k, d in decl.items() if k not in next(iter(given.values()))}
    for n in prompt.values():
        n["inputs"] = {k: filled.get(v, v) if isinstance(v, str) else v for k, v in n["inputs"].items()}
    for node, values in given.items():
        prompt[node]["inputs"]["values"] = json.dumps(values)
    return prompt


def test_describe_lists_the_params_of_nested_compositions(comfy):
    fields = describe(comfy, _placed("precomp_reuse", "4", "20", {"6": {"title": "First", "accent": "#ff6b6b"},
                                                                  "8": {"title": "Second", "accent": "#3a86ff"}}))["fields"]
    assert [(f["node"], f["input"], f["name"], f["value"]) for f in fields] == [
        ("6", "values", "title", "First"), ("6", "values", "accent", "#ff6b6b"), ("8", "values", "title", "Second"),
        ("8", "values", "accent", "#3a86ff")]
    prompt = _placed("bench/b03_lower_third_callout", "2", "31", {"27": {"name": "Mara Lindqvist", "job": "Night market photographer"},
                                                                  "28": {"name": "Jun Okafor-Lee", "job": "Street food historian"}})
    d = describe(comfy, prompt)
    laid = describe(comfy, prompt, values={"name": "Zoe", "28.job": "Cook"})
    assert [f["value"] for f in d["fields"]] == ["Mara Lindqvist", "Night market photographer", "Jun Okafor-Lee", "Street food historian"]
    assert [f["value"] for f in laid["fields"]] == ["Zoe", "Night market photographer", "Jun Okafor-Lee", "Cook"]
    a, b = (png(req(comfy, "GET", x["poster"]["url"] + "&fmt=png")[2]).astype(int) for x in (d, laid))
    ys, xs = np.nonzero(np.abs(a - b).max(-1) > 40)
    assert len(ys) > 200 and ys.min() > 0.6 * a.shape[0] and xs.max() < 0.35 * a.shape[1]


def test_describe_is_fast_when_warm(comfy):
    prompt = example("title_intro")
    describe(comfy, prompt)
    ms = []
    for _ in range(5):
        t = time.perf_counter()
        describe(comfy, prompt)
        ms.append((time.perf_counter() - t) * 1000)
    print(f"title_intro describe warm: {sorted(ms)}")
    assert sorted(ms)[2] < 80


def _layer(d, path):
    return next(x for x in d["layers"] if x["path"] == path)


def test_write_back_moves_the_layer(comfy):
    prompt = example("title_intro")
    d = describe(comfy, prompt)
    sub = _layer(d, "5")
    src = sub["source"]
    assert (src["node"], src["start"]["node"], src["start"]["input"]) == ("15", "15", "start")
    assert src["start"]["value"] == 0.9 and src["start"]["offset"] == 0 and sub["start"] == 0.9
    prompt[src["start"]["node"]]["inputs"][src["start"]["input"]] = 2.0
    prompt[src["duration"]["node"]]["inputs"][src["duration"]["input"]] = 1.0
    d2 = describe(comfy, prompt)
    assert (_layer(d2, "5")["start"], _layer(d2, "5")["end"]) == (2.0, 3.0)
    assert canon(d2["composition"]) == canon(real_composition(comfy, prompt))


def test_write_back_through_a_primitive_and_a_stagger(comfy):
    prompt = example("title_intro")
    prompt["900"] = {"class_type": "PrimitiveFloat", "inputs": {"value": 1.25}}
    prompt["15"]["inputs"]["start"] = ["900", 0]
    d = describe(comfy, prompt)
    s = _layer(d, "5")["source"]["start"]
    assert (s["node"], s["input"], s["value"]) == ("900", "value", 1.25) and _layer(d, "5")["start"] == 1.25
    prompt["900"]["inputs"]["value"] = 0.5
    assert _layer(describe(comfy, prompt), "5")["start"] == 0.5

    prompt = example("anim_stagger")
    d = describe(comfy, prompt)
    moved = [x for x in d["layers"] if x["source"] and x["source"]["derived_by"]]
    assert moved, "a Stagger moves its layers"
    x = moved[-1]
    s = x["source"]["start"]
    assert x["local_start"] == pytest.approx((s["value"] or 0.0) + s["offset"])
    prompt[s["node"]]["inputs"][s["input"]] = (s["value"] or 0.0) + 0.5
    x2 = _layer(describe(comfy, prompt), x["path"])
    assert x2["start"] == pytest.approx(x["start"] + 0.5)


def test_sequence_children_are_placed_by_the_sequence(comfy):
    d = describe(comfy, example("sequence_transitions"))
    seq = next(x for x in d["layers"] if x["kind"] == "sequence")
    kids = [x for x in d["layers"] if x["parent"] == seq["path"]]
    assert kids and all(k["source"]["start"]["editable"] is False for k in kids if k["source"]["start"])


def test_placeholder_then_cached_output(comfy):
    prompt = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "c2v_test_image.png"}},
        "5": {"class_type": "ImageScaleBy", "inputs": {"image": ["1", 0], "upscale_method": "bilinear", "scale_by": 0.9}},
        "2": {"class_type": "TestThird", "inputs": {"image": ["5", 0]}},
        "3": {"class_type": "C2V_ImageLayer", "inputs": {"image": ["2", 0], "width": 0.5, "height": 0.5}},
        "4": {"class_type": "C2V_Composition", "inputs": {"width": 640, "height": 360, "fps": 30, "duration": 1,
                                                           "background": "#000", "layers.layer0": ["3", 0]}}}
    d = describe(comfy, prompt)
    assert "5" in d["executed"], "a core node that needs no model runs"
    assert [s["node"] for s in d["stale"]] == ["2"] and d["layers"][0]["stale"]
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/frame?f=0&scale=1&fmt=png")
    assert st == 200 and png(data).shape == (360, 640, 3)
    real = real_composition(comfy, prompt)
    d2 = describe(comfy, prompt)
    assert d2["stale"] == [] and "2" in d2["cached"] and not d2["layers"][0]["stale"]
    assert canon(d2["composition"]) == canon(real) and d2["id"] != d["id"]


def test_model_node_is_not_run(comfy):
    st, d = jreq(comfy, "POST", "/code2video/describe", {"prompt": example("transcribe")})
    if st == 400:
        assert d["error"] == "unknown_node"
        return
    if st == 200:
        assert "2" in d["cached"]
        return
    assert st == 422 and d["error"] == "needs_run" and "waits for Words of the voice (Transcribe (Whisper)), which has not run yet" in d["message"]
    assert [s["class_type"] for s in d["stale"]] == ["C2V_Transcribe"]


def test_a_node_nobody_filled_yet_is_no_error_and_a_mistake_names_its_node(comfy):
    canvas = {"width": 64, "height": 64, "fps": 30, "background": "#000"}
    captions = {"captions": "", "size": 0.05, "color": "#fff", "highlight": "color", "highlight_color": "#ff0", "position": "bottom"}
    text = {"text": "Hi", "size": 0.1, "color": "dark green"}

    def ask(layer=None, **more):
        wf = {"9": {"class_type": "C2V_Composition", "inputs": {**canvas, **more, **({"layers.layer0": ["1", 0]} if layer else {})}}}
        return jreq(comfy, "POST", "/code2video/describe", {"prompt": {**wf, **({"1": layer} if layer else {})}, "node": "9"})
    st, d = ask()
    assert (st, d["error"], d["message"], d["node"]) == (422, "nothing_yet", "Nothing to show yet: connect a layer to Composition.", "9")
    st, d = ask({"class_type": "C2V_CaptionsLayer", "inputs": captions})
    assert d["error"] == "nothing_yet" and d["message"].startswith("Nothing to show yet. Captions Layer: captions is empty")
    st, d = ask({"class_type": "C2V_TextLayer", "inputs": text, "_meta": {"title": "Headline"}})
    assert st == 200 and not d["valid"] and [(t["level"], t["node"]) for t in d["told"]] == [("error", "1")], d
    assert d["told"][0]["text"].startswith("Headline (Text Layer): 'color' must be a colour")
    st, d = ask({"class_type": "C2V_TextLayer", "inputs": {**text, "color": "#fff"}}, background="blue sky")
    assert st == 200 and [t["node"] for t in d["told"]] == ["9"] and d["told"][0]["text"].startswith("Composition: 'background' must be a colour"), d
    st, d = ask({"class_type": "C2V_ImageLayer", "inputs": {}, "_meta": {"title": "Photo"}})
    told = [t for t in d["told"] if t["node"]]
    assert st == 200 and [(t["level"], t["node"], t["title"]) for t in told] == [("info", "1", "Photo (Image Layer)")]
    assert told[0]["text"].startswith("Photo (Image Layer): has no picture or clip yet")
    assert len(d["told"]) == len(d["checks"])


@pytest.mark.parametrize("prompt,code", [
    ({"1": {"class_type": "C2V_Composition", "inputs": {"layers.layer0": ["2", 0]}}}, "bad_prompt"),
    ({"1": {"class_type": "NoSuchNode", "inputs": {}}}, "unknown_node"),
    ({"1": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["2", 0]}},
      "2": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["1", 0]}}}, "cycle"),
    ({"1": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#123"}},
      "2": {"class_type": "C2V_Composition", "inputs": {"width": -4, "height": 100, "fps": 30, "background": "#000",
                                                         "layers.layer0": ["1", 0]}}}, "invalid_inputs"),
])
def test_describe_errors(comfy, prompt, code):
    node = "1" if code in ("bad_prompt", "unknown_node", "cycle") else None
    st, d = jreq(comfy, "POST", "/code2video/describe", {"prompt": prompt, "node": node})
    assert st in (400, 422) and d["error"] == code, d


def test_describe_a_layer_node(comfy):
    prompt = example("title_intro")
    d = describe(comfy, prompt, node="15", canvas={"width": 640, "height": 360, "fps": 24})
    c = d["composition"]["canvas"]
    assert (c["width"], c["height"], c["fps"]) == (640, 360, 24.0)
    assert [x["kind"] for x in d["layers"]] == ["text"]
