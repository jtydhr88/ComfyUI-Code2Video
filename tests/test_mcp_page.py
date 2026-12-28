from __future__ import annotations

import asyncio
import copy
import json

import pytest

from code2video.agent import api_to_workflow as a2w
from code2video.agent import workflow_to_api as w2a
from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video.mcp import canvas, changes, editing, films, pages  # noqa: E402
from code2video.nodes import all_nodes  # noqa: E402

pytestmark = pytest.mark.neutral
INFO = {i["name"]: i for n in all_nodes() if (i := json.loads(json.dumps(n.GET_NODE_INFO_V1(), default=str)))}


def film(text: str = "Hello") -> dict:
    return {
        "bg": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#102030"}},
        "title": {"class_type": "C2V_TextLayer", "inputs": {"text": text, "color": "#ffffff", "size": 0.1}},
        "comp": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 30, "duration": 2, "background": "#000000",
                                                             "layers.layer0": ["bg", 0], "layers.layer1": ["title", 0]}}}


class Page:
    def __init__(self):
        self.prompt, self.mark, self.title, self.log, self.answers, self.opened = {}, None, "Unsaved Workflow", [], True, []

    def shown(self) -> dict:
        full = {k: {**n, "inputs": {**{name: a2w._default(spec) for part in INFO[n["class_type"]]["input"].values() for name, spec in part.items()
                                       if a2w._is_widget(spec) and name != "editor"}, **n["inputs"]}} for k, n in self.prompt.items()}
        mark = self.mark and {k: self.mark[k] for k in ("film", "copy", "step")}
        return copy.deepcopy({"shown": True, "title": self.title, "mark": mark, "prompt": full, "graph": {"extra": {"code2video": self.mark}}})

    def ask(self, sid, op, wait=0, **m):
        self.log.append(op)
        if not self.answers:
            return None
        if op in ("read", "show"):
            return self.shown() if not m.get("film") or self.mark and self.mark["film"] == m["film"] else {"shown": False}
        if op == "open":
            self.title, self.mark = m["title"].split("/")[-1], m["graph"]["extra"]["code2video"]
            self.prompt = w2a.workflow_to_api(m["graph"], INFO)
            return self.shown()
        assert (self.mark or {}).get("copy") == m["copy"]
        for old, new in m["rename"]:
            for n in self.prompt.values():
                if (n["_meta"]["part"] + "/").startswith(old + "/"):
                    n["_meta"]["part"] = new + n["_meta"]["part"][len(old):]
        for block in m["blocks"]:
            for n in block["nodes"]:
                values = w2a._positional(n, INFO[n["type"]])[0]
                self.prompt[n["properties"]["c2v_id"]] = {"class_type": n["type"], "_meta": {"part": block["part"]},
                                                          "inputs": {name: v for name, _, v in values}}
            for n in block["moved"]:
                self.prompt[n["id"]]["_meta"]["part"] = block["part"]
        for nid, name in m["unlink"]:
            del self.prompt[nid]["inputs"][name]
        self.opened += m["open"]
        for nid, name, v in m["set"]:
            self.prompt[nid]["inputs"][name] = v
        for nid, name, *link in m["links"]:
            self.prompt[nid]["inputs"][name] = link
        for nid in m["remove"]:
            del self.prompt[nid]
        self.mark = m["mark"]
        return self.shown()


@pytest.fixture
def page(tmp_path, monkeypatch):
    import folder_paths
    monkeypatch.setattr(folder_paths, "user_directory", str(tmp_path / "user"))
    monkeypatch.setattr(folder_paths, "output_directory", str(tmp_path / "output"))
    p = Page()
    monkeypatch.setattr(canvas, "object_info", lambda *wfs: INFO)
    monkeypatch.setattr(pages, "live", lambda: ["sid"])
    monkeypatch.setattr(pages, "ask", p.ask)
    monkeypatch.setattr(canvas.server, "public", lambda: "http://here:8188")
    monkeypatch.setattr(canvas.server, "address", lambda: "http://here:8188")
    return p


def opened(page, wf: dict) -> films.Film:
    f = films.save(films.Film("one"), wf, None, title="One")
    canvas.open_tab(canvas.laid_out(f, f.workflow()), "one")
    return f


def edited(f: films.Film, **change) -> films.Film:
    return films.save(f, films.changed(f.workflow(), change.get("remove", []), change.get("add", {}), change.get("set", {}), change.get("parts")), f.rev)


def same(page, f: films.Film) -> bool:
    return not any(changes.diff(page.prompt, films.open_film(f.name).workflow(), INFO).values())


def test_what_the_user_changed_and_what_the_agent_changes_are_both_there(page):
    f = opened(page, film())
    assert canvas.sync(f) == (f, {}) and films.open_film("one").rev == 1
    page.prompt["title"]["inputs"]["text"] = "By hand"
    page.prompt["12"] = {"class_type": "C2V_ShapeLayer", "_meta": {"part": "Dot"}, "inputs": {"shape": "ellipse"}}
    page.prompt["comp"]["inputs"]["layers.layer2"] = ["12", 0]
    f, said = canvas.sync(f)
    assert said == {"changed_on_the_page": {"set": {"title.text": "By hand", "comp.layers.layer2": ["12", 0]}, "added": ["12"],
                                            "inside": {"Dot": ["12"]}}} and f.rev == 2
    assert f.workflow()["12"] == {"class_type": "C2V_ShapeLayer", "_meta": {"part": "Dot"}, "inputs": {"shape": "ellipse", "fill": "#ffffff"}}
    assert f.workflow()["bg"] == {**film()["bg"], "_meta": {"part": ""}}
    f = edited(f, set={"title.size": 0.2, "comp.layers.layer1": ["glow", 0]},
               add={"glow": {"class_type": "C2V_Effect", "inputs": {"layer": ["title", 0], "effect": "glow"}}})
    assert "is one undo step" in canvas.after_edit(f) and page.log.count("apply") == 2
    assert page.prompt["title"]["inputs"]["text"] == "By hand" and page.prompt["title"]["inputs"]["size"] == 0.2 and same(page, f)
    assert page.prompt["comp"]["inputs"]["layers.layer1"] == ["glow", 0] and page.prompt["glow"]["inputs"]["layer"] == ["title", 0]


def test_a_field_changed_by_hand_and_another_by_the_agent_are_both_kept(page):
    def words(**values):
        return json.dumps({k: {"type": "string", "default": v, "label": k.title()} for k, v in values.items()})
    wf = film("{{a}}") | {"words": {"class_type": "C2V_CompositionParams", "inputs": {"params": words(a="one", b="two")}}}
    wf["comp"]["inputs"]["params"] = ["words", 0]
    f = opened(page, wf)
    f = edited(f, set={"words.params": words(a="agent", b="two")})
    page.prompt["words"]["inputs"]["params"] = words(a="one", b="hand")
    f, said = canvas.sync(f)
    assert said["changed_on_the_page"] == {"fields": {"b": "hand"}}
    assert json.loads(f.workflow()["words"]["inputs"]["params"]) == json.loads(words(a="agent", b="hand")) and same(page, f)


def test_an_undo_on_the_page_takes_the_agents_change_back(page):
    f = opened(page, film())
    before = copy.deepcopy(page.prompt)
    f = edited(f, set={"title.text": "Agent"})
    canvas.after_edit(f)
    page.prompt = before
    f, said = canvas.sync(f)
    assert said["changed_on_the_page"] == {"set": {"title.text": "Hello"}} and f.workflow()["title"]["inputs"]["text"] == "Hello"


def test_a_page_that_cannot_take_the_change_is_told_and_the_film_keeps_it(page):
    f = edited(opened(page, film()), set={"title.text": "Agent"})
    real = page.ask

    def refuse(sid, op, wait=0, **m):
        if op == "apply":
            raise ValueError("another workflow came to the front")
        return real(sid, op, wait, **m)
    pages.ask = refuse
    assert "another workflow came to the front" in canvas.after_edit(f) and "still shows" in canvas.sync(f)[1]["page"]
    pages.ask = real
    assert canvas.sync(f) == (f, {}) and page.prompt["title"]["inputs"]["text"] == "Agent"


def test_a_page_that_fell_behind_keeps_its_own_change_and_gets_the_agents(page):
    f = opened(page, film())
    canvas.after_edit(edited(f, set={"title.size": 0.2}))
    other = Page()
    other.prompt, other.mark = copy.deepcopy(page.prompt), page.mark
    f = films.open_film("one")
    canvas.after_edit(edited(f, set={"title.size": 0.3, "bg.fill": "#ffffff"}))
    page.prompt, page.mark = other.prompt, other.mark
    page.prompt["title"]["inputs"]["text"] = "Second page"
    f, said = canvas.sync(films.open_film("one"))
    assert said["changed_on_the_page"] == {"set": {"title.text": "Second page"}}
    assert page.prompt["title"]["inputs"]["size"] == 0.3 and page.prompt["bg"]["inputs"]["fill"] == "#ffffff" and same(page, f)


def test_layers_close_up_as_they_do_on_the_page(page):
    f = opened(page, {**film(), "dot": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", "fill": "#ff0000"}},
                      "comp": {**film()["comp"], "inputs": {**film()["comp"]["inputs"], "layers.layer2": ["dot", 0]}}})
    f = edited(f, remove=["title"], set={"comp.layers.layer1": None})
    assert f.workflow()["comp"]["inputs"]["layers.layer1"] == ["dot", 0] and "layers.layer2" not in f.workflow()["comp"]["inputs"]
    canvas.after_edit(f)
    assert same(page, f) and canvas.sync(f)[1] == {}


def test_new_parts_and_moved_nodes_are_laid_out_where_they_go():
    def text(part):
        return {"class_type": "C2V_TextLayer", "_meta": {"part": part}, "inputs": {"text": "End", "color": "#ffffff"}}
    wf = {k: films.in_part(n, "") for k, n in film().items()} | {k: films.in_part(film()["bg"], "One") for k in ("dot", "ring")}
    wf["comp"]["inputs"]["layers.layer2"] = ["dot", 0]
    group = {"class_type": "C2V_Group", "_meta": {"part": "End"}, "inputs": {"layers.layer0": ["name", 0], "layers.layer1": ["title", 0]}}
    s = changes.steps({"remove": [], "add": {"name": text("End/Words"), "end": group, "near": text("One")},
                       "set": {"comp.layers.layer1": ["end", 0]}, "parts": {"title": "End/Words", "dot": "Uno"}}, wf, INFO)
    at = {b["part"]: b for b in s["blocks"]}
    assert list(at) == ["", "End", "One", "Uno", "End/Words"] and s["rename"] == []
    assert [p["name"] for b in s["blocks"] if b["part"] == "" for p in b["parts"]] == ["End", "Uno"] and at[""]["near"] == ["comp"] and not at[""]["nodes"]
    assert [p["name"] for p in at["End"]["parts"]] == ["Words"] and [n["properties"]["c2v_id"] for n in at["End"]["nodes"]] == ["end"]
    words = at["End/Words"]
    assert [m["id"] for m in words["moved"]] == ["title"] and [n["properties"]["c2v_id"] for n in words["nodes"]] == ["name"]
    assert {("end", "layers.layer0", "name", 0), ("end", "layers.layer1", "title", 0), ("comp", "layers.layer1", "end", 0)} <= set(s["links"])


def test_an_edit_opens_and_closes_the_nodes_whose_advanced_inputs_it_sets(page):
    text = {k: {"class_type": "C2V_TextLayer", "inputs": {"text": k, "color": "#ffffff", "size": 0.1, **v}} for k, v in (("thin", {}), ("bold", {"weight": 800}), ("wide", {"weight": 700}))}
    comp = {**film()["comp"], "inputs": {**film()["comp"]["inputs"], "layers.layer1": ["thin", 0], "layers.layer2": ["bold", 0], "layers.layer3": ["wide", 0]}}
    f = opened(page, {"bg": film()["bg"], **text, "comp": comp})
    shown = page.shown()["prompt"]
    asked = lambda **d: changes.steps({"remove": [], "add": {}, "set": {}, "parts": {}, **d}, shown, INFO)["open"]
    size = lambda **v: a2w.convert({"1": {"class_type": "C2V_TextLayer", "inputs": {"text": "x", "color": "#fff", **v}}}, INFO)["nodes"][0]["size"][1]
    by = size(weight=800) - size()
    assert by > 500 and asked(set={"thin.weight": 800, "bold.weight": None, "wide.weight": 900, "bg.fill": "#ffffff"}) == [["thin", True, by], ["bold", False, by]]
    assert asked(set={"thin.size": 0.2, "thin.weight": 400}) == [] and asked(set={"thin.weight": 800}, parts={"thin": "Words"}) == [["thin", True, 0]]
    canvas.after_edit(edited(f, set={"thin.letter_spacing": 0.1}))
    assert page.opened == [["thin", True, by]]


def test_a_new_part_has_room_for_the_fields_fed_from_outside():
    wf = {k: films.in_part(n, "") for k, n in film().items()}
    words = {"class_type": "C2V_CompositionToJSON", "_meta": {"part": ""}, "inputs": {"composition": ["comp", 0]}}
    note = {"class_type": "C2V_TextLayer", "_meta": {"part": "Note"}, "inputs": {"text": ["words", 0], "color": "#ffffff"}}
    s = changes.steps({"remove": [], "add": {"note": note}, "set": {}, "parts": {}}, {**wf, "words": words}, INFO)
    assert [(p["name"], p["size"], p["pictures"]) for b in s["blocks"] for p in b["parts"]] == [("Note", [300, 128], 0)]


def test_a_part_that_only_changed_its_name_is_renamed():
    before = {"a": "One", "b": "One/Icon", "c": "Two", "d": ""}
    assert changes.renamed(before, {**before, "a": "Card", "b": "Card/Icon"}) == {"One": "Card"}
    assert changes.renamed(before, {**before, "b": "One/Sign"}) == {"One/Icon": "One/Sign"}
    assert changes.renamed(before, {**before, "a": "Wrap/One", "b": "Wrap/One/Icon"}) == {"One": "Wrap/One"}
    for other in ({"a": "", "b": "Icon"}, {"a": "Two", "b": "Two/Icon"}, {"b": "One"}, {"a": "Card"}):
        assert changes.renamed(before, {**before, **other}).keys() <= {"One/Icon"}, other
    wf = {k: {"class_type": "C2V_TextLayer", "_meta": {"part": p}, "inputs": {}} for k, p in before.items()}
    s = changes.steps({"remove": [], "add": {}, "set": {}, "parts": {"a": "Card", "b": "Card/Icon"}}, wf, INFO)
    assert s["rename"] == [("One", "Card")] and s["blocks"] == [] and s["links"] == []


def test_parts_go_to_the_page_and_come_back(page):
    f = opened(page, film())
    f = edited(f, parts={"title": "Words"}, add={"tag": {"class_type": "C2V_TextLayer", "inputs": {"text": "new", "color": "#ffffff", "size": 0.1}}},
               set={"comp.layers.layer2": ["tag", 0]})
    canvas.after_edit(f)
    assert page.prompt["title"]["_meta"]["part"] == "Words" and page.prompt["tag"]["_meta"]["part"] == "" and same(page, f)
    page.prompt["title"]["_meta"]["part"], page.prompt["title"]["inputs"]["text"] = "Headline", "By hand"
    page.prompt["bg"]["_meta"]["part"] = "Back/Fill"
    f, said = canvas.sync(films.open_film("one"))
    assert said["changed_on_the_page"] == {"set": {"title.text": "By hand"}, "parts": {"bg": "Back/Fill"}, "renamed": {"Words": "Headline"},
                                           "inside": {"Headline": ["title"]}}
    assert f.workflow()["bg"]["_meta"]["part"] == "Back/Fill" and same(page, f)


def test_the_workflow_in_front_becomes_a_film(page):
    page.title, page.prompt = "My intro", {"3": film()["bg"], "5": {**film()["comp"], "inputs": {**film()["comp"]["inputs"], "layers.layer0": ["3", 0]}}}
    del page.prompt["5"]["inputs"]["layers.layer1"]
    f, _ = canvas.adopt(None)
    assert (f.name, f.title, page.mark["film"]) == ("my-intro", "My intro", "my-intro") and f.workflow()["3"]["inputs"] == film()["bg"]["inputs"]
    assert canvas.adopt(None)[0].name == "my-intro" and films.names() == ["my-intro"]
    films.save(films.Film("other"), film(), None)
    with pytest.raises(ValueError, match="the page shows the workflow 'My intro', film my-intro, not film other"):
        canvas.adopt("other")
    page.title, page.mark, page.prompt = "Pictures", None, {"1": film()["title"]}
    f, _ = canvas.adopt(None)
    found = editing.structure(f.workflow())["findings"]
    assert f.name == "pictures" and "it is no film yet" in found[0]["problem"] and "op edit" in found[0]["fix"]
    page.mark, page.prompt = None, {}
    with pytest.raises(ValueError, match="'Pictures' on the page is empty"):
        canvas.adopt(None)


def test_without_a_page_the_tools_say_what_to_ask_the_user(page, monkeypatch):
    f = films.save(films.Film("one"), film(), None)
    page.title = "Another"
    assert "another workflow" in canvas.after_edit(f)
    page.answers = False
    with pytest.raises(ValueError, match="did not answer"):
        canvas.adopt(None)
    monkeypatch.setattr(pages, "live", lambda: [])
    with pytest.raises(ValueError, match="no ComfyUI page is open: ask the user to open http://here:8188"):
        canvas.adopt("one")
    assert "no ComfyUI page is open" in canvas.after_edit(f)


def test_an_edit_against_the_version_before_the_users_change_names_the_change(page):
    opened(page, film())
    page.prompt["title"]["inputs"]["text"] = "By hand"
    with pytest.raises(ValueError, match=r'"title.text": "By hand".*rev=2'):
        asyncio.run(editing.run({"op": "edit", "film": "one", "rev": 1, "set": {"title.size": 0.2}}))


@pytest.mark.parametrize("part", [None, "Words"])
@pytest.mark.parametrize("nid, name, by_hand", [("title", "size", 0.9), ("title", "text", "By hand"), ("bg", "fill", "#ff0000")])
def test_what_the_user_changes_while_an_edit_is_made_stays(page, monkeypatch, part, nid, name, by_hand):
    opened(page, film() | {"title": films.in_part(film()["title"], "Words")})
    real = editing.structure

    def meanwhile(wf):
        page.prompt[nid]["inputs"][name] = by_hand
        return real(wf)
    monkeypatch.setattr(editing, "structure", meanwhile)
    out = asyncio.run(editing.run({"op": "edit", "film": "one", "rev": 1, "set": {"title.size": 0.25, "title.weight": 700}, **({"part": part} if part else {})}))
    want = {"title.size": 0.25, "title.weight": 700, f"{nid}.{name}": by_hand}
    f = films.open_film("one")
    for wf in (page.prompt, f.workflow()):
        assert {k: wf[k.split(".")[0]]["inputs"][k.split(".")[1]] for k in want} == want
    assert f"the user changed film one on the page: {json.dumps({'set': {f'{nid}.{name}': by_hand}})[:-1]}" in out["page"] and "now at rev 3" in out["page"]
    assert canvas.sync(f) == (f, {})


@pytest.mark.parametrize("part", [None, "Words"])
@pytest.mark.parametrize("name, by_hand", [("size", 0.9), ("text", "By hand")])
def test_what_the_user_changed_between_a_get_and_an_edit_stays(page, part, name, by_hand):
    opened(page, film() | {"title": films.in_part(film()["title"], "Words")})
    at = {"film": "one", **({"part": part} if part else {})}
    got = asyncio.run(editing.run({"op": "get", **at}))
    page.prompt["title"]["inputs"][name] = by_hand
    with pytest.raises(ValueError, match=f'"title.{name}": .*send your change again with rev=2'):
        asyncio.run(editing.run({"op": "edit", **at, "rev": got["part"]["rev"] if part else got["rev"], "set": {"title.size": 0.25}}))
    assert page.prompt["title"]["inputs"][name] == films.open_film("one").workflow()["title"]["inputs"][name] == by_hand


def test_an_edit_mends_what_the_user_broke_on_the_page(page):
    wf = film() | {"in": {"class_type": "C2V_Enter", "inputs": {"layer": ["title", 0], "preset": "slideUp", "duration": 0.5}}}
    wf["comp"]["inputs"]["layers.layer1"] = ["in", 0]
    f = opened(page, wf)
    del page.prompt["title"], page.prompt["in"]["inputs"]["layer"]
    f, said = canvas.sync(f)
    assert said["changed_on_the_page"]["removed"] == ["title"]
    out = asyncio.run(editing.run({"op": "edit", "film": "one", "rev": f.rev, "set": {"in.layer": ["bg", 0]}}))
    assert out["page"].startswith("the change is on the page") and page.prompt["in"]["inputs"]["layer"] == ["bg", 0]


def test_a_broken_film_stays_off_the_page_until_it_is_whole(page):
    f = opened(page, film())
    f = edited(f, set={"comp.layers.layer1": ["gone", 0]})
    assert "until the errors are fixed" in canvas.after_edit(f) and page.log.count("apply") == 0
    f = edited(f, set={"comp.layers.layer1": ["title", 0], "title.text": "Whole"})
    canvas.after_edit(f)
    assert page.prompt["title"]["inputs"]["text"] == "Whole" and same(page, f)


def test_a_delivery_brings_the_quality_or_names_what_the_user_changed(page):
    made = {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["comp", 0], "quality": "high", "engine_3d": "blender"}}
    f = opened(page, film() | {"out": {**made, "inputs": {"composition": ["comp", 0]}}})
    now, theirs, shown = canvas.show(f, f.workflow() | {"out": made}, "One")
    assert (now.rev, theirs) == (1, {}) and shown.prompt["out"]["inputs"].items() >= made["inputs"].items() and canvas.sync(f)[1] == {}
    page.prompt["title"]["inputs"]["text"] = "By hand"
    now, theirs, shown = canvas.show(f, f.workflow() | {"out": made}, "One")
    assert (now.rev, theirs, shown) == (2, {"set": {"title.text": "By hand"}}, None)


def test_the_page_used_last_is_asked_first(monkeypatch):
    monkeypatch.setattr(pages, "_focus", {})
    monkeypatch.setattr(pages, "_server", lambda: type("S", (), {"sockets": {"a": 1, "b": 1, "c": 1}}))
    for sid, focused in (("a", True), ("b", True), ("c", False), ("a", True), ("gone", True), ("a", False)):
        pages.announce(sid, focused)
    assert pages.live() == ["a", "b", "c"]
