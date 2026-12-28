import json
import re

import pytest

from code2video import plain
from code2video.agent import api_to_workflow as a2w
from code2video.agent.build import Workflow
from code2video.catalogue import _comfy_on_path
from code2video.findings import Finding
from code2video.schema import NothingYet, registry, units
from code2video.schema.build import composition, entry, layer
from code2video.schema.presets import presets
from tests.prompts import composition as drawn_by

_comfy_on_path()

from code2video.nodes import all_nodes  # noqa: E402

pytestmark = pytest.mark.neutral
NODES = {n.define_schema().node_id: n for n in all_nodes()}
INFO = {k: json.loads(json.dumps(n.GET_NODE_INFO_V1(), default=str)) for k, n in NODES.items()}
INPUTS = [(k, name, spec[0], spec[1] if len(spec) > 1 else {}) for k, i in INFO.items() for part in ("required", "optional")
          for name, spec in i["input"].get(part, {}).items()]
TEXT = layer("text", {"text": "Hi"}, duration=2.0)
CODE_WORDS = re.compile(r"presets\.json|effects\.json|docs/|skills/|Chromium|\bcrf\b|x264|media reference|ANIM_VALUE|OBJECT3D|FILE_3D|LOAD3D|"
                        r"\bruntime\b|in Python|spectral-flux|closed.form|native backend|\ba LAYER\b|\ba COMPOSITION\b")


def run(node, **kw):
    return NODES[node].execute(**kw).result[0]


def particles(**kw):
    return run("C2V_ParticlesLayer", **{"preset": "snow", "seed": 5, **kw})["params"]


def test_every_seed_stays_as_typed():
    seeds = [(k, o) for k, name, _, o in INPUTS if name == "seed"]
    assert len(seeds) >= 9 and [k for k, o in seeds if o.get("control_after_generate") != "fixed"] == []
    assert {(o["min"], o["max"]) for _, o in seeds} == {(0, 2 ** 31 - 1), (1 - 2 ** 31, 2 ** 31 - 1)}


@pytest.mark.parametrize("node, more", [("C2V_ShapeLayer", {"shape": "rect", "fill": "#fff"}),
                                        ("C2V_MathLayer", {"latex": "x", "font_size": 0.1, "fill": "#fff"})])
def test_a_seed_that_draws_nothing_does_not_change_the_film(node, more):
    assert run(node, **more, seed=7) == run(node, **more, seed=8)
    assert run(node, **more, seed=7, fill_style="hatch") != run(node, **more, seed=8, fill_style="hatch")


def test_what_the_particles_node_shows_is_what_is_drawn():
    names = ("emitter", "x", "y", "rate", "direction", "size", "blend", "sprite")
    shown = {i.id: i.default for i in NODES["C2V_ParticlesLayer"].define_schema().inputs if i.id in names}
    made = particles(**shown)
    assert {k: made[k] for k in shown} == shown and len(shown) == len(names)
    assert particles(rate=60.0) == {"preset": "snow", "seed": 5, "rate": 60.0} and particles() == {"preset": "snow", "seed": 5}


@pytest.mark.parametrize("preset", [k for k in presets()["particles"] if k != "none"])
def test_a_workflow_saved_with_a_preset_beside_untouched_fields_draws_the_preset(preset):
    untouched = {name: o["default"] for k, name, _, o in INPUTS if k == "C2V_ParticlesLayer" and "default" in o and name not in ("preset", "seed")}
    assert particles(preset=preset, **untouched) == {"preset": preset, "seed": 5}
    assert particles(preset=preset, **{**untouched, "size": 0.05, "x": 0.2}) == {"preset": preset, "seed": 5, "size": 0.05, "x": 0.2}
    filled = a2w.as_the_page_sends({"1": {"class_type": "C2V_ParticlesLayer", "inputs": {"preset": preset, "seed": 5}}}, INFO)["1"]["inputs"]
    assert particles(**{**filled, "rate": 60.0, "x": 0.5, "direction": -90.0})["rate"] == 60.0


def test_a_connected_picture_is_the_emitter_and_the_sprite():
    import torch
    p = particles(emitter="point", sprite="dot", emitter_image=torch.ones(1, 4, 4, 3), sprite_image=torch.ones(1, 4, 4, 3))
    assert (p["emitter"], p["sprite"]) == ("image", "image") and p["emitter_image"] and p["sprite_image"]
    for missing in ("emitter", "sprite"):
        with pytest.raises(NothingYet, match=f"{missing} image needs a picture"):
            particles(**{missing: "image"})


def test_a_film_laid_on_the_canvas_shows_the_values_of_the_preset():
    wf = {"1": {"class_type": "C2V_ParticlesLayer", "inputs": {"preset": "confettiBurst", "seed": 3, "size": 0.05}}}
    of = presets()["particles"]["confettiBurst"]["params"]
    sent = a2w.as_the_page_sends(wf, INFO)["1"]["inputs"]
    assert (sent["rate"], sent["speed"], sent["size"]) == (0, of["speed"], 0.05)
    drawn = run("C2V_ParticlesLayer", **sent)["params"]
    assert {k: drawn[k] for k in of if k != "size"} == {k: v for k, v in of.items() if k != "size"}
    slots = [s["name"] for s in a2w._slots(INFO["C2V_ParticlesLayer"], {}) if s["widget"]]
    saved = a2w.convert(wf, INFO)["nodes"][0]["widgets_values"]
    assert saved[slots.index("rate") + 1] == 0 and saved[slots.index("seed") + 1] == "fixed"


def test_steps_fit_the_unit():
    of = {(k, name): o for k, name, t, o in INPUTS if t == "FLOAT"}
    steps = {("C2V_Transform", "rotation"): 1, ("C2V_TextLayer", "duration"): 0.05, ("C2V_Transform", "x"): 0.01,
             ("C2V_TextLayer", "stroke_width"): 0.001, ("C2V_Composition", "fps"): 1}
    assert {k: of[k]["step"] for k in steps} == steps
    assert [k for k, o in of.items() if "round" in o] == []
    assert units.step("s", 0.02) == 0.005 and units.step("line", 0.0012) == 0.001


def test_a_size_or_place_has_no_largest_value():
    lengths = [(k, name, o) for k, name, t, o in INPUTS if t == "FLOAT" and "×" in (o.get("display_name") or "")]
    assert len(lengths) > 100 and [(k, name) for k, name, o in lengths if o["max"] < 1e15 or o["min"] not in (0, 0.001, -1, -1e15)] == []


@pytest.mark.parametrize("node, more, name, value", [
    ("ShapeLayer", {"shape": "rect"}, "width", 18.936979), ("Transform", {}, "x", -10.416667), ("Transform", {}, "y", 250.0),
    ("TextLayer", {"text": "Hi"}, "size", 90), ("TextLayer", {"text": "Hi"}, "shadow_x", -3.5), ("ShapeLayer", {"shape": "rect"}, "stroke_width", 2.5),
    ("ShapeLayer", {"shape": "rect", "fill_style": "hatch"}, "seed", -7), ("Group", {"layout": "row"}, "gap", 1.5)])
def test_a_value_the_renderer_can_use_is_taken_as_it_is(node, more, name, value):
    wf = Workflow(640, 360)
    links = {"target": wf.ShapeLayer(shape="rect")} if node == "Transform" else {"layers": [wf.ShapeLayer(shape="rect")]} if node == "Group" else {}
    wf.composition([getattr(wf, node)(**links, **more, **{name: value})], duration=2)
    drawn = drawn_by(wf.prompt())["layers"][0]
    assert (drawn["chain"][-1] if node == "Transform" else drawn)["params"][name] == value


def test_a_text_of_ninety_canvas_heights_is_kept_and_told(capsys, tmp_path, monkeypatch):
    import folder_paths
    monkeypatch.setattr(folder_paths, "output_directory", str(tmp_path))
    pytest.importorskip("skia")
    wf = Workflow(640, 360)
    wf.composition([wf.TextLayer(text="Harvest", size=90)], duration=2)
    film = drawn_by(wf.prompt())
    assert film["layers"][0]["params"]["size"] == 90
    (told,) = findings(*film["layers"])
    assert told[:2] == ("warning", "layers[0]") and "108 times as high as the canvas" in told[2]
    video = NODES["C2V_RenderComposition"].execute(film, filename_prefix="ninety", quality="draft")
    assert [f["level"] for f in video.ui["told"]] == ["warning"] and "108 times as high as the canvas" in capsys.readouterr().out


@pytest.mark.parametrize("options", ["A, B", [], {"A": 1}])
def test_choices_that_are_no_list_leave_the_film_as_it_is_and_are_told(capsys, tmp_path, monkeypatch, options):
    import folder_paths
    monkeypatch.setattr(folder_paths, "output_directory", str(tmp_path))
    pytest.importorskip("skia")
    form = run("C2V_CompositionParams", params=json.dumps({"side": {"type": "string", "default": "A", "options": options}}))
    film = composition([layer("text", {"text": "{{side}}"}, duration=1.0)], width=64, height=36, fps=10, duration=0.5, params=form)
    around = composition([layer("precomp", {"composition": film})], width=64, height=36, fps=10, duration=0.5)
    for whole, where in ((film, "params.side.options"), (around, "layer 1")):
        video = NODES["C2V_RenderComposition"].execute(whole, filename_prefix="side", quality="draft", determinism_check=False)
        assert [f["level"] for f in video.ui["told"]] == ["warning"], video.ui["told"]
        printed = capsys.readouterr().out
        assert where in printed and "options is no list of values to choose from" in printed
        text, ok = NODES["C2V_CheckComposition"].execute(whole).result
        assert ok and "options is no list" in text


def test_the_blur_of_a_reflection_counts_only_where_there_is_one():
    limits = next(o for k, name, _, o in INPUTS if (k, name) == ("C2V_3DScene", "reflection_blur"))
    box = run("C2V_3DPrimitive", shape="box", width=1.0, height=1.0, depth=1.0, color="#fff")
    assert limits["max"] >= 40 and run("C2V_3DScene", objects={"object0": box}, reflection_blur=40.0) == run("C2V_3DScene", objects={"object0": box})
    with pytest.raises(ValueError, match="reflection_blur.*above the maximum 0.5"):
        run("C2V_3DScene", objects={"object0": box}, reflection=0.3, reflection_blur=40.0)


def test_a_film_only_chrome_draws_passes_the_look_for_layers_out_of_sight():
    film = composition([layer("text", {"text": "\u2067Harvest\u2069"}, duration=1.0)], width=64, height=36, fps=10, duration=0.5)
    text, ok = NODES["C2V_CheckComposition"].execute(film).result
    assert ok and "it renders in Chrome" in text


def test_the_unit_is_in_the_name_on_the_node():
    names = {(k, name): o.get("display_name") for k, name, _, o in INPUTS}
    assert names["C2V_TextLayer", "size"] == "size (× height)" and names["C2V_Transform", "x"] == "x (× canvas)"
    assert names["C2V_Transform", "rotation"] == "rotation (°)" and names["C2V_TextLayer", "duration"] == "duration (s)"
    kinds = [k for f in ("layer", "chain", "anim", "object3d", "audio") for k in registry().kinds(f)]
    assert {p.unit for k in kinds for p in k.params} <= set(units.UNITS)


def test_tooltips_speak_of_the_picture():
    assert [(k, name) for k, name, _, o in INPUTS if not o.get("tooltip")] == []
    said = [(k, name, m[0]) for k, name, _, o in INPUTS if (m := CODE_WORDS.search(o.get("tooltip") or ""))]
    assert said + [(k, m[0]) for k, i in INFO.items() if (m := CODE_WORDS.search(i["description"]))] == []


def test_what_goes_in_and_what_comes_out_have_names_of_their_own():
    for k in ("C2V_Transform", "C2V_Animate", "C2V_Transform3D"):
        assert INFO[k]["input"]["required"]["target"][1]["display_name"] != INFO[k]["output_name"][0]


def test_a_mistake_stops_the_node_that_holds_it():
    for kw, words in (({"color": "dark green"}, "'color' must be a colour.*got 'dark green'.*Did you mean 'darkgreen'"),
                      ({"color": "#fff", "stroke_color": "blurple9"}, "'stroke_color' must be a colour")):
        with pytest.raises(ValueError, match=words) as e:
            run("C2V_TextLayer", text="Hi", size=0.1, **kw)
        assert "params." not in str(e.value) and "layers[" not in str(e.value)
    with pytest.raises(ValueError, match="property: unknown property 'Scale'.*Did you mean 'scale'") as e:
        run("C2V_Animate", target=TEXT, property="Scale", value_json="1")
    assert "chain[" not in str(e.value)
    with pytest.raises(ValueError, match="strength: unknown param 'strength'"):
        run("C2V_Effect", layer=TEXT, effect="vignette", params='{"strength": 0.8}')
    check = NODES["C2V_Composition"].validate_inputs
    assert "'background' must be a colour" in check("blue sky") and check("#123") is check("{{sky}}") is check(None) is True


@pytest.mark.parametrize("node, kw", [
    ("C2V_CaptionsLayer", {"captions": "", "size": 0.05, "color": "#fff", "highlight": "color", "highlight_color": "#ff0", "position": "bottom"}),
    ("C2V_LottieLayer", {}), ("C2V_AudioTrack", {}), ("C2V_3DModel", {}), ("C2V_MotionPath", {"layer": TEXT}),
    ("C2V_Animate", {"target": TEXT, "property": "x"}), ("C2V_SpectrumLayer", {"mode": "spectrum", "style": "bars"})])
def test_a_node_nobody_filled_yet_is_no_mistake(node, kw):
    with pytest.raises(NothingYet):
        run(node, **kw)


def findings(*layers):
    from code2video.placed import sight
    return [(f.level, f.where, f.problem) for f in sight(composition(list(layers), width=640, height=360, duration=2))]


def moved(**params):
    return [entry("transform", params)]


def test_layers_still_empty_are_named():
    found = findings(run("C2V_ImageLayer"), run("C2V_VideoLayer"), layer("text", {"text": " "}), layer("shape", {"shape": "path"}),
                     layer("shape", {"fill": "", "stroke_width": 0}), layer("text", {"text": "Hi"}))
    assert [f[:2] for f in found] == [("info", f"layers[{i}]") for i in range(5)] and all("draws nothing" in f[2] for f in found)


def test_a_style_without_its_amount_is_named():
    drawn = entry("animate", {"property": "params.stroke_width", "value": 0.1})
    found = findings(layer("shape", {"stroke_style": "pencil"}), layer("text", {"text": "A", "shadow_color": "#000"}),
                     layer("text", {"text": "A", "stroke_color": "#f00", "stroke_width": 0.004}),
                     layer("shape", {"stroke_style": "chalk", "fill_style": "hatch"}), layer("shape", {"stroke_style": "pencil"}, chain=[drawn]))
    assert [w for _, w, _ in found] == ["layers[0]", "layers[1]"] and "stroke_style is pencil but stroke_width is 0" in found[0][2]


def test_layers_nobody_can_see_are_measured():
    pytest.importorskip("skia")
    keys = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": -0.5}, {"t": 2, "value": 1.5}]}}
    credits = layer("text", {"text": "\n".join("A Name" for _ in range(300)), "size": 0.05})
    group = layer("group", children=[layer("shape", {}, chain=moved(x=2.0))], chain=moved(x=-1.0))
    assert findings(layer("shape", {}, chain=moved(x=keys)), credits, layer("shape", {"width": 30, "height": 0.2}),
                    layer("shape", {}, chain=moved(x=1.0)), group) == []
    big, away, inside = findings(layer("text", {"text": "Harvest", "size": 90}), layer("image", {"src": "input:a.png"}, chain=moved(x=2.4)),
                                 layer("group", children=[layer("shape", {})], chain=moved(y=-0.8)))
    assert big[1] == "layers[0]" and re.search(r"is \d+ times as wide and 108 times as high as the canvas", big[2])
    assert away[1:] == ("layers[1]", "is outside the picture all the time it is on: at 1.00 s it reaches from 1.90 to 2.90 across and from "
                        "0.00 to 1.00 down, and the picture is 0 to 1") and inside[1] == "layers[2/0]"


def test_the_report_names_the_node_by_its_title():
    f = [Finding("error", None, "layers[2].params.color", "'color' must be a colour", "")]
    assert plain.report(plain.told(f)) == "1 error.\nerror: layer 3: 'color' must be a colour."
    assert plain.told(f, lambda path: plain.Place("Headline (Text Layer)", "7", "color")) == [
        {"level": "error", "node": "7", "title": "Headline (Text Layer)", "input": "color", "text": "Headline (Text Layer): 'color' must be a colour."}]
    empty = plain.told([Finding("info", 0.0, "layers[0]", "has no picture or clip yet and draws nothing", "")])
    assert plain.report(empty).startswith("No mistakes, but 1 layer still draws nothing.") and plain.report([]) == "OK: no problems found."


@pytest.mark.parametrize("node, more", [("C2V_CounterLayer", {"from": 0, "to": 9, "decimals": 0, "prefix": "", "suffix": ""}), ("C2V_ChartLayer", {"data": "a,b\nx,1", "chart": "bar", "width": 0.8, "height": 0.6, "entrance": "grow"})])
def test_a_typed_easing_is_a_curve_or_a_form(node, more):
    typed = {"easeOutBack": "easeOutBack", "spring(170,12)": "spring(170, 12)", "steps(4, start)": "steps(4, start)",
             "cubic-bezier(0.1, 0, 0.2, 1)": [0.1, 0, 0.2, 1], "bezier(.1,0,.2,1.5)": [0.1, 0, 0.2, 1.5]}
    for text, easing in typed.items():
        made = run(node, **more, easing=text)
        assert made["params"]["easing"] == easing and findings(made) == []
    with pytest.raises(ValueError, match="unknown easing 'wobble'"):
        run(node, **more, easing="wobble")
