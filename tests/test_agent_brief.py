from __future__ import annotations

import json

import pytest

from code2video.agent import brief, look, review
from code2video.agent.work import Place, linked_media
from code2video.schema.build import composition, entry, layer

pytestmark = pytest.mark.native_only


BG = layer("background", {"fill": "#101018"})


def _text(text, size, x, y, color="#ffffff", start=0.0, duration=None, chain=None, **kw):
    return layer("text", {"text": text, "size": size, "color": color, **kw}, start=start, duration=duration,
                 chain=[entry("transform", {"x": x, "y": y}), *(chain or [])])


def _rect(w, h, x, y, fill="#ff8800", start=0.0, duration=None, chain=None):
    return layer("shape", {"shape": "rect", "width": w, "height": h, "fill": fill}, start=start, duration=duration,
                 chain=[entry("transform", {"x": x, "y": y}), *(chain or [])])


def _problems(rep, *needles):
    return [f for f in rep.findings if all(n in (f.where + " " + f.problem) for n in needles)]


def _brief_findings(comp, b, step=0.25):
    rep = look.run(comp, step=step)
    return brief.check(comp, b, rep)


def test_brief_text_fidelity():
    comp = composition([BG, _text("NIMBUS", 0.12, 0.5, 0.3), _text("Think together", 0.06, 0.5, 0.5),
                        _text("Now in beta", 0.06, 0.5, 0.7), _text("8脳 faster", 0.05, 0.5, 0.85),
                        _text("Ana", 0.02, 0.1, 0.1)], width=640, height=360, duration=2)
    out = _brief_findings(comp, {"copy": ["Nimbus", "Think together."], "format": {"duration": 3}})
    txt = "\n".join(f.line() for f in out)
    assert "\"NIMBUS\" changes the casing of the brief's \"Nimbus\"" in txt
    assert "\"Now in beta\" is not in the brief" in txt
    assert "number \"8脳\"" in txt or "\"8脳 faster\"" in txt
    assert "\"Think together.\" is on screen without \".\"" in txt
    assert "duration is 2, the brief asks for 3" in txt
    assert any(f.level == "info" and "\"Ana\"" in f.problem for f in out)
    assert not _brief_findings(comp, {"format": {"duration": 2}}), "without copy no text is strange"
    own = "\n".join(f.line() for f in _brief_findings(comp, {"copy": ["Nimbus", "Think together."], "extra_text": True}))
    assert "is not in the brief" not in own and "changes the casing" in own and "is on screen without" in own
    ok = composition([BG, _text("Nimbus", 0.12, 0.5, 0.3), _text("Think", 0.06, 0.4, 0.5),
                      _text("together.", 0.06, 0.6, 0.5)], width=640, height=360, duration=2)
    assert not _brief_findings(ok, {"copy": ["Nimbus", "Think together."]})


def test_brief_of_one_film_section():
    b = {"copy": ["Opening title", "Second title", "The end"], "format": {"width": 640, "fps": 25, "duration": 6},
         "media": ["map.png"], "chart": {"type": "bar", "labels": ["a"], "values": [7]},
         "timing": [{"text": "Opening title", "from": 0, "to": 3}, {"text": "Second title", "from": 3, "to": 5}]}
    comp = composition([BG, _text("Second title", 0.12, 0.5, 0.3, start=1.0), _text("Made up", 0.12, 0.5, 0.6)],
                       width=640, height=360, duration=3)
    out = [f.line() for f in _brief_findings(comp, brief.section(b, 1, 2, 3.0, 6.0))]
    assert len(out) == 3, out
    assert "fps is 30, the brief asks for 25" in out[0] and "\"Made up\" is not in the brief" in out[1]
    assert "the brief asks for 0-2 s" in out[2]
    b["sections"] = [{"copy": ["Opening title"]}, {"copy": ["Second title", "The end"], "media": ["map.png"]}]
    out = "\n".join(f.line() for f in _brief_findings(comp, brief.section(b, 1, 2, 3.0, 6.0)))
    assert "\"The end\" is not on screen" in out and "map.png is not used" in out and "Opening" not in out


def test_brief_media_timing_sections_chart(tmp_path):
    from PIL import Image
    from code2video.media import MediaResolver
    Image.new("RGB", (320, 200), (200, 210, 230)).save(tmp_path / "app.png")
    res = MediaResolver({"input": tmp_path}, allow_files=False)
    img = layer("image", {"src": "input:app.png", "width": 0.5, "height": 0.5}, start=1.0, duration=1.0,
                chain=[entry("transform", {"x": 0.5, "y": 0.5}), entry("effect", {"name": "duotone"})])
    card = _rect(0.15, 0.1, 0.55, 0.5, start=1.2, duration=0.8)
    s1 = _text("Too many tabs.", 0.08, 0.5, 0.2, duration=1.8)
    cta = _text("Try it free", 0.08, 0.5, 0.5, start=2.0)
    lt = _text("Dr. Lena Ortiz", 0.05, 0.3, 0.85, start=1.0, duration=1.0)
    chart = layer("chart", {"chart": "line", "data": {"labels": ["2019", "2020"], "series": [{"name": "s", "values": [2.1, 3.0]}]}}, start=2.0)
    comp = composition([BG, s1, img, card, cta, lt, chart], width=640, height=360, duration=3)
    b = {"copy": ["Too many tabs.", "Try it free", "Dr. Lena Ortiz"], "allow": ["2019", "2020"],
         "media": [{"file": "app.png", "as_given": True}, {"file": "clip.mp4"}],
         "timing": [{"text": "Dr. Lena Ortiz", "from": 0.5, "to": 2.5}],
         "sections": [{"name": "problem", "copy": ["Too many tabs."]}, {"name": "app", "media": ["app.png"]},
                      {"name": "cta", "copy": ["Try it free"]}],
         "chart": {"type": "bar", "labels": ["2019", "2020"], "values": [2.1, 3.1]}}
    rep = look.run(comp, res, step=0.1)
    txt = "\n".join(f.line() for f in brief.check(comp, b, rep))
    assert "drawn over the supplied app.png" in txt, txt
    assert "duotone changes how the supplied app.png looks" in txt
    assert "the supplied clip.mp4 is not used" in txt
    assert "\"Dr. Lena Ortiz\"" in txt and "the brief asks for 0.5-2.5 s" in txt
    assert "\"problem\" and \"app\" are on screen together" in txt
    assert "type line, the brief asks for a bar chart" in txt and "values [2.1, 3.0] instead of [2.1, 3.1]" in txt
    asked = "\n".join(f.line() for f in brief.check(comp, {**b, "media": [{"file": "app.png"}, {"file": "clip.mp4"}]}, rep))
    assert "supplied app.png" not in asked and "the supplied clip.mp4 is not used" in asked
    nochart = composition([BG, _text("2019 2.1", 0.05, 0.5, 0.5)], width=640, height=360, duration=1)
    out = "\n".join(f.line() for f in _brief_findings(nochart, {"chart": b["chart"]}))
    assert "never on screen as numbers: 2020 3.1" in out


def test_a_text_outside_its_window_is_told_which_way_to_move():
    comp = composition([BG, _text("Ada Moreau", 0.08, 0.5, 0.5, start=1.0, duration=1.5)], width=320, height=180, duration=6)

    def fix(start, end):
        out = _brief_findings(comp, {"copy": ["Ada Moreau"], "timing": [{"text": "Ada Moreau", "from": start, "to": end}]})
        return next((f.fix for f in out if f.where == '"Ada Moreau"'), None)
    assert fix(1.0, 2.5) is None
    assert fix(2.0, 2.5) == "enter later, at 2 s and stay fully on screen until 2.5 s"
    assert fix(0.0, 1.5) == "enter so it is readable by 0.5 s and be off the screen by 2 s"
    assert fix(1.0, 4.0) == "enter so it is readable by 1.5 s and stay fully on screen until 4 s"


def test_a_supplied_model_in_a_3d_scene_is_used():
    scene = layer("scene3d", {"objects": [{"kind": "group", "params": {"objects": [{"kind": "model", "params": {"src": "input:drive.glb"}}]}}]})
    comp = composition([BG, scene], width=320, height=180, duration=1)
    used = lambda name: [f.problem for f in brief.check(comp, {"media": [{"file": name}]}, None)]
    assert used("drive.glb") == [] and used("input:drive.glb") == [] and used("other.glb") == ["the supplied other.glb is not used"]


def test_a_picture_that_comes_by_link_is_the_supplied_one():
    comp = composition([BG, layer("image", {"src": "sha256:ab.png"}, chain=[entry("effect", {"name": "glow"})])], width=320, height=180, duration=1)
    told = lambda linked: [f.problem for f in brief.check(comp, {"media": [{"file": "app.png", "as_given": True}]}, None, linked)]
    assert told({}) == ["the supplied app.png is not used"] and told({"app.png": ["sha256:other.png"]}) == []
    assert told({"app.png": ["sha256:ab.png"]}) == ["glow changes how the supplied app.png looks"]


def test_brief_load_reads_caption_words(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "words.json").write_text(json.dumps([{"text": "hi", "start": 0, "end": 0.3}]))
    (tmp_path / "brief.json").write_text(json.dumps({"captions": {"words": "media/words.json"}}))
    assert brief.load(tmp_path / "brief.json")["_words"][0]["text"] == "hi"


@pytest.mark.parametrize("bad,name", [({"extraText": True}, "extra_text"), ({"media": [{"file": "a.png", "asGiven": True}]}, "as_given")])
def test_a_brief_with_an_unknown_field_is_refused_with_its_name(bad, name):
    with pytest.raises(ValueError, match=f"did you mean {name}"):
        brief.read(bad, None)


def test_a_review_is_its_errors_and_the_measures_outside_human_work():
    found = [{"t": 1, "where": "title", "problem": "cut off", "fix": "smaller"}]
    far = review.outside({"duration": 5, "largest_text": 0.7}, "title")
    assert review.verdict([], [], {})[0] == "PASS" and "nothing was compared" in review.verdict([], [])[1]
    assert review.verdict(found, [])[0] == review.verdict([], far)[0] == "FIX"
    assert "1 blocking" in review.verdict(found, far)[1] and "human range" in review.verdict(found, far)[1]
    text = review.report(found, far)
    assert "BLOCKING: t=1.0s · title · cut off" in text and "measured: t=-" in text and "verdict: FIX" in text
    assert review.parse('Here it is: {"blocking": []}') == []
    with pytest.raises(ValueError, match="did not answer"):
        review.parse('{"scores": {}}')


def test_review_prompt_carries_the_copy(tmp_path):
    import av
    import numpy as np
    v = tmp_path / "v.mp4"
    with av.open(str(v), "w") as c:
        s = c.add_stream("libx264", rate=30)
        s.width, s.height, s.pix_fmt = 320, 180, "yuv420p"
        for i in range(30):
            for pk in s.encode(av.VideoFrame.from_ndarray(np.full((180, 320, 3), i * 4, np.uint8), format="rgb24")):
                c.mux(pk)
        for pk in s.encode():
            c.mux(pk)
    review.make_inputs(v, "A title.", tmp_path / "r", brief_json={"copy": ["Nimbus", "Think together."]})
    p = (tmp_path / "r" / "prompt.md").read_text(encoding="utf-8")
    assert "\"Think together.\"" in p and "blocking" in p and "score" not in p.lower()


def test_a_piece_is_measured_against_human_pieces_of_its_own_kind():
    h = review.HUMAN["chart"]
    inside = {"largest_text": sum(h["largest_text"]) / 2, "longest_still": h["longest_still"] / 2, "final_hold": h["final_hold"] / 2,
              "duration": 9.0}
    assert review.outside(inside, "chart") == [] and review.uncompared(inside, "chart", "") == {}
    notes = review.outside({"largest_text": h["largest_text"][0] / 2, "longest_still": h["longest_still"] + 1,
                            "final_hold": h["final_hold"] + 1, "duration": 20.0}, "chart")
    assert [n["where"].split()[0] for n in notes] == ["largest", "whole", "ending"]
    assert notes[0]["target"].startswith("human chart pieces: ") and f"n = {h['n']}" in notes[0]["target"]
    held = {"largest_text": 0.02, "longest_still": 12.0, "final_hold": 12.0, "duration": 12.0}
    assert len(review.outside(held, "title")) == 3 and review.outside(held, "data") == []
    assert [n["measured"] for n in review.outside({**held, "duration": 45.0, "longest_still": 40.0}, "data")] == ["longest still 40 s"]
    assert review.outside(held, None) == []
    assert [review.kind_of(b) for b in ({"category": "data"}, {"category": "game trailer"}, {}, None)] == ["data", None, None, None]


def test_brief_flags_supplied_media_pushed_out_of_frame(tmp_path):
    from PIL import Image
    from code2video.media import MediaResolver
    Image.new("RGB", (320, 200), (200, 210, 230)).save(tmp_path / "app.png")
    res = MediaResolver({"input": tmp_path}, allow_files=False)
    push = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": 1.0}, {"t": 1.0, "value": 1.8}]}}
    img = layer("image", {"src": "input:app.png", "width": 0.8, "height": 0.8},
                chain=[entry("transform", {"x": 0.5, "y": 0.5, "scale": push})])
    comp = composition([BG, img], width=640, height=360, duration=2)
    rep = look.run(comp, res, step=0.25)
    out = brief.check(comp, {"media": [{"file": "app.png", "as_given": True}]}, rep)
    assert any("cut off by the frame edge" in f.problem for f in out), [f.line() for f in out]
    assert not brief.check(comp, {"media": [{"file": "app.png"}]}, rep)


def test_the_answer_says_what_it_did_not_compare_and_why():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.mcp.looking import compared
    check = {"duration": 18.0, "largest_text": 0.08, "longest_still": 5.5, "final_hold": 5.5}
    render = {"duration": 17.97, "cuts_per_min": 0.0, "change_share": 0.078, "longest_still": 5.5, "still_share": 0.922}
    for measures in (check, render):
        got = compared({"category": "explainer"}, measures, "untaken")
        assert "human_pieces" not in got and "outside_what_human_pieces_do" not in got
        assert set(got["not_compared"]) == set(review.LONG_MEASURES)
        assert all("shorter than the human explainer films (8.5-21 minutes)" in got["not_compared"][k]
                   for k in ("cuts_per_min", "change_share", "still_share", "longest_still"))
        assert got["not_compared"]["largest_text"] == "no human data for this kind" and got["not_compared"]["wpm"] == "untaken"
        assert "title (5-30 s), chart (5-43 s)" in got["category_for_this_length"]
    cutty = {"duration": 146.9, "cuts_per_min": 19.61, "change_share": 0.33, "longest_still": 2.1, "still_share": 0.67}
    got = compared({"category": "data"}, cutty, "untaken")
    assert got["human_pieces"] == {"n": 6, "longest_still": 34.6} and got["outside_what_human_pieces_do"] == []
    assert "146.9 s" in got["not_compared"]["cuts_per_min"] and "No measured human piece" in got["category_for_this_length"]
    got = compared({"category": "data"}, {**cutty, "duration": 305.0}, "untaken")
    assert "category_for_this_length" not in got and got["human_pieces"]["cuts_per_min"] == (0.0, 6.17)
    assert [n["measured"] for n in got["outside_what_human_pieces_do"]] == ["hard cuts per minute 19.61"]
    long_check = compared({"category": "data"}, {**check, "duration": 305.0}, "c2v_check does not measure it")
    assert long_check["not_compared"]["cuts_per_min"] == "c2v_check does not measure it"
    assert set(long_check["human_pieces"]) == {"n", "longest_still"}
    short = compared({"category": "3d-short"}, cutty, "untaken")
    assert set(short["human_pieces"]) == {"n", "cuts_per_min", "change_share", "longest_still", "still_share"} and "category_for_this_length" not in short
    assert [n["measured"].rsplit(" ", 1)[0] for n in short["outside_what_human_pieces_do"]] == [
        "share of time with a visible change", "share of time in stills over 1.5 s"]
    assert "shorter than the human 3d-short films" in compared({"category": "3d-short"}, {**cutty, "duration": 20.0}, "")["not_compared"]["cuts_per_min"]
    assert compared({"category": "title"}, check | {"longest_still": 3.0, "final_hold": 3.0}, "") == {
        "kind": "title", "human_pieces": review.human_range("title"), "outside_what_human_pieces_do": []}
    assert set(compared({"category": "title"}, None, "not checked")["not_compared"]) == set(review.MEASURES)
    assert compared(None, check, "") == compared({"copy": ["Hi"]}, check, "") == {"not_compared": "the brief names no category"}
    assert "'logo-sting'" in compared({"category": "logo-sting"}, check, "")["not_compared"]


def test_a_film_of_two_frames_has_measures():
    rep = look.run(composition([BG, _text("Hello", 0.2, 0.5, 0.5)], width=640, height=360, fps=10, duration=0.2))
    got = review.measures_of_looks([{"motion": rep.motion, "measures": rep.measures, "duration": 0.2}])
    assert got["longest_still"] == got["duration"] == 0.2 and got["largest_text"] == 0.2 and got["final_hold"] is None


def test_text_no_human_piece_goes_below_is_named_once_and_only_at_its_largest():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.agent.work import Checked
    from code2video.kinds import load_all
    from code2video.nodes.render import look_findings
    from code2video.schema import build
    load_all()

    def text(words, size, y, chain=()):
        return build.layer("text", {"text": words, "size": size}, chain=[build.entry("transform", {"y": y}), *chain])
    comp = build.composition([build.layer("background", {"fill": "#0f1a24"}), text("Northern Lights", 0.14, 0.4),
                              text("A film by Ada", 0.006, 0.6),
                              text("Growing", 0.05, 0.8, [build.entry("enter", {"preset": "scale", "duration": 1.0})])],
                             width=640, height=360, fps=10, duration=2)
    done = Checked("", look_findings(comp), comp, look.run(comp, step=0.5))
    small = [f for f in done.findings if "too small" in f.problem]
    assert [f.where for f in small] == ['layers[2] text "A film by Ada"'] and "2.2 px at 640x360" in small[0].problem


SOUND = {"a": {"class_type": "C2V_AudioTrack", "inputs": {"src": "input:song.wav"}}}
BEATS = {"g": {"class_type": "C2V_BeatGrid", "inputs": {"audio": ["a", 0]}},
         "bt": {"class_type": "C2V_BeatTime", "inputs": {"beats": ["g", 0], "beat": 1}},
         "t": {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "start": ["bt", 0]}}}
FEATURE = {"f": {"class_type": "C2V_AudioFeature", "inputs": {"audio": ["a", 0]}},
           "t": {"class_type": "C2V_ShapeLayer", "inputs": {"width": ["f", 0]}}}


@pytest.mark.parametrize("nodes, inputs, used", [
    (SOUND, {"audio.track0": ["a", 0]}, True),
    (SOUND, {"audio.track7": ["a", 0]}, True),
    ({**SOUND, **BEATS}, {"layers.layer0": ["t", 0]}, True),
    ({**SOUND, **FEATURE}, {"layers.layer0": ["t", 0]}, True),
    ({"p": {"class_type": "PrimitiveString", "inputs": {"value": "input:song.wav"}},
      "a": {"class_type": "C2V_AudioTrack", "inputs": {"src": ["p", 0]}}, **BEATS}, {"layers.layer0": ["t", 0]}, True),
    ({**SOUND, "m": {"class_type": "C2V_MixAudio", "inputs": {"tracks.track0": ["a", 0]}},
      "join": {"class_type": "ConcatenateVideo", "inputs": {"complete_audio": ["m", 0]}}}, {}, True),
    (SOUND, {}, False),
    ({**SOUND, "g": BEATS["g"]}, {}, False),
    ({"o": {"class_type": "LoadAudio", "inputs": {"audio": "other.wav"}},
      "a": {"class_type": "C2V_AudioTrack", "inputs": {"src": "input:song.wav", "audio": ["o", 0]}}}, {"audio.track0": ["a", 0]}, False)])
def test_a_supplied_sound_is_used_where_it_is_heard_or_measured(nodes, inputs, used):
    wf = {**nodes, "comp": {"class_type": "C2V_Composition", "inputs": inputs}}
    comp = composition([BG], width=320, height=180, duration=1)
    told = [f.problem for f in brief.check(comp, {"media": [{"file": "song.wav"}]}, None, linked_media(wf, "comp", Place()))]
    assert told == ([] if used else ["the supplied song.wav is not used"])


def test_the_sound_of_a_composition_is_used():
    comp = composition([BG], width=320, height=180, duration=1, audio=[entry("track", {"src": "input:talk.mp4", "start": 0})])
    told = lambda name: [f.problem for f in brief.check(comp, {"media": [{"file": name, "as_given": True}]}, None)]
    assert told("talk.mp4") == [] and told("other.wav") == ["the supplied other.wav is not used"]
