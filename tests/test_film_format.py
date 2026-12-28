from __future__ import annotations

import json

import pytest
from PIL import Image

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaError, plain_ref
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer

_comfy_on_path()

from code2video.nodes import render  # noqa: E402
from code2video.nodes.composition import CompositionParams, JSONToComposition  # noqa: E402
from code2video.preview import film  # noqa: E402
from code2video.preview.fields import Film, alike  # noqa: E402
from tests.pass_nodes import PASSES_ON, passed  # noqa: E402

pytestmark = pytest.mark.neutral


def text(s, start=0.0, duration=None, chain=None, **kw):
    return layer("text", {"text": s, **kw}, start=start, duration=duration, chain=chain)


def enter(duration=0.5, delay=0.0):
    return entry("enter", {"preset": "fade", "duration": duration, "delay": delay})


def test_params_take_a_label():
    decl = {"who": {"type": "string", "default": "Ann", "label": "姓名"}, "size": {"type": "number", "default": 2}}
    assert CompositionParams.execute(json.dumps(decl)).result[0] == decl
    wf = {"1": {"class_type": "C2V_CompositionParams", "inputs": {"params": json.dumps(decl)}},
          "2": {"class_type": "C2V_Composition", "inputs": {"params": ["1", 0]}},
          "3": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["2", 0], "param_values": '{"size": 3}'}}}
    assert Film(wf, None).fields(["2"]) == [
        {"name": "who", "type": "string", "label": "姓名", "value": "Ann", "node": "1", "input": "params"},
        {"name": "size", "type": "number", "label": "size", "value": 3, "node": "3", "input": "param_values"}]
    with pytest.raises(ValueError, match=r"who\.label: label must be text, got 3"):
        CompositionParams.execute(json.dumps({"who": {"type": "string", "label": 3}}))


def test_fields_carry_their_limits_and_the_section_they_belong_to():
    def node(kind, part="", **inputs):
        return {"class_type": kind, "inputs": inputs, "_meta": {"part": part}}

    def section(k):
        decl = json.dumps({"font": {"type": "string", "default": "bold", "options": ["bold", "hand"]},
                           "jump": {"type": "number", "default": 5, "min": 0, "max": 10, "step": 0.5}})
        return {f"p{k}": node("C2V_CompositionParams", f"{k} Part/Form", params=decl),
                f"c{k}": node("C2V_Composition", f"{k} Part", params=[f"p{k}", 0]),
                f"r{k}": node("C2V_RenderComposition", f"{k} Part", composition=[f"c{k}", 0])}
    one = section(1)
    wf = {**one, **section(2), "join": node("ConcatenateVideo", **{"videos.video0": ["r1", 0], "videos.video1": ["r2", 0]})}
    fields = Film(wf, None).fields(["r1", "r2"])
    assert [f.get("part") for f in fields] == ["1 Part", "1 Part", "2 Part", "2 Part"]
    assert fields[0] == {"name": "font", "type": "string", "label": "font", "options": ["bold", "hand"], "value": "bold",
                         "node": "p1", "input": "params", "part": "1 Part"}
    assert {k: fields[1][k] for k in ("min", "max", "step")} == {"min": 0, "max": 10, "step": 0.5}
    assert all("part" not in f for f in Film(one, None).fields(["r1"]))
    shared = {**wf, "p1": node("C2V_CompositionParams", params=one["p1"]["inputs"]["params"])}
    assert all("part" not in f for f in Film(shared, None).fields(["r1"]))
    CompositionParams.execute(one["p1"]["inputs"]["params"])


def test_fields_in_several_parts_are_under_the_names_of_their_parts():
    def node(kind, part="", **inputs):
        return {"class_type": f"C2V_{kind}", "inputs": inputs, "_meta": {"part": part}}

    def built(*parts):
        wf = {"top": node("Composition", **{f"layers.layer{i}": [f"in{i}", 0] for i in range(len(parts))}), "r": node("RenderComposition", composition=["top", 0])}
        for i, part in enumerate(parts):
            wf |= {f"p{i}": node("CompositionParams", part, params=json.dumps({"color": {"type": "color", "default": "#ffffff", "label": "颜色"}})),
                   f"c{i}": node("Composition", part, params=[f"p{i}", 0]), f"in{i}": node("Precomp", part, composition=[f"c{i}", 0])}
        return Film(wf, None).fields(["top"])
    assert [f.get("part") for f in built("文字/表单", "琴弦")] == ["文字", "琴弦"] and alike(built("文字", "琴弦")) == []
    assert [f.get("part") for f in built("", "琴弦")] == [None, "琴弦"]
    for same in (built("", ""), built("文字", "文字")):
        found, = alike(same)
        assert all("part" not in f for f in same) and "2 fields named '颜色' (p0.color, p1.color)" in found.problem and "nodes p0, p1 into parts" in found.fix


def test_fields_of_nested_compositions_and_films_say_where_each_value_is():
    def node(kind, **inputs):
        return {"class_type": f"C2V_{kind}", "inputs": inputs}

    def params(**d):
        return node("CompositionParams", params=json.dumps({k: {"type": "string", "default": v} for k, v in d.items()}))

    def found(film, *comps):
        return [(f["node"], f["input"], f["name"], f["value"]) for f in film.fields(list(comps))]
    wf = {"card": params(title="Card", line="-"), "c": node("Composition", params=["card", 0]),
          "p1": node("Precomp", composition=["c", 0], values='{"title": "{{head}}"}'),
          "p2": node("Precomp", composition=["c", 0], values='{"title": "Two"}'), "g": node("Group", **{"layers.layer0": ["p2", 0]}),
          "top": params(head="Head"), "a": node("Composition", params=["top", 0], **{"layers.layer0": ["p1", 0], "layers.layer1": ["g", 0]}),
          "blur": node("MotionBlur", composition=["a", 0]), "ra": node("RenderComposition", composition=["blur", 0]),
          "b": node("JSONToComposition", json=json.dumps(composition([text("{{end}}")], params={"end": {"type": "string", "default": "E"}}))),
          "rb": node("RenderComposition", composition=["b", 0], param_values='{"end": "Fin"}')}
    before = json.dumps(wf)
    assert found(Film(wf, None), "blur", "b") == [
        ("top", "params", "head", "Head"), ("card", "params", "line", "-"), ("p2", "values", "title", "Two"),
        ("rb", "param_values", "end", "Fin")]
    laid = Film(wf, None).lay({"head": "H2", "p2.title": "2", "card.line": "=", "end": "E2"})
    assert [f[3] for f in found(laid, "blur", "b")] == ["H2", "=", "2", "E2"] and json.dumps(wf) == before
    assert laid.values("blur") == {} and laid.values("b") == {"end": "E2"}
    assert json.loads(laid.wf["p1"]["inputs"]["values"]) == {"title": "{{head}}"}
    assert Film(wf, None).lay({"nobody": 1}).values("blur") == {"nobody": 1}


@pytest.mark.parametrize("kind", PASSES_ON)
def test_a_composition_has_the_values_of_the_render_node_it_reaches(kind):
    def node(kind, **inputs):
        return {"class_type": f"C2V_{kind}", "inputs": inputs}

    def shown(comp, values=None, user=None):
        film = Film(wf, None, comp, user).lay(values)
        return [(f["node"], f["name"], f["value"]) for f in film.fields([comp])], film.values(comp)
    declared = json.dumps({"who": {"type": "string", "default": "Ann"}})
    wf = {"p": node("CompositionParams", params=declared), "c": node("Composition", params=["p", 0]), **passed(kind, "c"),
          "blur": node("MotionBlur", composition=[kind, 0]),
          "r": node("RenderComposition", composition=["blur", 0], param_values='{"who": "Bob"}')}
    for comp in ("c", kind, "blur"):
        assert shown(comp) == ([("r", "who", "Bob")], {"who": "Bob"})
        assert shown(comp, {"who": "Cy"}) == ([("r", "who", "Cy")], {"who": "Cy"})
    wf["r"]["inputs"]["param_values"] = ""
    assert shown("c", {"who": "Cy"}) == shown("blur", {"who": "Cy"}) == ([("p", "who", "Cy")], {})
    wf["r"]["inputs"]["param_values"] = '{"who": "Bob"}'
    wf["near"] = node("RenderComposition", composition=[kind, 0], param_values='{"who": "Eve"}')
    wf["bare"] = node("RenderComposition", composition=[kind, 0])
    assert [shown(c)[1]["who"] for c in ("c", kind, "blur")] == ["Eve", "Eve", "Bob"]
    assert [shown("c", user=u)[1] for u in ("r", "near", "bare")] == [{"who": "Bob"}, {"who": "Eve"}, {}]
    assert [f["value"] for f in Film(wf, None).fields(["r", "near", "bare"])] == ["Bob", "Eve", "Ann"]
    inner = {**wf, "n": node("Precomp", composition=[kind, 0], values='{"who": "Dee"}'),
             "top": node("Composition", **{"layers.layer0": ["n", 0]}), "r": node("RenderComposition", composition=["top", 0])}
    del inner["near"], inner["bare"]
    assert [(f["node"], f["value"]) for f in Film(inner, None, "top").fields(["top"])] == [("n", "Dee")]


@pytest.mark.parametrize("layers, t", [
    ([layer("background", {}), text("a", chain=[enter(0.5, 0.2)]), text("b", start=1.0, chain=[enter()])], 1.5),
    ([layer("group", {}, start=2.0, children=[text("a", start=0.5)], chain=[enter(1.0)])], 3.0),
    ([text("a", duration=1.0), text("b", start=2.0, duration=1.0), text("c", start=2.5, duration=0.5)], 2.5),
    ([text("abcd", chain=[entry("textAnimator", {"duration": 0.4, "stagger": 0.2})])], 1.0),
    ([text("a", duration=0.4, chain=[enter(0.6)])], 0.2),
    ([text("{{line}}", chain=[enter()]), text("b")], 0.0),
    ([layer("background", {}), layer("shape", {}, start=1.0, chain=[enter()])], 1.5),
    ([], 0.0),
])
def test_the_poster_shows_every_text(layers, t):
    comp = composition(layers, duration=5, params={"line": {"type": "string", "default": ""}})
    assert film.settled_time(comp) == pytest.approx(t, abs=1e-6)


def test_the_poster_of_a_film_is_counted_in_film_seconds():
    a, b = composition([text("a")], duration=2), composition([text("b")], duration=3)
    first, second = film.poster([(a, {}), (b, {})]), film.poster([(a, {}), (b, {})], t=3.5)
    assert first["t"] == 0 and second["t"] == 3.5 and second["url"].endswith("/frame?t=1.5")
    assert first["url"].split("/")[4] != second["url"].split("/")[4] and first["url"].startswith("/api/code2video/preview/")


def test_the_payload_a_host_gets():
    comp = composition([text("{{t}}")], width=640, height=360, fps=25, duration=2,
                       params={"t": {"type": "string", "default": "Hi"}})
    found = render.look_findings(comp)
    p = film.payload("intro", "Intro", {"1": {}}, [(comp, {}), (comp, {})], [{"name": "t"}], findings=found,
                     video={"filename": "a.mp4", "subfolder": "", "type": "output"})
    assert list(p) == ["film", "title", "workflow", "fields", "poster", "video", "duration", "width", "height", "fps",
                       "findings"]
    assert (p["duration"], p["width"], p["height"], p["fps"], len(p["fields"])) == (4, 640, 360, 25, 1)
    assert p["findings"] == [{"level": "info", "t": None, "where": "audio", "fix": "",
                              "problem": "no audio; the 2s video is silent"}]
    json.dumps(p)


def test_check_composition_gives_its_text_and_the_same_findings_as_data():
    comp = composition([layer("code", {"code": "x"}, start=1.0),
                        text("a", start=1.0, duration=0.5, size=0.02, chain=[enter(1.0)])], duration=4)
    out = render.CheckComposition.execute(comp)
    lines = out.result[0].splitlines()
    assert lines[1:4] == [
        "warning: layer 2: is on screen 0.50s, shorter than its enter + exit (1.00s). Longer duration or shorter "
        "animations.",
        "info: nothing is on screen in the first frame.",
        "info: layer 1: Code Layer has no params: its colours, words and amounts can only be changed in the script. "
        "Move them into params to keep them editable."]
    found = out.ui["findings"]
    assert [f["t"] for f in found[:4]] == [0.0, 1.0, 1.0, None] and len(found) == len(lines) - 1
    assert found[2] == {"level": "warning", "t": 1.0, "where": "layers[1]", "fix": "longer duration or shorter animations",
                        "problem": "is on screen 0.50s, shorter than its enter + exit (1.00s)"}
    bad = render.CheckComposition.execute(composition([text(3)]))
    assert bad.result[1] is False and bad.ui["findings"][0]["where"] == "layers[0].params.text"


def test_annotated_names_are_media_references(resolver):
    (resolver.roots["input"] / "sub").mkdir()
    Image.new("RGB", (8, 8), "red").save(resolver.roots["input"] / "sub" / "a b.png")
    (resolver.roots["output"] / "c.png").write_bytes(b"x")
    assert plain_ref("sub/a b.png [input]") == "input:sub/a b.png"
    assert plain_ref("input:x [1].png") == "input:x [1].png" and plain_ref("x [final].png") == "x [final].png"
    assert resolver.resolve("sub/a b.png [input]") == resolver.resolve("input:sub/a b.png")
    assert resolver.exists("c.png [output]") and not resolver.exists("c.png [input]")
    with pytest.raises(MediaError, match="outside the input folder"):
        resolver.resolve("../output/c.png [input]")
    comp = composition([layer("image", {"src": "sub/a b.png [input]"}), text("shown [input]")])
    assert validate(comp, media_exists=resolver.exists).ok
    assert not validate(composition([layer("image", {"src": "a.png [other]"})])).ok
    from code2video.render.prepare import prepare
    p = {"photo": {"type": "string", "default": "sub/a b.png [input]"}}
    prep = prepare(composition([layer("image", {"src": {"$param": "photo"}}), text("shown [input]")], params=p),
                   resolver=resolver)
    from code2video.render.native.check import uncovered
    drawn = layer("code", {"code": "function renderAt(t) {}", "assets": ["sub/a b.png [input]"]})
    assert uncovered(composition([drawn])) == []
    a, b = prep.composition["layers"]
    assert a["params"]["src"] == "input:sub/a b.png" and b["params"]["text"] == "shown [input]"


def test_json_to_composition_writes_annotated_names_as_references(resolver, monkeypatch):
    from code2video.nodes import composition as node
    monkeypatch.setattr(node, "resolver", lambda: resolver)
    (resolver.roots["input"] / "m.glb").write_bytes(b"x")
    scene = layer("scene3d", {"objects": [entry("model", {"src": "m.glb [input]"})]})
    out = JSONToComposition.execute(json.dumps(composition([scene]))).result[0]
    assert out["layers"][0]["params"]["objects"][0]["params"]["src"] == "input:m.glb"


def test_an_animated_text_counts_as_text():
    comp = composition([text(keyframes((0, "a"), (1, "b")), chain=[enter(1.0)])], duration=3)
    assert film.settled_time(comp) == 1.0


def fielded(**given):
    def node(kind, **inputs):
        return {"class_type": f"C2V_{kind}", "inputs": inputs}
    return {"p": node("CompositionParams", params=json.dumps({
                "title": {"type": "string", "default": "Hi"}, "size": {"type": "number", "default": 0.1, "min": 0.05, "max": 0.3},
                "side": {"type": "string", "default": "left", "options": ["left", "right"]},
                "tint": {"type": "color", "default": "#ffffff"}})),
            "t": node("TextLayer", text="{{title}} {{extra}}", size=0.1, color="{{tint}}"),
            "c": node("Composition", params=["p", 0], **{"layers.layer0": ["t", 0]}),
            "in": node("Precomp", composition=["c", 0], values='{"title": "{{head}}"}'),
            "top": node("Composition", **{"layers.layer0": ["in", 0]}),
            "r": node("RenderComposition", composition=["c", 0], param_values=json.dumps(given))}


@pytest.mark.parametrize("values, said", [
    ({"nope": 1}, "values 'nope': the film has no such field; its fields: p.title, r.size, p.side, p.tint"),
    ({"titel": "x"}, "(did you mean title"), ({"title": 5}, "must be a string, got 5"), ({"size": 0.9}, "above the maximum 0.3"),
    ({"side": "top"}, "must be one of left, right"), ({"tint": "#12"}, "must be a colour"),
    ({"title": None}, "they set nothing here"), ({"title": "{{size}}"}, "plain value"), ({"p.head": "x"}, "no such field")])
def test_a_value_the_film_cannot_hold_is_refused(values, said):
    with pytest.raises(ValueError) as e:
        Film(fielded(size=0.2), None).change(values)
    assert said in str(e.value)


def test_a_value_is_changed_where_it_lives_and_null_takes_it_away():
    film = Film(fielded(size=0.2), None).change({"title": "Yo", "size": 0.3, "extra": "more"})
    assert json.loads(film.wf["p"]["inputs"]["params"])["title"]["default"] == "Yo"
    assert film.values("c") == {"size": 0.3, "extra": "more"} and film.stray() == []
    assert film.change({"size": None}).values("c") == {"extra": "more"}


def test_null_gives_a_field_the_value_it_had_before_values_were_tried():
    title = lambda film: json.loads(film.wf["p"]["inputs"]["params"])["title"]["default"]
    first = Film(fielded(size=0.2), None).change({"title": "Yo"})
    second = Film(first.wf, None).change({"p.title": "Ho"}, json.loads(json.dumps(first.before)))
    assert title(second) == "Ho" and title(back := Film(second.wf, None).change({"title": None}, second.before)) == "Hi"
    assert back.before == {}
    by_hand = json.loads(json.dumps(second.wf).replace("Ho", "Hand"))
    with pytest.raises(ValueError, match="set nothing here"):
        Film(by_hand, None).change({"title": None}, second.before)
    again = Film(by_hand, None).change({"title": "X"}, second.before)
    assert title(again.change({"title": None}, again.before)) == "Hand"


def test_given_values_the_film_cannot_hold_are_named_with_their_node():
    wf = fielded(nope=1, size=9)
    wf["in"]["inputs"]["values"] = '{"gone": 1}'
    film = Film(wf, None)
    assert [(node, name) for node, name, _ in film.stray()] == [("in", "gone"), ("r", "nope"), ("r", "size")]
    film.change({"nope": None, "size": None, "in.gone": None})
    assert film.stray() == [] and "param_values" not in film.wf["r"]["inputs"] and film.wf["in"]["inputs"]["values"] == "{}"


def test_text_below_the_smallest_human_text_is_named_at_its_final_size():
    from code2video.legible import SMALLEST, small_text
    from code2video.schema import build

    def layer(kind="text", chain=(), children=None, **params):
        return build.layer(kind, {"text": "A film by Ada", **params} if kind == "text" else params, chain=list(chain), children=children)

    def found(*layers, width=1920, height=1080):
        return [f.where for f in small_text(build.composition(list(layers), width=width, height=height, duration=2))]

    def scaled(k):
        return build.entry("transform", {"scale": k})
    keys = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": 0.1}, {"t": 1, "value": 0.6}]}}
    assert found(layer(size=0.14), layer(size=0.006)) == ["layers[1]"]
    assert found(layer(size=SMALLEST), layer(size=0.03, chain=[scaled(0.5)]), layer(size=0.006, chain=[scaled(2)])) == []
    assert found(layer(size=0.012, chain=[scaled(0.5)])) == found(layer(size=0.012, chain=[scaled(keys)])) == ["layers[0]"]
    assert found(layer("group", [scaled(0.4)], [layer(size=0.02)])) == ["layers[0/0]"]
    assert found(layer("group", [build.entry("camera", {"zoom": 3})], [layer(size=0.006)])) == []
    assert found(layer(size=0.03, markup=True, text='A <span size="0.005">note</span>')) == ["layers[0]"]
    assert found(layer("chart", data=[], font_size=0.007), layer("callout", text="x", subtext="y", sub_size=0.005),
                 layer("callout", text="x", sub_size=0.005)) == ["layers[0]", "layers[1]"]
    assert found(layer(size=0.006), width=1080, height=1920) == [] and found(layer(size=0.004), width=1080, height=1920) == ["layers[0]"]
    inner = build.composition([layer(size=0.02)], width=1080, height=1080, duration=2)
    assert found(layer("precomp", composition=inner)) == [] and found(layer("precomp", [scaled(0.3)], composition=inner)) == ["layers[0/0]"]
    comp = build.composition([layer(size=0.14), layer(size=0.006)], width=640, height=360, duration=2)
    text, ok = render.CheckComposition.execute(comp).result
    assert ok and "warning: layer 2: text too small to read: 2.2 px at 640x360, 0.6 % of the height; the smallest text in 59 human " \
                  "pieces is 0.84 %, 3.0 px here. A larger size" in text
