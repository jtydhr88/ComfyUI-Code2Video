from __future__ import annotations

import asyncio
import copy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from code2video.agent.client import Stopped
from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video.agent.work import target  # noqa: E402
from code2video.mcp import canvas, changes, edit_route, editing, films, jobs, looking, modelling, pages, scope, server, tools  # noqa: E402
from code2video.preview.fields import in_section  # noqa: E402
from tests.test_mcp_page import INFO, Page, edited, film, opened, same  # noqa: E402

pytestmark = pytest.mark.neutral


class TitledPage(Page):
    def ask(self, sid, op, wait=0, **m):
        if op == "apply":
            self.sent = copy.deepcopy(m)
        r = super().ask(sid, op, wait, **m)
        if op != "apply":
            return r
        for nid, title in m["title"]:
            self.prompt[nid]["_meta"]["title"] = title or INFO[self.prompt[nid]["class_type"]]["display_name"]
        return self.shown()


@pytest.fixture
def page(tmp_path, monkeypatch):
    import folder_paths
    monkeypatch.setattr(folder_paths, "user_directory", str(tmp_path / "user"))
    monkeypatch.setattr(folder_paths, "output_directory", str(tmp_path / "output"))
    p = TitledPage()
    monkeypatch.setattr(canvas, "object_info", lambda *wfs: INFO)
    monkeypatch.setattr(pages, "live", lambda: ["sid"])
    monkeypatch.setattr(pages, "ask", p.ask)
    monkeypatch.setattr(server, "address", lambda: "http://here:8188")
    return p


def text(part: str | None = None, words: str = "Hi", title: str = "") -> dict:
    meta = {k: v for k, v in (("part", part), ("title", title)) if v or v is not None and k == "part"}
    return {"class_type": "C2V_TextLayer", **({"_meta": meta} if meta else {}), "inputs": {"text": words, "color": "#ffffff", "size": 0.1}}


def whole() -> dict:
    wf = {k: films.in_part(n, "") for k, n in film().items()}
    wf |= {"a": text("One"), "a_in": text("One/Inner"), "b": text("Two"),
           "render": {"class_type": "C2V_RenderComposition", "_meta": {"part": ""}, "inputs": {"composition": ["comp", 0], "filename_prefix": "code2video/one/One"}}}
    wf["comp"]["inputs"] |= {f"layers.layer{i}": [k, 0] for i, k in enumerate(("bg", "title", "a", "a_in", "b"))}
    return wf


def edit(name: str, part: str | None, rev: int, **change) -> dict:
    return editing.film({"op": "edit", "film": name, "rev": rev, **({} if part is None else {"part": part}), **change})


@pytest.fixture
def parted(page):
    page.answers = False
    films.save(films.Film("f"), whole(), None, title="F")
    return "f"


def test_a_part_has_a_version_that_its_own_changes_move(parted):
    revs = lambda: [films.open_film(parted).rev_of(p) for p in (None, "", "One", "One/Inner", "Two")]  # noqa: E731
    assert revs() == [1, 1, 1, 1, 1]
    out = edit(parted, "Two", 1, set={"b.text": "New"})
    assert out["part"] == {"name": "Two", "rev": 2} and revs() == [2, 1, 1, 1, 2]
    edit(parted, "One/Inner", 1, set={"a_in.text": "New"})
    assert revs() == [3, 1, 2, 2, 2]
    edit(parted, "", 1, set={"title.text": "New"})
    assert revs() == [4, 2, 2, 2, 2]
    edit(parted, None, 4, parts={"b": "One"})
    assert revs() == [5, 2, 3, 2, 3]
    films.remember(parted, parts={})
    assert revs() == [5, 0, 0, 0, 0] and edit(parted, "One", 0, set={"a.text": "Old film"})["part"]["rev"] == 1


def test_a_part_edit_reaches_its_own_nodes_and_links_to_any(parted):
    edit(parted, "One", 1, add={"new": text(), "deep": text("One/Inner"), "a_in": text(words="Whole")}, set={"new.text": "Set", "a.text": ["title", 0]})
    wf = films.open_film(parted).workflow()
    assert {k: wf[k]["_meta"]["part"] for k in ("new", "deep", "a_in")} == {"new": "One", "deep": "One/Inner", "a_in": "One/Inner"}
    assert wf["new"]["inputs"]["text"] == "Set" and wf["a"]["inputs"]["text"] == ["title", 0]
    got = editing.film({"op": "get", "film": parted, "part": "One"})
    assert set(got["workflow"]) == {"a", "a_in", "new", "deep"} and got["part"] == {"name": "One", "rev": 2} and got["rev"] == 2
    assert set(editing.film({"op": "get", "film": parted, "part": ""})["workflow"]) == {"bg", "title", "comp", "render"}


@pytest.mark.parametrize("change, said", [
    ({"set": {"b.text": "x"}}, "node b belongs to part 'Two', outside part 'One'"), ({"remove": ["title"]}, "node title belongs to the outer canvas"),
    ({"parts": {"b": "One"}}, "node b belongs to part 'Two'"), ({"parts": {"a": "Two"}}, "node a belongs to part 'Two', outside part 'One'"),
    ({"titles": {"b": "Name"}}, "node b belongs to part 'Two'"), ({"add": {"b": text()}}, "add b: this id is taken by a C2V_TextLayer in part 'Two'"),
    ({"add": {"b": text("One")}}, "give your node another id"), ({"add": {"new": text("Two")}}, "node new belongs to part 'Two'"),
    ({"set": {"gone.text": "x"}}, "no node gone"), ({"title": "Name"}, "title: of the whole film"), ({"brief": {}}, "brief: of the whole film")])
def test_a_part_edit_that_reaches_outside_is_refused_with_the_owner(parted, change, said):
    with pytest.raises(ValueError, match=said):
        edit(parted, "One", 1, **change)
    assert films.open_film(parted).rev == 1


def test_a_value_of_another_part_is_refused(page):
    page.answers = False
    wf = whole()
    wf["p"] = {"class_type": "C2V_CompositionParams", "_meta": {"part": "Two"}, "inputs": {"params": {"word": {"type": "string", "default": "Hi", "label": "Word"}}}}
    wf["b"]["inputs"]["text"], wf["comp"]["inputs"]["params"] = "{{word}}", ["p", 0]
    films.save(films.Film("v"), films.parsed(wf, "workflow"), None)
    with pytest.raises(ValueError, match="node p belongs to part 'Two', outside part 'One'"):
        edit("v", "One", 1, values={"word": "Mine"})
    assert edit("v", "Two", 1, values={"word": "Mine"})["part"]["rev"] == 2
    assert json.loads(films.open_film("v").workflow()["p"]["inputs"]["params"])["word"]["default"] == "Mine"


def test_a_part_edit_names_the_files_of_its_own_renders(page):
    page.answers = False
    films.save(films.Film("n"), sections(), None)
    edit("n", "One", 1, set={"a_text.text": "New"})
    now = films.open_film("n")
    assert now.rev_of("Two") == 1 and "filename_prefix" not in now.workflow()["b_render"]["inputs"]
    assert now.workflow()["a_render"]["inputs"]["filename_prefix"] == "code2video/n/n - One"


def test_a_part_asked_for_wrongly_is_told_the_names(parted):
    for call, said in ((lambda: edit(parted, "Two", 7, set={}), "part 'Two' of film f is at rev 1, not 7"),
                       (lambda: edit(parted, "Tow", 1, set={}), r"no part 'Tow' \(did you mean Two\?\); the film's parts: One, One/Inner, Two. An edit with rev=0 makes"),
                       (lambda: editing.film({"op": "edit", "film": parted, "part": "Two"}), "part 'Two' of film f is at rev 1"),
                       (lambda: editing.film({"op": "get", "film": parted, "part": "Tow"}), "no part 'Tow'"),
                       (lambda: editing.film({"op": "get", "film": parted, "part": "Two", "section": "Two"}), "part or section, one of them"),
                       (lambda: editing.film({"op": "write", "film": parted, "part": "Two", "workflow": whole()}), "op write takes no part")):
        with pytest.raises(ValueError, match=said):
            call()
    assert edit(parted, "Three", 0, add={"c": text()})["part"] == {"name": "Three", "rev": 1}


def test_a_part_edit_lands_when_another_part_was_saved_meanwhile(parted, monkeypatch):
    real, others = films.save, iter(["Two"])

    def save(f, wf, rev, **meta):
        if next(others, None):
            real(f, films.changed(f.workflow(), [], {}, {"b.text": "Meanwhile"}), rev)
        return real(f, wf, rev, **meta)
    monkeypatch.setattr(films, "save", save)
    assert edit(parted, "One", 1, set={"a.text": "Mine"})["part"]["rev"] == 2
    wf = films.open_film(parted).workflow()
    assert (wf["a"]["inputs"]["text"], wf["b"]["inputs"]["text"]) == ("Mine", "Meanwhile")


def test_a_film_is_read_while_it_is_saved(parted):
    def save(_):
        f = films.open_film(parted)
        return films.save(f, f.workflow(), f.rev).rev
    with ThreadPoolExecutor(3) as pool:
        reads = [pool.submit(lambda: [films.open_film(parted).workflow() for _ in range(300)]) for _ in range(2)]
        assert [save(k) for k in range(100)] == list(range(2, 102)) and all(len(r.result()) == 300 for r in reads)


def test_a_change_by_hand_stops_only_the_edit_of_its_part(page):
    opened(page, whole())
    page.prompt["b"]["inputs"]["text"] = "By hand"
    out = asyncio.run(editing.run({"op": "edit", "film": "one", "part": "One", "rev": 1, "set": {"a.text": "Agent"}}))
    assert out["part"]["rev"] == 2 and "one undo step" in out["page"]
    assert (page.prompt["a"]["inputs"]["text"], page.prompt["b"]["inputs"]["text"]) == ("Agent", "By hand")
    page.prompt["b"]["inputs"]["text"] = "Again"
    with pytest.raises(ValueError, match=r'"b.text": "Again".*Part \'Two\' is now at rev 3'):
        asyncio.run(editing.run({"op": "edit", "film": "one", "part": "Two", "rev": 2, "set": {"b.size": 0.2}}))


def test_a_new_version_ends_only_the_work_of_the_same_part():
    ended = []

    def work(job):
        try:
            while True:
                job.beat()
                time.sleep(0.01)
        except Stopped:
            ended.append((job.scope, job.version))
            raise
    for at, version in (("One", "1"), ("Two", "1"), (None, "1"), ("One/Inner", "1"), ("One", "2")):
        jobs.attach("s", "check", version, {"part": at}, work, at)
    time.sleep(0.2)
    assert ended == [("One", "1")]
    assert {j.scope for j in jobs.stop("s", "One")} == {"One", "One/Inner"}
    time.sleep(0.2)
    assert sorted(ended[1:]) == [("One", "2"), ("One/Inner", "1")]
    assert {j.scope for j in jobs.stop("s")} == {"Two", None}


def sections() -> dict:
    wf = {"mark": text(""), "form": {"class_type": "C2V_CompositionParams", "_meta": {"part": ""}, "inputs": {"params": "{}"}}}
    for k, part in (("a", "One"), ("b", "Two")):
        wf |= {f"{k}_text": text(part + "/Words"), f"{k}_other": text(part + "/Other"),
               f"{k}_comp": {"class_type": "C2V_Composition", "_meta": {"part": part}, "inputs": {
                   "params": ["form", 0], "layers.layer0": ["mark", 0], "layers.layer1": [f"{k}_text", 0], "layers.layer2": [f"{k}_other", 0]}},
               f"{k}_render": {"class_type": "C2V_RenderComposition", "_meta": {"part": part}, "inputs": {"composition": [f"{k}_comp", 0]}}}
    return wf | {"join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["a_render", 0], "videos.video1": ["b_render", 0]}}}


def test_work_reads_what_is_upstream_of_what_it_is_asked_for():
    wf = sections()
    one = {"mark", "form", "a_text", "a_other", "a_comp", "a_render"}
    for ask in ({"section": "1"}, {"section": "One"}, {"part": "One"}):
        at, read, asked = scope.of_work(wf, ask)
        assert at == "One" and set(read) == one and asked["section"] in ("1", "One")
    at, read, asked = scope.of_work(wf, {"part": "Two/Words"})
    assert (at, set(read), asked) == ("Two/Words", {"mark", "form", "b_text", "b_other", "b_comp", "b_render"}, {"section": "2"})
    assert scope.of_work(wf, {"part": ""}) == ("", wf, {"section": None}) and scope.of_work(wf, {}) == (None, wf, {})
    with pytest.raises(ValueError, match="no part 'Three'"):
        scope.of_work(wf, {"part": "Three"})


def played(*parts: str) -> dict:
    wf = {f"r{i}": {"class_type": "C2V_RenderComposition", "_meta": {"part": part}, "inputs": {"composition": [f"c{i}", 0]}} for i, part in enumerate(parts)}
    wf |= {f"c{i}": {"class_type": "C2V_Composition", "_meta": {"part": part}, "inputs": {"duration": i + 1, "fps": 10, "layers.layer0": [f"t{i}", 0]}} for i, part in enumerate(parts)}
    wf |= {f"t{i}": text(part + "/Words/Deep") for i, part in enumerate(parts)}
    return wf | {"join": {"class_type": "ConcatenateVideo", "_meta": {"part": ""}, "inputs": {f"videos.video{i}": [f"r{i}", 0] for i in range(len(parts))}}}


NESTED = ("intro", "rover/DIF", "rover/MST", "rover/arm/TUR", "a/b", "a/bc", "q1", "q1/s2")


@pytest.mark.parametrize("i", range(len(NESTED)))
def test_a_part_at_any_depth_is_in_its_own_section(i):
    wf, name = played(*NESTED) | {"loose": text("rover/Common")}, NESTED[i]
    for part in (name, name + "/Words", name + "/Words/Deep"):
        assert scope.of_work(wf, {"part": part}) == (part, scope.reached(wf, f"r{i}"), {"section": str(i + 1)})
    assert scope.of_work(wf, {"section": name})[0] == scope.of_work(wf, {"section": str(i + 1)})[0] == name
    assert target(wf, None, name)[2] == f"r{i}" and set(films.pick(wf, None, name)) == {f"r{i}", f"c{i}", f"t{i}"}
    assert in_section(wf, [f"t{i}"])(f"t{i}") == {"part": name}


def test_a_part_of_several_sections_or_of_none_is_the_whole_film():
    wf = played(*NESTED) | {"loose": text("rover/Common")}
    assert [scope.section_of(wf, part) for part in ("rover", "a", "rover/Common", "rover/New", "")] == [None] * 5 and scope.section_of(wf, "rover/arm") == "4"
    begun = played("intro", "rover/DIF") | {"next": text("rover/MST")}
    assert (scope.section_of(begun, "rover/MST"), scope.section_of(begun, "rover")) == (None, "2")
    beside = played("intro", "One/Render")
    beside["t1"]["_meta"]["part"] = "One/Words"
    assert scope.section_of(beside, "One/Words") == "2" and target(beside, None, "One")[2] == "r1"


def test_a_section_named_by_a_path_above_several_is_refused_with_the_names():
    with pytest.raises(ValueError, match=r"3 sections are 'rover' or inside it, name one of them; the film's sections are 1 \(intro\), 2 \(rover/DIF\)"):
        target(played(*NESTED), None, "rover")


@pytest.mark.parametrize("part, frames", [("rover/DIF", 20), ("rover/DIF/New", 20), ("rover/New", None), ("rover", 360), ("assets/prop/cup", None), ("New", None)])
def test_a_script_is_told_the_length_of_the_section_its_part_is_in(page, monkeypatch, part, frames):
    page.answers = False
    films.save(films.Film("f"), played(*NESTED), None)
    monkeypatch.setattr(server.Place, "described", lambda self, wf, links: [{"canvas": {"fps": 10, "duration": wf[k]["inputs"]["duration"]}} for k, _ in links], raising=False)
    assert modelling._facts(films.open_film("f"), part) == {"fps": 10, "frames": frames}


@pytest.fixture
def drawn(page, monkeypatch):
    page.answers = False
    films.save(films.Film("f"), sections() | {"loose": text("One")}, None, title="F")
    go, made = threading.Event(), []

    def draw(film, wf, a, job):
        made.append(job)
        while not go.wait(0.01):
            job.beat("drawing")
        return {"words": wf["a_other"]["inputs"]["text"]}
    for name in ("check", "frames"):
        monkeypatch.setattr(looking, name, draw)
    return go, made


@pytest.mark.parametrize("tool", ["check", "frames"])
def test_calls_on_a_section_and_on_its_part_are_answered_from_one_job(drawn, tool):
    go, made = drawn
    call = tools.table()[f"c2v_{tool}"]["handler"]

    async def together():
        calls = [asyncio.ensure_future(call({"film": "f", **ask})) for ask in ({"section": "1"}, {"part": "One"}, {"section": "One"})]
        await asyncio.sleep(0.5)
        go.set()
        return await asyncio.gather(*calls, return_exceptions=True)
    assert asyncio.run(together()) == [{"film": "f", "state": "done", "words": "Hi"}] * 3 and len(made) == 1


@pytest.mark.parametrize("tool", ["check", "frames"])
@pytest.mark.parametrize("finished", [False, True])
def test_a_part_is_drawn_again_after_a_change_of_its_section(drawn, tool, finished):
    go, made = drawn
    call = tools.table()[f"c2v_{tool}"]["handler"]
    ask = {"film": "f", "part": "One/Words"}
    assert asyncio.run(call({**ask, "wait": 0.1}))["state"] == "running"
    if finished:
        go.set()
        made[0].done.result(5)
    edit("f", "One/Other", 1, set={"a_other.text": "New"})
    go.set()
    assert asyncio.run(call(ask))["words"] == "New" and len(made) == 2


def test_a_part_is_told_what_is_on_its_nodes_and_on_the_picture():
    wf = sections() | {"set": {"class_type": "C2V_3DScene", "_meta": {"part": "Two"}, "inputs": {"objects.object0": ["b_text", 0]}}}
    said = lambda where, level="warning": {"level": level, "where": where}  # noqa: E731
    mine = [said("node b_text (C2V_TextLayer), layers[1] text"), said("node b_other (C2V_TextLayer), layers[2] over node b_text (C2V_TextLayer), layers[1]"),
            said("whole frame"), said("node b_comp (C2V_Composition), canvas.duration"), said("3d scene node set (C2V_3DScene), layers[0]"),
            said('"node based"'), said("node b_other (C2V_TextLayer)", "error")]
    others = [said("node b_other (C2V_TextLayer), layers[2] text"), said("node a_comp (C2V_Composition), canvas.duration"), said("nodes mark, b_other", "info")]
    out = looking.of_part({"clean": False, "findings": [*others, *mine], "looked_at": [{}]}, wf, "Two/Words")
    assert out["findings"] == mine and out["clean"] is False
    assert looking.of_part({"clean": False, "findings": others}, wf, "Two/Words")["clean"] is True
    assert looking.of_part({"clean": False, "findings": others}, wf, None)["findings"] == others


def test_a_name_of_a_node_goes_to_the_page_and_comes_back(page):
    f = opened(page, whole())
    edit("one", None, 1, titles={"title": "Headline"})
    assert "one undo step" in canvas.after_edit(films.open_film("one")) and page.sent["title"] == [["title", "Headline"]] and page.sent["joins"] is False
    f = films.open_film("one")
    assert page.prompt["title"]["_meta"]["title"] == "Headline" and same(page, f) and canvas.sync(f) == (f, {})
    page.prompt["title"]["_meta"]["title"], page.prompt["b"]["_meta"]["title"] = "By hand", "Line"
    f, said = canvas.sync(f)
    assert said["changed_on_the_page"] == {"titles": {"title": "By hand", "b": "Line"}, "inside": {"Two": ["b"]}}
    assert films.title_of(f.workflow()["title"]) == "By hand"
    f = edited(f, add={"title": film("Replaced")["title"]})
    canvas.after_edit(f)
    assert page.prompt["title"]["inputs"]["text"] == "Replaced" and page.prompt["title"]["_meta"]["title"] == "By hand"
    edit("one", "Two", f.rev_of("Two"), titles={"b": ""})
    canvas.after_edit(films.open_film("one"))
    assert page.sent["title"] == [["b", ""]] and "title" not in films.open_film("one").workflow()["b"]["_meta"] and canvas.sync(films.open_film("one"))[1] == {}
    for titles, said in (({"gone": "x"}, "titles: no node gone"), ({"b": 3}, "titles b: a title is a text, got 3")):
        with pytest.raises(ValueError, match=said):
            edit("one", None, films.open_film("one").rev, titles=titles)


@pytest.mark.parametrize("change", [
    {"set": {"title.text": "New", "title.weight": 800, "comp.layers.layer1": ["glow", 0]},
     "add": {"glow": {"class_type": "C2V_Effect", "inputs": {"layer": ["title", 0], "effect": "glow"}}}},
    {"remove": ["title"], "set": {"comp.layers.layer1": None}}, {"parts": {"a": "Uno", "a_in": "Uno/Inner"}, "titles": {"b": "Line"}},
    {"parts": {"b": "One"}, "add": {"new": text("Three", "New", "Name")}, "set": {"comp.layers.layer5": ["new", 0]}},
    {"part": "One", "add": {"new": text()}, "set": {"a.text": "New"}}])
def test_the_route_answers_with_the_change_an_edit_sends_to_the_page(page, change):
    f = opened(page, whole())
    canvas.sync(f)
    before = page.shown()["prompt"]
    answer = edit_route.change({"prompt": before, "edit": change})
    made = answer["steps"]
    edit("one", change.get("part"), 1, **{k: v for k, v in change.items() if k != "part"})
    canvas.after_edit(films.open_film("one"))
    assert set(answer) == {"prompt", "steps"} and not any(changes.diff(answer["prompt"], films.open_film("one").workflow(), INFO).values())
    plain = lambda m: json.loads(json.dumps({k: m[k] for k in made}))  # noqa: E731
    there, here = plain(page.sent), plain(made)
    for b in (*there["blocks"], *here["blocks"]):
        assert all(p.pop("id") for p in b["parts"])
    assert here == there and any(here.values()) and page.prompt != before


def test_the_route_refuses_what_the_page_could_not_apply(page):
    wf = whole()
    gone = edit_route.change({"prompt": wf, "edit": {"remove": ["title"]}})
    assert gone["steps"]["remove"] == ["title"] and gone["steps"]["blocks"] == [] and gone["prompt"].keys() == wf.keys() - {"title"}
    for change, said in (({"set": {"comp.layers.layer1": ["gone", 0]}}, "node comp input layers.layer1 links to node gone"),
                         ({"add": {"x": {"class_type": "C2V_Nothing", "inputs": {}}}}, "node x: ComfyUI has no node C2V_Nothing"),
                         ({"part": "One", "set": {"b.text": "x"}}, "node b belongs to part 'Two'"), ({"values": {}}, "no input edit.values")):
        with pytest.raises(ValueError, match=said):
            edit_route.change({"prompt": wf, "edit": change})
    assert films.names() == [] and changes.diff(wf, whole(), INFO) == {"remove": [], "add": {}, "set": {}, "parts": {}, "titles": {}}
