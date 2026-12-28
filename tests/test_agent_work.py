from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import av
import numpy as np
import pytest
from PIL import Image

from code2video.agent import brief, client, work, workflow
from code2video.agent.__main__ import main
from code2video.agent.build import Workflow
from code2video.agent.client import Comfy
from code2video.agent.work import Place
from code2video.media import MediaResolver
from tests import film_example as F
from tests.prompts import register_nodes
from tests.test_mcp import Client

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "api"


@pytest.fixture
def place(comfy_session, monkeypatch):
    register_nodes()
    import folder_paths
    base = Path(Client(comfy_session)("guide")["server"]["input_folder"]).parent
    roots = {k: base / k for k in ("input", "output", "temp")}
    for k, d in roots.items():
        monkeypatch.setattr(folder_paths, f"{k}_directory", str(d))
    return Place(MediaResolver(roots, allow_files=False), comfy_session.url, True, say=pytest.fail)


def piece(text="Hello there", **inputs) -> dict:
    wf = Workflow(320, 180, fps=10)
    title = wf.TextLayer(text=text, size=0.2, color="#ffffff", **inputs).Transform(y=0.5)
    wf.composition([wf.BackgroundLayer(fill="#102030"), title], duration=1.0)
    return wf.prompt()


@pytest.mark.native_only
def test_check_returns_every_finding_as_data(place, tmp_path):
    b = brief.read({"copy": ["Hello there", "Buy now"], "format": {"duration": 2}}, place.resolver.resolve)
    done = work.check(piece(), place, brief=b)
    assert done.ok and done.look.backend == "native" and done.composition["canvas"]["width"] == 320
    assert [f.problem for f in done.brief] == ["duration is 1, the brief asks for 2", "\"Buy now\" is not on screen"]
    assert done.findings == done.structure + done.look.findings + done.brief
    assert {"level", "t", "where", "problem", "fix"} == set(done.findings[0].to_json())
    work.save_check(done, tmp_path / "out")
    assert json.loads((tmp_path / "out" / "look.json").read_text(encoding="utf-8"))["brief"][0]["level"] == "error"
    assert json.loads((tmp_path / "out" / "composition.json").read_text(encoding="utf-8")) == done.composition


@pytest.mark.neutral
def test_check_stops_at_what_is_wrong_before_it_draws(place):
    wf = piece()
    wf["text1"]["inputs"]["colour"] = "#fff"
    done = work.check(wf, place)
    assert not done.ok and done.composition is None and "did you mean color" in done.findings[0].problem
    assert done.findings[0].where == "node text1 (C2V_TextLayer)"
    code = {"1": {"class_type": "C2V_CodeLayer", "inputs": {"code": "function renderAt(t) { const = 1 }"}},
            "2": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 64, "fps": 30, "duration": 1,
                                                              "background": "#000000", "layers.layer0": ["1", 0]}}}
    limited = work.check(code, place, brief={"code_layers": 0})
    assert "this task allows 0" in limited.findings[0].problem and not limited.ok
    broken = work.check(code, place)
    assert not broken.ok and broken.look is None
    assert any(f.level == "error" and f.problem.startswith("code: SyntaxError") for f in broken.findings)


@pytest.mark.neutral
def test_problems_lists_all_the_builder_would_refuse():
    wf = piece()
    assert workflow.problems(wf) == []
    wf["text1"]["inputs"] |= {"font": "Comic Sans", "colour": "#fff"}
    wf["transform1"]["inputs"]["x"] = "left"
    wf["9"] = {"class_type": "C2V_TextLayr", "inputs": {}}
    wf["10"] = {"class_type": "ImageScale", "inputs": {}}
    wf["11"] = {"class_type": "C2V_Group", "inputs": {}}
    found = {f.where: f.problem for f in workflow.problems(wf)}
    assert "has no input 'colour'" in found["node text1 (C2V_TextLayer)"]
    assert "takes a number, got 'left'" in found["node transform1 (C2V_Transform)"]
    assert "did you mean C2V_TextLayer" in found["node 9 (C2V_TextLayr)"]
    assert "layers needs at least 1 item" in found["node 11 (C2V_Group)"] and len(found) == 4
    wf["transform1"]["inputs"]["target"] = ["gone", 0]
    assert any("links to node gone" in f.problem for f in workflow.problems(wf))
    loop = {"1": {"class_type": "C2V_Transform", "inputs": {"target": ["2", 0]}},
            "2": {"class_type": "C2V_Transform", "inputs": {"target": ["1", 0]}}}
    assert any("loop of links" in f.problem for f in workflow.problems(loop))


@pytest.mark.native_only
def test_frames_and_renders_return_files(place, tmp_path):
    wf = piece("Frames and renders")
    r = work.frames(wf, place, tmp_path / "sheet.png", times=[0.5, 0.2, 0.5], each=tmp_path)
    assert r.times == [0.2, 0.5] and r.sheet.is_file() and len(r.frames) == 2 and r.page_errors == []
    drawn = work.render(wf, place, quality="draft", sheet=tmp_path / "r.jpg")
    assert drawn.video == place.resolver.roots["output"] / "code2video" / drawn.item["filename"]
    assert drawn.item["filename"].endswith(".mp4") and (drawn.item["subfolder"], drawn.item["type"]) == ("code2video", "output")
    assert drawn.sheet.is_file() and drawn.inspected["frames"] == 10 and drawn.sections[0]["reused"] is False
    again = work.render(wf, place, quality="draft", sheet=tmp_path / "r.jpg")
    assert again.video == drawn.video and again.drawn == [] and "quality" not in wf["render"]["inputs"]


@pytest.mark.native_only
def test_one_section_of_a_film(place, tmp_path, comfy_session, capsys):
    F.write_media(place.resolver.roots["input"], 10.0)
    wf = F.build(0.8).prompt(render=False)
    parts = workflow.sections(wf)
    assert [(p["n"], p["start"], p["end"]) for p in parts] == [(1, 0, 0.8), (2, 0.8, 1.6), (3, 1.6, 2.4), (4, 2.4, 3.2)]
    r = work.render(wf, place, quality="draft", section="3", sheet=tmp_path / "s.jpg")
    assert [s["n"] for s in r.sections] == [3] and r.video.name.startswith("film_s3") and r.inspected["frames"] == 24
    whole = work.render(wf, place, quality="draft", sheet=tmp_path / "f.jpg")
    assert [s["reused"] for s in whole.sections] == [False, False, True, False]
    assert whole.inspected["frames"] == 96
    done = work.check(wf, place, section=parts[1]["name"], step=0.5)
    assert done.composition["canvas"]["duration"] == 0.8 and done.span is None
    with pytest.raises(ValueError, match="the film's sections are 1 "):
        work.check(wf, place, section="9")
    p = work.film_payload(wf, place, "water", "Water", video=whole.item)
    assert p["duration"] == 3.2 and p["video"]["filename"].endswith(".mp4") and p["workflow"] == wf
    (tmp_path / "film.json").write_text(json.dumps(wf), encoding="utf-8")
    assert main(["render", str(tmp_path / "film.json"), "--url", comfy_session.url, "--quality", "draft"]) == 0
    assert "rendered 0: none" in capsys.readouterr().out
    assert (tmp_path / "c2v-out" / "render.mp4").read_bytes() == whole.video.read_bytes()


@pytest.mark.native_only
def test_sections_have_the_length_of_what_they_render(place):
    wf = Workflow(320, 180, fps=10)
    renders = []
    for k in range(3):
        with wf.part(f"part {k + 1}"):
            c = wf.composition([wf.TextLayer(text=f"Part {k + 1}", size=0.2, start=k // 2, duration=2 - k // 2)],
                               duration=0.0 if k == 1 else 2.0)
            renders.append(wf.RenderComposition(composition=c.MotionBlur(samples=2) if k == 0 else c))
    wf.film(renders)
    p = wf.prompt(render=False)
    assert [(s["start"], s["end"]) for s in work.film_parts(p, place)] == [(0, 2), (2, 4), (4, 6)]
    assert workflow.sections(p)[0]["end"] == 2
    b = {"copy": ["Part 1", "Part 2", "Part 3"], "timing": [{"text": "Part 3", "from": 4, "to": 6}]}
    assert any("Part 3" in f.where for f in work.check(p, place, section="3", brief=b).brief)


def captioned(param_values=None) -> dict:
    params = {"who": {"type": "string", "default": "I"}, "ink": {"type": "color", "default": "#ffffff"}}
    wf = {"1": {"class_type": "C2V_CompositionParams", "inputs": {"params": json.dumps(params)}},
          "2": {"class_type": "C2V_TextLayer", "inputs": {"text": "{{who}}", "size": 0.4, "color": "{{ink}}"}},
          "3": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 10, "duration": 1.0, "background":
                                                            "#000000", "layers.layer0": ["2", 0], "params": ["1", 0]}},
          "4": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["3", 0], "quality": "draft"}}}
    if param_values is not None:
        wf["4"]["inputs"]["param_values"] = param_values
    return wf


def pictures(wf, place, out, values=None) -> dict:
    from code2video.preview import engine as E

    def first(path):
        with av.open(str(path)) as c:
            return next(c.decode(video=0)).to_ndarray(format="rgb24")
    wf = work.film_of(wf, place).lay(values).wf
    video = work.render(wf, place, sheet=out / "r.jpg")
    p = work.film_payload(wf, place, "f", "F", video=video.item)
    url = urlsplit(p["poster"]["url"])
    c = E.get(url.path.split("/")[4])
    frames = work.frames(wf, place, out / "s.png", times=[0], each=out)
    alone = work.render_composition(wf, place, sheet=out / "c.jpg")
    look = work.check(wf, place).look
    made = {"render": first(video.video), "alone": first(alone.video), "frames": np.asarray(Image.open(frames.frames[0]))[..., :3],
            "poster": asyncio.run(E.frame_array(c, E.Spec(0, c.width, c.height)))[..., :3]}
    return {"ink": {k: int((v.max(-1) > 128).sum()) for k, v in made.items()}, "payload": p,
            "text": next(iter(look.text_tracks.values()))[0][2]}


@pytest.mark.native_only
def test_a_film_has_the_values_of_its_render_node_everywhere(place, tmp_path):
    plain = pictures(captioned(), place, tmp_path)
    assert plain["payload"]["poster"]["t"] == 0 and plain["text"] == "I" and [f["value"] for f in plain["payload"]["fields"]] == ["I", "#ffffff"]
    own = pictures(captioned('{"who": "WWW"}'), place, tmp_path)
    laid = pictures(captioned('{"who": "I"}'), place, tmp_path, values={"who": "WWW"})
    linked = captioned(["5", 0]) | {"5": {"class_type": "PrimitiveString", "inputs": {"value": '{"who": "WWW"}'}}}
    done = work.film_payload(linked, place, "f", "F")
    for p in (own, laid):
        assert p["text"] == "WWW" and p["payload"]["fields"][0]["value"] == "WWW"
        assert min(p["ink"].values()) > 3 * max(plain["ink"].values())
        assert max(p["ink"].values()) - min(p["ink"].values()) < 0.1 * max(p["ink"].values())
    assert done["fields"] == own["payload"]["fields"] and done["poster"] == own["payload"]["poster"]
    again = work.film_payload(laid["payload"]["workflow"], place, "f", "F")
    assert again["fields"] == laid["payload"]["fields"] and again["poster"] == laid["payload"]["poster"]
    with pytest.raises(ValueError, match=r"node 4 \(C2V_RenderComposition\) param_values: not valid JSON"):
        work.check(captioned("{who"), place)


@pytest.mark.native_only
def test_two_sections_of_one_composition_have_the_values_of_their_own_render_nodes(place, tmp_path):
    wf = captioned('{"who": "I"}')
    wf |= {"5": {"class_type": "C2V_RenderComposition", "_meta": {"part": "two"}, "inputs": {
        "composition": ["3", 0], "quality": "draft", "param_values": '{"who": "WWW"}'}},
           "6": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["4", 0], "videos.video1": ["5", 0]}}}

    def ink(section):
        r = work.frames(wf, place, tmp_path / "s.png", section=section, times=[0], each=tmp_path)
        return int((np.asarray(Image.open(r.frames[0]))[..., :3].max(-1) > 128).sum())
    assert ink("two") > 3 * ink("1")
    assert next(iter(work.check(wf, place, section="2").look.text_tracks.values()))[0][2] == "WWW"
    p = work.film_payload(work.film_of(wf, place).lay({"5.who": "MMM"}).wf, place, "f", "F")
    assert [(f["node"], f["value"]) for f in p["fields"] if f["name"] == "who"] == [("4", "I"), ("5", "MMM")]


@pytest.mark.native_only
def test_values_reach_the_params_of_a_nested_composition(place, tmp_path):
    wf = captioned()
    del wf["4"]
    wf |= {"6": {"class_type": "C2V_Precomp", "inputs": {"composition": ["3", 0]}},
           "7": {"class_type": "C2V_Precomp", "inputs": {"composition": ["3", 0], "start": 1.2, "values": '{"who": "II"}'}},
           "8": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 10, "duration": 2.0, "background":
                                                             "#000000", "layers.layer0": ["6", 0], "layers.layer1": ["7", 0]}},
           "4": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["8", 0], "quality": "draft"}}}
    plain = pictures(wf, place, tmp_path)
    named = pictures(wf, place, tmp_path, values={"who": "WWW"})
    second = pictures(wf, place, tmp_path, values={"7.who": "WWW"})
    at = [(f["node"], f["name"], f["value"]) for f in plain["payload"]["fields"]]
    assert at == [("1", "who", "I"), ("1", "ink", "#ffffff"), ("7", "who", "II")]
    assert [f["value"] for f in named["payload"]["fields"]] == ["WWW", "#ffffff", "II"]
    assert [f["value"] for f in second["payload"]["fields"]] == ["I", "#ffffff", "WWW"]
    assert named["text"] == "WWW" and min(named["ink"].values()) > 3 * max(plain["ink"].values())
    assert second["text"] == "I" and second["ink"] == plain["ink"]


@pytest.mark.neutral
def test_deliveries_are_numbered_and_carry_their_workflow(tmp_path, monkeypatch):
    from code2video.agent import video
    (tmp_path / "r.mp4").write_bytes(b"film")
    monkeypatch.setattr(video, "inspect", lambda p: {"problems": []})
    a = work.deliver(tmp_path / "r.mp4", tmp_path / "out" / "ad.mp4", workflow={"1": {"class_type": "X", "inputs": {}}})
    b = work.deliver(tmp_path / "r.mp4", tmp_path / "out" / "ad.mp4", workflow={})
    assert [p.name for p in (a.video, b.video)] == ["ad_v1.mp4", "ad_v2.mp4"]
    assert json.loads((tmp_path / "out" / "ad_v1.json").read_text(encoding="utf-8"))["1"]["class_type"] == "X"
    monkeypatch.setattr(video, "inspect", lambda p: {"problems": ["black frames"]})
    assert work.deliver(tmp_path / "r.mp4", tmp_path / "out" / "ad.mp4").problems == ["black frames"]
    assert len(list((tmp_path / "out").iterdir())) == 4


@pytest.mark.neutral
def test_cancel_by_tag_and_a_prompt_cancelled_elsewhere(monkeypatch):
    queue, posts = [[0, "a", {}, {"c2v_agent": "film-1"}, []], [1, "b", {}, {"c2v_agent": "film-2"}, []]], []

    def get(self, path, timeout=60):
        return json.dumps({"queue_running": queue[:1], "queue_pending": queue[1:]} if path == "/queue" else {}).encode()

    def post(self, path, data):
        posts.append((path, data))
        return {"prompt_id": "new"}
    monkeypatch.setattr(Comfy, "get", get)
    monkeypatch.setattr(Comfy, "post", post)
    assert work.cancel(Comfy("http://x", "film-2")) == {"b": "film-2"}
    assert posts == [("/queue", {"delete": ["b"]}), ("/interrupt", {"prompt_id": "b"})]
    stopped = {"messages": [["execution_interrupted", {"prompt_id": "a"}]]}
    assert client._exec_error(stopped) == "prompt a was cancelled"
    queue.clear()
    with pytest.raises(RuntimeError, match="prompt new was cancelled"):
        Comfy("http://x", "film-3").run({})
    assert posts[2][1]["extra_data"] == {"c2v_agent": "film-3"}


@pytest.mark.neutral
@pytest.mark.parametrize("status", ["success", "error"])
def test_a_stop_that_comes_too_late_keeps_the_finished_render(monkeypatch, status):
    looks, done = [], {"status": {"status_str": status}, "outputs": {"1": {}}}

    def get(self, path, timeout=60):
        looks.append(path)
        running = [[0, "new", {}, {}, []]] if len(looks) < 4 else []
        return json.dumps({"queue_running": running, "queue_pending": []} if path == "/queue" else {} if running else {"new": done}).encode()

    def beat(prompt):
        raise client.Stopped("the render was cancelled")
    monkeypatch.setattr(Comfy, "get", get)
    monkeypatch.setattr(Comfy, "post", lambda self, path, data: {"prompt_id": "new"})
    if status == "success":
        assert Comfy("http://x", beat=beat).run({}) == done
    else:
        with pytest.raises(client.Stopped):
            Comfy("http://x", beat=beat).run({})


@pytest.mark.neutral
def test_every_call_to_comfyui_has_the_api_prefix(monkeypatch, tmp_path):
    import io
    from code2video.agent import api_to_workflow
    seen = []

    def urlopen(req, timeout=0):
        seen.append(urlsplit(getattr(req, "full_url", req)).path)
        return io.BytesIO(b'{"name": "a.txt"}')
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    comfy, file = Comfy("http://x"), tmp_path / "a.txt"
    file.write_text("a", encoding="utf-8")
    comfy.get("/queue")
    comfy.cancel("p")
    comfy.fetch({"filename": "a.mp4"}, tmp_path / "a.mp4")
    comfy.upload(file)
    api_to_workflow.load_object_info("http://x")
    assert seen == ["/api/queue", "/api/queue", "/api/interrupt", "/api/view", "/api/upload/image", "/api/object_info"]
