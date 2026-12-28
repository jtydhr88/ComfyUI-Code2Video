from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import av
import numpy as np
import pytest

from code2video import media
from code2video.agent import workflow
from code2video.agent.client import Stopped
from code2video.catalogue import _comfy_on_path, catalogue, preset_tables
from code2video.schema.presets import presets
from code2video.schema.validate import validate
from code2video.vendor.agentkit import shared_tools
from tests.prompts import composition

_comfy_on_path()
from code2video.preview.fields import Film as FieldFilm  # noqa: E402
from code2video.mcp import args, connect, editing, films, guide, jobs, nodes, server, tools  # noqa: E402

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
    return tmp_path


def test_arguments_are_checked_against_the_schema():
    assert args.checked(SCHEMA, {"film": 3, "n": 2.0, "workflow": '{"1": {}}', "times": [1, 2.5], "each": None}) == {
        "film": "3", "n": 2, "workflow": {"1": {}}, "times": [1, 2.5]}
    for bad, match in (({}, "film is required"), ({"film": "x", "tims": []}, "did you mean times"), ({"film": "x", "n": 0}, "outside"),
                       ({"film": "x", "op": "c"}, "not one of a, b"), ({"film": "x", "times": ["1"]}, r"times\[0\] takes a number"),
                       ({"film": "x", "workflow": "{"}, "not JSON"), ({"film": "x", "each": 1}, "boolean")):
        with pytest.raises(ValueError, match=match):
            args.checked(SCHEMA, bad)


def test_a_brief_of_another_shape_is_refused_when_it_is_written():
    schema = tools.table()["c2v_film"]["inputSchema"]
    good = {"category": "title", "format": {"width": 1920, "duration": 6}, "copy": ["Ada Moreau"], "captions": {"words": "input:w.json"},
            "timing": [{"text": "Ada Moreau", "from": 1, "to": 5}], "media": [{"file": "a.mp4", "as_given": True}]}
    assert args.checked(schema, {"op": "write", "brief": good})["brief"] == good
    for bad, match in (({"format": "video"}, "brief.format takes a"), ({"copy": {"name": "Ada"}}, "brief.copy takes an array"),
                       ({"timing": "slides in"}, "brief.timing takes a"), ({"background": "dark"}, "no input brief.background")):
        with pytest.raises(ValueError, match=match):
            args.checked(schema, {"op": "write", "brief": bad})


def test_the_same_call_joins_the_running_work():
    go, runs = threading.Event(), []

    def work(job):
        runs.append(job)
        while not go.wait(0.01):
            job.beat("frame 3 of 9")
        return {"ok": True}

    async def both():
        first = await jobs.settle("f", "check", "v1", {"step": 1}, 0.2, work)
        assert first["state"] == "running" and first["progress"] == "frame 3 of 9"
        go.set()
        return await asyncio.gather(*(jobs.settle("f", "check", "v1", {"step": 1}, 5, work) for _ in range(2)))
    assert [r["ok"] for r in asyncio.run(both())] == [True, True] and len(runs) == 1


def test_a_connection_file_with_the_unprefixed_address_gets_the_prefixed_one(tmp_path):
    config, mark = tmp_path / ".mcp.json", tmp_path / "connected.json"
    old = ('{"mcpServers": {"mine": {"url": "http://a/mcp"},\r\n  "code2video": {"type": "http", '
           '"url": "http://192.168.0.5:8190/code2video/mcp"}}}\r\n')
    new = old.replace("/code2video/mcp", "/api/code2video/mcp")
    config.write_bytes(old.encode())
    assert connect.write(tmp_path, mark, "x") and config.read_bytes() == new.encode()
    assert not connect.write(tmp_path, mark, "x") and config.read_bytes() == new.encode()


def test_a_render_links_to_the_address_its_caller_used():
    item = {"filename": "a.mp4", "subfolder": "code2video", "type": "output"}
    came = server.came_from("http://192.168.0.5:8188")
    try:
        out = asyncio.run(jobs.settle("lan", "render", "v1", {}, 5, lambda job: server.file_link(item)))
    finally:
        server.leave(came)
    assert out["link"].startswith("http://192.168.0.5:8188/api/view?")


def test_reading_a_clip_says_how_far_it_is_and_stops(tmp_path):
    clip, seen = tmp_path / "clip.mp4", []
    with av.open(str(clip), "w") as out:
        s = out.add_stream("libx264", rate=10)
        s.width, s.height, s.pix_fmt = 64, 36, "yuv420p"
        for i in range(30):
            out.mux(s.encode(av.VideoFrame.from_ndarray(np.full((36, 64, 3), i * 8, np.uint8), format="rgb24")))
        out.mux(s.encode())

    def beat(text):
        seen.append(text)
        if len(seen) == 5:
            raise Stopped("cancelled")
    before = media.reading.set(beat)
    try:
        with pytest.raises(Stopped):
            media.extract_frames(clip, tmp_path / "frames")
    finally:
        media.reading.reset(before)
    assert seen[-1] == "reading clip.mp4, frame 3 of 30"
    assert media.extract_frames(clip, tmp_path / "frames")["count"] == 30
    from code2video.mcp.media import _probe
    assert {k: _probe(clip, "input:clip.mp4")[k] for k in ("fps", "duration", "frames")} == {"fps": 10.0, "duration": 3.0, "frames": 30}


def test_two_threads_store_the_same_file(tmp_path):
    big = tmp_path / "set.json"
    big.write_bytes(b"x" * (8 << 20))
    for k in range(6):
        store = media.MediaResolver({}, tmp_path / f"store{k}")
        with ThreadPoolExecutor(4) as pool:
            refs = list(pool.map(lambda _: store.store_file(big), range(4)))
        assert len(set(refs)) == 1 and [p.name for p in store.store.iterdir()] == [refs[0].partition(":")[2]]


def test_a_new_version_and_a_stopped_chat_end_the_work():
    ended = []

    def work(job):
        try:
            while True:
                job.beat()
                time.sleep(0.01)
        except Stopped:
            ended.append(job.version)
            raise

    async def run():
        await jobs.settle("g", "render", "v1", {}, 0, work)
        call = asyncio.ensure_future(jobs.settle("g", "render", "v2", {}, 60, work))
        await asyncio.sleep(0.3)
        assert ended == ["v1"]
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        await asyncio.sleep(0.3)
    asyncio.run(run())
    assert ended == ["v1", "v2"] and jobs.stop("g") == []


def test_urgent_calls_draw_between_the_frames_of_a_long_job():
    from code2video.render.native import thread
    from code2video.render.renderer import _interrupted
    go, log = threading.Event(), []

    def long():
        go.set()
        for _ in range(200):
            time.sleep(0.01)
            thread.yield_point()
            if log:
                return "ended after the urgent call"
    f = thread.submit(long)
    go.wait(5)
    with thread.urgent():
        thread.call(lambda: (_interrupted(), log.append(thread.in_urgent_job())))
    assert f.result(5) == "ended after the urgent call" and log == [True] and not thread.in_urgent_job()


def test_a_film_is_described_while_it_renders():
    from code2video.preview.describe import describe_checked
    from code2video.render.native import thread
    from tests.prompts import register_nodes
    register_nodes()
    go, told = threading.Event(), threading.Event()

    def render():
        go.set()
        end = time.monotonic() + 20
        while time.monotonic() < end and not told.is_set():
            time.sleep(0.01)
            thread.yield_point()
        return told.is_set()
    f = thread.submit(render)
    go.wait(5)
    assert describe_checked(_film(), "c", thumbnail=False)["valid"]
    told.set()
    assert f.result(30)


def test_a_stop_says_what_ended_early_and_what_was_finished(tmp_path, monkeypatch):
    from code2video.agent.client import Comfy
    from code2video.mcp import films, rendering
    from code2video.media import MediaResolver
    import folder_paths
    monkeypatch.setattr(folder_paths, "user_directory", str(tmp_path / "user"))
    films.save(films.Film("one"), _film(), None)
    with av.open(str(tmp_path / "one.mp4"), "w") as out:
        s = out.add_stream("libx264", rate=10)
        s.width, s.height, s.pix_fmt = 64, 36, "yuv420p"
        for _ in range(5):
            out.mux(s.encode(av.VideoFrame.from_ndarray(np.zeros((36, 64, 3), np.uint8), format="rgb24")))
        out.mux(s.encode())
    history = {"ready": {"status": {"status_str": "success"}, "outputs": {"r": {"images": [{"filename": "one.mp4", "subfolder": "", "type": "output"}]}}},
               "cut": {"status": {"status_str": "error"}, "outputs": {}}}
    comfy = Comfy("http://x")
    monkeypatch.setattr(comfy, "ended", history.get)
    monkeypatch.setattr(rendering.work, "cancel", lambda c: {})
    monkeypatch.setattr(rendering.server, "place", lambda *a: SimpleNamespace(comfy=lambda: comfy, resolver=MediaResolver({"output": tmp_path}, tmp_path / "store")))
    monkeypatch.setattr(rendering.server, "public", lambda: "http://x")

    def stopped(prompt, ends_with_the_stop):
        def work(job):
            job.prompt, job.text = prompt, "frame 3 of 5"
            while ends_with_the_stop:
                job.beat()
                time.sleep(0.01)
            job.stop.wait(5)
            time.sleep(0.2)
            return {}
        jobs.attach("one", "render", prompt, {}, work)
        time.sleep(0.1)
        return rendering.cancel({"film": "one"})
    cut = stopped("cut", True)
    assert cut == {"film": "one", "stopped": [{"what": "render", "at": "frame 3 of 5", "prompt": "cut"}]}
    ready = stopped("ready", False)
    assert ready["stopped"] == [] and ready["finished"][0]["frames"] == 5 and ready["finished"][0]["video"]["filename"] == "one.mp4"


def _film(text="Hi") -> dict:
    return {"t": {"class_type": "C2V_TextLayer", "inputs": {"text": text, "size": 0.1, "color": "#ffffff"}},
            "c": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 1, "background": "#000000",
                                                               "layers.layer0": ["t", 0]}}}


def test_every_example_reads_well_on_the_canvas():
    for path in (guide.PACK / "examples" / "api").rglob("*.json"):
        assert editing._crowded(json.loads(path.read_text(encoding="utf-8"))) == [], path.name


def test_every_example_has_its_name_and_a_line_or_is_not_offered():
    told = json.loads(nodes.SHOWS.read_text(encoding="utf-8"))
    names = json.loads((guide.PACK / "tests" / "example_names.json").read_text(encoding="utf-8"))
    assert {k: e["name"] for k, e in told.items()} == names
    assert {p.relative_to(nodes.EXAMPLES).with_suffix("").as_posix() for p in nodes.EXAMPLES.rglob("*.json")} == set(told)
    lines = [e["shows"] for e in told.values() if e["shows"]]
    assert len(lines) == len(set(lines)) == len(nodes.examples()) == 129 and all(20 < len(x) <= 160 for x in lines)
    kinds = r"\b(promo|title card|lower third|logo|headline|product|trailer|brand)\b"
    assert [x for x in lines if re.search(kinds, x, re.I)] == []


def test_every_offered_example_is_a_film_to_write():
    for name, e in nodes.examples().items():
        got, a, at = {}, nodes.nodes([f"example:{name}"]), 0
        got |= a["workflow"]
        while at := a.get("next_offset", 0):
            a = nodes.nodes([f"example:{name.upper()}"], offset=at)
            got |= a["workflow"]
        assert got == e["workflow"] and a["shows"] == e["shows"], name
        assert [f.line() for f in workflow.problems(films.parsed(got, name)) if f.level == "error"] == [], name


def test_examples_are_listed_searched_and_named_with_their_nodes():
    listed = nodes.nodes(["examples"])
    assert set(listed["nodes"]["examples"]) == set(nodes.examples()) and len(json.dumps(listed, ensure_ascii=False)) < films.PAGE
    assert listed["nodes"]["examples"]["Value Math"]["nodes"] == ["Animate", "BackgroundLayer", "Keyframes", "Oscillator", "ShapeLayer",
                                                                  "Transform", "ValueMath"]
    assert "Value Math" in nodes.nodes(search="valuemath looped")["examples"]
    for asked, name in (("reveal through a matte", "Masks and Mattes"), ("cutting on beats", "Beat Grid"), ("one value follows another", "Value Math"),
                        ("morph one shape into another", "Shape Morph and Gooey"), ("slowing down clips", "Time Remap")):
        assert name in list(nodes.nodes(search=asked)["examples"])[:4], asked
    assert "bookFlip" in nodes.nodes(search="page turning")["transitions"]
    assert set(nodes.nodes(search="quacksalver")) == {"nodes", "exact_inputs", "example_films", "preset_tables"}
    using = nodes.nodes(["Mask", "Composition"])["nodes"]
    assert len(using["C2V_Mask"]["examples"]) == 3 and "Masks and Mattes" in using["C2V_Mask"]["examples"]
    assert "examples" not in using["C2V_Composition"]


def test_no_tool_text_names_a_kind_of_film_and_no_placeholder_a_subject():
    told = json.dumps({k: [t["description"], t["inputSchema"]] for k, t in tools.table().items()}, ensure_ascii=False)
    assert re.findall(r"(?i)lower.third|kinetic|promo|explainer|logo|a short chart|media-3d|overlay_ok|crop_ok|recolour_ok", told) == []
    given = {(n["id"], i["name"]): i.get("default") for n in catalogue()["nodes"] for i in n["inputs"]}
    assert given["C2V_LayerId", "id"] == "layer" and given["C2V_Table", "text"] == "A 1 2 3\nB 4 5 6"
    assert list(json.loads(given["C2V_CompositionParams", "params"])) == ["text", "color"]


def test_the_connection_file_is_written_once_and_never_over_another(tmp_path):
    base, mark = tmp_path / "comfy", tmp_path / "user" / "connected.json"
    base.mkdir()
    config = base / ".mcp.json"
    assert connect.write(base, mark, "http://127.0.0.1:8188/api/code2video/mcp")
    assert json.loads(config.read_text(encoding="utf-8")) == {
        "mcpServers": {"code2video": {"type": "http", "url": "http://127.0.0.1:8188/api/code2video/mcp"}}}
    config.write_text('{"mcpServers": {}}', encoding="utf-8")
    assert not connect.write(base, mark, "x") and config.read_text(encoding="utf-8") == '{"mcpServers": {}}'
    config.rename(base / "gone.json")
    assert not connect.write(base, mark, "x") and not config.exists()
    other = tmp_path / "other"
    other.mkdir()
    (other / ".mcp.json").write_text("mine", encoding="utf-8")
    assert not connect.write(other, tmp_path / "fresh.json", "x") and (other / ".mcp.json").read_text(encoding="utf-8") == "mine"


def _texts() -> dict[str, str]:
    return {"SKILL": (guide.SKILL / "SKILL.md").read_text(encoding="utf-8"), "instructions": guide.INSTRUCTIONS,
            **{k: p.read_text(encoding="utf-8") for k, p in guide.topics().items()}}


def test_the_guide_names_what_exists():
    texts, topics = _texts(), guide.topics()
    table = re.findall(r"^\| `([\w-]+)` \|", texts["SKILL"], re.M)
    assert set(table) == set(topics) and len((guide.SKILL / "SKILL.md").read_bytes()) < 10240
    names = {n["id"] for n in catalogue()["nodes"]} | {t for n in catalogue()["nodes"] for i in n["inputs"] + n["outputs"]
                                                      for t in str(i["type"]).split(",")}
    known = {f"c2v_{t}" for t in ("guide", "nodes", "media", "film", "check", "frames", "render", "deliver", "cancel")}
    for name, text in texts.items():
        assert not re.search(r"code2video\.agent (?!import)|`(check|frames|render|scene|review) [\w`-]|--(strip|node|section)\b", text), name
        assert set(re.findall(r"\bC2V_\w+", text)) - {"C2V_", "C2V_BLENDER"} <= names, name
        assert set(re.findall(r"\bc2v_[a-z]+", text)) <= known, name
        assert {t for t in re.findall(r"`([\w-]+)\.md`", text)} <= set(topics), name


def test_the_script_language_of_3d_models_is_a_topic():
    said = guide.guide("sculta")["text"]
    assert "sculta" in guide.topics() and "topic sculta" in nodes.nodes(["3DScriptModel"])["nodes"]["C2V_3DScriptModel"]["description"]
    assert all(word in said for word in ("revolve(", "bevel(", "mat(", "group(", "pivot("))


def test_an_unknown_topic_leads_to_the_start_page():
    with pytest.raises(ValueError, match="no topic 'lower thirds'; topics: .*c2v_guide without a topic says which"):
        guide.guide("lower thirds")


def _whole(wf: dict) -> dict:
    out = {n["id"]: n["outputs"][0]["type"] for n in catalogue()["nodes"] if n["outputs"]}
    used = {v[0] for n in wf.values() for v in n["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)}

    def gives(k: str) -> str | None:
        n = wf[k]
        return gives(n["inputs"]["target"][0]) if "target" in n["inputs"] else out.get(n["class_type"])
    ends = {k: gives(k) for k in wf if k not in used}
    if "C2V_COMPOSITION" in ends.values():
        return wf
    solid = [k for k, t in ends.items() if t == "C2V_OBJECT3D"]
    scene = {"scene": {"class_type": "C2V_3DScene", "inputs": {f"objects.object{i}": [k, 0] for i, k in enumerate(solid)}}} if solid else {}
    layers = [k for k, t in ends.items() if t == "C2V_LAYER"] + list(scene)
    return {**wf, **scene, "whole": {"class_type": "C2V_Composition", "inputs": {
        "width": 640, "height": 360, "fps": 30, "duration": 6, "background": "#000000", **{f"layers.layer{i}": [k, 0] for i, k in enumerate(layers)}}}}


def test_the_examples_of_the_guide_are_valid_films():
    blocks = {k: [json.loads(b) for b in re.findall(r"```json\n(.*?)```", t, re.S)] for k, t in _texts().items() if k != "brief"}
    assert len(blocks["workflow"]) == 5
    for name, found in blocks.items():
        for wf in found:
            wf = films.parsed(wf, name)
            assert [f.line() for f in workflow.problems(wf)] == [], name
            if "input:" not in json.dumps(wf):
                assert validate(composition(_whole(wf))).errors == [], (name, list(wf))


def test_the_effect_and_transition_tables_are_complete():
    texts, tables = _texts(), preset_tables()
    rows = {k: set(re.findall(r"`(\w+)`", " ".join(x for x in texts[k].splitlines() if x.startswith("|")))) for k in ("layout-colour", "scenes")}
    assert set(tables["effects"]) <= rows["layout-colour"] and set(tables["transitions"]) <= rows["scenes"]


def test_a_transition_or_effect_is_told_with_the_meaning_of_its_params():
    told = nodes.nodes(["clockWipe", "waveWarp", "scanReveal", "transitions", "clockWip"])
    assert "radians" in told["nodes"]["clockWipe"]["params"]["smoothness"]["doc"] and told["nodes"]["clockWipe"]["transition"] == "clockWipe"
    assert [next(iter(x)) for x in told["nodes"]["scanReveal"]] == ["effect", "transition"] and "clockWipe" in told["unknown"]["clockWip"]
    assert set(told["nodes"]["transitions"]) == set(presets()["transitions"])
    declared = [*catalogue()["presets"]["effects"].items(), *presets()["transitions"].items()]
    assert [(k, p) for k, v in declared for p, d in (v.get("params") or {}).items() if not d.get("doc") or "default" not in d and d["type"] not in ("color", "image")] == []


WORDS = {
    "SKILL": "bool changed_on_the_page checks info label next options s1_sky s1_words",
    "motion": "animate stroke_width",
    "3d": "angle check hand_r head u_duration u_fps u_frame u_resolution u_time z fragColor0 "
          "at_white behind_the_objects blur_px casts_shadow facts farthest from lamps lit near_black nearest picture ratio renderers server shaded shots "
          "surface_repeat surroundings t to",
    "brief": "true",
    "build": "animate large_films_with_a_shell script url wrote_rev",
    "code-layer": "branches crypto en fetch filter getImageData ja ko measureText navigator speed structuredClone t toDataURL toLocaleDateString toLocaleString",
    "human-ranges": "category_for_this_length data explainer human_pieces kinetic not_compared outside_what_human_pieces_do promo",
    "layout-colour": "bar0_2 char3 cx cy head last line0 point0_2 stops tail",
    "long-film": "complete_audio",
    "looking": "also auto_fit camera checks early_share entrances error event_times events final_hold flicker_s info jumps_s largest_text last_event lamps level linger longest_still looked_at "
               "max_gap max_width measures page_gap problems shots sound still_there stills surroundings three_d warning",
    "numbers": "bar0_2 point0_2 trim_end",
    "plan": "rotation",
    "sculta": "a all b bolt_0 bolt_1 bottom_rim def outer_rim rot seam sharp sides top_rim vertical",
    "shapes": "head",
    "speech-audio": "beat_drift checks count delete frames info keep level looked_at lufs next_offset offset onset_db peak_db seconds silent sound speech transparent warning",
    "text": "angle double rest tnum underline",
    "workflow": "added bool changed_on_the_page doc fields inside int json key next_offset null options page removed renamed s1_ball s1_ball_in string",
}
NAME = r"((?:params\.)?[a-z][a-zA-Z0-9]*(?:_[a-z0-9]+)*)"


def _strings(schema: dict) -> set[str]:
    out = {str(e) for e in schema.get("enum") or []}
    for k, v in (schema.get("properties") or {}).items():
        out |= {k} | _strings(v)
    return out | (_strings(schema["items"]) if "items" in schema else set())


def _named_wrongly(texts: dict[str, str]) -> dict[str, set[str]]:
    seams, tables, asked = presets()["transitions"], preset_tables(), tools.table()
    own = {n["id"]: {i["name"] for i in n["inputs"]} | {o["name"] for o in n["outputs"]}
           | {str(o) for i in n["inputs"] for o in i.get("options") or []} for n in catalogue()["nodes"]}
    called = {n["display"]: n["id"] for n in catalogue()["nodes"]} | {k: k for k in own}
    always = {str(x) for k in ("enter_exit", "transitions", "effects", "effect_stacks", "particles", "easings", "shapes", "blend_modes")
              for x in tables[k]} | set(guide.topics()) | set(nodes.TABLES)
    strange: dict[str, set[str]] = {}
    every = {f"params.{x}" for names in own.values() for x in names}
    for topic, text in texts.items():
        keys = set(re.findall(r'"(\w+)":', "".join(re.findall(r"```json.*?```", text, flags=re.S))))
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        spoken = {nid for name, nid in called.items() if re.search(rf"\b{re.escape(name)}\b", text)}
        fx = [d for k in set(re.findall(r"\w+", text)) for d in (tables["effects"].get(k), seams.get(k)) if d]
        params = {n: p for d in fx for n, p in (d.get("params") or {}).items()}
        known = always.union(asked, every, keys, *(own[n] for n in spoken), *(_strings(s["inputSchema"]) for k, s in asked.items() if k in text),
                             params, {str(o) for p in params.values() for o in p.get("options") or []}, WORDS.get(topic, "").split())
        bad = set(re.findall(rf"`{NAME}`", text)) - known
        bad |= {f"{nid}.{x}" for nid, x in re.findall(rf"`(C2V_\w+)` `{NAME}`", text) if x not in own[nid]}
        picks: dict[str, set[str]] = {}
        for i in (i for n in catalogue()["nodes"] if n["id"] in spoken for i in n["inputs"] if i.get("options")):
            picks.setdefault(i["name"], set()).update(map(str, i["options"]))
        bad |= {f"{k} {v}" for k, v in re.findall(rf"`{NAME}` `{NAME}`", text) if k in picks and v not in picks[k] | {"true", "false"}}
        if bad:
            strange[topic] = bad
    return strange


def test_every_input_option_and_argument_a_topic_names_exists():
    assert _named_wrongly(_texts()) == {}
    broken = {"3d": "Put parts in a `C2V_3DGroup`, each group's `pivot` at its joint", "text": "`C2V_TextLayer` `letter_space` opens",
              "motion": "`C2V_ValueMath` with `op` `average`"}
    assert _named_wrongly(broken) == {"3d": {"pivot"}, "text": {"letter_space", "C2V_TextLayer.letter_space"},
                                      "motion": {"average", "op average"}}


def test_an_app_is_told_only_what_it_has(monkeypatch):
    monkeypatch.setattr(guide.server, "address", lambda: "http://here:8188")
    page = guide.guide()
    assert "build" in page["topics"] and "large_films_with_a_shell" in page["server"] and "Workflows list" in page["guide"]
    token = shared_tools.enter({"agent": "App", "chat": "c", "film": lambda payload: None})
    try:
        start = guide.guide()
        texts = {"start": start["guide"], **{k: guide.guide(k)["text"] for k in start["topics"]}}
        assert "build" not in texts and set(start["server"]) == {"films", "files_in_input", "renderers", "applications_3d", "side_by_side"}
        with pytest.raises(ValueError, match="no topic 'build'"):
            guide.guide("build")
    finally:
        shared_tools.leave(token)
    for name, text in texts.items():
        found = re.findall(r"Workflows list|the tab\b|ComfyUI page|have a shell|with_a_shell|\bcurl\b|claude mcp|topic `build`|`build\.md`|\bbuilder\b|Workflow\(|wf\.(part|film|save|frames)\b"
                           r"|blender -b|comfy-mcp|@file:", text)
        assert not found, (name, found)
    assert "node or card" in texts["start"] and "## The film in the app" in texts["workflow"]


def test_the_guide_tells_the_blender_of_this_machine(monkeypatch, home):
    from code2video.render.blender import find
    exe = home / "blender.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(find, "_version", lambda path, changed: (5, 3, 1))
    monkeypatch.setattr(find, "candidates", lambda: [exe])
    (home / "input").mkdir()
    known = guide.guide()["server"]
    assert known["renderers"][-1] == "blender" and known["blender"] == {"version": "5.3.1", "path": str(exe)}
    monkeypatch.setattr(find, "candidates", lambda: [])
    known = guide.guide()["server"]
    assert "blender" not in known and "blender" not in known["renderers"]


def test_the_apps_get_the_same_tools():
    shared_tools.register("code2video-test", tools.table, lambda: guide.INSTRUCTIONS)
    try:
        assert set(shared_tools.titles("zh")) >= set(tools.table()) and all(s["titles"]["zh"] for s in tools.table().values())
    finally:
        shared_tools.unregister("code2video-test")


def test_findings_are_of_the_composition_with_its_values():
    from code2video.agent.build import Workflow
    from code2video.nodes.render import composition_findings
    wf = Workflow(320, 180, fps=10)
    params = wf.CompositionParams(params={"build": {"type": "number", "default": 0.2, "max": 5}, "ink": {"type": "color", "default": "#fff"}})
    text = wf.animate(wf.TextLayer(text="x", size=0.2, color="{{ink}}").Enter(preset="fade"), "opacity", [(0, 1), (1, 1)])
    wf.composition([text], duration=1, params=params)
    comp = composition(wf.prompt())
    next(e for e in comp["layers"][0]["chain"] if e["kind"] == "enter")["params"]["duration"] = "{{build}}"

    def problems(values):
        return [(f.level, f.where, f.problem) for f in composition_findings(comp, values, lambda ref: True)[0] if f.level != "info"]
    assert problems(None) == [] and problems({"ink": "none"}) == []
    assert problems({"build": 2})[0][:2] == ("warning", "layers[0]")
    assert "above the maximum" in problems({"build": 9})[0][2] and "blurple" in problems({"ink": "blurple"})[0][2]
