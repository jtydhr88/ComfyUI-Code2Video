from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_mcp import Client, Refused

pytestmark = [pytest.mark.native_only, pytest.mark.api]
ONE, TWO = "1 First", "2 Second"


class Session(Client):
    def __init__(self, comfy):
        super().__init__(comfy)
        self.id = uuid.uuid4().hex

    def rpc(self, method: str, **params) -> dict:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        head = {"Content-Type": "application/json", "Mcp-Session-Id": self.id}
        with urllib.request.urlopen(urllib.request.Request(self.url, body, head), timeout=300) as r:
            return json.loads(r.read())


def section(k: int, part: str, seconds: float) -> dict:
    return {f"s{k}_{name}": {"class_type": f"C2V_{ct}", "_meta": {"part": part + inner}, "inputs": inputs} for name, ct, inner, inputs in (
        ("words", "TextLayer", "/Words", {"text": f"Section {k}", "size": 0.1, "color": "#ffffff"}),
        ("in", "Enter", "/Words", {"layer": [f"s{k}_words", 0], "preset": "slideUp", "duration": 0.5}),
        ("comp", "Composition", "", {"width": 1280, "height": 720, "fps": 20, "duration": seconds, "background": "#203040",
                                     "layers.layer0": ["mark", 0], "layers.layer1": [f"s{k}_in", 0]}),
        ("render", "RenderComposition", "", {"composition": [f"s{k}_comp", 0]}))}


def joined(*seconds: float) -> dict:
    mark = {"class_type": "C2V_ShapeLayer", "_meta": {"part": ""}, "inputs": {"shape": "rect", "width": 0.1, "height": 0.02, "fill": "#e0a030", "start": 0}}
    at = {"class_type": "C2V_Transform", "_meta": {"part": ""}, "inputs": {"target": ["mark_shape", 0], "y": 0.9}}
    return {"mark_shape": mark, "mark": at, **section(1, ONE, seconds[0]), **section(2, TWO, seconds[1]),
            "join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["s1_render", 0], "videos.video1": ["s2_render", 0]}},
            "save": {"class_type": "SaveVideo", "inputs": {"video": ["join", 0]}}}


@pytest.fixture
def two(comfy_session):
    return Session(comfy_session), Session(comfy_session)


def note(text: str) -> dict:
    return {"class_type": "C2V_TextLayer", "inputs": {"text": text, "size": 0.05, "color": "#ffffff"}}


def nodes(client, film: str) -> dict:
    return client("film", op="get", film=film)["workflow"]


def test_two_sessions_edit_two_parts_from_the_same_version(two):
    a, b = two
    a("film", op="write", film="both", workflow=joined(1, 1))
    mine, yours = a("film", op="get", film="both", part=ONE), b("film", op="get", film="both", part=TWO)
    assert set(mine["workflow"]) == {"s1_words", "s1_in", "s1_comp", "s1_render"} and mine["part"] == {"name": ONE, "rev": 1}
    done = a("film", op="edit", film="both", part=ONE, rev=mine["part"]["rev"], set={"s1_words.text": "From a"})
    assert (done["rev"], done["part"]) == (2, {"name": ONE, "rev": 2})
    done = b("film", op="edit", film="both", part=TWO, rev=yours["part"]["rev"], set={"s2_words.text": "From b"})
    assert (done["rev"], done["part"]) == (3, {"name": TWO, "rev": 2})
    now = nodes(a, "both")
    assert (now["s1_words"]["inputs"]["text"], now["s2_words"]["inputs"]["text"]) == ("From a", "From b")
    with pytest.raises(Refused, match=f"part '{ONE}' of film both is at rev 2, not 1"):
        b("film", op="edit", film="both", part=ONE, rev=1, set={"s1_words.text": "Late"})
    with pytest.raises(Refused, match="film both .* is at rev 3, not 1"):
        b("film", op="edit", film="both", rev=1, set={"s1_words.text": "Late"})


def test_a_session_that_ended_leaves_its_film_to_the_others(two):
    a, b = two
    a("film", op="write", film="left", workflow=joined(1, 1))
    with pytest.raises(Refused, match="still open works on it"):
        b("film", op="delete", film="left", rev=1)
    end = urllib.request.Request(a.url, method="DELETE", headers={"Mcp-Session-Id": a.id})
    assert urllib.request.urlopen(end, timeout=30).status == 204
    with pytest.raises(Refused, match="delete it with rev=1"):
        b("film", op="delete", film="left")
    assert b("film", op="delete", film="left", rev=1)["deleted"]


def test_two_sessions_edit_two_parts_at_the_same_moment(two):
    a, _ = two
    a("film", op="write", film="race", workflow=joined(1, 1))

    def turns(who, part, node):
        rev = 1
        for k in range(6):
            rev = who("film", op="edit", film="race", part=part, rev=rev, set={f"{node}.text": f"{node} {k}"})["part"]["rev"]
        return rev
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(turns, two, (ONE, TWO), ("s1_words", "s2_words"))) == [7, 7]
    now = a("film", op="get", film="race")
    assert now["rev"] == 13 and [now["workflow"][k]["inputs"]["text"] for k in ("s1_words", "s2_words")] == ["s1_words 5", "s2_words 5"]


def test_a_node_of_another_part_is_not_replaced_by_one_of_the_same_id(two):
    a, b = two
    a("film", op="write", film="ids", workflow=joined(1, 1))
    a("film", op="edit", film="ids", part=ONE, rev=1, add={"note": note("Note of a")}, set={"s1_comp.layers.layer2": ["note", 0]})
    with pytest.raises(Refused, match=f"add note: .*taken by a C2V_TextLayer in part '{ONE}'"):
        b("film", op="edit", film="ids", part=TWO, rev=1, add={"note": note("Note of b")}, set={"s2_comp.layers.layer2": ["note", 0]})
    now = nodes(a, "ids")
    assert now["note"] == {**note("Note of a"), "_meta": {"part": ONE}} and "layers.layer2" not in now["s2_comp"]["inputs"]


def test_a_check_goes_on_while_another_section_is_changed_and_checked(two):
    a, b = two
    a("film", op="write", film="long", workflow=joined(1, 20))
    ask = {"film": "long", "section": 2, "step": 0.05}
    assert a.once("check", **ask, wait=0.5)["state"] == "running"
    with ThreadPoolExecutor(2) as pool:
        waiting = pool.submit(a.once, "check", **ask)
        time.sleep(0.5)
        b("film", op="edit", film="long", rev=1, set={"s1_words.text": "Changed"})
        joining = pool.submit(a.once, "check", **ask)
        other = b("check", film="long", section=1)
        assert other["looked_at"][0]["duration"] == 1
        done = waiting.result(120)
        assert joining.result(120)["looked_at"] == done["looked_at"]
    assert done["state"] == "done" and done["looked_at"][0]["frames"] >= 400


def test_a_check_of_a_part_goes_on_while_another_part_of_the_picture_is_changed(two):
    a, b = two
    wf = section(1, "All", 20) | {"mark": {**note("Mark"), "_meta": {"part": "Mark"}}}
    a("film", op="write", film="solo", workflow=wf)
    ask = {"film": "solo", "part": "All/Words", "step": 0.05}
    with ThreadPoolExecutor(2) as pool:
        waiting = pool.submit(a.once, "check", **ask)
        time.sleep(1.5)
        b("film", op="edit", film="solo", part="Mark", rev=1, set={"mark.text": "Changed"})
        assert b("check", film="solo", part="Mark", range=[0, 1])["state"] == "done"
        assert waiting.result(120)["state"] == "done"


def test_a_section_and_its_part_are_checked_together(two):
    a, b = two
    tiny = {**note("Tiny"), "_meta": {"part": ""}}
    tiny["inputs"]["size"] = 0.006
    wf = joined(1, 20) | {"tiny": tiny, "loose": {**note("Loose"), "_meta": {"part": TWO}}}
    wf["s2_comp"]["inputs"]["layers.layer2"] = ["tiny", 0]
    a("film", op="write", film="pair", workflow=wf)
    ask = {"film": "pair", "step": 0.05}
    assert a.once("check", **ask, section=2, wait=0.5)["state"] == "running"
    with ThreadPoolExecutor(2) as pool:
        whole, own = [x.result(120) for x in [pool.submit(a.once, "check", **ask, section=2), pool.submit(b.once, "check", **ask, part=TWO)]]
    assert whole["looked_at"] == own["looked_at"] and own["state"] == "done"
    assert [any("node tiny" in f["where"] and "too small" in f["problem"] for f in r["findings"]) for r in (whole, own)] == [True, False]


def test_a_part_is_checked_as_its_section_is_now(two):
    a, b = two
    a("film", op="write", film="now", workflow=joined(1, 20))
    ask = {"film": "now", "part": TWO + "/Words", "step": 0.05}
    assert a.once("check", **ask, wait=0.5)["state"] == "running"
    b("film", op="edit", film="now", part=TWO, rev=1, set={"s2_comp.duration": 2})
    assert a("check", **ask)["looked_at"][0]["duration"] == 2


def test_a_part_is_drawn_in_its_section_and_told_its_own_findings(two):
    a, _ = two
    wf = joined(1, 1)
    wf["s1_words"]["inputs"]["size"] = wf["s2_words"]["inputs"]["size"] = 0.006
    a("film", op="write", film="own", workflow=wf)
    small = lambda r: [f["where"].split(" (")[0] for f in r["findings"] if "too small" in f["problem"]]  # noqa: E731
    r = a("check", film="own", part=TWO + "/Words")
    assert small(r) == ["node s2_words"] and r["looked_at"][0]["duration"] == 1 and r["clean"] is False
    outer = a("check", film="own", part="")
    assert small(outer) == [] and [x["section"] for x in outer["looked_at"]] == [1, 2]
    assert a("frames", film="own", part=TWO, times=[0.5])["times"] == [0.5]
    for tool in ("check", "frames"):
        with pytest.raises(Refused, match="no part '2 Secnd' .*did you mean 2 Second"):
            a(tool, film="own", part="2 Secnd")
        with pytest.raises(Refused, match="part or section, one of them"):
            a(tool, film="own", part=TWO, section=2)


def test_a_stop_of_one_part_leaves_the_work_of_another(two):
    a, b = two
    a("film", op="write", film="stops", workflow=joined(1, 20))
    ask = {"film": "stops", "part": TWO, "step": 0.05}
    assert a.once("check", **ask, wait=0.5)["state"] == "running"
    assert b("cancel", film="stops", part=ONE)["stopped"] == []
    assert a("check", **ask)["state"] == "done"
    assert a.once("check", **ask, wait=0.5)["state"] == "running"
    assert [x["what"] for x in b("cancel", film="stops", part=TWO)["stopped"]] == ["check"]
    assert a.once("check", **ask, wait=0.5)["state"] == "running"
    assert [x["what"] for x in b("cancel", film="stops")["stopped"]] == ["check"]


def test_the_edit_route_answers_with_the_change_and_keeps_nothing(two):
    a, _ = two
    a("film", op="write", film="route", workflow=joined(1, 1))
    before, films = a("film", op="get", film="route"), len(a("film", op="list")["films"])
    edit = {"add": {"note": note("New")}, "set": {"s1_comp.layers.layer2": ["note", 0], "s1_words.text": "Set"}, "titles": {"s1_words": "Words"}}

    def post(path, body):
        req = urllib.request.Request(a.comfy.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    for path in ("/api/code2video/edit", "/code2video/edit"):
        answer = post(path, {"prompt": before["workflow"], "edit": edit})
        change, after = answer["steps"], answer["prompt"]
        assert after.keys() == before["workflow"].keys() | {"note"} and after["note"] == {**note("New"), "_meta": {"part": ONE}}
        assert after["s1_words"]["inputs"]["text"] == "Set" and after["s1_comp"]["inputs"]["layers.layer2"] == ["note", 0]
        block, = change["blocks"]
        assert block["part"] == ONE and [n["properties"]["c2v_id"] for n in block["nodes"]] == ["note"]
        assert change["links"] == [["s1_comp", "layers.layer2", "note", 0]] and change["set"] == [["s1_words", "text", "Set"]]
        assert change["title"] == [["s1_words", "Words"]]
    for body, said in (({"prompt": before["workflow"], "edit": {"set": {"gone.x": 1}}}, "no node gone"), ({"edit": {}}, "prompt is required"),
                       ({"prompt": before["workflow"], "edit": {"rev": 1}}, "no input edit.rev")):
        with pytest.raises(urllib.error.HTTPError) as e:
            post("/api/code2video/edit", body)
        assert e.value.code == 400 and said in json.loads(e.value.read())["error"]
    assert a("film", op="get", film="route") == before and len(a("film", op="list")["films"]) == films
