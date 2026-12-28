from __future__ import annotations

import base64
import io
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image

from code2video import speech
from code2video.agent.build import Workflow
from code2video.render.backend import blender_available
from tests import film_example as F
from tests.native.api_frames import EXAMPLES
from tests.native.preview_media import example_media

pytestmark = [pytest.mark.native_only, pytest.mark.api]
TOOLS = ["guide", "nodes", "media", "film", "check", "frames", "render", "deliver", "cancel"]


class Refused(Exception):
    pass


class Client:
    def __init__(self, comfy):
        self.comfy, self.url, self.pictures = comfy, comfy.url + "/api/code2video/mcp", []

    def rpc(self, method: str, **params) -> dict:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        with urllib.request.urlopen(urllib.request.Request(self.url, body, {"Content-Type": "application/json"}), timeout=300) as r:
            return json.loads(r.read())

    def once(self, tool: str, **args) -> dict:
        r = self.rpc("tools/call", name=f"c2v_{tool}", arguments=args)["result"]
        text, *rest = r["content"]
        if r["isError"]:
            raise Refused(text["text"])
        self.pictures = [Image.open(io.BytesIO(base64.b64decode(c["data"]))) for c in rest]
        assert all(c["type"] == "image" and c["mimeType"] == "image/jpeg" for c in rest)
        return json.loads(text["text"])

    def __call__(self, tool: str, **args) -> dict:
        while (r := self.once(tool, **args)).get("state") == "running":
            pass
        return r

    def queued(self) -> list[str]:
        q = self.comfy.get_json("/queue")
        return [i[3].get("c2v_agent") for i in q["queue_running"] + q["queue_pending"]]


@pytest.fixture(scope="module")
def mcp(comfy_session):
    return Client(comfy_session)


def piece(text: str = "Hello there", seconds: float = 2.0, size: tuple[int, int] = (320, 180)) -> dict:
    return {"bg": {"class_type": "C2V_BackgroundLayer", "inputs": {
                "fill": {"type": "linear", "angle": 90, "stops": [[0, "#102030"], [1, "#305070"]]}}},
            "params": {"class_type": "C2V_CompositionParams", "inputs": {"params": {
                "title": {"type": "string", "default": text, "label": "Title"}}}},
            "title": {"class_type": "C2V_TextLayer", "inputs": {"text": "{{title}}", "size": 0.2, "color": "#ffffff"}},
            "title_in": {"class_type": "C2V_Enter", "inputs": {"layer": ["title", 0], "preset": "slideUp", "duration": 0.5}},
            "comp": {"class_type": "C2V_Composition", "inputs": {
                "width": size[0], "height": size[1], "fps": 10, "duration": seconds, "background": "#000000",
                "params": ["params", 0], "layers.layer0": ["bg", 0], "layers.layer1": ["title_in", 0]}}}


def errors(r: dict) -> list[str]:
    return [f["problem"] for f in r["findings"] if f["level"] == "error"]


def test_a_client_connects_and_sees_nine_tools(mcp):
    r = mcp.rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "1"})["result"]
    assert r["serverInfo"]["name"] == "code2video" and len(r["instructions"]) < 1500 and "c2v_guide" in r["instructions"]
    tools = mcp.rpc("tools/list")["result"]["tools"]
    assert [t["name"] for t in tools] == [f"c2v_{t}" for t in TOOLS]
    assert all(t["title"] and len(t["description"]) < 1024 and t["inputSchema"]["type"] == "object" for t in tools)
    hints = {t["name"][4:]: t["annotations"] for t in tools}
    assert [t for t in TOOLS if hints[t]["readOnlyHint"]] == ["guide", "nodes", "media"]
    assert [t for t in TOOLS if hints[t]["destructiveHint"]] == ["film"] and not any(h["openWorldHint"] for h in hints.values())
    for method in ("GET", "DELETE"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(mcp.url, method=method), timeout=30)
        assert e.value.code == 405
    if mcp.comfy.proc:
        entry = json.loads((mcp.comfy.base / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["code2video"]
        assert entry["type"] == "http" and entry["url"].endswith("/api/code2video/mcp")


def test_guide_and_nodes(mcp):
    start = mcp("guide")
    assert "## Work loop" in start["guide"] and not start["guide"].startswith("---")
    assert {"plan", "workflow", "brief"} <= set(start["topics"]) and "native" in start["server"]["renderers"]
    assert "class_type" in mcp("guide", topic="workflow")["text"]
    with pytest.raises(Refused, match="did you mean motion"):
        mcp("guide", topic="motionn")
    r = mcp("nodes", names=["TextLayer", "glow", "easings", "TextLayr"])
    assert "size" in [i["name"] for i in r["nodes"]["C2V_TextLayer"]["inputs"]]
    assert "radius" in r["nodes"]["glow"]["params"] and "easeOutCubic" in r["nodes"]["easings"]
    assert "TextLayer" in r["unknown"]["TextLayr"]
    assert "C2V_ChartLayer" in mcp("nodes", search="chart bar")["nodes"]
    assert "Masks and Mattes" in mcp("nodes", search="matte")["examples"]
    many = mcp("nodes", names=list(mcp("nodes")["nodes"]))
    assert many["call_again_with_names"] and len(json.dumps(many)) < 45000


def test_an_example_is_fetched_written_and_drawn(mcp):
    e = mcp("nodes", names=["example:Masks and Mattes"])
    assert e["example"] == "Masks and Mattes" and "matte" in e["shows"]
    assert errors(mcp("film", op="write", film="from-example", workflow=e["workflow"])) == []
    assert mcp("frames", film="from-example", times=[1.0])["page_errors"] == []
    with pytest.raises(Refused, match="did you mean Value Math"):
        mcp("nodes", names=["example:Value Maths"])
    with pytest.raises(Refused, match="one example per call"):
        mcp("nodes", names=["example:Value Math", "example:Spring"])
    both = mcp("nodes", names=["example:Value Math", "TextLayer"])
    assert both["example"] == "Value Math" and list(both["nodes"]) == ["C2V_TextLayer"]


def test_media_is_listed_with_its_measures(mcp, tmp_path):
    Image.new("RGB", (64, 48), (200, 30, 30)).save(tmp_path / "c2v_mcp_card.png")
    mcp.comfy.upload(tmp_path / "c2v_mcp_card.png")
    assert {"ref": "input:c2v_mcp_card.png", "kind": "image", "width": 64, "height": 48} in mcp("media")["files"]
    assert mcp("media", folder="c2v_mcp_card.png")["files"][0]["width"] == 64
    for outside in ("../user", "input:../user", "file:C:/", "input:C:/Windows"):
        with pytest.raises(Refused):
            mcp("media", folder=outside)


def test_a_film_is_written_checked_rendered_and_delivered(mcp):
    wrong = piece()
    wrong["title"]["inputs"]["colour"] = wrong["title"]["inputs"].pop("color")
    r = mcp("film", op="write", title="Hello, wörld!", workflow=wrong, brief={"copy": ["Hello there"], "format": {"duration": 2}})
    film = r["film"]
    assert film.startswith("hello-w-rld") and r["rev"] == 1 and "did you mean color" in errors(r)[0]
    with pytest.raises(Refused, match="at rev 1, not 9"):
        mcp("film", op="edit", film=film, rev=9, set={"title.size": 0.1})
    r = mcp("film", op="edit", film=film, rev=1, set={"title.colour": None, "title.color": "#ffffff"})
    assert errors(r) == [] and (r["width"], r["fps"], r["duration"]) == (320, 10, 2)
    assert [(f["name"], f["label"], f["value"]) for f in r["fields"]] == [("title", "Title", "Hello there")]
    got = mcp("film", op="get", film=film, nodes=["render", "bg"])["workflow"]
    assert got["render"]["inputs"]["composition"] == ["comp", 0] and json.loads(got["bg"]["inputs"]["fill"])["angle"] == 90
    check = mcp("check", film=film)
    assert check["state"] == "done" and {"level", "t", "where", "problem", "fix"} <= set(check["findings"][0])
    seen = mcp("frames", film=film, times=[0.2, 1.5], each=True)
    assert seen["times"] == [0.2, 1.5] and len(mcp.pictures) == 3 and max(mcp.pictures[0].size) <= 1568
    assert mcp.pictures[1].size == (320, 180)
    with pytest.raises(Refused, match="no render of its present version"):
        mcp("deliver", film=film)
    made = mcp("render", film=film, quality="draft")
    assert made["checks"]["frames"] == 20 and len(mcp.pictures) == 1 and mcp.comfy.get(made["video"]["url"])[4:8] == b"ftyp"
    assert made["video"]["filename"].startswith("Hello, wörld!_0")
    first = mcp("deliver", film=film)
    assert first["delivered"]["filename"] == "Hello, wörld!_v1.mp4" and first["workflow"] == "Code2Video/Hello, wörld!.json"
    data = mcp.comfy.get(first["delivered"]["url"])
    r = mcp("film", op="edit", film=film, rev=2, values={"title": "Hello again"})
    assert r["fields"][0]["value"] == "Hello again"
    with pytest.raises(Refused, match="no render of its present version"):
        mcp("deliver", film=film)
    mcp("render", film=film, quality="draft")
    assert mcp("deliver", film=film)["delivered"]["filename"] == "Hello, wörld!_v2.mp4"
    assert mcp.comfy.get(first["delivered"]["url"]) == data
    assert mcp("film", op="list")["films"][-1]["film"]
    graph = mcp.comfy.get_json("/userdata/workflows%2FCode2Video%2FHello%2C%20w%C3%B6rld!.json")
    assert {"C2V_TextLayer", "C2V_RenderComposition"} <= {n["type"] for n in graph["nodes"]}


def test_a_value_the_film_cannot_hold_is_refused_and_nothing_is_stored(mcp):
    r = mcp("film", op="write", film="held", workflow=piece("Held", 1.0))
    for values, said in (({"nope": 1}, "no such field; its fields: params.title"), ({"titel": "x"}, "did you mean title"),
                         ({"title": 4}, "must be a string"), ({"title": "Kept", "nope": 1}, "no such field")):
        with pytest.raises(Refused, match=said):
            mcp("film", op="edit", film="held", rev=1, values=values)
        with pytest.raises(Refused, match=said):
            mcp("film", op="write", film="held", rev=1, workflow=piece(), values=values)
    now = mcp("film", op="get", film="held")
    assert now["rev"] == 1 and "nope" not in json.dumps(now["workflow"]) and "Held" in json.dumps(now["workflow"])
    r = mcp("film", op="edit", film="held", rev=1, set={"render.param_values": {"nope": 1}})
    found = next(f for f in r["findings"] if f["level"] == "error")
    assert found["where"] == "node render (C2V_RenderComposition)" and '{"render.nope": null}' in found["fix"] and len(r["fields"]) == 1
    assert mcp("check", film="held")["findings"][0]["fix"] == found["fix"]
    for tool in ("frames", "render"):
        with pytest.raises(Refused, match="render.nope"):
            mcp(tool, film="held")
    r = mcp("film", op="edit", film="held", rev=2, values={"nope": None})
    assert errors(r) == [] and mcp("frames", film="held", times=[0.5])["times"] == [0.5]


@pytest.mark.parametrize("change, said", [
    ({"set": {"comp.layers.layer0": None, "comp.layers.layer1": None}}, "layers needs at least 1 item"), ({"remove": ["comp"]}, "links to node comp, which is not"),
    ({"set": {"comp.layers.layer1": ["title_in", 3]}}, "which has outputs 0..0"),
    ({"set": {"title_in.layer": ["title_in", 0]}}, "loop of links")])
def test_a_broken_film_is_told_by_every_tool(mcp, change, said):
    now = mcp("film", op="list")["films"]
    rev = next((f["rev"] for f in now if f["film"] == "broken"), None)
    r = mcp("film", op="write", film="broken", workflow=piece(), **({"rev": rev} if rev else {}))
    r = mcp("film", op="edit", film="broken", rev=r["rev"], **change)
    check = mcp("check", film="broken")
    assert any(said in e for e in errors(r)) and any(said in e for e in errors(check)) and check["clean"] is False
    for tool in ("frames", "render"):
        with pytest.raises(Refused, match=said):
            mcp(tool, film="broken")


def test_every_fault_of_a_film_is_in_one_answer(mcp):
    node = lambda ct, **inputs: {"class_type": f"C2V_{ct}", "inputs": inputs}  # noqa: E731
    wf = {**piece(), "axis": node("3DScriptModel", script="a = cyl(0.1,0.2,axis=0)"), "word": node("3DScriptModel", script="b = nothing(3)"),
          "cam": node("3DCamera"), "pan": node("Animate", target=["cam", 0], property="params.nope", value_json="1"),
          "scene": node("3DScene", **{"objects.object0": ["axis", 0], "objects.object1": ["word", 0], "objects.object2": ["pan", 0]}),
          "grow": node("Animate", target=["bg", 0], property="params.nonsense", value_json="1")}
    wf["comp"]["inputs"] |= {"layers.layer0": ["grow", 0], "layers.layer2": ["scene", 0]}
    hits = {"node axis (C2V_3DScriptModel)": "invalid axis", "node word (C2V_3DScriptModel)": "unknown function 'nothing'",
            "node pan (C2V_Animate)": "params.nope", "node grow (C2V_Animate)": "no param 'nonsense'"}
    r = mcp("film", op="write", film="faults", workflow=wf)
    found = {f["where"]: f["problem"] for f in r["findings"] if f["level"] == "error"}
    assert found.keys() == hits.keys() and all(said in found[where] for where, said in hits.items())
    wf["late"] = node("TextLayer", text="x", size=0.1, colour="#fff")
    wf["gone"] = node("Transform", target=["nobody", 0])
    wf["comp"]["inputs"] |= {"layers.layer3": ["late", 0], "layers.layer4": ["gone", 0]}
    r = mcp("film", op="write", film="faults", rev=1, workflow=wf)
    assert {f["where"].split(" ")[1] for f in r["findings"]} == {"axis", "word", "pan", "grow", "late", "gone"}


def test_the_editors_run_of_a_film_reuses_the_agents_render(mcp):
    mcp("film", op="write", film="rerun", workflow=piece("Again", 1.0))
    made = mcp("render", film="rerun", quality="final")["video"]
    wf = mcp("film", op="get", film="rerun")["workflow"]
    for n in wf.values():
        given = mcp.comfy.get_json(f"/object_info/{n['class_type']}")[n["class_type"]]["input"].get("optional") or {}
        for name, (kind, *more) in given.items():
            if kind in ("STRING", "FLOAT", "INT", "BOOLEAN", "COMBO") and name != "editor":
                n["inputs"].setdefault(name, more[0]["default"])
    assert wf["title"]["inputs"]["align"] == "center"
    assert mcp.comfy.run(wf)["outputs"]["render"]["images"][0]["filename"] == made["filename"]


def test_a_delivered_workflow_renders_at_the_quality_that_was_delivered(mcp):
    mcp("film", op="write", film="fine", workflow=piece("Fine", 1.0))
    made = mcp("render", film="fine", quality="high")["video"]
    url = mcp("deliver", film="fine")["delivered"]["url"]
    run = mcp.comfy.run(json.loads(mcp.comfy.get(url.replace(".mp4", ".json"))))
    assert run["outputs"]["render"]["images"][0]["filename"] == made["filename"]


def boxes() -> dict:
    wf = piece("Boxes", 0.5) | {"cam": {"class_type": "C2V_3DCamera", "inputs": {"position_z": 5}}, "lamp": {"class_type": "C2V_3DLights", "inputs": {"light": "directional"}}}
    for i, engine in enumerate(("pygfx", "raycast")):
        wf[f"box{i}"] = {"class_type": "C2V_3DPrimitive", "inputs": {"shape": "box", "width": 1, "height": 1, "rotation_y": 30, "color": "#e07a5f"}}
        wf[f"scene{i}"] = {"class_type": "C2V_3DScene", "inputs": {
            "engine": engine, "samples": 4, "width": 0.5, **{f"objects.object{k}": [n, 0] for k, n in enumerate((f"box{i}", "cam", "lamp"))}}}
        wf["comp"]["inputs"][f"layers.layer{i + 2}"] = [f"scene{i}", 0]
    return wf


@pytest.mark.parametrize("engine", ["raycast", pytest.param("blender", marks=pytest.mark.skipif(not blender_available(), reason="no Blender"))])
def test_one_engine_draws_the_3d_scenes_of_a_render_and_the_film_stays(mcp, engine):
    name = f"boxes-{engine}"
    wf = mcp("film", op="write", film=name, workflow=boxes()) and mcp("film", op="get", film=name)["workflow"]
    own, over = mcp("render", film=name, quality="draft"), mcp("render", film=name, quality="draft", engine_3d=engine)
    assert (own["engine_3d"], over["engine_3d"]) == ("per_scene", engine) and own["video"] != over["video"]
    looks = [mcp("frames", film=name, times=[0], **a) and np.asarray(mcp.pictures[0], int) for a in ({}, {"engine_3d": engine})]
    assert (looks[0] != looks[1]).any() and mcp("film", op="get", film=name)["workflow"] == wf
    done = mcp("deliver", film=name, accept="boxes")
    assert f"engine_3d per_scene -> {engine}" in done["changed_in_the_workflow"]
    sent = json.loads(mcp.comfy.get(done["delivered"]["url"].replace(".mp4", ".json")))
    assert [sent[f"scene{i}"]["inputs"]["engine"] for i in (0, 1)] == ["pygfx", "raycast"]
    assert mcp.comfy.run(sent)["outputs"]["render"]["images"][0]["filename"] == over["video"]["filename"]


def test_a_workflow_the_user_changed_is_kept(mcp):
    mcp("film", op="write", film="kept", workflow=piece("Kept", 1.0))
    mcp("render", film="kept", quality="draft")
    assert mcp("deliver", film="kept")["workflow"] == "Code2Video/kept.json"
    assert "kept" not in mcp("deliver", film="kept")
    body = json.dumps({"mine": True}).encode()
    urllib.request.urlopen(urllib.request.Request(
        mcp.comfy.url + "/userdata/workflows%2FCode2Video%2Fkept.json?overwrite=true", body, method="POST"), timeout=30)
    r = mcp("deliver", film="kept")
    assert r["workflow"] == "Code2Video/kept (2).json" and "Code2Video/kept.json" in r["kept"]
    assert mcp.comfy.get_json("/userdata/workflows%2FCode2Video%2Fkept.json") == {"mine": True}
    assert mcp("deliver", film="kept")["workflow"] == "Code2Video/kept (2).json"


def test_a_film_of_sections_renders_what_changed(mcp, tmp_path):
    F.write_media(tmp_path, 10.0)
    F.save(tmp_path / "c2v_mcp_film.json")
    (tmp_path / "c2v_mcp_film.json").write_text(json.dumps(F.build(1.0).prompt(render=False)), encoding="utf-8")
    for f in tmp_path.iterdir():
        mcp.comfy.upload(f)
    for bad in ("input:../user/x.json", "output:x.json", "file:C:/x.json"):
        with pytest.raises(Refused):
            mcp("film", op="write", film="water", src=bad)
    r = mcp("film", op="write", film="water", src="input:c2v_mcp_film.json")
    assert [(s["n"], s["start"], s["end"]) for s in r["sections"]] == [(1, 0, 1), (2, 1, 2), (3, 2, 3), (4, 3, 4)]
    checked = mcp("check", film="water")
    assert [x["section"] for x in checked["looked_at"]] == [1, 2, 3, 4]
    part = mcp("check", film="water", range=[1.5, 2.5])
    assert [x["section"] for x in part["looked_at"]] == [2, 3]
    assert mcp("frames", film="water", times=[0.5, 2.5])["times"] == [0.5, 2.5]
    assert len(mcp("frames", film="water", section=2, n=3)["times"]) == 3
    assert [s["rendered"] for s in mcp("render", film="water", quality="draft")["sections"]] == [True] * 4
    third = mcp("film", op="get", film="water", section=3)
    head = next(k for k, n in third["workflow"].items() if n["class_type"] == "C2V_TextLayer")
    mcp("film", op="edit", film="water", rev=third["rev"], set={f"{head}.text": "03  Changed"})
    again = mcp("render", film="water", quality="draft")
    assert [s["rendered"] for s in again["sections"]] == [False, False, True, False] and again["video"]["filename"].startswith("water_0")
    assert mcp("deliver", film="water", accept="a quiet ledger")["delivered"]["filename"] == "water_v1.mp4"


def test_a_film_of_no_measured_kind_is_held_to_no_range(mcp):
    for name, brief in (("quiet", {}), ("sting", {"category": "logo-sting"})):
        mcp("film", op="write", film=name, workflow=piece("Hello", 14), brief=brief)
        assert "kind" not in mcp("check", film=name)
        made = mcp("render", film=name, quality="draft")
        assert "category" in made["not_compared"] and made["checks"]["frozen_s"] and made["checks"]["problems"] == []
        assert mcp("deliver", film=name)["delivered"]["filename"] == f"{name}_v1.mp4"
    mcp("film", op="write", film="long-title", workflow=piece("Hello", 14), brief={"category": "title"})
    made = mcp("render", film="long-title", quality="draft")
    assert made["checks"]["problems"][0].startswith("no change for 4.4 s") and "has not looked" in made["not_compared"]["final_hold"]
    with pytest.raises(Refused, match="no change for 4.4 s"):
        mcp("deliver", film="long-title")


def test_two_agents_on_two_films(mcp):
    a, b = Client(mcp.comfy), Client(mcp.comfy)
    a("film", op="write", film="agent-a", workflow=piece("Alpha", 60, (1920, 1080)))
    b("film", op="write", film="agent-b", workflow=piece("Beta", 1))
    assert a.once("render", film="agent-a", wait=2)["state"] == "running"
    assert b.once("render", film="agent-b", wait=1)["state"] == "running"
    assert a.once("render", film="agent-a", wait=1)["state"] == "running" and sorted(a.queued()) == ["film agent-a", "film agent-b"]
    t0 = time.monotonic()
    assert b("frames", film="agent-b", times=[0.5])["state"] == "done" and time.monotonic() - t0 < 30
    assert "film agent-a" in a.queued()
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(a, "render", film="agent-a")
        time.sleep(1)
        assert [s["what"] for s in b("cancel", film="agent-a")["stopped"]] == ["render"]
        with pytest.raises(Refused, match="was cancelled"):
            waiting.result(60)
    assert b("render", film="agent-b")["checks"]["frames"] == 10 and a.queued() == []
    assert b("cancel", film="agent-b")["stopped"] == []


def test_a_film_with_the_output_of_another_node_is_checked_and_drawn(mcp):
    wf = piece("Scaled", 1.0)
    wf["red"] = {"class_type": "EmptyImage", "inputs": {"width": 16, "height": 16, "batch_size": 1, "color": 0xff0000}}
    wf["big"] = {"class_type": "ImageScale", "inputs": {"image": ["red", 0], "upscale_method": "area", "width": 64, "height": 64,
                                                        "crop": "disabled"}}
    wf["card"] = {"class_type": "C2V_ImageLayer", "inputs": {"image": ["big", 0], "width": 1.0, "height": 1.0, "fit": "fill"}}
    wf["comp"]["inputs"]["layers.layer1"] = ["card", 0]
    assert errors(mcp("film", op="write", film="scaled", workflow=wf)) == []
    assert errors(mcp("check", film="scaled")) == []
    mcp("frames", film="scaled", times=[0.5], each=True)
    r, g, b = mcp.pictures[1].getpixel((160, 90))
    assert r > 200 and g < 50 and b < 50


def test_a_new_version_stops_the_render_of_the_old_one(mcp):
    mcp("film", op="write", film="again", workflow=piece("One", 60, (1920, 1080)))
    assert mcp.once("render", film="again", wait=1)["state"] == "running"
    mcp("film", op="edit", film="again", rev=1, set={"comp.duration": 1})
    assert mcp("render", film="again")["checks"]["frames"] == 10 and mcp.queued() == []


def test_errors_say_what_to_do(mcp):
    for args, match in ((dict(op="write", film="../x", workflow=piece()), "letters, digits"),
                        (dict(op="write", film="x"), "workflow .* or as src"),
                        (dict(op="write", film="x", workflow={"nodes": []}), "editor's format"),
                        (dict(op="write", film="x", workflow={"1": {"class_type": "C2V_CodeLayer", "inputs": {
                            "code": "@file:../../secret"}}}), "write the text of that file"),
                        (dict(op="get", film="nope"), "no film 'nope'"), (dict(op="get", film="x", noods=[]), "did you mean nodes"),
                        (dict(op="tidy"), "is not one of")):
        with pytest.raises(Refused, match=match):
            mcp("film", **args)
    with pytest.raises(Refused, match="film is required"):
        mcp("render")
    assert "unknown tool" in mcp.rpc("tools/call", name="c2v_run", arguments={})["error"]["message"]
    r = mcp("film", op="write", film="no-comp", workflow={"1": {"class_type": "C2V_TextLayer", "inputs": {
        "text": "x", "size": 0.1, "color": "#fff"}}})
    assert "no C2V_Composition" in errors(r)[0]
    r = mcp("film", op="write", film="no-media", workflow={
        "1": {"class_type": "C2V_ImageLayer", "inputs": {"src": "gone.png"}},
        "2": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 64, "fps": 10, "duration": 1, "background": "#000000",
                                                         "layers.layer0": ["1", 0]}}})
    assert "gone.png" in errors(r)[0]


def test_what_the_builder_saves_is_what_the_endpoint_takes(mcp):
    wf = Workflow(320, 180, fps=10)
    wf.composition([wf.TextLayer(text="Built", size=0.2)], duration=1)
    assert errors(mcp("film", op="write", film="built", workflow=wf.prompt())) == []


def test_a_script_sends_its_workflow_itself(mcp, tmp_path):
    script = tmp_path / "sent.py"
    script.write_text(f"from code2video.agent.build import Workflow\nwf = Workflow(320, 180, fps=10, url={mcp.comfy.url!r})\n"
                      "wf.composition([wf.TextLayer(text='Sent', size=0.2)], duration=1)\nwf.save('input:code2video/sent/workflow.json')\n", encoding="utf-8")
    exec(compile(script.read_text(encoding="utf-8"), str(script), "exec"), {})
    r = mcp("film", op="write", film="sent", src="input:code2video/sent/workflow.json")
    assert errors(r) == [] and r["script"]["file"].endswith("sent_rev1.py")


def test_a_media_file_is_not_a_form_field(mcp, tmp_path):
    Image.new("RGB", (64, 48), (200, 30, 30)).save(tmp_path / "c2v_mcp_card.png")
    mcp.comfy.upload(tmp_path / "c2v_mcp_card.png")
    wf = piece("Clip", 1.0)
    wf["clip"] = {"class_type": "C2V_ImageLayer", "inputs": {"src": "{{file}}"}}
    wf["comp"]["inputs"]["layers.layer1"] = ["clip", 0]
    r = mcp("film", op="write", film="clip", workflow=wf)
    assert "cannot take a form value" in errors(r)[0] and "Load Image" in errors(r)[0]
    wf["clip"]["inputs"]["src"] = "c2v_mcp_card.png"
    wf["swap"] = {"class_type": "C2V_Animate", "inputs": {"target": ["clip", 0], "property": "params.src", "value_json": '{"$param": "title"}'}}
    wf["comp"]["inputs"]["layers.layer1"] = ["swap", 0]
    r = mcp("film", op="write", film="clip", rev=r["rev"], workflow=wf)
    assert "params.src is a media file" in errors(r)[0]


def test_keys_made_by_text_nodes_are_there_before_a_run(mcp):
    wf = piece("Keys", 1.0)
    wf["text"] = {"class_type": "StringConcatenate", "inputs": {"string_a": "0: 0", "string_b": "1: 1", "delimiter": "\n"}}
    wf["keys"] = {"class_type": "C2V_Keyframes", "inputs": {"keys": ["text", 0]}}
    wf["fade"] = {"class_type": "C2V_Animate", "inputs": {"target": wf["comp"]["inputs"]["layers.layer1"], "property": "opacity", "value": ["keys", 0]}}
    wf["comp"]["inputs"]["layers.layer1"] = ["fade", 0]
    r = mcp("film", op="write", film="keys", workflow=wf)
    assert errors(r) == [] and r["duration"] == 1


def charted(data: str, title: str) -> dict:
    wf = piece(title, 1.0)
    wf["csv"] = {"class_type": "TestText", "inputs": {"text": data}}
    wf["chart"] = {"class_type": "C2V_ChartLayer", "inputs": {"data": ["csv", 0], "chart": "bar", "width": 0.8, "height": 0.6,
                                                                  "entrance": "none"}}
    wf["comp"]["inputs"]["layers.layer1"] = ["chart", 0]
    return wf


def test_a_film_whose_node_reads_a_queued_text_is_judged_on_the_text(mcp):
    r = mcp("film", op="write", film="charted", workflow=charted("name,value\nNorth,3\nSouth,5", "Charted"))
    assert errors(r) == [] and "duration" not in r
    assert "node csv (TestText)" in [f["where"] for f in r["findings"]] and [f["name"] for f in r["fields"]] == ["title"]
    seen = mcp("frames", film="charted", times=[0.9], each=True)
    assert seen["times"] == [0.9] and len(mcp.pictures[1].getcolors(1 << 20)) > 50
    mcp("film", op="write", film="charted-2", workflow=charted("name,value\nEast,4\nWest,7", "Charted 2"))
    assert errors(mcp("check", film="charted-2")) == []


def test_a_real_fault_beside_a_queued_node_is_told(mcp):
    wf = charted("", "Faulty")
    r = mcp("film", op="write", film="faulty", workflow=wf)
    assert errors(r) == []
    for tool in ("check", "frames"):
        with pytest.raises(Refused, match="C2V_ChartLayer.* failed: .*chart data is empty"):
            mcp(tool, film="faulty")
    wf["chart"]["inputs"]["data"] = ""
    del wf["csv"]
    r = mcp("film", op="write", film="faulty", rev=r["rev"], workflow=wf)
    assert "chart data is empty" in errors(r)[0]
    assert errors(mcp("check", film="faulty")) == errors(r)
    with pytest.raises(Refused, match="C2V_ChartLayer.* failed: .*chart data is empty"):
        mcp("frames", film="faulty")


def test_a_transcription_is_checked_and_drawn_before_any_render(mcp):
    if not speech.whisper_available() or "base" not in speech.whisper_models():
        pytest.skip("no whisper base checkpoint on this machine")
    for f in example_media():
        mcp.comfy.upload(f)
    for tool, args in (("frames", {"times": [1.0]}), ("check", {})):
        wf = json.loads((EXAMPLES / "transcribe.json").read_text(encoding="utf-8"))
        wf["2"]["inputs"]["prompt"] = f"Spoken for {tool}."
        assert errors(mcp("film", op="write", film=f"spoken-{tool}", workflow=wf)) == []
        r = mcp(tool, film=f"spoken-{tool}", **args)
        assert r["state"] == "done" and errors({"findings": r.get("findings", [])}) == []


def test_every_tool_names_the_node_of_a_finding(mcp):
    from tests.test_agent_fixes import scene_film
    wf = scene_film(dim={"class_type": "C2V_Animate", "inputs": {"target": ["sun", 0], "property": "params.width", "value": ["k", 0]}})
    wf["scene"]["inputs"]["objects.object1"] = ["dim", 0]
    for r in (mcp("film", op="write", film="named", workflow=wf), mcp("check", film="named")):
        assert [(f["where"], "'params.width' is no property" in f["problem"]) for f in r["findings"] if f["level"] == "error"] == [
            ("node dim (C2V_Animate), layers[0].params.objects[1].chain[0].params.property", True)]
    for tool, ask in (("frames", {"times": [0]}), ("check", {"scene": "check"}), ("check", {"scene": "facts ball"}), ("render", {})):
        with pytest.raises(Refused, match=r"node dim \(C2V_Animate\) failed: .*property: 'params.width' is no property"):
            mcp(tool, film="named", **ask)
    small = {"class_type": "C2V_TextLayer", "inputs": {"text": "tiny", "size": 0.006, "color": "#ffffff"}}
    wf = {"t": small, "g": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["t", 0]}}, "comp": {**scene_film()["comp"]}}
    wf["comp"]["inputs"] = {**wf["comp"]["inputs"], "layers.layer0": ["g", 0]}
    for r in (mcp("film", op="write", film="tiny", workflow=wf), mcp("check", film="tiny")):
        assert [f["where"].split(" text")[0] for f in r["findings"] if "too small" in f["problem"]] == ["node t (C2V_TextLayer), layers[0/0]"]
