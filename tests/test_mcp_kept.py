from __future__ import annotations

import asyncio
import json

import pytest

from code2video.agent import workflow
from code2video.agent.client import film_sections
from code2video.catalogue import _comfy_on_path
from code2video.vendor.agentkit import shared_tools

_comfy_on_path()
from code2video.mcp import canvas, films, media, server, tools  # noqa: E402
from tests.prompts import register_nodes  # noqa: E402

pytestmark = pytest.mark.neutral
FORM = {"who": {"type": "string", "default": "Ada", "label": "Name"}, "tint": {"type": "color", "default": "#ff0000", "label": "Colour"},
        "size": {"type": "number", "default": 3, "min": 1, "max": 9}}


def params(**values) -> dict:
    return {k: {**d, "default": values.get(k, d["default"])} for k, d in FORM.items()}


def piece(**values) -> dict:
    return {"p": {"class_type": "C2V_CompositionParams", "inputs": {"params": json.dumps(params(**values))}},
            "t": {"class_type": "C2V_TextLayer", "inputs": {"text": "{{who}}", "color": "{{tint}}", "size": 0.1}},
            "i": {"class_type": "C2V_ImageLayer", "inputs": {"src": "a.png [input]"}},
            "c": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 1, "background": "#000000",
                                                               "layers.layer0": ["i", 0], "layers.layer1": ["t", 0], "params": ["p", 0]}}}


class Host:
    def __init__(self):
        self.cards: dict[str, dict] = {}

    async def film(self, payload):
        self.cards[payload["film"]] = {(x["node"], x["input"], *x.get("path", [])): x["value"] for x in (*payload["fields"], *payload["media"])}
        return {"placed": payload["film"]}

    async def film_values(self, name):
        card = self.cards.get(name)
        return card and [{"node": k[0], "input": k[1], "value": v, **({"path": list(k[2:])} if k[2:] else {})} for k, v in card.items()]

    def by_hand(self, name, last, value):
        key, = [k for k in self.cards[name] if last in k]
        self.cards[name][key] = value


@pytest.fixture
def app(tmp_path, monkeypatch):
    import folder_paths
    for kind in ("user", "output", "input"):
        monkeypatch.setattr(folder_paths, f"{kind}_directory", str(tmp_path / kind))
        (tmp_path / kind).mkdir()
    from PIL import Image
    for name in ("a.png", "b.png"):
        Image.new("RGB", (8, 8), "#336699").save(tmp_path / "input" / name)
    monkeypatch.setattr(server, "address", lambda: "http://here:8188")
    monkeypatch.setattr(canvas, "object_info", lambda *w: {})
    monkeypatch.setattr(canvas, "convert", lambda prompt, info, name, num, editors: {"nodes": [], "extra": {}})
    register_nodes()
    host = Host()

    def call(name, **a):
        async def go():
            token = shared_tools.enter({"agent": "App", "chat": "c", "film": host.film, "film_values": host.film_values})
            try:
                return await tools.table()[f"c2v_{name}"]["handler"](a)
            finally:
                shared_tools.leave(token)
        return asyncio.run(go())
    host.call = call
    return host


def value(film: str, name: str):
    return json.loads(films.open_film(film).workflow()["p"]["inputs"]["params"])[name]["default"]


def test_what_the_user_sets_on_the_card_is_in_the_film_and_told(app):
    out = app.call("film", op="write", film="one", workflow=piece())
    assert "set_by_the_user" not in out
    app.call("deliver", film="one")
    assert app.call("film", op="canvas", film="one")["rev"] == 1
    app.by_hand("one", "who", "Grace")
    app.by_hand("one", "src", "b.png [input]")
    out = app.call("film", op="canvas", film="one")
    said = out["changed_on_the_card"]["changed"]
    assert said["p.who"] == {"was": "Ada", "now": "Grace"} and said["i.src"]["now"] == "b.png [input]" and "another picture" in said["i.src"]["file"]
    assert out["set_by_the_user"] == {"p.who": "Grace", "i.src": "b.png [input]"} and out["rev"] == 2
    assert next(f["value"] for f in out["fields"] if f["name"] == "who") == "Grace"
    again = app.call("film", op="get", film="one")
    assert "changed_on_the_card" not in again and again["set_by_the_user"]["p.who"] == "Grace" and again["rev"] == 2


def test_an_edit_keeps_what_the_user_set_unless_it_is_about_that_field(app):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("deliver", film="one")
    app.by_hand("one", "who", "Grace")
    out = app.call("film", op="edit", film="one", rev=1, set={"p.params": params(tint="#00ff00")})
    assert (value("one", "who"), value("one", "tint")) == ("Grace", "#00ff00")
    assert out["changed_on_the_card"]["changed"]["p.who"]["now"] == "Grace" and out["stays"] == {"p.who": "Grace"}
    app.call("deliver", film="one")
    out = app.call("film", op="write", film="one", rev=out["rev"], workflow=piece(tint="#0000ff"))
    assert value("one", "who") == "Grace" and value("one", "tint") == "#0000ff" and out["set_by_the_user"] == {"p.who": "Grace"}
    out = app.call("film", op="edit", film="one", rev=out["rev"], values={"who": "Joan"})
    assert value("one", "who") == "Joan" and out["changed_what_the_user_set"] == {"p.who": {"the_user_set": "Grace", "now": "Joan"}}
    assert "set_by_the_user" not in out
    out = app.call("film", op="edit", film="one", rev=out["rev"], title="Two")
    assert value("one", "who") == "Joan", "the card still shows the value it had before, that is no new change"
    app.call("deliver", film="one")
    app.by_hand("one", "who", "Grace")
    out = app.call("film", op="edit", film="one", rev=out["rev"], set={"p.params": params(who="Edith")})
    assert value("one", "who") == "Edith" and out["changed_what_the_user_set"]["p.who"]["now"] == "Edith"


def test_a_value_the_agent_set_stays_when_the_form_is_written_again(app):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("film", op="edit", film="one", rev=1, values={"size": 7})
    app.call("deliver", film="one")
    app.call("film", op="edit", film="one", rev=2, set={"p.params": {**params(), "extra": {"type": "bool", "default": True}}})
    assert value("one", "size") == 7 and value("one", "extra") is True
    app.call("film", op="edit", film="one", rev=3, set={"p.params": params(size=5)})
    assert value("one", "size") == 5


def test_a_film_is_not_handed_over_the_value_the_user_set_during_the_render(app):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("deliver", film="one")
    app.call("film", op="edit", film="one", rev=1, values={"who": "Joan"})
    app.by_hand("one", "who", "Grace")
    with pytest.raises(ValueError, match="changed film one on the card.*Grace.*now at rev 3"):
        app.call("deliver", film="one")
    assert value("one", "who") == "Grace" and "Grace" in app.cards["one"].values()
    assert "changed_on_the_card" not in app.call("deliver", film="one")
    app.by_hand("one", "size", 40)
    assert "above the maximum 9" in app.call("deliver", film="one")["changed_on_the_card"]["not_taken"]["p.size"]


def test_another_film_is_told_what_the_user_set_in_the_first(app):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("deliver", film="one")
    app.by_hand("one", "who", "Grace")
    out = app.call("film", op="write", film="two", workflow=piece())
    assert out["set_by_the_user_in_other_films"] == {"one": {"p.who": "Grace"}} and value("two", "who") == "Ada"
    assert "set_by_the_user_in_other_films" in app.call("film", op="list")


def test_a_value_the_film_cannot_take_is_told(app):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("deliver", film="one")
    app.by_hand("one", "size", 40)
    out = app.call("film", op="get", film="one")
    assert "above the maximum 9" in out["changed_on_the_card"]["not_taken"]["p.size"] and value("one", "size") == 3
    assert "changed_on_the_card" not in app.call("film", op="get", film="one")


def test_a_page_that_does_not_answer_stops_no_film(app, monkeypatch):
    app.call("film", op="write", film="one", workflow=piece())
    app.call("deliver", film="one")

    async def closed(name):
        raise ValueError("no page")
    monkeypatch.setattr(app, "film_values", closed)
    out = app.call("film", op="edit", film="one", rev=1, values={"who": "Joan"})
    assert "no page" in out["card_not_read"] and value("one", "who") == "Joan"
    assert "no page" in app.call("film", op="write", film="two", workflow=piece())["card_not_read"]


def test_an_empty_place_is_media_of_the_film_and_no_error(app):
    wf = piece()
    wf["i"] = {"class_type": "C2V_ImageLayer", "_meta": {"title": "Your logo"}, "inputs": {}}
    out = app.call("film", op="write", film="one", workflow=wf)
    assert not [f for f in out["findings"] if f["level"] == "error"] and any("draws nothing" in f["problem"] for f in out["findings"])
    assert {"node": "i", "input": "src", "kind": "image", "value": "", "label": "Your logo"} in media.used(films.open_film("one").workflow())
    app.call("deliver", film="one")
    app.by_hand("one", "src", "b.png [input]")
    app.call("film", op="get", film="one")
    assert films.open_film("one").workflow()["i"]["inputs"]["src"] == "b.png [input]"


def test_a_default_outside_its_own_choices_is_an_error(app):
    wf = piece()
    wf["p"]["inputs"]["params"] = json.dumps({**params(), "set": {"type": "string", "default": "nigh", "options": ["day", "night"]}})
    found = app.call("film", op="write", film="one", workflow=wf)["findings"]
    assert any(f["level"] == "error" and "must be one of day, night" in f["problem"] for f in found)


def test_sections_are_listed_as_they_are_played():
    wf: dict = {"join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["r1", 0], "videos.video1": ["r3", 0], "videos.video2": ["r2", 0]}}}
    for n in (2, 3, 1):
        wf[f"c{n}"] = {"class_type": "C2V_Composition", "_meta": {"part": f"S{n}"}, "inputs": {"duration": n}}
        wf[f"r{n}"] = {"class_type": "C2V_RenderComposition", "_meta": {"part": f"S{n}"}, "inputs": {"composition": [f"c{n}", 0]}}
    assert [x[2] for x in film_sections(wf)] == ["S1", "S3", "S2"]
    assert [(p["n"], p["name"], p["start"], p["end"]) for p in workflow.sections(wf)] == [(1, "S1", 0, 1), (2, "S3", 1, 4), (3, "S2", 4, 6)]
    wf["join"]["inputs"] |= {f"videos.video{k}": ["r2" if k == 10 else "r3", 0] for k in range(2, 11)}
    assert [x[2] for x in film_sections(wf)] == ["S1", "S3", "S2"]
