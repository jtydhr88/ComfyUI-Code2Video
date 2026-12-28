import json
import re
import sys

import pytest

from code2video.schema import EASINGS, registry, resolve_composition, validate
from code2video.schema.build import composition, entry, keyframes, layer
from code2video.schema.effects import catalogue, gl_transitions
from code2video.schema.export import is_fresh
from code2video.schema.keyframes import KeyframeSyntaxError, format_text, parse_text
from code2video.schema.presets import enter_exit_names, presets
from code2video.schema.registry import FAMILIES
from code2video.schema.timing import content_duration, sequence_starts, spans
from code2video.schema.report import _suggest
from code2video.schema.validate import _FIELDS, register_check


def errors(comp, **kw):
    return [i.text() for i in validate(comp, **kw).errors]


def comp_of(*layers, **kw):
    return composition(list(layers), width=320, height=180, duration=2, **kw)


def test_schema_json_is_fresh():
    assert is_fresh(), "run: python -m code2video.schema.export"


def test_registry_kinds():
    reg = registry()
    assert {"text", "image", "video", "shape", "background", "group", "precomp", "sequence"} <= set(
        reg.names("layer"))
    assert set(reg.names("chain")) >= {"transform", "animate", "enter", "exit"}
    assert {"effect", "mask"} <= set(reg.names("chain"))
    assert {"oscillator", "spring", "math"} <= set(reg.names("anim"))
    assert "audio" in reg.names("anim")
    assert {"scene3d", "spectrum"} <= set(reg.names("layer"))
    assert {"model", "primitive", "camera", "lights"} <= set(reg.names("object3d"))
    assert reg.get("chain", "enter").param("preset").options == tuple(enter_exit_names())


def test_hand_written_wrong_fields_are_errors():
    comp = {"v": 1, "kind": "composition", "canvas": {"width": 320, "height": 180, "fps": 30, "duration": 2,
                                                      "bg": "#000"},
            "layers": [{"v": 1, "kind": "txt", "params": {}},
                       {"v": 1, "kind": "text", "params": {"txt": "hi", "font_size": 0.1}, "begin": 0.5,
                        "chain": [{"v": 1, "kind": "transform", "params": {"pos": [0.5, 0.5]}},
                                  {"v": 1, "kind": "enter", "params": {"preset": "fade_in"}}]}]}
    errs = "\n".join(errors(comp))
    assert "canvas.bg: unknown canvas field 'bg'" in errs and "Known: background" in errs
    assert "unknown layer kind 'txt'" in errs and "'text'" in errs
    assert "unknown param 'txt'" in errs and "unknown param 'font_size'" in errs
    assert "unknown field 'begin'" in errs
    assert "unknown param 'pos'" in errs
    assert "'preset' must be one of" in errs and "'fade'" in errs


@pytest.mark.parametrize("bad,needle", [
    (layer("text", {"text": 3}), "'text' must be a string"),
    (layer("text", {"size": -1}), "below the minimum"),
    (layer("text", {"color": "#12"}), "must be a colour"),
    (layer("text", {"color": "notacolour"}), "must be a colour"),
    (layer("shape", {"shape": "hexagon"}), "must be one of"),
    (layer("image", {"src": "photo.png"}), "write 'input:photo.png'"),
    (layer("image", {}), "required param 'src' is missing"),
    (layer("text", {"align": keyframes((0, "left"), (1, "right"))}), "'align' cannot be animated"),
    (layer("text", {"size": keyframes((0, 0.1, "bounce"))}), "unknown easing 'bounce'"),
    (layer("text", {"size": keyframes((1, 0.1), (0, 0.2))}), "must not decrease"),
    (layer("text", {"size": {"$param": "nope"}}), "param 'nope' is used but not declared"),
    (layer("text", {}, chain=[entry("effect", {"name": "glo"})]), "must be one of"),
    (layer("text", {}, chain=[entry("animate", {"property": "wobble", "value": 1})]), "unknown property 'wobble'"),
    (layer("text", {}, chain=[entry("animate", {"property": "params.colour", "value": "#fff"})]),
     "has no param 'colour'"),
    (layer("text", {}, chain=[entry("animate", {"property": "@t.x", "value": 1})]), "no chain entry with id 't'"),
    (layer("text", {}, children=[]), "has no children"),
    (layer("sequence", {}, children=[layer("text", {})]), "a sequence child needs a duration"),
    (layer("precomp", {"composition": comp_of(), "values": {"x": 1}}), "declares no param 'x'"),
    ({"kind": "text", "params": {}}, "missing version field 'v'"),
])
def test_validation_errors(bad, needle):
    errs = "\n".join(errors(comp_of(bad)))
    assert needle in errs, errs


def test_valid_compositions_pass():
    inner = comp_of(layer("text", {"text": "{{title}}"}), params={"title": {"type": "string", "default": "x"}})
    comp = comp_of(
        layer("background", {"fill": {"type": "linear", "angle": 90, "stops": [[0, "#000"], [1, keyframes((0, "#f00"), (1, "#00f"))]]}}),
        layer("text", {"text": "hi", "color": "{{accent}}", "size": {"$param": "size"}},
              chain=[entry("transform", {"x": 0.2, "scale": [keyframes((0, 0), (1, 1)), 1], "blend": "screen"}, id="t"),
                     entry("animate", {"property": "@t.rotation", "value": keyframes((0, 0), (1, 90))}),
                     entry("animate", {"property": "params.letter_spacing", "value": keyframes((0, 0.2), (1, 0))}),
                     entry("enter", {"preset": "typewriter", "duration": 0.5, "easing": [0.4, 0, 0.2, 1]}),
                     entry("exit", {"preset": "pop"})]),
        layer("sequence", {"transitions": [{"preset": "crossfade", "duration": 0.3}]},
              children=[layer("shape", {}, duration=1), layer("shape", {"shape": "star"}, duration=1)]),
        layer("precomp", {"composition": inner, "values": {"title": "{{accent}}"}}, start=0.5),
        params={"accent": {"type": "color", "default": "#7fe9ff"}, "size": {"type": "number", "default": 0.1}})
    rep = validate(comp)
    assert rep.ok, rep.text()


def test_check_reads_the_param_values():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.render import CheckComposition
    decl = {"title": {"type": "string", "default": "Hi"}, "accent": {"type": "color", "default": "#ffd166"},
            "big": {"type": "number", "default": 0.13, "min": 0.01, "max": 0.3},
            "side": {"type": "string", "default": "left", "options": ["left", "right"]}, "build": {"type": "number", "default": 0.3}}
    comp = comp_of(layer("text", {"text": "{{title}} {{side}}", "color": "{{accent}}", "size": {"$param": "big"}}, duration=1,
                         chain=[entry("enter", {"preset": "fade", "duration": {"$param": "build"}})]), params=decl)

    def report(**values):
        text, ok = CheckComposition.execute(comp, json.dumps(values)).result
        return ok, text
    assert report() == report(title="Annual", accent="Tomato", big=0.2, side="right") and report()[0]
    for values, needle in (({"titel": "x"}, "param_values.titel: the composition declares no param 'titel'. Did you mean 'title'"),
                           ({"accent": "notacolour"}, "param_values.accent: 'accent' must be a colour"), ({"accent": 5}, "must be a colour"),
                           ({"title": ["a"]}, "must be a string"), ({"big": 9}, "above the maximum 0.3"), ({"big": "x"}, "must be a number"),
                           ({"side": "up"}, "must be one of left, right")):
        ok, text = report(**values)
        assert not ok and needle in text, (values, text)
    ok, text = report(build=1.5)
    assert ok and "shorter than its enter + exit (1.50s)" in text
    outer = comp_of(layer("precomp", {"composition": comp, "values": {"accent": "notacolour", "big": 0.2}}))
    assert [e.partition(": 'accent'")[0] for e in errors(outer)] == ["error: layers[0].params.values.accent"]


def test_the_choices_of_a_param_are_a_list_and_its_value_is_one_of_them():
    def said(**decl):
        return errors(comp_of(params={"side": {"type": "string", **decl}}))
    assert said(default="left", options=["left", "right"]) == []
    assert "must be one of left, right" in said(default="up", options=["left", "right"])[0]
    for options in ("left, right", [], {"left": 1}):
        assert said(default="left", options=options) == []


def test_every_check_of_a_kind_runs(monkeypatch):
    registry()
    monkeypatch.setattr(sys.modules["code2video.schema.validate"], "_CHECKS", {})
    for family, kind in (("layer", "background"), ("composition", "composition"), ("transition", "params")):
        for n in "12":
            register_check(family, kind, lambda v, obj, path, layer, m=f"{family} check {n}": v.err(path, m))
    seq = layer("sequence", {"transitions": [{"preset": "fade", "duration": 0.2, "params": {}}]},
                children=[layer("background", {}, duration=1), layer("background", {}, duration=1)])
    text = "\n".join(errors(comp_of(seq)))
    for family in ("layer", "composition", "transition"):
        assert f"{family} check 1" in text and f"{family} check 2" in text, text


def test_warnings():
    rep = validate(comp_of(layer("text", {}, start=5), layer("shape", {}, chain=[entry("enter", {"preset": "typewriter"})])))
    w = "\n".join(i.text() for i in rep.warnings)
    assert rep.ok and "never seen" in w and "only acts on text" in w


def test_keyframe_text():
    keys = parse_text("0: 0 easeOutCubic\n1.2s: 1 ; 2: [0.2, 0.8] bezier(0.4, 0, 0.2, 1)\n# note\n3: #ff8800\n4: hello")
    assert keys == [{"t": 0.0, "value": 0, "easing": "easeOutCubic"}, {"t": 1.2, "value": 1},
                    {"t": 2.0, "value": [0.2, 0.8], "easing": [0.4, 0.0, 0.2, 1.0]}, {"t": 3.0, "value": "#ff8800"},
                    {"t": 4.0, "value": "hello"}]
    assert parse_text(format_text(keys)) == keys
    words = [{"t": 0.0, "value": w} for w in ("true", "null", "NaN")]
    assert parse_text(format_text(words)) == words
    assert parse_text("[[0, 1, \"linear\"], [1, 2]]") == [{"t": 0.0, "value": 1, "easing": "linear"},
                                                          {"t": 1.0, "value": 2}]
    assert parse_text("0: 0\n1: 1", "easeInQuad")[0]["easing"] == "easeInQuad"
    for bad in ("0 0", "x: 1", "1: 0\n0: 1", "0: 1 bezier(1, 2)", ""):
        with pytest.raises(KeyframeSyntaxError):
            parse_text(bad)


def test_timing():
    seq = layer("sequence", {"transitions": [{"preset": "crossfade", "duration": 0.5}, {"preset": "cut", "duration": 9}]},
                children=[layer("text", {}, duration=2), layer("text", {}, duration=3), layer("text", {}, duration=1)])
    assert sequence_starts(seq) == [0.0, 1.5, 4.5]
    grp = layer("group", {}, start=1, children=[layer("text", {}, start=0.5, duration=2), seq])
    assert content_duration([grp]) == 1 + 5.5
    comp = composition([grp, layer("precomp", {"composition": comp_of(layer("text", {}))}, start=3)], duration=10)
    sp = {s.path: (s.start, s.end) for s in spans(comp)}
    assert sp["0"] == (1.0, 6.5) and sp["0/1/1"] == (2.5, 5.5) and sp["1"] == (3.0, 5.0) and sp["1/0"] == (3.0, 5.0)


def test_param_resolution():
    inner = comp_of(layer("text", {"text": "Hi {{name}}!", "size": {"$param": "s"}}),
                    params={"name": {"type": "string", "default": "x"}, "s": {"type": "number", "default": 0.1}})
    comp = comp_of(layer("precomp", {"composition": inner, "values": {"name": "{{who}}"}}),
                   params={"who": {"type": "string", "default": "Ann"}})
    out, missing = resolve_composition(comp, {"who": "Bob"})
    text = out["layers"][0]["params"]["composition"]["layers"][0]["params"]
    assert text == {"text": "Hi Bob!", "size": 0.1} and not missing


def test_easing_and_preset_tables():
    assert "easeOutBack" in EASINGS and "hold" in EASINGS
    pr = presets()
    for name, p in pr["enter_exit"].items():
        assert p.get("hidden") or (p.get("enter") and p.get("exit")), name
    for name, t in pr["transitions"].items():
        for k in ("in", "out"):
            assert t.get(k) is None or t[k] in pr["enter_exit"], (name, k)


def test_child_starting_after_its_parent_ends_is_flagged():
    sq = lambda **kw: layer("shape", {"shape": "rect"}, **kw)  # noqa: E731
    g = layer("group", {}, start=1.0, duration=1.0, children=[sq(start=0.5), sq(start=1.5)])
    w = [i.text() for i in validate(comp_of(g)).warnings]
    assert any("children[1]" in x and "after its parent ends" in x for x in w), w
    assert not any("children[0]" in x for x in w), w


def test_animate_takes_transform_axis_names():
    sq = layer("shape", {"shape": "rect"}, chain=[entry("animate", {"property": p, "value": 0.5})
                                                 for p in ("scale_x", "scale_y", "anchor_x", "transform.anchor_y")])
    assert errors(comp_of(sq)) == []
    bad = layer("shape", {"shape": "rect"}, chain=[entry("animate", {"property": "scaleZ", "value": 1})])
    assert any("scale_x" in e for e in errors(comp_of(bad)))


def test_z_moves_3d_objects_only():
    chain = [entry("transform", {"z": 0.2}), entry("animate", {"property": "z", "value": 0.2})]
    flat = validate(comp_of(layer("shape", {}, chain=chain))).text()
    assert "z moves 3D objects only" in flat and "unknown property 'z'" in flat
    box = {**entry("primitive", {"shape": "box"}), "chain": chain}
    assert validate(comp_of(layer("scene3d", {"objects": [box]}))).ok


def test_particle_colours_can_be_params():
    def found(*colours):
        return errors(comp_of(layer("particles", {"colors": list(colours)}), params={"accent": {"type": "color", "default": "#ff0000"}}))
    assert found("{{accent}}", "#00ff00") == [] and "colors must be" in str(found("{{accent}}", 3))


def camel(name):
    return re.sub(r"_([a-z0-9])", lambda m: m[1].upper(), name)


def test_every_name_is_snake_case_and_its_camel_case_spelling_gets_it_back():
    tables = [[p.name for p in k.params] for f in FAMILIES for k in registry().kinds(f)]
    tables += [list(e["params"]) for e in catalogue()["effects"].values()]
    tables += [list(t.get("params") or {}) for t in gl_transitions().values()] + [list(t) for t in _FIELDS.values()]
    for names in tables:
        for n in names:
            assert re.fullmatch(r"[a-z][a-z0-9]*(_[a-z0-9]+)*", n), n
            if camel(n) != n:
                assert repr(n) in _suggest(camel(n), names), n


def scene(*objects):
    return layer("scene3d", {"objects": list(objects)})


def animated(target, prop):
    return {**target, "chain": [*(target.get("chain") or []), entry("animate", {"property": prop, "value": 1})]}


TEXT = layer("text", {"text": "a"})


@pytest.mark.parametrize("name,build", [
    ("stroke_width", lambda k: layer("shape", {k: 0.1})),
    ("letter_spacing", lambda k: animated(TEXT, f"params.{k}")),
    ("scale_x", lambda k: animated(TEXT, k)),
    ("rotation_x", lambda k: {**TEXT, "chain": [entry("textAnimator", {"properties": {k: 1}})]}),
    ("rotation_y", lambda k: animated({**TEXT, "chain": [entry("textAnimator", {}, id="t")]}, f"@t.properties.{k}")),
    ("blend_mode", lambda k: layer("shape", {}, chain=[entry("effect", {"name": "glow", k: "add"})])),
    ("blend_mode", lambda k: animated(layer("shape", {}, chain=[entry("effect", {"name": "glow"}, id="g")]), f"@g.{k}")),
    ("inner_radius", lambda k: layer("shape", {}, chain=[entry("repeater", {"vary": [{"property": f"params.{k}", "from": 0, "to": 1}]})])),
    ("new_page", lambda k: layer("captions", {"words": [{"text": "a", "start": 0, "end": 1, k: True}]})),
    ("inner_cone_angle", lambda k: scene(entry("lights", {"lights": [{"type": "spot", k: 10}]}))),
    ("outer_cone_angle", lambda k: scene(animated(entry("lights", {"lights": [{"type": "spot"}]}), f"params.lights.0.{k}"))),
    ("ground_color", lambda k: scene(entry("lights", {"environment": {k: "#fff"}}))),
    ("ortho_height", lambda k: scene(entry("camera", {"keys": [{"t": 0, k: 2}]}))),
    ("shade_color", lambda k: scene(entry("model", {"src": "input:a.glb", "parts": [{"name": "Hair", k: "#fff"}]}))),
    ("texture_repeat", lambda k: scene(animated(entry("primitive"), f"params.{k}"))),
    ("from_step", lambda k: layer("sequence", {"transitions": [{"preset": "colorPhase", "duration": 0.5, "params": {k: [0, 0, 0, 0]}}]},
                                  children=[layer("shape", {}, duration=1), layer("shape", {}, duration=1)])),
])
def test_a_camel_case_key_is_refused_with_its_name(name, build):
    errs = [e for e in errors(comp_of(build(camel(name)))) if camel(name) in e]
    assert errs and all(name in e for e in errs), errors(comp_of(build(camel(name))))


def test_a_camel_case_canvas_key_is_refused_with_its_name():
    comp = comp_of(layer("shape", {}))
    comp["canvas"][camel("motion_blur")] = {"samples": 4}
    assert any(repr(camel("motion_blur")) in e and "'motion_blur'" in e for e in errors(comp))
