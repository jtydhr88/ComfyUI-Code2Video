from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from code2video.agent import look
from code2video.agent.client import Comfy, root_composition, with_tools
from code2video.agent.video import contact_sheet, inspect
from code2video.schema.build import composition, entry, layer

BOTH_BACKENDS = True

PACK = Path(__file__).resolve().parents[1]
EXAMPLES = PACK / "examples" / "api"


def _text(text, size, x, y, color="#ffffff", start=0.0, duration=0.0, chain=None):
    return layer("text", {"text": text, "size": size, "color": color}, start=start, duration=duration or None,
                 chain=[entry("transform", {"x": x, "y": y}), *(chain or [])])


@pytest.mark.neutral
def test_root_composition_and_tools():
    wf = json.loads((EXAMPLES / "title_intro.json").read_text(encoding="utf-8"))
    assert root_composition(wf) == "30"
    out = with_tools(wf, "30", {"1": {"class_type": "C2V_CheckComposition", "inputs": {"composition": ["@comp", 0]}},
                                "2": {"class_type": "PreviewAny", "inputs": {"source": ["@1", 0]}}})
    assert "31" not in out and "32" not in out
    assert out["c2vtool1"]["inputs"]["composition"] == ["30", 0]
    assert out["c2vtool2"]["inputs"]["source"] == ["c2vtool1", 0]
    used = json.loads((EXAMPLES / "bench" / "b34_box_heading_3d.json").read_text(encoding="utf-8"))
    out = with_tools(used, root_composition(used), {})
    assert out["107"]["class_type"] == "C2V_RenderFrames"
    assert not any(n["class_type"] == "C2V_RenderComposition" for n in out.values())
    used["111"]["inputs"]["texture"] = ["gone", 0]
    with pytest.raises(ValueError, match="node 111 input texture links to node gone"):
        with_tools(used, root_composition(used), {})


@pytest.mark.neutral
@pytest.mark.parametrize("node, count", [({"class_type": "C2V_CodeLayer", "inputs": {"code": "x"}}, 1),
                                         ({"class_type": "C2V_ShaderLayer", "inputs": {"code": "void main() {}"}}, 1),
                                         ({"class_type": "C2V_ShaderLayer", "inputs": {"code": "", "preset": "noise"}}, 0)])
def test_the_code_layer_limit_counts_written_shaders(node, count, tmp_path, capsys):
    from code2video.agent.__main__ import main
    wf = {"1": node, "2": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 64, "fps": 30, "duration": 1, "background": "#000000",
                                                                        "layers.layer0": ["1", 0]}}}
    (tmp_path / "wf.json").write_text(json.dumps(wf))
    (tmp_path / "brief.json").write_text(json.dumps({"code_layers": 0}))
    main(["check", str(tmp_path / "wf.json"), "--no-look", "--url", "http://127.0.0.1:9"])
    assert ("1 layer(s) drawn by code" in capsys.readouterr().out) == bool(count)


@pytest.mark.neutral
def test_video_checks(tmp_path):
    import av
    p = tmp_path / "v.mp4"
    with av.open(str(p), "w") as c:
        s = c.add_stream("libx264", rate=30)
        s.width, s.height, s.pix_fmt = 320, 180, "yuv420p"
        for i in range(150):
            img = np.zeros((180, 320, 3), np.uint8)
            if i >= 15 and i < 30:
                img[:, : 10 + i * 2] = 200
            elif i >= 30:
                img[:, :70] = 200
            for pk in s.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                c.mux(pk)
        for pk in s.encode():
            c.mux(pk)
    rep = inspect(p)
    assert rep["first_frame_empty"] and rep["frozen_s"] and rep["frozen_s"][0][0] <= 1.1
    assert not any("first frame" in p for p in rep["problems"]) and any("black frames" in p for p in rep["problems"])
    sheet = contact_sheet(p, tmp_path / "s.jpg", n=8)
    assert sheet.exists()


@pytest.mark.neutral
def test_a_transparent_film_is_read_once_and_shown_over_a_checkerboard(tmp_path, monkeypatch):
    from code2video.agent import video
    from code2video.render.encode import VideoWriter
    p, n = tmp_path / "over.webm", 40
    w = VideoWriter(p, 640, 360, 10, transparent=True)
    for i in range(n):
        img = np.zeros((360, 640, 4), np.uint8)
        img[300:340, :40 + 10 * i] = (255, 200, 90, 160)
        w.write(img)
    w.close()
    contact_sheet(p, tmp_path / "alone.jpg")
    read, decoded = [], video.decoded
    monkeypatch.setattr(video, "decoded", lambda c, s: (read.append(f.pts) or f for f in decoded(c, s)))
    rep = inspect(p, out=tmp_path / "same.jpg")
    assert len(read) == n and rep["transparent"] and rep["problems"] == []
    assert (tmp_path / "same.jpg").read_bytes() == (tmp_path / "alone.jpg").read_bytes()
    (_, first), = video.decode(p, times=[0.0])[0]
    assert first[0, 0].tolist() == [150] * 3 and first[0, 24].tolist() == [118] * 3
    assert np.abs(first[320, 10].astype(int) - np.array([255, 200, 90]) * 160 / 255 - 150 * 95 / 255).max() < 20


@pytest.mark.neutral
def test_a_small_moving_dot_is_not_a_still_film(tmp_path):
    import av
    from PIL import Image, ImageDraw
    for name, moving in (("dot", True), ("still", False)):
        with av.open(str(tmp_path / f"{name}.mp4"), "w") as c:
            s = c.add_stream("libx264", rate=30)
            s.width, s.height, s.pix_fmt = 1280, 720, "yuv420p"
            for i in range(120):
                a = 2 * np.pi * i / 120 if moving else 0
                x, y, im = 640 + 150 * np.cos(a), 360 + 150 * np.sin(a), Image.new("RGB", (1280, 720), "#d9d9d9")
                ImageDraw.Draw(im).ellipse((x - 9, y - 9, x + 9, y + 9), fill="#ff6f61")
                for pk in s.encode(av.VideoFrame.from_image(im)):
                    c.mux(pk)
            for pk in s.encode():
                c.mux(pk)
    assert inspect(tmp_path / "dot.mp4")["frozen_s"] == [] and inspect(tmp_path / "still.mp4")["frozen_s"]


@pytest.mark.neutral
def test_a_bare_ending_the_brief_asks_for_is_no_finding():
    from code2video.agent import fill
    times = [i / 10 for i in range(100)]
    fills = [0.0 if 4 <= t < 5 or t >= 9 else 0.4 for t in times]
    assert [f["where"] for f in fill.analyse(times, fills, 10)[0]] == ["transition", "ending"]
    assert [f["where"] for f in fill.analyse(times, fills, 10, bare_end=True)[0]] == ["transition"]
    thin = [0.08 if t >= 9 else 0.4 for t in times]
    assert fill.analyse(times, thin, 10)[0] == []


@pytest.mark.neutral
def test_long_film_holds_within_human_long_films_pass(tmp_path):
    import av
    p = tmp_path / "long.mp4"
    with av.open(str(p), "w") as c:
        s = c.add_stream("libx264", rate=10)
        s.width, s.height, s.pix_fmt = 64, 36, "yuv420p"
        for i in range(3200):
            img = np.full((36, 64, 3), 60, np.uint8)
            k = i if i < 1000 or 1200 <= i < 2000 else 1000 if i < 1200 else 2000
            img[:, k % 64] = 220
            img[k % 36] = 220
            for pk in s.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                c.mux(pk)
        for pk in s.encode():
            c.mux(pk)
    rep = inspect(p, still=34.6)
    assert [round(b - a) for a, b in rep["frozen_s"]] == [20, 120]
    assert inspect(p)["problems"] == []
    held = [x for x in rep["problems"] if x.startswith("no change")]
    assert len(held) == 1 and held[0].startswith("no change for 34.6 s") and "[100." not in held[0]


def test_look_checks_find_planted_problems():
    bg = layer("background", {"fill": "#101018"})
    comp = composition([
        bg,
        _text("A TITLE THAT IS FAR TOO WIDE FOR THE FRAME", 0.2, 0.5, 0.3),
        _text("dim words nobody reads", 0.05, 0.5, 0.7, color="#22222c"),
        _text("Overlap one", 0.06, 0.5, 0.5),
        _text("Overlap two", 0.06, 0.52, 0.51),
        _text("Six words shown far too briefly", 0.05, 0.5, 0.88, start=1.0, duration=0.5),
    ], width=640, height=360, fps=30, duration=5)
    rep = look.run(comp)
    text = rep.text()
    assert not rep.ok
    assert "runs off the canvas" in text
    assert "contrast" in text and "dim words" in text
    assert "overlap" in text
    assert "readable for about" in text


def test_look_checks_text_on_own_plate_and_glow():
    light = layer("background", {"fill": "#f4f2ee"})
    title = _text("Clean", 0.12, 0.5, 0.42, color="#1e1c1a",
                  chain=[entry("enter", {"preset": "slideUp", "duration": 0.6})])
    plate = layer("text", {"text": "On its own plate", "size": 0.06, "color": "#ffffff", "background": "#202030",
                           "padding": 0.02}, chain=[entry("transform", {"x": 0.5, "y": 0.75})])
    glow = layer("text", {"text": "Glow", "size": 0.08, "color": "#1e1c1a"},
                 chain=[entry("transform", {"x": 0.5, "y": 0.15}), entry("effect", {"name": "glow"})])
    comp = composition([light, title, plate, glow], width=640, height=360, fps=30, duration=2.5)
    rep = look.run(comp)
    flagged = " ".join(f.where for f in rep.findings if f.level != "info")
    assert "Clean" not in flagged and "plate" not in flagged, rep.text()
    assert not rep.page_errors


def _enter(t):
    return [entry("enter", {"preset": "slideUp", "duration": 0.5})]


def test_pacing_is_told_in_numbers_and_never_as_a_finding():
    bg = layer("background", {"fill": "#101018"})
    items = [_text(w, 0.06, 0.2 + 0.2 * i, 0.5, start=0.2, chain=_enter(0)) for i, w in enumerate("ONE TWO THREE FOUR".split())]
    late = _text("Later text", 0.05, 0.5, 0.8, start=2.2)
    rep = look.run(composition([bg, *items, late], width=640, height=360, fps=30, duration=8))
    assert rep.findings == [], rep.text()
    m = rep.motion
    assert m["events"] >= 3 and m["last_event"] == 2.267 and m["max_gap"] == 5.73 and m["early_share"] == 1.0 and not m["camera"]
    assert m["entrances"] == [0.267] * 4 + [2.267] and len(m["stills"]) == 2 and m["stills"][1] == [2.267, 7.967]


def test_a_film_in_which_nothing_changes_is_a_still():
    bg = layer("background", {"fill": "#101018"})
    still = look.run(composition([bg, _text("Always", 0.1, 0.5, 0.5)], width=640, height=360, fps=30, duration=3))
    assert [(f.level, f.fix) for f in still.findings] == [("warning", "no layer changes after the first frame: a video of this is a still")]
    assert still.motion["stills"] == [[0.0, 2.967]] and still.measures["first_frame_flat"] is False


def test_a_flat_first_frame_is_a_measure():
    bg = layer("background", {"fill": "#304060"})
    rep = look.run(composition([bg, _text("Later", 0.1, 0.5, 0.5, start=0.5)], width=640, height=360, fps=30, duration=3))
    assert rep.measures["first_frame_flat"] is True and rep.findings == [], rep.text()


def test_a_push_on_a_group_is_a_camera_move():
    push = entry("transform", {"scale": {"v": 1, "kind": "keyframes", "params": {"keys": [
        {"t": 0, "value": 1.0}, {"t": 6.0, "value": 1.25}]}}})
    ground = layer("shape", {"shape": "rect", "width": 0.9, "height": 0.9, "fill": "#334455"})
    rep = look.run(composition([layer("group", {}, children=[ground, _text("Closer", 0.08, 0.5, 0.5)], chain=[push])],
                               width=640, height=360, fps=30, duration=6))
    assert rep.motion["camera"] and rep.findings == [], rep.text()


def test_callout_bubble_never_shows_an_empty_plate():
    bg = layer("background", {"fill": "#203040"})
    co = layer("callout", {"style": "bubble", "text": "Solar noon: 12:04", "target": [0.78, 0.24],
                           "elbow": [0.6, 0.42], "text_reveal": "words", "enter_duration": 0.9}, start=0.5, children=[])
    ring = layer("callout", {"style": "ring", "text": "Ring", "target": [0.3, 0.3], "elbow": [0.15, 0.6],
                             "lens_size": 0.08}, start=0.5, children=[])
    comp = composition([bg, co, ring], width=640, height=360, fps=30, duration=3)
    rep = look.run(comp, step=1 / 30, backend="chrome")
    assert not any("plate shows empty" in f.problem for f in rep.findings), rep.text()
    assert not rep.page_errors


@pytest.fixture(scope="module")
def comfy(tmp_path_factory):
    from tests.comfy_server import ComfyServer
    srv = ComfyServer(base=tmp_path_factory.mktemp("comfy")).start()
    yield srv
    srv.stop()


def test_cli_against_comfy(comfy, tmp_path, capsys):
    from code2video.agent.__main__ import main
    wf = tmp_path / "wf.json"
    wf.write_text((EXAMPLES / "title_intro.json").read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["check", str(wf), "--url", comfy.url, "--base", str(comfy.base)]) == 0
    out = capsys.readouterr().out
    assert "look check:" in out and (tmp_path / "c2v-out" / "composition.json").exists()
    assert main(["frames", str(wf), "--url", comfy.url, "--strip", "1"]) == 0
    assert (tmp_path / "c2v-out" / "frames.png").exists()
    assert main(["render", str(wf), "--url", comfy.url]) == 0
    rep = inspect(tmp_path / "c2v-out" / "render.mp4")
    assert rep["width"] == 1280 and abs(rep["duration"] - 4) < 0.1
    bad = json.loads(wf.read_text(encoding="utf-8"))
    bad["11"]["inputs"]["font"] = "Comic Sans"
    wf.write_text(json.dumps(bad), encoding="utf-8")
    assert main(["check", str(wf), "--url", comfy.url, "--no-look"]) == 2
    assert "prompt rejected" in capsys.readouterr().err


@pytest.mark.chrome_only
@pytest.mark.parametrize("case", ["effect", "late_effect", "luma_source", "luma_source_with_effect"])
def test_shader_layer_with_webgl_effect_or_as_luma_matte_renders(case):
    import asyncio
    from code2video.render.prepare import prepare
    from code2video.render.renderer import Session

    def sh(start=0.0, chain=None):
        return layer("shader", {"preset": "gradientFlow"}, start=start, chain=chain or [])
    duo = [entry("effect", {"name": "duotone"})]
    word = lambda m: layer("text", {"text": "MATTE", "size": 0.4}, chain=[entry("transform", {"x": 0.5, "y": 0.5}), m])
    layers = {"effect": [sh(chain=duo)], "late_effect": [sh(1.0, [entry("effect", {"name": "glow"})])],
              "luma_source": [word(entry("mask", {"mode": "layer", "matte": "luma", "source": sh()}))],
              "luma_source_with_effect": [word(entry("mask", {"mode": "layer", "matte": "luma", "source": sh(chain=duo)}))]}
    prep = prepare(composition([layer("background", {"fill": "#222"}), *layers[case]], width=640, height=360, duration=2))

    async def go():
        async with Session(prep, "jpeg") as s:
            imgs = [await asyncio.wait_for(s.frame(f), 30) for f in (45, 0, 30, 59)]
            return imgs, list(s.page.errors)
    imgs, errors = asyncio.run(go())
    assert not errors and imgs[0].std() > 2 and imgs[3].std() > 2


@pytest.mark.neutral
def test_review_runs_the_supplied_reviewer(tmp_path, capsys):
    import av
    import sys
    from code2video.agent.__main__ import main
    v = tmp_path / "v.mp4"
    with av.open(str(v), "w") as c:
        s = c.add_stream("libx264", rate=30)
        s.width, s.height, s.pix_fmt = 320, 180, "yuv420p"
        for i in range(60):
            img = np.full((180, 320, 3), 40, np.uint8)
            img[60:120, i * 4: i * 4 + 40] = 220
            for pk in s.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                c.mux(pk)
        for pk in s.encode():
            c.mux(pk)
    answer = {"blocking": [{"t": 1.2, "where": "box", "problem": "cut off", "fix": "move it in"}]}
    fake = tmp_path / "fake.py"
    fake.write_text("import json, sys, pathlib\nsys.stdin.read()\nassert pathlib.Path('sheet.jpg').exists()\n"
                    f"print(json.dumps({answer!r}))\n")
    (tmp_path / "brief.json").write_text(json.dumps({"category": "data"}))
    assert main(["review", str(v), "--brief", "A box moves.", "--reviewer", json.dumps([sys.executable, str(fake)])]) == 0
    out = capsys.readouterr().out
    assert "BLOCKING: t=1.2s · box" in out and "verdict: FIX" in out and "measured: duration 1.97" in out
    folder = tmp_path / "c2v-out" / "review-1"
    assert (folder / "prompt.md").read_text(encoding="utf-8").count("A box moves.") == 1
    log = json.loads((tmp_path / "c2v-out" / "reviews.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert (log["blocking"], log["outside"], log["verdict"]) == (1, 0, "FIX")


def test_device_url_size_makes_the_address_readable():
    def comp(**kw):
        dev = layer("device", {"device": "browser", "url": "flowdeck.app", "width": 0.6, **kw}, children=[])
        return composition([layer("background", {"fill": "#203040"}), dev], width=1280, height=720, duration=1)
    small, big = (next(tr[0][3] for tr in look.run(comp(**kw), step=0.5).text_tracks.values() if tr[0][2] == "flowdeck.app")
                  for kw in ({}, {"url_size": 0.03}))
    assert small < 0.02 and big == pytest.approx(0.03, abs=0.003)


@pytest.mark.neutral
def test_deliver_copies_the_reviewed_render_and_checks_another(tmp_path, capsys):
    import av
    from code2video.agent.__main__ import main
    from code2video.agent.work import sha256
    wf = tmp_path / "workflow.json"
    wf.write_text("{}", encoding="utf-8")
    out = tmp_path / "c2v-out"
    out.mkdir()

    def render(shift):
        with av.open(str(out / "render.mp4"), "w") as c:
            s = c.add_stream("libx264", rate=30)
            s.width, s.height, s.pix_fmt = 320, 180, "yuv420p"
            for i in range(60):
                img = np.full((180, 320, 3), 40, np.uint8)
                img[60:120, i * 4 + shift: i * 4 + shift + 40] = 220
                for pk in s.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                    c.mux(pk)
            for pk in s.encode():
                c.mux(pk)
    render(0)
    (out / "reviews.jsonl").write_text(json.dumps({"folder": "review-1", "sha256": sha256(out / "render.mp4"),
                                                   "verdict": "PASS"}) + "\n", encoding="utf-8")
    assert main(["deliver", str(wf)]) == 0
    assert "review-1 reviewed (PASS)" in capsys.readouterr().out
    assert json.loads((out / "delivered.json").read_text(encoding="utf-8"))["reviewed"] is True
    render(8)
    assert main(["deliver", str(wf)]) == 0
    assert "not reviewed; review-1 (PASS) reviewed an earlier render" in capsys.readouterr().out
    first, second = (tmp_path / f"final_v{n}.mp4" for n in (1, 2))
    assert second.read_bytes() == (out / "render.mp4").read_bytes() != first.read_bytes()
    assert not (tmp_path / "final.mp4").exists()
    assert json.loads((out / "delivered.json").read_text(encoding="utf-8"))["reviewed"] is False
    (tmp_path / "out" / "ad_v7.mp4").parent.mkdir()
    (tmp_path / "out" / "ad_v7.mp4").write_bytes(b"kept")
    assert main(["deliver", str(wf), "--out", str(tmp_path / "out" / "ad_v2.mp4")]) == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["ad_v7.mp4", "ad_v8.mp4"]
    assert (tmp_path / "out" / "ad_v7.mp4").read_bytes() == b"kept"


@pytest.mark.parametrize("stop", [KeyboardInterrupt, TimeoutError])
def test_stopped_command_cancels_its_own_prompt_and_the_next_one_names_a_stale_one(monkeypatch, capsys, stop):
    from code2video.agent.__main__ import main
    queue, posts = [[0, "mine-old", {}, {"c2v_agent": "render film.json"}, []], [1, "other", {}, {}, []]], []

    def get(self, path, timeout=60):
        if path == "/queue":
            return json.dumps({"queue_running": queue[:1], "queue_pending": queue[1:]}).encode()
        raise stop("stopped")

    def post(self, path, data):
        posts.append((path, data))
        return {"prompt_id": "new"}
    monkeypatch.setattr(Comfy, "get", get)
    monkeypatch.setattr(Comfy, "post", post)
    with pytest.raises(stop):
        Comfy("http://x").run({})
    assert posts[1:] == [("/queue", {"delete": ["new"]}), ("/interrupt", {"prompt_id": "new"})]
    note = capsys.readouterr().out
    assert "agent cancel mine-old" in note and "render film.json" in note and "other" not in note
    assert main(["cancel", "other", "--url", "http://x"]) == 2 and len(posts) == 3
    assert main(["cancel", "mine-old", "--url", "http://x"]) == 0
    assert posts[3:] == [("/queue", {"delete": ["mine-old"]}), ("/interrupt", {"prompt_id": "mine-old"})]
