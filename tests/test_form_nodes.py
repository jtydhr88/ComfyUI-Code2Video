from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from code2video import captions as cap
from code2video import chartdata, speech, tabledata
from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video.nodes.audio import AudioTrackNode, BeatGrid, Transcribe, WordTimings, analysis_input  # noqa: E402
from code2video.nodes.form import FormValue, Table  # noqa: E402
from code2video.schema import validate, validate_layer  # noqa: E402

pytestmark = pytest.mark.neutral
DRINKS = "珍珠奶茶 420 380 450\n柠檬茶 150 160 240"


@pytest.mark.parametrize("text", [DRINKS, DRINKS.replace(" ", "\t"), DRINKS.replace(" ", ","), "\n" + DRINKS.replace("\n", "  \n\n") + "\n"])
def test_a_pasted_table_drives_charts_totals_and_labels(text):
    data, running, totals, total, name, value = Table.execute(text, 1, -1).result
    chart = chartdata.parse(data)
    assert chart["labels"] == ["1", "2", "3"] and [(s["name"], s["values"]) for s in chart["series"]] == [
        ("珍珠奶茶", [420, 380, 450]), ("柠檬茶", [150, 160, 240])]
    assert [s["values"] for s in chartdata.parse(running)["series"]] == [[420, 800, 1250], [150, 310, 550]]
    assert chartdata.parse(totals)["labels"] == ["珍珠奶茶", "柠檬茶"] and (total, name, value) == (1800.0, "柠檬茶", 550.0)
    assert Table.execute(text, 0, 2).result[4:] == ("珍珠奶茶", 450.0)


def test_a_table_with_column_names_and_names_of_several_words():
    t = tabledata.read('drink,Jan,Feb\nIced green tea,"1,200",3.5')
    assert t.columns == ["Jan", "Feb"] and t.rows == [("Iced green tea", [1200.0, 3.5])]
    assert tabledata.read("Iced green tea 12 -3.5").rows == [("Iced green tea", [12.0, -3.5])]


@pytest.mark.parametrize("text, said", [("", "one line per item"), ("Tea 1 2\nCoffee 3", "Coffee.*has 1 numbers, the lines above have 2"),
                                        ("Tea 1 2\nCoffee", "line 2 has no numbers")])
def test_a_table_that_cannot_be_read_names_the_line(text, said):
    with pytest.raises(ValueError, match=said):
        Table.execute(text)


def test_a_form_value_for_any_node():
    form = {"word": {"type": "string", "default": "trick"}, "share": {"type": "number", "default": 62.4}, "rows": {"type": "json", "default": [1]}}
    assert FormValue.execute(form, "word").result == ("trick", 0.0, 0) and FormValue.execute(form, "share").result == ("62.4", 62.4, 62)
    assert FormValue.execute(form, "rows").result[0] == "[1]"
    with pytest.raises(ValueError, match="the form has no 'wrd'.*did you mean word"):
        FormValue.execute(form, "wrd")


def test_a_word_that_is_not_said_starts_nothing():
    words = json.dumps([{"text": "one", "start": 0.5, "end": 0.8}, {"text": "trick", "start": 1.2, "end": 1.6}])
    time = lambda **kw: WordTimings.execute(words, **kw).result[1]
    assert time(word="trick", offset=2.0) == 3.2 and time(word="trick", missing="never") == 1.2
    assert time(word="magic", missing="never") > 9000 and time(word="", missing="never") > 9000 and time(word="") == 0.5
    with pytest.raises(ValueError, match="occurs 0 time"):
        time(word="magic")


def test_a_layer_of_an_unsaid_word_is_left_out_without_a_finding():
    away = float(WordTimings.execute('[{"text": "one", "start": 0.5, "end": 0.8}]', word="magic", missing="never").result[1])
    text = {"v": 1, "kind": "text", "params": {"text": "a", "size": 0.1}, "duration": 1, "chain": []}

    def warned(start):
        group = {"v": 1, "kind": "group", "params": {}, "start": start, "chain": [], "children": [{**text, "start": 0}]}
        comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 4}, "layers": [{**text, "start": start}, group]}
        return validate(comp).warnings
    assert warned(away) == [] and "never seen" in warned(9)[0].message


def test_words_are_transcribed_once(tmp_path, monkeypatch):
    import folder_paths
    heard = []
    monkeypatch.setattr(folder_paths, "get_system_user_directory", lambda name: str(tmp_path / name))
    monkeypatch.setattr(speech, "whisper_models", lambda: {"base": tmp_path})
    monkeypatch.setattr(speech, "transcribe", lambda *a: heard.append(a) or {"words": [{"text": "hi", "start": 0, "end": 1}], "language": "", "detected": ""})
    signal, token = np.zeros((1, 160), np.float32), speech.known_only.set(True)
    try:
        with pytest.raises(speech.NotHeard):
            speech.heard(signal, 16000, "base")
        speech.known_only.set(False)
        first = speech.heard(signal, 16000, "base")
        speech.known_only.set(True)
        assert speech.heard(signal, 16000, "base") == first and len(heard) == 1
        with pytest.raises(speech.NotHeard):
            speech.heard(signal, 16000, "base", "zh")
    finally:
        speech.known_only.reset(token)


class Listener:
    is_multilingual, device = True, "cpu"
    dims = SimpleNamespace(n_mels=80)

    def __init__(self, chance):
        self.chance = chance

    def detect_language(self, mel):
        return None, self.chance


@pytest.mark.parametrize("language, chance, detected", [
    ("zh", {"en": 0.99, "zh": 0.01}, "en"), ("en", {"en": 0.99, "zh": 0.01}, ""), ("English", {"en": 0.99, "zh": 0.01}, ""),
    ("zh", {"en": 0.25, "jw": 0.2, "zh": 0.1}, "")])
def test_speech_in_another_language_than_the_one_set_is_found(language, chance, detected):
    pytest.importorskip("whisper")
    said = {"language": language, "detected": speech._other_language(Listener(chance), np.zeros(32000, np.float32), 0.5, language)}
    assert said["detected"] == detected
    found = speech.language_findings("words", said)
    assert [f.level for f in found] == ["warning"] * bool(detected)
    assert all("'zh'" in f.problem and "'en'" in f.problem and "language empty" in f.fix for f in found)


def test_params_of_another_transition_are_named():
    seam = {"preset": "cube", "params": {"smoothness": 0.5}}
    layers = [{"v": 1, "kind": "shape", "duration": 1, "params": {"shape": "rect"}}] * 2
    rep = validate_layer({"v": 1, "kind": "sequence", "params": {"transitions": [seam]}, "children": layers})
    assert "transition 'cube' has no param 'smoothness'" in rep.text() and "it takes persp" in rep.text()


@pytest.mark.parametrize("field, wrong", [({"type": "string", "default": "Tea 420 380\nCoffee 150 160"}, True),
                                          ({"type": "json", "default": {"labels": ["a"], "series": [{"name": "x", "values": [1]}]}}, False)])
def test_a_chart_of_a_text_field_is_sent_to_the_table_node(field, wrong):
    chart = {"v": 1, "kind": "chart", "params": {"data": {"$param": "table"}, "chart": "bar"}}
    comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 36, "fps": 10, "duration": 1}, "params": {"table": field},
            "layers": [{"v": 1, "kind": "group", "params": {}, "children": [chart]}]}
    found = validate(comp).errors
    assert [(i.path, "C2V_Table" in i.fix) for i in found] == ([("layers[0].children[0].params.data", True)] if wrong else []), found


def _pieces(line, page=None):
    return [{"text": t, "start": i * 0.2, "end": i * 0.2 + 0.2} | ({"new_page": True} if i == page else {}) for i, t in enumerate(line.split("/"))]


@pytest.mark.parametrize("pieces, words", [
    ("数/据/显示/有/62/%/的/居/民/每/周/都会/去/公园/走走/。", "数据/显示/有/62%/的/居民/每周/都会/去/公园/走走。"),
    ("一/年/卖/出/珍/珠/奶/茶/，/第/一/名", "一年/卖出/珍珠/奶茶，/第一名"),
    ("數/據/顯/示/居/民/每/週/去/公/園", "數據/顯示/居民/每週/去/公園"),
    ("Is/that/right/?", "Is/that/right?")])
def test_pieces_of_a_word_are_one_word(pieces, words):
    got = cap.parse(json.dumps(_pieces(pieces)))
    assert "/".join(w["text"] for w in got) == words
    assert got[-1]["end"] == pytest.approx(0.2 * len(pieces.split("/")))


NAMES = ["张伟", "王芳", "马斯克", "抖音", "小红书", "大模型", "工作流", "赵磊", "提示词", "折叠屏"]


@pytest.mark.parametrize("line", ["今天我们请到了张伟和他的同事王芳一起来聊聊", "这个工作流用了三个节点和一个大模型", "马斯克在发布会上说特斯拉明年会涨价",
                                  "打开微信扫一扫就能看到我们的抖音和小红书", "机器学习工程师赵磊正在微调扩散模型", "她分享了提示词和折叠屏手机的写法"])
@pytest.mark.parametrize("chars", (6, 8, 10, 14))
def test_names_and_new_words_stay_on_one_line(line, chars):
    from code2video.schema.registry import REGISTRY
    from code2video.render.native.kinds.captions import paginate
    pages = paginate(cap.parse(line, 6.0), {**REGISTRY.get("layer", "captions").defaults(), "max_chars": chars}, 1080, 1920)
    lines = ["".join(w.text for w in ln["words"]) for pg in pages for ln in pg.lines]
    assert "".join(lines) == line and max(map(len, lines)) <= chars
    assert [n for n in NAMES if n in line and not any(n in ln for ln in lines)] == []


def test_words_of_a_transcription_are_kept_as_they_are():
    said = [{"text": t, "start": i, "end": i + 1} for i, t in enumerate(["这", "款", "云途", "手机", "，", "5", "分钟", "充满"])]
    words = cap.parse(json.dumps(said))
    assert [w["text"] for w in words] == ["这款", "云途", "手机，", "5", "分钟", "充满"] and [w["text"] for w in words if w.get("keep")] == ["分钟"]
    assert not any(w.get("new_page") for w in words) and cap.parse(json.dumps(words)) == words


def test_a_new_page_stays_where_the_film_put_it():
    assert [w["text"] for w in cap.finish(_pieces("居/民/居/民", 1))] == ["居", "民", "居民"]


def test_a_chinese_keyword_is_found_across_words():
    words = json.dumps(_pieces("他/们/每/周/都会/去/公园/走走"))
    find = lambda w: speech.find_word(cap.parse(words), w)["start"]
    assert find("公园") == 1.2 and find("去公园") == 1.0 and find("周") == pytest.approx(0.4)
    assert speech.find_word(cap.parse("it is a big day today"), "big day")["text"] == "big day"
    with pytest.raises(ValueError, match="occurs 0 time"):
        speech.find_word(cap.parse("it is a big day today"), "ig day")


@pytest.mark.parametrize("line", ["数据显示有62%的居民每周都会去公园走走，风景很好。", "小镇去年做了一次公园调查，结果让人有点意外了。"])
@pytest.mark.parametrize("chars", range(5, 13))
def test_caption_lines_break_between_words(line, chars):
    from code2video.schema.registry import REGISTRY
    from code2video.render.native.kinds.captions import paginate
    words = cap.parse(line, 6.0)
    pages = paginate(words, {**REGISTRY.get("layer", "captions").defaults(), "max_chars": chars}, 1080, 1920)
    lines = [[w.text for w in ln["words"]] for pg in pages for ln in pg.lines]
    assert [t for ln in lines for t in ln] == [w["text"] for w in words]
    assert not [ln for pg in pages for ln in pg.lines[1:] if len("".join(w.text for w in ln["words"]).strip("，。")) < 2]


@pytest.mark.parametrize("trim", [{}, {"start_time": 0.5, "duration": 1.0}])
def test_the_sound_of_a_video_is_read_without_its_frames(tmp_path, monkeypatch, trim):
    from comfy_api.latest._input_impl.video_types import VideoFromFile

    from code2video.preview import sound
    from tests.media_fixtures import make_video
    make_video(tmp_path / "v.mp4")
    video = VideoFromFile(str(tmp_path / "v.mp4"), **trim)
    core = video.get_components()
    monkeypatch.setattr(VideoFromFile, "get_components", lambda self: pytest.fail("the frames were decoded"))
    _, (audio,), (fps,), _, _ = sound.components(video)
    assert (audio["waveform"] == core.audio["waveform"]).all() and audio["sample_rate"] == core.audio["sample_rate"]
    assert fps == float(core.frame_rate)
    prompt = {"g": {"class_type": "GetVideoComponents", "inputs": {"video": ["v", 0]}}, "t": {"class_type": "C2V_Transcribe", "inputs": {"audio": ["g", 1]}}}
    assert sound.only("g", prompt) and not sound.only("g", prompt | {"i": {"class_type": "PreviewImage", "inputs": {"images": ["g", 0]}}})


def test_the_length_of_a_film_is_a_form_value():
    from code2video.nodes.motion import TimeRemap
    code, text = {"v": 1, "kind": "code", "params": {}}, {"v": 1, "kind": "text", "duration": 3.0, "params": {"text": "x"}}
    group = {"v": 1, "kind": "group", "duration": 39.0, "params": {}, "children": [code, text]}

    def timed(layer, **kw):
        out = TimeRemap.execute(layer, **kw).args[0]
        return out["duration"], out["chain"][-1]["params"]["speed"]
    assert timed(group, duration=39.0) == (39.0, 1.0) and timed(group, duration=20.0) == (20.0, 1.95)
    assert timed(group, duration=20.0, fit_duration=False) == (20.0, 1.0) and timed(group, duration=20.0, speed=0.5) == (20.0, 0.5)
    assert timed(group, speed=2.0) == (19.5, 2.0)
    del group["duration"]
    with pytest.raises(ValueError, match=r"Group has no length to fit into 20 s, its layers\.layer0 \(code\) lasts until the Group ends"):
        timed(group, duration=20.0)


@pytest.mark.parametrize("remap", [{"speed": 2.0}, {"curve": {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": 0}, {"t": 5, "value": 10}]}}}])
def test_layer_times_go_through_the_time_remap_of_a_parent(remap):
    from code2video.schema import validate
    from code2video.schema.timing import spans
    text = lambda start, d=2.0: {"v": 1, "kind": "text", "start": start, "duration": d, "params": {"text": "x"}, "chain": []}
    group = {"v": 1, "kind": "group", "duration": 5.0, "params": {}, "children": [text(1.0), text(7.0), text(8.0, 1.0), text(12.0)],
             "chain": [{"v": 1, "kind": "timeRemap", "params": remap}]}
    comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 36, "fps": 30, "duration": 5.0}, "layers": [group]}
    shown = {s.path: (s.start, s.end) for s in spans(comp)}
    assert shown["0/0"] == pytest.approx((0.5, 1.5), abs=0.04) and shown["0/1"] == pytest.approx((3.5, 4.5), abs=0.04)
    assert spans(comp)[1].rate == pytest.approx(0.5, abs=0.01) and [s.start for s in spans(comp, on_screen=False)][1:3] == [1.0, 7.0]
    late = [i.path for i in validate(comp).issues if "never seen" in i.message]
    assert late == ["layers[0].children[3]"]


def test_layer_times_under_a_reversed_group():
    from code2video.schema.timing import spans
    dot = {"v": 1, "kind": "text", "start": 0.0, "duration": 1.0, "params": {"text": "x"}}
    group = {"v": 1, "kind": "group", "duration": 4.0, "params": {}, "children": [dot], "chain": [{"v": 1, "kind": "timeRemap", "params": {"reverse": True}}]}
    s = spans({"canvas": {"width": 64, "height": 36, "fps": 30, "duration": 4.0}, "layers": [group]})[1]
    assert (s.start, s.end) == pytest.approx((3.0, 4.0), abs=0.04)


@pytest.mark.parametrize("backend", ["native", "chrome"])
def test_a_layer_plays_on_the_screen_of_a_3d_device(backend, tmp_path):
    from code2video.media import MediaResolver
    from code2video.nodes.device import device_3d
    from code2video.render import render_frames
    from code2video.render.chrome import find_chrome
    if backend == "chrome" and not find_chrome():
        pytest.skip("needs Chrome")
    keys = lambda *kv: {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": t, "value": v} for t, v in kv]}}
    dot = {"v": 1, "kind": "shape", "params": {"shape": "rect", "width": 1.0, "height": 0.2, "fill": "{{ink}}"},
           "chain": [{"v": 1, "kind": "transform", "params": {"y": keys((0, 0.2), (1, 0.8))}}]}
    phone = device_3d("phone", {"screen_color": "#0000ff"}, dot, 0.08)
    camera = {"v": 1, "kind": "camera", "params": {"position": [0, 0, 5], "fov": 30}, "chain": []}
    scene = {"v": 1, "kind": "scene3d", "params": {"objects": [phone, camera]}}
    group = {"v": 1, "kind": "group", "params": {}, "children": [scene], "chain": [{"v": 1, "kind": "timeRemap", "params": {"speed": 2.0}}]}
    comp = {"v": 1, "kind": "composition", "canvas": {"width": 320, "height": 320, "fps": 10, "duration": 0.6, "background": "#000000"},
            "params": {"ink": {"type": "color", "default": "#ff0000"}}, "layers": [group]}
    at = []
    for img in render_frames(comp, [0, 0.3, 0.5], backend=backend, resolver=MediaResolver(roots={}, store=tmp_path)).images:
        red, blue = (img[..., 0] > 200) & (img[..., 2] < 60), (img[..., 2] > 200) & (img[..., 0] < 60)
        assert red.sum() > 500 and blue.sum() > 2000
        at.append(np.nonzero(red)[0].mean())
    assert at[1] - at[0] > 60 and at[2] - at[1] > 40


MARKS = {"red": (255, 0, 0), "green": (0, 255, 0), "yellow": (255, 255, 0), "cyan": (0, 255, 255)}


def marked_screen(kind, folder):
    import torch
    from comfy_api.latest import InputImpl, Types
    from fractions import Fraction
    img = np.full((180, 320, 3), 128, np.uint8)
    for color, box in zip(MARKS.values(), [np.s_[:40, :40], np.s_[:40, -40:], np.s_[-40:, :40], np.s_[-40:, -40:]]):
        img[box] = color
    images = torch.from_numpy(img)[None].float() / 255
    if kind == "image":
        return images
    InputImpl.VideoFromComponents(Types.VideoComponents(images=images.repeat(10, 1, 1, 1), frame_rate=Fraction(10))).save_to(str(folder / "marks.mp4"))
    return InputImpl.VideoFromFile(str(folder / "marks.mp4"))


def marks_on_screen(img):
    near = lambda color: np.abs(img[..., :3].astype(int) - color).max(-1) < 70
    seen = {k: near(c) for k, c in MARKS.items()}
    ys, xs = np.nonzero(np.any([*seen.values(), near((255, 0, 255)), near((128, 128, 128))], 0))
    w, h = np.ptp(xs), np.ptp(ys)
    return {k: ((np.nonzero(m)[1].mean() - xs.min()) / w, (np.nonzero(m)[0].mean() - ys.min()) / h) for k, m in seen.items() if m.sum() > 20}


@pytest.mark.parametrize("backend", ["native", "chrome"])
@pytest.mark.parametrize("kind", ["image", "video"])
def test_a_picture_fits_the_screen_of_a_3d_device_as_it_does_in_2d(backend, kind, tmp_path, monkeypatch):
    from code2video.media import MediaResolver
    from code2video.nodes import common, device
    from code2video.render import render_frames
    from code2video.render.chrome import find_chrome
    if backend == "chrome" and not find_chrome():
        pytest.skip("needs Chrome")
    media = MediaResolver(roots={}, store=tmp_path / "store")
    for module in (common, device):
        monkeypatch.setattr(module, "resolver", lambda: media)
    screen = marked_screen(kind, tmp_path)
    monkeypatch.setattr(MediaResolver, "ref_for_path", lambda self, p: self.store_file(p))
    camera = {"v": 1, "kind": "camera", "params": {"position": [0, 0, 5], "fov": 30}, "chain": []}
    for fit, count in (("contain", 4), ("fill", 4), ("cover", 0)):
        flat, body = device.DeviceMockup.execute("phone", screen, fit, screen_color="#ff00ff").result
        scene = {"v": 1, "kind": "scene3d", "params": {"objects": [body, camera], "tone_mapping": "none"}}
        a, b = (marks_on_screen(render_frames({"v": 1, "kind": "composition", "canvas": {
            "width": 320, "height": 320, "fps": 10, "duration": 0.5, "background": "#000000"}, "layers": [x]}, [0.2], backend=backend,
            resolver=media).images[0]) for x in (flat, scene))
        assert len(a) == count and a.keys() == b.keys(), fit
        assert all(np.abs(np.subtract(a[k], b[k])).max() < 0.03 for k in a), (fit, a, b)


def test_the_film_is_the_composition_whose_render_feeds_nothing():
    from code2video.agent.client import film_renders, film_sections, root_composition, transparent_renders
    from code2video.agent.work import output_node
    from code2video.mcp.films import with_render
    comp = lambda *links: {"class_type": "C2V_Composition", "inputs": {f"layers.layer{i}": [k, 0] for i, k in enumerate(links)}}
    render = lambda c, **kw: {"class_type": "C2V_RenderComposition", "inputs": {"composition": [c, 0], **kw}}
    nodes = {"screen": comp("a"), "screen_out": render("screen", transparent=True), "phone": {"class_type": "C2V_DeviceMockup", "inputs": {"screen": ["screen_out", 0]}},
             "a": {"class_type": "C2V_TextLayer", "inputs": {}}, "main": comp("phone"), "out": render("main")}
    for order in (list(nodes), list(nodes)[::-1]):
        wf = {k: nodes[k] for k in order}
        assert film_renders(wf) == ["out"] and root_composition(wf) == "main" and output_node(wf) == "out" and not transparent_renders(wf)
        bare = {k: n for k, n in wf.items() if k != "out"}
        assert root_composition(bare) == "main" and with_render(bare, "film")["render"]["inputs"]["composition"] == ["main", 0]
        two = {**wf, "end": comp("a"), "end_out": render("end"), "join": {"class_type": "ConcatenateVideo", "inputs": {"videos.video0": ["out", 0], "videos.video1": ["end_out", 0]}}}
        assert {c for _, c, _ in film_sections(two)} == {"main", "end"}


def test_the_sound_of_a_video_goes_where_an_audio_goes(monkeypatch):
    from pathlib import Path

    from comfy_api.latest import InputImpl
    from comfy_extras.nodes_audio import load
    clip = Path(__file__).resolve().parents[1] / "examples" / "media" / "c2v_test_video.mp4"
    video = InputImpl.VideoFromFile(str(clip))
    monkeypatch.setattr(InputImpl.VideoFromFile, "get_components", lambda self: pytest.fail("the pictures were read"))
    wave, rate = load(str(clip))
    signal, sr, start = analysis_input(video, 1.5)
    assert np.array_equal(signal, wave.numpy()) and (sr, start) == (rate, 1.5)
    asked = []
    monkeypatch.setattr(speech, "whisper_help", lambda model: "")
    monkeypatch.setattr(speech, "heard", lambda sig, sr, *a: asked.append((sig, sr)) or {"words": [], "language": "", "detected": ""})
    Transcribe.execute(video, "base")
    assert np.array_equal(asked[0][0], wave.numpy()) and asked[0][1] == rate
    monkeypatch.setattr("code2video.nodes.audio.video_ref", lambda v: "input:clip.mp4")
    assert AudioTrackNode.execute(audio=video).result[0]["params"]["src"] == "input:clip.mp4"
    for node in (Transcribe, BeatGrid, AudioTrackNode):
        spec = {**node.GET_NODE_INFO_V1()["input"].get("required", {}), **node.GET_NODE_INFO_V1()["input"].get("optional", {})}
        assert "VIDEO" in spec["audio"][0].split(",")


def test_a_video_without_sound_is_told():
    from pathlib import Path

    from comfy_api.latest import InputImpl
    clip = Path(__file__).resolve().parents[1] / "examples" / "media" / "c2v_city.mp4"
    with pytest.raises(ValueError, match="this video has no sound"):
        analysis_input(InputImpl.VideoFromFile(str(clip)), 0)
