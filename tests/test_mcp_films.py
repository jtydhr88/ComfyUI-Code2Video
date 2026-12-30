from __future__ import annotations

import asyncio
import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from code2video.agent import api_to_workflow, workflow
from code2video.catalogue import _comfy_on_path
from code2video.vendor.agentkit import shared_tools

_comfy_on_path()
from code2video.findings import Finding  # noqa: E402
from code2video.mcp import media as media_tool  # noqa: E402
from code2video.preview.fields import Film as FieldFilm  # noqa: E402
from code2video.mcp import canvas, editing, films, handed, rendering, server, telling, tools  # noqa: E402

pytestmark = pytest.mark.neutral
SCHEMA = {"type": "object", "required": ["film"], "properties": {
    "film": {"type": "string"}, "n": {"type": "integer", "minimum": 1}, "each": {"type": "boolean"},
    "op": {"type": "string", "enum": ["a", "b"]}, "times": {"type": "array", "items": {"type": "number"}},
    "workflow": {"type": "object", "additionalProperties": True}}}


def work_film(wf):
    return FieldFilm(wf, lambda link: None)


@pytest.fixture
def home(tmp_path, monkeypatch):
    import folder_paths
    monkeypatch.setattr(folder_paths, "user_directory", str(tmp_path / "user"))
    monkeypatch.setattr(folder_paths, "output_directory", str(tmp_path / "output"))
    monkeypatch.setattr(folder_paths, "input_directory", str(tmp_path / "input"))
    monkeypatch.setattr(server, "address", lambda: "http://here:8188")
    monkeypatch.setattr(canvas, "object_info", lambda *w: {})
    return tmp_path


def test_films_on_disk(home):
    f = films.save(films.Film("one"), {"1": {"class_type": "X", "inputs": {}}}, None, title="One", brief={"copy": ["a"]})
    assert (f.rev, f.title, f.brief()) == (1, "One", {"copy": ["a"]})
    with pytest.raises(ValueError, match="another film name"):
        films.save(films.Film("one"), {}, None)
    films.save(films.Film("one"), {"2": {"class_type": "X", "inputs": {}}}, 1)
    assert films.open_film("one").rev == 2 and films.open_film("one").title == "One" and films.names() == ["one"]
    assert films.slug("One") == "one-2" and films.slug("第一部") == "film"
    for bad in ("..", "a/b", "a\\b", "", "x" * 65, "a.b"):
        with pytest.raises(ValueError):
            films.Film(bad)


def _film(text="Hi") -> dict:
    return {"t": {"class_type": "C2V_TextLayer", "inputs": {"text": text, "size": 0.1, "color": "#ffffff"}},
            "c": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 1, "background": "#000000",
                                                               "layers.layer0": ["t", 0]}}}


def test_a_session_takes_away_only_the_films_it_made(home, monkeypatch):
    now = {"id": "one"}
    monkeypatch.setattr(server, "session", lambda: now["id"])
    monkeypatch.setattr(server, "STARTED", server.time.monotonic())
    for name in ("draft", "given"):
        editing.film({"op": "write", "film": name, "title": "片头 " + name, "workflow": _film()})
        folder = films.deliveries(name)
        folder.mkdir(parents=True)
        for file in ("mine_00001_.mp4", "by hand_00001_.mp4", "x_v1.mp4"):
            (folder / file).write_bytes(b"v")
        (folder / "mine_00001_").mkdir()
        (folder / "mine_00001_" / "mine_00001_000001.png").write_bytes(b"p")
        films.rendered(name, *({"filename": f, "subfolder": f"code2video/{name}", "type": "output"} for f in ("mine_00001_.mp4", "mine_00001_")))
    films.remember("given", delivered="片头 given")
    now["id"] = "two"
    editing.film({"op": "write", "film": "draft", "rev": 1, "workflow": _film("Changed")})
    with pytest.raises(ValueError, match="not made in this session and a session that is still open works on it"):
        editing.film({"op": "delete", "film": "draft"})
    now["id"] = None
    films.save(films.Film("old"), _film(), None)
    assert [f["made_in_this_session"] for f in editing.listed()] == [False] * 3
    with pytest.raises(ValueError, match="no session of an agent made it"):
        editing.film({"op": "delete", "film": "old", "rev": 1})
    now["id"] = "one"
    assert [f["film"] for f in editing.listed() if f["made_in_this_session"]] == ["draft", "given"]
    assert editing.film({"op": "delete", "film": "draft"})["deleted_renders"] == ["mine_00001_.mp4", "mine_00001_"]
    assert "stays" in editing.film({"op": "delete", "film": "given"}) and films.names() == ["old"]
    assert sorted(p.name for p in films.deliveries("draft").iterdir()) == ["by hand_00001_.mp4", "x_v1.mp4"]
    assert len(list(films.deliveries("given").iterdir())) == 4


def test_a_film_goes_when_its_makers_session_is_over_and_nobody_works_on_it(home, monkeypatch):
    now = {"id": "maker", "at": 0.0}
    monkeypatch.setattr(server, "session", lambda: now["id"])
    monkeypatch.setattr(server, "time", SimpleNamespace(monotonic=lambda: now["at"]))
    monkeypatch.setattr(server, "STARTED", 0.0)
    monkeypatch.setattr(server, "_seen", {})
    monkeypatch.setattr(server, "_on", {})

    def call(who, op, film="draft", at=None, **a):
        now.update({"id": who} | ({} if at is None else {"at": at}))
        server.seen(film)
        return editing.film({"op": op, "film": film, **a})
    call("maker", "write", workflow=_film())
    call("maker", "write", "second", workflow=_film())
    with pytest.raises(ValueError, match="still open works on it"):
        call("other", "delete", rev=1)
    call("helper", "get", at=3000.0)
    with pytest.raises(ValueError, match="still open works on it"):
        call("other", "delete", at=4000.0, rev=1)
    assert {f["film"]: f["can_be_deleted"] for f in editing.listed()} == {"draft": False, "second": True}
    with pytest.raises(ValueError, match="delete it with rev=1"):
        call("other", "delete", at=7000.0)
    assert call("other", "delete", rev=1)["deleted"] and films.names() == ["second"]
    call("maker", "get", "second")
    with pytest.raises(ValueError, match="still open works on it"):
        call("other", "delete", "second", rev=1)
    server.ended("maker")
    assert call("other", "delete", "second", rev=1)["deleted"]


def test_every_file_of_a_film_has_its_title(home):
    def prefix(film, node):
        return films.open_film(film).workflow()[node]["inputs"]["filename_prefix"]
    editing.film({"op": "write", "film": "tea", "title": "山野茶事: 片头", "workflow": _film()})
    assert prefix("tea", "render") == "code2video/tea/山野茶事- 片头"
    editing.film({"op": "edit", "film": "tea", "rev": 1, "title": "茶"})
    assert prefix("tea", "render") == "code2video/tea/茶"
    editing.film({"op": "edit", "film": "tea", "rev": 2, "set": {"render.filename_prefix": "mine/x"}})
    editing.film({"op": "edit", "film": "tea", "rev": 3, "title": "Tea"})
    assert prefix("tea", "render") == "mine/x"
    wf = {k: {**n, "_meta": {"part": part}} for part in ("1 A/B", "2 End") for k, n in {
        f"c{part[0]}": _film()["c"] | {"inputs": _film()["c"]["inputs"] | {"layers.layer0": ["t", 0]}},
        f"r{part[0]}": {"class_type": "C2V_RenderComposition", "inputs": {"composition": [f"c{part[0]}", 0]}}}.items()}
    wf |= {"t": _film()["t"], "join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["r1", 0], "videos.video1": ["r2", 0]}},
           "save": {"class_type": "SaveVideo", "inputs": {"video": ["join", 0], "filename_prefix": "video/ComfyUI"}}}
    editing.film({"op": "write", "film": "long", "title": "Long", "workflow": wf})
    assert [prefix("long", k) for k in ("r1", "r2", "save")] == ["code2video/long/Long - 1 A-B", "code2video/long/Long - 2 End", "code2video/long/Long"]
    assert films.file_name(' .."?*" ', "tea") == "tea"


@pytest.mark.parametrize("title, name, file", [
    ("CON", "con-film", "_CON"), ("nul.txt", "nul-txt", "_nul.txt"), ("Aux .mp4", "aux-mp4", "_Aux .mp4"), ("com1", "com1-film", "_com1"),
    ("Console", "console", "Console"), ("Ends with. ", "ends-with", "Ends with"), ("???", "film", "film"),
    ("长" * 100, "film", "长" * 40), ("a" * 300, "a" * 56, "a" * 64)])
def test_a_title_becomes_names_every_system_takes(home, title, name, file):
    made = editing.film({"op": "write", "title": title, "workflow": _film()})
    assert (made["film"], made["title"]) == (name, title)
    assert films.open_film(name).workflow()["render"]["inputs"]["filename_prefix"] == f"code2video/{name}/{file}"
    assert editing.film({"op": "write", "title": title, "workflow": _film()})["film"] == name + "-2"


def test_a_device_name_is_refused_in_plain_words(home):
    with pytest.raises(ValueError, match="Windows keeps this name for a device.*name the film nul-film"):
        editing.film({"op": "write", "film": "nul", "workflow": _film()})
    editing.film({"op": "write", "film": "Tea", "workflow": _film()})
    assert films.slug("tea") == "tea-2"


def test_the_build_script_stays_with_the_film(home, tmp_path):
    import folder_paths
    folder = Path(folder_paths.get_input_directory()) / "code2video" / "tea"
    folder.mkdir(parents=True)
    script = tmp_path / "tea.py"

    def built(text):
        script.write_text(f"from code2video.agent.build import Workflow\nwf = Workflow(64, 36, fps=10)\n"
                          f"wf.composition([wf.TextLayer(text='{text}', size=0.2)], duration=1)\nwf.save(r'{folder / 'workflow.json'}')\n", encoding="utf-8")
        runpy.run_path(str(script))
    built("One")
    out = editing.film({"op": "write", "film": "tea", "src": "input:code2video/tea/workflow.json"})
    first = Path(out["script"]["file"])
    assert first.name == "tea_rev1.py" and out["script"]["wrote_rev"] == 1 and "'One'" in first.read_text(encoding="utf-8")
    built("Two")
    script.unlink()
    out = editing.film({"op": "write", "film": "tea", "rev": 1, "src": "input:code2video/tea/workflow.json"})
    assert Path(out["script"]["file"]).name == "tea_rev2.py" and first.is_file()
    out = editing.film({"op": "edit", "film": "tea", "rev": 2, "title": "Tea"})
    assert (out["rev"], out["script"]["wrote_rev"]) == (3, 2)
    assert "script" not in editing.film({"op": "write", "film": "typed", "workflow": _film()})


def test_an_app_works_on_its_own_film_and_not_on_a_tab(home, monkeypatch):
    film = films.save(films.Film("card"), _film(), None)
    monkeypatch.setattr(canvas.pages, "live", lambda: pytest.fail("the page was asked"))
    token = shared_tools.enter({"agent": "App", "chat": "c", "film": lambda payload: None})
    try:
        assert canvas.sync(film) == (film, {}) and "hands the film over" in canvas.after_edit(film)
        assert canvas.adopt("card")[0].name == "card" and films.names() == ["card"]
        with pytest.raises(ValueError, match="name it with film"):
            canvas.adopt(None)
        assert server.session() == "c"
    finally:
        shared_tools.leave(token)


def test_edits_of_a_workflow():
    wf = {"t": {"class_type": "C2V_TextLayer", "inputs": {"text": "a"}}, "t.x": {"class_type": "C2V_Group", "inputs": {}},
          "10": {"class_type": "C2V_Transform", "_meta": {"part": "Card"}, "inputs": {"target": ["t", 0]}}}
    out = films.changed(wf, [], {"n": {"class_type": "C2V_Group", "inputs": {"layers.layer0": [7, 0]}}},
                        {"t.text": "b", "t.x.layers.layer0": ["t", 0], "10.x": 0.5, "10.target": None}, {"t": "Card/Words"})
    assert out["t"]["inputs"] == {"text": "b"} and out["t.x"]["inputs"] == {"layers.layer0": ["t", 0]}
    assert out["t"]["_meta"] == {"part": "Card/Words"} and films.changed(wf, [], {"10": out["n"]}, {})["10"]["_meta"] == {"part": "Card"}
    assert out["10"]["inputs"] == {"x": 0.5} and out["n"]["inputs"] == {"layers.layer0": ["7", 0]} and wf["t"]["inputs"]["text"] == "a"
    for bad in (dict(remove=["q"]), dict(values={"q.text": 1})):
        with pytest.raises(ValueError, match="no node q"):
            films.changed(wf, bad.get("remove", []), {}, bad.get("values", {}))
    with pytest.raises(ValueError, match="parts: no node q"):
        films.changed(wf, [], {}, {}, {"q": "Card"})
    pages, at = {}, 0
    big = [(str(i), "x" * 9000) for i in range(10)]
    while at is not None:
        shown, at = films.page(big, at)
        assert len(json.dumps(dict(shown))) < 40000
        pages |= dict(shown)
    assert pages == dict(big)


def test_a_node_is_in_the_part_it_names_or_where_its_consumers_are():
    def node(part=None, *links):
        return {"class_type": "X", **({} if part is None else {"_meta": {"part": part}}), "inputs": {f"i{k}": [x, 0] for k, x in enumerate(links)}}
    wf = {"text": node(None, "font"), "font": node(), "both": node(), "own": node(""), "icon": node("Card/Icon", "both", "own"),
          "plate": node("Card", "text", "both", "icon"), "comp": node(None, "plate")}
    assert {k: n["_meta"]["part"] for k, n in films.placed(wf).items()} == {
        "text": "Card", "font": "Card", "both": "Card", "own": "", "icon": "Card/Icon", "plate": "Card", "comp": ""}
    loop = {"a": node(None, "b"), "b": node(None, "a")}
    assert {n["_meta"]["part"] for n in films.placed(loop).values()} == {""}
    for nid, n, match in (("1:2", node(), "holds no ':'"), ("a", node("Card//Icon"), "names joined by /"), ("a", node(3), "names joined by /")):
        with pytest.raises(ValueError, match=match):
            films.parsed({nid: n}, "workflow")


def test_a_section_is_a_top_level_part():
    def render(part, comp):
        return {"class_type": "C2V_RenderComposition", "_meta": {"part": part}, "inputs": {"composition": [comp, 0]}}
    wf = {"t": {"class_type": "C2V_TextLayer", "_meta": {"part": "End/Words"}, "inputs": {}},
          "c": {"class_type": "C2V_Composition", "_meta": {"part": "End"}, "inputs": {"layers.layer0": ["t", 0], "duration": 2}},
          "r": render("End", "c"), "c1": {"class_type": "C2V_Composition", "inputs": {"duration": 1}}, "r1": render("", "c1"),
          "join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["r1", 0], "videos.video1": ["r", 0]}}}
    assert [(s["name"], s["path"]) for s in workflow.sections(wf)] == [("r1", "c1"), ("End", "c")]
    assert set(films.pick(wf, None, "End")) == {"t", "c", "r"} and set(films.pick(wf, None, "r1")) == {"c1", "r1"}


def test_node_and_part_numbers_stay_when_a_film_changes():
    def node(part=""):
        return {"class_type": "X", "_meta": {"part": part}, "inputs": {}}
    num = api_to_workflow.canvas_numbers({"a": node(), "b": node("One/Icon"), "7": node(), "c": node()})
    assert num == {"7": 7, "a": 8, "c": 9, ":One": 10, ":One/Icon": 11, "b": 12}
    later = api_to_workflow.canvas_numbers({"c": node("Two"), "new": node("One"), "b": node("One"), "8": node()}, json.loads(json.dumps(num)))
    assert later.items() >= num.items() and len(set(later.values())) == len(later) and later["8"] != 8
    assert api_to_workflow.canvas_numbers({"3": node(), "1": node("One")}) == {"3": 3, "1": 1, ":One": 4}


def test_the_media_a_film_reads():
    wf = {"1": {"class_type": "C2V_VideoLayer", "inputs": {"src": "output:shots/a.mp4"}},
          "2": {"class_type": "C2V_ImageLayer", "inputs": {"src": "logo.png"}, "_meta": {"title": "Logo"}},
          "3": {"class_type": "LoadVideo", "inputs": {"file": "b.mp4 [temp]"}},
          "4": {"class_type": "C2V_ImageLayer", "inputs": {"src": "{{pic}}"}},
          "5": {"class_type": "C2V_RegionsLayer", "inputs": {"src": "sha256:ab.svg"}}}
    assert [(m["node"], m["input"], m["kind"], m["value"], m["label"]) for m in media_tool.used(wf)] == [
        ("1", "src", "video", "shots/a.mp4 [output]", "a"), ("2", "src", "image", "logo.png [input]", "Logo"),
        ("3", "file", "video", "b.mp4 [temp]", "b")]


def test_the_film_an_app_gets_says_where_each_value_is(home, monkeypatch):
    wf = {"p": {"class_type": "C2V_CompositionParams", "inputs": {"params": json.dumps({"who": {"type": "string", "default": "Ada", "label": "Name"}})}},
          "t": {"class_type": "C2V_TextLayer", "inputs": {"text": "{{who}}"}},
          "c": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 1, "background": "#000000",
                                                             "layers.layer0": ["t", 0], "params": ["p", 0]}}}
    film = films.save(films.Film("host"), films.with_render(wf, "host"), None, title="Host")
    monkeypatch.setattr(canvas, "object_info", lambda *w: {})
    monkeypatch.setattr(server, "address", lambda: "")
    monkeypatch.setattr(canvas, "convert", lambda prompt, info, name, num, editors: {"nodes": sorted(str(num[k]) for k in prompt), "extra": {}})
    monkeypatch.setattr(rendering.work, "film_payload", lambda wf, place, name, title, **kw: {
        "film": name, "workflow": wf, "fields": work_film(wf).fields([next(k for k, n in wf.items() if n["class_type"] == "C2V_Composition")])})
    out = rendering._payload(film, film.workflow())
    who = out["fields"][0]
    assert who["path"] == ["who", "default"]
    assert json.loads(out["workflow"][who["node"]]["inputs"][who["input"]])["who"]["default"] == "Ada"
    assert out["workflow"][out["output"]]["class_type"] == "C2V_RenderComposition" and out["graph"]["nodes"] == sorted(out["workflow"])
    assert sorted(films.open_film("host").meta["numbers"].values()) == [1, 2, 3, 4]
    film = films.open_film("host")
    film = films.save(film, films.changed(film.workflow(), [], {}, {}, {"t": "Name", "p": "Form"}), film.rev)
    again = rendering._payload(film, film.workflow())
    assert again["fields"] == out["fields"] and again["workflow"][who["node"]]["_meta"]["part"] == "Form"


def test_an_app_gets_the_film_from_deliver(home, monkeypatch):
    films.save(films.Film("app"), {"1": {"class_type": "X", "inputs": {}}}, None)
    monkeypatch.setattr(rendering, "_payload", lambda film, wf: {"film": film.name, "fields": [], "media": []})

    async def place(payload):
        return {"placed": payload["film"]}

    async def run():
        token = shared_tools.enter({"agent": "App", "chat": "c", "film": place})
        try:
            return await tools.table()["c2v_deliver"]["handler"]({"film": "app"})
        finally:
            shared_tools.leave(token)
    out = asyncio.run(run())
    assert out["placed"] == "app" and "node or card" in out["tell_the_user"] and set(out) == {"placed", "tell_the_user"}


def test_every_tool_asks_comfyui_for_the_same_prompt(home, monkeypatch):
    from code2video.agent import work
    from code2video.agent.client import Comfy
    from code2video.preview import describe
    info = {"C2V_TextLayer": {"input": {"required": {"text": ["STRING", {}]}, "optional": {"align": ["COMBO", {"options": ["left", "center"], "default": "center"}]}},
                              "input_order": {"required": ["text"], "optional": ["align"]}}}
    monkeypatch.setattr(canvas, "object_info", lambda *w: info)
    asked = []
    monkeypatch.setattr(describe, "outputs", lambda wf, links: asked.append(wf))
    monkeypatch.setattr(Comfy, "run", lambda self, wf: asked.append(wf) or {})
    monkeypatch.setattr(work, "ui_text", lambda h, node: "{}")
    work.compositions(_film(), server.place("x"), ["c"])
    asked.append(server.sent(_film()))
    seen = []
    real = editing.describe_checked
    monkeypatch.setattr(editing, "describe_checked", lambda wf, *a, **kw: seen.append(wf) or real(wf, *a, **kw))
    editing.structure(films.with_render(_film(), "x"))
    assert len(asked) == 3 and [wf["t"]["inputs"]["align"] for wf in [*asked, *seen]] == ["center"] * 4


def test_a_crowded_level_names_its_groups():
    wf = {f"t{i}": {"class_type": "C2V_TextLayer", "inputs": {}} for i in range(100)}
    wf |= {"left": {"class_type": "C2V_Group", "inputs": {f"layers.layer{i}": [f"t{i}", 0] for i in range(40)}},
           "right": {"class_type": "C2V_Group", "inputs": {f"layers.layer{i}": [f"t{i + 39}", 0] for i in range(30)}}}
    found, = editing._crowded(wf)
    assert found.level == "warning" and "102 nodes" in found.problem and found.fix.endswith("only they use: left 40, right 30")
    parts = {k: films.in_part(n, "Left/Words" if k in ("left", *(f"t{i}" for i in range(30))) else "") for k, n in wf.items()}
    assert editing.on_canvas(parts) == {"": 72, "Left": 1, "Left/Words": 31} and editing._crowded(parts) == []


def test_a_render_that_is_not_part_of_the_film_is_named(home):
    wf = _film() | {"r": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["c", 0]}},
                    "small": _film()["c"] | {"inputs": _film()["c"]["inputs"] | {"width": 32}}}
    small = {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["small", 0]}}
    said = lambda **nodes: [f["problem"] for f in editing.film({"op": "write", "title": "Two", "workflow": wf | nodes})["findings"] if "not part of it" in f["problem"]]
    assert said(small_out=small) == ["the film is composition c; not part of it: render small_out (composition small)"]
    assert said() == said(again={"class_type": "C2V_RenderComposition", "inputs": {"composition": ["c", 0]}}) == []
    assert said(small_out=small, join={"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["r", 0], "videos.video1": ["small_out", 0]}}) == []


def test_fields_nobody_can_tell_apart_are_told_until_they_are_in_parts(home, monkeypatch):
    monkeypatch.setattr(editing, "describe_checked", lambda wf, *a, **kw: {
        "node": "top", "checks": [], "fields": work_film(wf).fields(["top"]), "width": 64, "height": 36, "fps": 10, "duration": 1.0})
    declared = {"color": {"type": "color", "default": "#ffffff", "label": "Colour"}}
    wf = {"top": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 1, "background": "#000000",
                                                               "layers.layer0": ["in_a", 0], "layers.layer1": ["in_b", 0]}}}
    for k in "ab":
        wf |= {f"p_{k}": {"class_type": "C2V_CompositionParams", "inputs": {"params": declared}},
               f"t_{k}": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.2, "color": "{{color}}"}},
               f"c_{k}": {"class_type": "C2V_Composition", "inputs": wf["top"]["inputs"] | {"params": [f"p_{k}", 0], "layers.layer0": [f"t_{k}", 0]}},
               f"in_{k}": {"class_type": "C2V_Precomp", "inputs": {"composition": [f"c_{k}", 0]}}}
        del wf[f"c_{k}"]["inputs"]["layers.layer1"]
    said = lambda r: [f["fix"] for f in r["findings"] if f["where"] == "form"]
    flat = editing.film({"op": "write", "title": "Form", "workflow": wf})
    assert len(said(flat)) == 1 and "nodes p_a, p_b into parts" in said(flat)[0]
    apart = editing.film({"op": "edit", "film": flat["film"], "rev": 1, "parts": {"p_a": "Words", "p_b": "Line"}})
    assert said(apart) == [] and [f["part"] for f in apart["fields"]] == ["Words", "Line"]


def test_media_an_app_cannot_send_along_is_named():
    wf = {"1": {"class_type": "C2V_ImageLayer", "inputs": {"src": "a.png"}}, "2": {"class_type": "C2V_ImageLayer", "inputs": {
        "src": "b.png [input]"}}, "3": {"class_type": "C2V_VideoLayer", "inputs": {"src": "output:c.mp4"}}}
    found = editing._media_names(wf)
    assert [f.where for f in found] == ["node 1 (C2V_ImageLayer)", "node 3 (C2V_VideoLayer)"] and "'a.png [input]'" in found[0].fix


def test_an_app_hands_its_film_to_the_tools(home, monkeypatch):
    wf = {"1": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1}},
          "2": {"class_type": "C2V_Composition", "inputs": {"layers.layer0": ["1", 0]}}}
    first = handed.handed({"title": "Name", "workflow": wf, "fields": [{"node": "1", "input": "size", "type": "number", "label": "Size", "min": 0, "x": 1}]})
    assert first == {"film": "name"} and handed.handed({"film": "name", "title": "Other", "workflow": wf}) == first
    assert handed.handed({"film": "gone", "title": "Name", "workflow": wf}) == {"film": "name-2"}
    film = films.open_film("name")
    kept = handed.with_more(film, {"7": {"class_type": "C2V_TextLayer", "inputs": {"size": 0.2}}}, {"1": "7"}, [])
    assert kept == [{"node": "7", "input": "size", "type": "number", "label": "Size", "min": 0, "name": "size", "value": 0.2}]
    assert handed.with_more(film, {"7": {"class_type": "C2V_TextLayer", "inputs": {"size": ["2", 0]}}}, {"1": "7"}, []) == []


def test_a_transparent_film_may_end_empty_and_is_one_composition():
    clear = {"r": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["c", 0], "transparent": True}}}
    empty = {"level": "warning", "where": "ending"}
    assert editing.ordered([empty], clear) == [] and editing.ordered([empty], {}) == [empty]
    joined = {**clear, "c": {"class_type": "C2V_Composition", "inputs": {}}, "j": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["r", 0]}}}
    assert any("transparent is on in a film of sections" in f.problem for f in workflow.problems(joined))


def _finding(node, seconds, level="warning", problem="is on screen for {}s only.", t=None):
    return {"level": level, "t": t, "where": f"node {node} (C2V_TextLayer), layers[{len(node)}/1] text", "problem": problem.format(seconds), "fix": ""}


def test_a_finding_on_many_layers_is_one_entry_that_names_them():
    many = [_finding(n, s, t=s) for n, s in (("a", 0.1), ("b", 0.2), ("c", 0.1))]
    other = _finding("a", 3, problem="fully readable for about {} s")
    one, two = telling.grouped([*many, other])
    assert one == {**many[0], "count": 3, "also": ["node b (C2V_TextLayer) text at 0.20 s: 0.2", "node c (C2V_TextLayer) text at 0.10 s"]} and two == other
    assert telling.grouped(many[:2]) == many[:2]


def _in_scene(kind, amount, *objects, t=0.0):
    f = Finding("warning", t, "3d scene node set (C2V_3DScene), layers[0]", f"{' and '.join(map(repr, objects))} {kind}, {amount} deep", "move one", kind, objects, amount)
    return f.to_json()


def test_findings_of_one_scene_are_one_entry_that_names_every_object(monkeypatch):
    monkeypatch.setattr(server, "session", lambda: "one")
    monkeypatch.setattr(telling, "_told", {})
    pairs = [_in_scene("intersects", a, *who) for a, who in ((0.05, ("key1", "base")), (0.3, ("key7", "base")), (0.2, ("key12", "base")), (0.4, ("objects[3]", "objects[6]")))]
    floats = _in_scene("floats", 0.1, "key1", "base")
    one, two = telling.tell("tea", {"findings": [*pairs, floats]})["findings"]
    assert one == {"level": "warning", "t": 0.0, "where": pairs[0]["where"], "problem": pairs[0]["problem"], "fix": "move one", "count": 4, "also": [
        "'key7', 'base' at 0.00 s: 0.3", "'key12', 'base' at 0.00 s: 0.2", "'objects[3]', 'objects[6]' at 0.00 s: 0.4"]}
    assert "'key1' and 'base' floats" in two["problem"]
    still = telling.tell("tea", {"findings": pairs})["still_there"]
    assert len(still) == 1 and [who.split(": ")[1] for who in still[0]["on"]] == ["'key1', 'base'", "'key7', 'base'", "'key12', 'base'", "'objects[3]', 'objects[6]'"]


def test_a_number_in_a_name_is_no_measure():
    many = [{"level": "error", "t": None, "where": "brief", "problem": f"{text!r} is on no frame of {k} looked at", "fix": ""} for k, text in enumerate(("Step 1", "Step 2", "Step 3"))]
    assert telling.grouped(many) == many


def test_a_finding_told_before_is_named_and_not_told_again(monkeypatch):
    now = {"id": "one"}
    monkeypatch.setattr(server, "session", lambda: now["id"])
    monkeypatch.setattr(telling, "_told", {})
    old, error = [_finding(n, 1) for n in "abcd"], _finding("e", 2, "error", "no such input {}")
    first = telling.tell("tea", {"rev": 1, "findings": [error, *old]})
    assert [f.get("count") for f in first["findings"]] == [None, 4] and "still_there" not in first
    moved = [{**f, "where": f["where"].replace("layers[1", "layers[7")} for f in old]
    fresh = _finding("f", 1)
    second = telling.tell("tea", {"rev": 2, "findings": [error, *moved[:3], fresh]})
    assert second["findings"] == [error, fresh]
    assert second["still_there"] == [{"level": "warning", "problem": old[0]["problem"], "on": [f"node {n} (C2V_TextLayer) text" for n in "abc"]}]
    changed = telling.tell("tea", {"findings": [_finding("a", 0.5)]})
    assert changed["findings"] == [_finding("a", 0.5)] and "still_there" not in changed
    assert "still_there" not in telling.tell("tea", {"findings": old}, whole=True)
    assert telling.tell("milk", {"findings": old[:1]})["findings"] == old[:1]
    now["id"] = "two"
    assert telling.tell("tea", {"findings": old[:1]})["findings"] == old[:1]
    now["id"] = None
    assert all(telling.tell("tea", {"findings": old[:1]})["findings"] == old[:1] for _ in range(2))
    assert telling.tell("tea", {"state": "running"}) == {"state": "running"}
