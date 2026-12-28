from __future__ import annotations

import json
import threading
import time

import pytest

from code2video.agent import brief, look
from code2video.render.native import thread as render_thread
from code2video.schema.build import composition, entry, keyframes, layer

pytestmark = pytest.mark.native_only


def _text(text, size, x, y, color="#ffffff", start=0.0, duration=None, chain=None, **kw):
    return layer("text", {"text": text, "size": size, "color": color, **kw}, start=start, duration=duration,
                 chain=[entry("transform", {"x": x, "y": y}), *(chain or [])])


def _rect(w, h, x, y, fill="#ff8800", start=0.0, duration=None, chain=None):
    return layer("shape", {"shape": "rect", "width": w, "height": h, "fill": fill}, start=start, duration=duration,
                 chain=[entry("transform", {"x": x, "y": y}), *(chain or [])])


BG = layer("background", {"fill": "#101018"})


def _problems(rep, *needles):
    return [f for f in rep.findings if all(n in (f.where + " " + f.problem) for n in needles)]


def test_native_pass_measures_text_and_layers():
    comp = composition([BG, _text("Title", 0.1, 0.5, 0.3), _rect(0.2, 0.1, 0.5, 0.7),
                        layer("counter", {"from": 0, "to": 17.3, "decimals": 1},
                              chain=[entry("transform", {"x": 0.2, "y": 0.8})])],
                       width=640, height=360, duration=3)
    rep = look.run(comp, step=0.5)
    assert rep.backend == "native"
    texts = {p: tr[-1] for p, tr in rep.text_tracks.items()}
    assert texts["1"][2] == "Title" and abs(texts["1"][3] - 0.1) < 0.01
    assert texts["3"][2] == "17.3"
    last = {L["path"]: L for L in rep.layer_samples[-1]}
    assert last["2"]["kind"] == "shape" and abs((last["2"]["x1"] - last["2"]["x0"]) - 128) < 2
    assert last["1"]["z"] < last["2"]["z"] < last["3"]["z"]


@pytest.mark.parametrize("span", [None, (0.0, 1 / 30)])
def test_a_film_of_one_frame_is_checked(span):
    ball = layer("scene3d", {"objects": [{"v": 1, "kind": "primitive", "params": {"shape": "sphere"}, "chain": []}]})
    comp = composition([BG, ball, _text("Off the edge of the picture", 0.2, 0.9, 0.5), _text("Grey", 0.2, 0.5, 0.2, color="#181820")],
                       width=640, height=360, duration=1 / 30)
    rep = look.run(comp, span=span)
    assert rep.samples == 1 and rep.sample_times == [0.0] and len(rep.three_d) == 1
    assert _problems(rep, "Grey", "contrast")


def test_shape_over_text_and_label_on_an_edge():
    comp = composition([BG, _text("Covered words", 0.08, 0.3, 0.3), _rect(0.2, 0.12, 0.3, 0.3),
                        _rect(0.3, 0.3, 0.7, 0.75, fill="#3060ff"), _text("17.3", 0.08, 0.7, 0.6)],
                       width=640, height=360, duration=1.5)
    rep = look.run(comp, step=0.25)
    assert _problems(rep, "layers[2] shape over layers[1] text", "drawn over the text"), rep.text()
    assert _problems(rep, "\"17.3\" on the edge of layers[3] shape"), rep.text()
    clean = composition([BG, _rect(0.3, 0.3, 0.7, 0.7, fill="#3060ff"), _text("17.3", 0.08, 0.7, 0.7),
                         _text("Free", 0.08, 0.3, 0.3)], width=640, height=360, duration=1.5)
    rep2 = look.run(clean, step=0.25)
    assert not _problems(rep2, "drawn over the text") and not _problems(rep2, "on the edge"), rep2.text()


def test_an_accent_bar_through_the_letters():
    def lower_third(x, bar=0.1, text="Harbour pilot, Port of Esbjerg"):
        comp = composition([BG, _rect(0.5, 0.2, 0.33, 0.8, fill="#182434"), _rect(0.008, 0.2, bar, 0.8, fill="#43d9c5"),
                            _text(text, 0.04, x, 0.8)], width=1280, height=720, duration=1.5)
        return look.run(comp, step=0.25)
    crossed = lower_third(0.2)
    assert _problems(crossed, "on layers[2] shape", "a bar runs through the letters"), crossed.text()
    for rep in (lower_third(0.35), lower_third(0.5, 0.5, "Before     After")):
        assert not _problems(rep, "runs through the letters"), rep.text()


def test_chip_plate_over_the_neighbouring_chip():
    chip = lambda t, x, y=0.5, **kw: _text(t, 0.06, x, y, background="#2b2f55", padding=0.02, **kw)
    comp = composition([BG, chip("Satellites", 0.36), chip("Deep space", 0.5)], width=640, height=360, duration=1.5)
    rep = look.run(comp, step=0.25)
    assert _problems(rep, "layers[2] text over layers[1] text", "its plate covers"), rep.text()
    apart = composition([BG, chip("Satellites", 0.3), chip("Deep space", 0.72),
                         chip("Before", 0.3, 0.2, duration=0.5), chip("After", 0.36, 0.2, start=0.6),
                         _rect(0.4, 0.12, 0.5, 0.8, fill="#e0e0e0"), _text("On its plate", 0.05, 0.5, 0.8, color="#101018"),
                         _text("Shadowed", 0.08, 0.5, 0.35, color="#000000"),
                         chip("Shadowed", 0.503, 0.353)], width=640, height=360, duration=1.5)
    rep2 = look.run(apart, step=0.25)
    assert not _problems(rep2, "its plate covers"), rep2.text()


def test_lines_over_a_label_are_judged_by_their_ink():
    ray = lambda k: layer("shape", {"shape": "path", "path": "M 0 0 L 1 1", "width": 0.8, "height": 0.8, "fill": "", "stroke_width": 0.004,
                                    "stroke_color": "#ffffff"}, chain=[entry("transform", {"x": 0.5, "y": 0.5 + k * 0.002})])
    comp = composition([BG, _text("56°", 0.06, 0.75, 0.3), _text("112°", 0.06, 0.25, 0.72), *(ray(k) for k in range(14)),
                        _text("Hidden", 0.06, 0.8, 0.15), _rect(0.3, 0.12, 0.8, 0.15)], width=640, height=360, duration=1)
    rep = look.run(comp, step=0.25)
    over = _problems(rep, "drawn over the text")
    assert [f.where for f in over] == ['layers[18] shape over layers[17] text "Hidden"'], rep.text()


def test_a_shape_may_come_before_or_after_the_text_on_it():
    name = lambda **kw: _text("Decode", 0.06, 0.5, 0.5, **kw)
    lit = composition([BG, _rect(0.3, 0.3, 0.5, 0.5, fill="#203050"), _rect(0.3, 0.3, 0.5, 0.5, fill="#304a80", start=1.5), name()],
                      width=640, height=360, duration=3)
    wire = layer("shape", {"shape": "path", "path": "M 0 0 L 1 1", "width": 0.5, "height": 0.4, "fill": "", "stroke_width": 0.01, "stroke_color": "#ffffff"})
    drawn = composition([BG, wire, name(start=1.5)], width=640, height=360, duration=3)
    used = composition([BG, _rect(0.4, 0.4, 0.5, 0.5, fill="#203050"), _rect(0.1, 0.1, 0.5, 0.4), name(start=1.5)], width=640, height=360, duration=3)
    early = composition([BG, _rect(0.4, 0.4, 0.5, 0.5, fill="#203050"), name(start=1.5)], width=640, height=360, duration=3)
    late = composition([BG, _rect(0.4, 0.4, 0.5, 0.5, fill="#203050", start=1.5), name()], width=640, height=360, duration=3)
    for comp in (lit, drawn, used, early, late):
        rep = look.run(comp)
        assert not _problems(rep, "plate"), rep.text()
    own = look.run(composition([BG, name(background="#203050", padding=0.03, chain=[
        entry("textAnimator", {"preset": "fade", "split": "word", "delay": 1.2, "duration": 0.3})])], width=640, height=360, duration=3))
    assert _problems(own, "its plate shows empty from 0.00 s"), own.text()


def test_a_camera_may_move_past_a_text_that_was_read():
    zoom = keyframes((0, 1), (2, 1), (2.5, 5), (5, 5))
    scene = lambda *chain: composition([BG, layer("group", {}, chain=list(chain), children=[
        _text("Decode", 0.08, 0.2, 0.2), _rect(0.1, 0.1, 0.5, 0.5)])], width=640, height=360, duration=5)
    rep = look.run(scene(entry("camera", {"zoom": zoom})))
    assert not _problems(rep, "runs off the canvas"), rep.text()
    assert not _problems(look.run(scene(entry("camera", {"zoom": zoom})), span=(3, 4)), "runs off the canvas")
    never = look.run(scene(entry("camera", {"zoom": 5})))
    assert _problems(never, "runs off the canvas"), never.text()


def test_what_stays_through_a_scene_change_is_no_fault_and_text_near_the_edge_is_told_when_it_is_cut():
    s1 = layer("group", {}, duration=2.0, children=[_text("One", 0.1, 0.3, 0.4), _rect(0.3, 0.3, 0.6, 0.5),
                                                     _rect(0.2, 0.2, 0.3, 0.7, fill="#20c0a0")])
    s2 = layer("group", {}, start=2.0, children=[layer("background", {"fill": "#f0e0c0"}),
                                                  _text("Two", 0.1, 0.5, 0.5, color="#202020")])
    dot = layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.05, "fill": "#ff2060"},
                chain=[entry("transform", {"x": 0.85, "y": 0.2})])
    edge = _text("Edge", 0.06, 0.06, 0.9)
    comp = composition([BG, s1, s2, dot, edge], width=640, height=360, duration=4)
    rep = look.run(comp, step=0.25)
    assert not _problems(rep, "layers[3] shape"), rep.text()
    near = lambda x: look.run(composition([BG, _text("Edge", 0.06, x, 0.9), _rect(0.2, 0.2, 0.5, 0.4, start=1)], width=640, height=360, duration=2))
    assert near(0.06).findings == [] and _problems(near(0.02), "\"Edge\"", "runs off the canvas")


def test_spoken_words_without_a_caption():
    words = [{"text": w, "start": 0.2 + 0.4 * i, "end": 0.5 + 0.4 * i} for i, w in enumerate(
        "here is the thing nobody tells you about".split())]
    shown = _text("here is the thing", 0.06, 0.5, 0.8, duration=1.8)
    comp = composition([BG, shown], width=360, height=640, duration=3.5)
    rep = look.run(comp, step=0.2, words=words)
    gap = _problems(rep, "no caption on screen")
    assert gap and gap[0].t >= 1.6, rep.text()
    full = composition([BG, layer("captions", {"words": words, "size": 0.05})], width=360, height=640, duration=3.5)
    assert not _problems(look.run(full, step=0.2), "no caption on screen")


def test_next_phrase_shown_just_before_its_first_word_is_no_gap():
    words = [{"text": w, "start": s, "end": s + 0.22} for w, s in zip(
        "here is the thing nobody tells you".split(), (0.2, 0.4, 0.6, 0.8, 1.1, 1.35, 1.6))]
    first = _text("here is the thing", 0.06, 0.5, 0.8, duration=1.0)
    second = _text("nobody tells you", 0.06, 0.5, 0.8, start=1.0, duration=1.5)
    comp = composition([BG, first, second], width=360, height=640, duration=2.5)
    rep = look.run(comp, step=0.25, words=words)
    assert not _problems(rep, "no caption on screen"), rep.text()


@pytest.mark.parametrize("step", [0.25, 0.2, 0.1])
def test_a_change_of_caption_style_in_a_pause_is_no_gap(step):
    words = [{"text": w, "start": a, "end": b} for w, a, b in (("your", 0.0, 0.4), ("screen,", 0.4, 0.82), ("one", 1.04, 1.44), ("word", 1.44, 1.8))]
    def run(second):
        styles = [layer("captions", {"words": words, "size": 0.05, "max_chars": n}, chain=[
            entry("transform", {"opacity": keyframes((0, a, "hold"), (t, 1 - a))})]) for n, a, t in ((20, 1, 1.02), (1, 0, second))]
        return _problems(look.run(composition([BG, *styles], width=360, height=640, duration=2), step=step), "no caption on screen")
    assert not run(1.02)
    gap, = run(1.5)
    assert gap.t == 1.04 and "from 1.04 s to 1.44 s" in gap.problem and '"one"' in gap.problem


def test_a_pause_between_phrases_needs_no_caption():
    words = [{"text": w, "start": s, "end": s + 0.4} for w, s in zip("right in middle your viewers".split(), (0.0, 0.4, 0.8, 1.9, 2.3))]
    held = [_text("right in middle", 0.06, 0.5, 0.8, duration=1.9), _text("your viewers", 0.06, 0.5, 0.8, start=1.9, duration=1.1)]
    gone = [_text("right in middle", 0.06, 0.5, 0.8, duration=1.5), held[1]]
    for shown in (held, gone):
        rep = look.run(composition([BG, *shown], width=360, height=640, duration=3), step=0.25, words=words)
        assert not _problems(rep, "no caption on screen"), rep.text()


def test_chinese_words_found_in_a_caption_shown_character_by_character():
    words = [{"text": "黑白", "start": 0.2, "end": 0.6}, {"text": "竖线。", "start": 0.6, "end": 1.2}]
    comp = composition([BG, _text("一 排 黑 白 竖 线", 0.06, 0.5, 0.8, font="Noto Sans SC")], width=360, height=640,
                       duration=1.5)
    assert not _problems(look.run(comp, step=0.2, words=words), "no caption on screen")


def test_section_check_gets_the_words_of_its_own_span(tmp_path, monkeypatch):
    from code2video.agent import __main__ as M
    wf = {"1": {"class_type": "C2V_Composition", "inputs": {"duration": 4.0}},
          "2": {"class_type": "C2V_Composition", "inputs": {"duration": 3.0}},
          "3": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["1", 0]}},
          "4": {"class_type": "C2V_RenderComposition", "inputs": {"composition": ["2", 0]}},
          "5": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["3", 0], "videos.video1": ["4", 0]}}}
    (tmp_path / "workflow.json").write_text(json.dumps(wf))
    words = [{"text": "opening", "start": 1.0, "end": 1.4}, {"text": "second", "start": 4.5, "end": 4.9}]
    (tmp_path / "brief.json").write_text(json.dumps({"captions": {"words": words}}))
    comp = composition([BG], width=64, height=36, duration=3.0)
    ui = {"c2vtool1": {"text": ["OK: no problems found."]}, "c2vtool3": {"text": [json.dumps(comp)]}}
    monkeypatch.setattr(M.Place, "comfy", lambda *a: type("C", (), {"run": lambda self, p: {"outputs": ui}})())
    seen = {}

    def run(comp_d, res, **kw):
        seen["words"] = kw["words"]
        raise SystemExit(0)
    monkeypatch.setattr(look, "run", run)
    with pytest.raises(SystemExit):
        M.main(["check", str(tmp_path / "workflow.json"), "--node", "2", "--base", str(tmp_path), "--url", "x"])
    assert seen["words"] == [{"text": "second", "start": 0.5, "end": pytest.approx(0.9)}]


def _brief_findings(comp, b, step=0.25):
    rep = look.run(comp, step=step)
    return brief.check(comp, b, rep)


def _bar(x, h_final, grow, fill="#30a0ff"):
    keys = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": grow[0], "value": [1, 0.0]},
                                                              {"t": grow[1], "value": [1, 1.0]}]}}
    return layer("shape", {"shape": "rect", "width": 0.12, "height": h_final, "fill": fill},
                 chain=[entry("transform", {"x": x, "y": 0.85, "anchor": [0.5, 1.0], "scale": keys})])


def test_chart_labels_out_of_step_with_their_bars():
    comp = composition([BG, layer("chart", {"chart": "bar", "entrance": "draw", "entrance_duration": 2.0,
                                            "data": {"labels": ["a", "b"], "series": [{"values": [2.1, 17.3]}]}},
                                  start=0.5)], width=640, height=360, duration=3)
    rep = look.run(comp, step=0.25)
    assert _problems(rep, "chart", "final numbers while the bars rise"), rep.text()
    counting = composition([BG, layer("chart", {"chart": "bar", "entrance": "count", "entrance_duration": 2.0,
                                                "data": {"labels": ["a"], "series": [{"values": [2.1]}]}})],
                           width=640, height=360, duration=3)
    assert not [f for f in look.run(counting, step=0.5).findings if "chart" in f.where]
    line = composition([BG, layer("chart", {"chart": "line", "entrance": "draw", "entrance_duration": 2.0,
                                            "data": {"labels": ["a", "b", "c"], "series": [{"values": [2, 5, 3]}]}})], width=640, height=360, duration=4)
    assert look.run(line, step=0.25).findings == []
    fixed = _text("17.3", 0.07, 0.3, 0.12)
    bars = [_bar(0.3, 0.6, (0.2, 2.2)), _bar(0.6, 0.3, (0.2, 2.2))]
    rep = look.run(composition([BG, *bars, fixed], width=640, height=360, duration=3), step=0.2)
    hit = _problems(rep, "\"17.3\"", "ahead of its bar")
    assert hit and hit[0].t < 2.2, rep.text()
    cnt = layer("counter", {"from": 0, "to": 17.3, "decimals": 1, "count_duration": 2.0, "delay": 0.2,
                            "easing": "linear", "size": 0.07}, chain=[entry("transform", {"x": 0.3, "y": 0.12})])
    keys = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0.2, "value": [1, 0.0]},
                                                              {"t": 2.2, "value": [1, 1.0], "easing": "linear"}]}}
    lin = layer("shape", {"shape": "rect", "width": 0.12, "height": 0.6, "fill": "#30a0ff"},
                chain=[entry("transform", {"x": 0.3, "y": 0.85, "anchor": [0.5, 1.0], "scale": keys})])
    rep = look.run(composition([BG, lin, bars[1], cnt], width=640, height=360, duration=3), step=0.2)
    assert not _problems(rep, "its bar"), rep.text()


def test_empty_frames_between_scenes_and_at_the_end():
    a = layer("group", {}, duration=1.5, children=[_text("First scene", 0.12, 0.5, 0.5), _rect(0.5, 0.2, 0.5, 0.8)])
    b = layer("group", {}, start=2.2, duration=1.5, children=[_text("Second", 0.12, 0.5, 0.5),
                                                              _rect(0.6, 0.2, 0.5, 0.2)])
    comp = composition([BG, a, b], width=640, height=360, duration=5)
    rep = look.run(comp, step=0.1)
    tr = _problems(rep, "transition", "hold nothing but the ground")
    assert tr and 1.4 <= tr[0].t <= 1.7, rep.text()
    assert _problems(rep, "ending", "hold nothing but the ground, to the end"), rep.text()
    assert rep.measures["max_text"] > 0.1 and rep.measures["end_fill"] < rep.measures["peak_fill"]
    full = composition([BG, _text("Always here", 0.12, 0.5, 0.5)], width=640, height=360, duration=3)
    assert not _problems(look.run(full, step=0.25), "hold nothing")
    quiet = composition([BG, a, _text("small", 0.05, 0.5, 0.5, start=1.5)], width=640, height=360, duration=5)
    assert not _problems(look.run(quiet, step=0.25), "hold nothing")
    assert not _problems(look.run(comp, step=0.25, bare_end=True), "ending")


def test_native_callout_ring_and_plated_text_follow_chrome():
    from code2video.render.renderer import render_frames
    import numpy as np
    ring = layer("callout", {"style": "ring", "text": "Ring", "target": [0.3, 0.4], "elbow": [0.6, 0.2],
                             "lens_size": 0.1, "line_width": 0.004, "dot_size": 0}, children=[])
    box = layer("callout", {"style": "box", "text": "Boxed", "target": [0.7, 0.7], "elbow": [0.8, 0.9],
                            "fill": "rgba(10,12,20,0.9)", "region": [0.1, 0.1]}, children=[])
    comp = composition([layer("background", {"fill": "#000"}), ring, box], width=640, height=360, duration=2)
    imgs = {b: render_frames(comp, [0.5, 1.9], backend=b).images for b in ("native", "chrome")}
    a = imgs["native"][1][..., :3].astype(np.float32).mean(-1)
    cx, cy, r = 0.3 * 640, 0.4 * 360, 0.1 * 360
    ys, xs = np.nonzero(a > 100)
    d = np.hypot(xs - cx, ys - cy)
    assert ((abs(d - r) < 3).sum()) > 0.6 * 2 * np.pi * r, "the ring is not drawn natively"
    diff = np.abs(imgs["native"][1][..., :3].astype(np.int16) - imgs["chrome"][1][..., :3].astype(np.int16)).max(-1)
    assert (diff > 64).mean() < 0.01


def test_a_check_inside_another_check_finds_what_it_finds_alone():
    words = [{"text": w, "start": i * 0.5, "end": i * 0.5 + 0.5} for i, w in enumerate("charts that count up".split())]
    caps = composition([BG, layer("captions", {"words": words, "size": 0.08})], width=640, height=360, duration=2)
    title = composition([BG, _text("Quarterly revenue", 0.12, 0.5, 0.4), _rect(0.3, 0.2, 0.5, 0.8)], width=640, height=360, duration=2)

    def seen(rep):
        return rep.to_json(), rep.text_tracks, rep.layer_samples
    alone = [seen(look.run(c, backend="native")) for c in (title, caps)]
    inner, started = [], []

    def check_captions():
        with render_thread.urgent():
            inner.append(seen(look.run(caps, backend="native")))

    def beat(text):
        if not started:
            started.append(threading.Thread(target=check_captions))
            started[0].start()
            while not render_thread._urgent and started[0].is_alive():
                time.sleep(0.01)
    outer = seen(look.run(title, backend="native", beat=beat))
    started[0].join()
    assert [outer, *inner] == alone
