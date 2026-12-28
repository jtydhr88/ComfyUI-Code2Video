import asyncio
import json

import numpy as np
import pytest
from PIL import Image

from code2video import captions as cap
from code2video import chartdata
from code2video.fonts import FONTS_DIR, bundled, font_css, font_options
from code2video.kinds.lottie_shader_code import SHADER_PRESETS
from code2video.render import DeterminismError, Session, check_determinism, prepare, render_frames, render_video
from code2video.render.page import PageError
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer
from tests import layer_fixtures as F

BOTH_BACKENDS = True

W, H = 320, 180


def comp_of(*layers, duration=2.0, w=W, h=H, **kw):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=w, height=h, duration=duration, **kw)


def near(img, rgb, tol=40):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def bbox(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


async def _dom(comp, frame, expr, resolver=None, **kw):
    prep = prepare(comp, resolver=resolver) if resolver else comp
    async with Session(prep, **kw) as s:
        await s.page.seek(frame)
        return await s.page.evaluate(expr)


def dom(comp, frame, expr, **kw):
    return asyncio.run(_dom(comp, frame, expr, **kw))


@pytest.mark.neutral
def test_caption_formats():
    srt = cap.parse(F.SRT)
    assert [w["text"] for w in srt][:3] == ["Charts", "that", "count"] and srt[0]["start"] == 0.2
    assert srt[0].get("new_page") and srt[3].get("new_page") and srt[3]["start"] == 1.6 and srt[-1]["end"] == 3.0
    vtt = cap.parse(F.VTT_KARAOKE)
    assert [(w["text"], w["start"], w["end"]) for w in vtt] == [("Hello", 0, 0.5), ("brave", 0.5, 1.0),
                                                                 ("new", 1.0, 1.5), ("world", 1.5, 2.0)]
    wx = cap.parse(json.dumps(F.WHISPERX))
    assert [w["text"] for w in wx] == ["Hello", "there", "again"] and wx[2]["new_page"]
    words = F.WHISPERX["segments"][0]["words"]
    assert cap.parse(repr(words)) == cap.parse(json.dumps(words)), "a Python repr from a string node works too"
    pages = [{"text": "Hello", "start": 0, "end": 1, "new_page": True}, {"text": "World", "start": 1, "end": 2, "new_page": True},
             {"text": "again", "start": 2, "end": 3}]
    assert [w.get("new_page") for w in cap.parse(json.dumps(pages))] == [True, True, None]
    chunks = cap.parse(json.dumps({"chunks": [{"text": " Hi", "timestamp": [0.0, 0.4]}, {"text": " you", "timestamp": [0.5, 0.9]}]}))
    assert [(w["text"], w["start"], w["end"]) for w in chunks] == [("Hi", 0.0, 0.4), ("you", 0.5, 0.9)]
    zh = cap.parse("你好，世界", 2.0)
    assert [w["text"] for w in zh] == ["你好，", "世界"] and zh[-1]["end"] == 2.0
    plain = cap.parse("one two three")
    assert [w["start"] for w in plain] == [0, cap.WORD_SECONDS, 2 * cap.WORD_SECONDS]
    gaps = cap.finish([{"text": "a", "start": 1.0}, {"text": "b", "start": 2.0, "end": 2.5}])
    assert gaps[0]["end"] == 2.0


@pytest.mark.neutral
def test_chart_formats():
    wide = chartdata.parse(F.SALES_CSV)
    assert wide["labels"] == ["Q1", "Q2", "Q3", "Q4"] and [s["name"] for s in wide["series"]] == ["2025", "2026"]
    assert wide["series"][1]["values"] == [150, 210, 260, 320]
    race = chartdata.parse(F.RACE_CSV)
    assert race["labels"] == ["2020", "2021", "2022", "2023"] and [s["name"] for s in race["series"]] == ["Alpha", "Beta", "Gamma"]
    assert race["series"][2]["values"] == [20, 25, 30, 90]
    assert chartdata.parse('{"a": 1, "b": 2}') == {"labels": ["a", "b"], "series": [{"name": "value", "values": [1, 2]}]}
    rows = chartdata.parse('[{"year": 2020, "x": 1, "y": 2}, {"year": 2021, "x": 3, "y": null}]')
    assert rows["labels"] == ["2020", "2021"] and rows["series"][1]["values"] == [2, None]
    assert chartdata.parse("[[\"k\", \"v\"], [\"a\", 3], [\"b\", 4]]")["series"][0] == {"name": "v", "values": [3, 4]}
    assert chartdata.parse("name;value\nx;1 234\ny;5")["series"][0]["values"] == [1234, 5]
    gaps = chartdata.parse("quarter,2025,2026\nQ1,3,1\nQ2,5,\nQ3,,4\nQ4")
    assert gaps == {"labels": ["Q1", "Q2", "Q3", "Q4"], "series": [{"name": "2025", "values": [3, 5, None, None]}, {"name": "2026", "values": [1, None, 4, None]}]}
    assert chartdata.parse("name,a,b\nx,1,")["series"][1] == {"name": "b", "values": [None]}
    assert chartdata.parse("name,a,\nx,1\ny,2") == {"labels": ["x", "y"], "series": [{"name": "a", "values": [1, 2]}]}
    assert chartdata.check({"labels": ["a"], "series": [{"name": "s", "values": [1, 2]}]})


@pytest.mark.neutral
def test_validation_of_new_kinds():
    bad = comp_of(layer("captions", {"words": [{"text": "x", "start": 2, "end": 1}, {"word": "y"}]}),
                  layer("chart", {"data": {"labels": ["a"], "series": [{"values": ["no"]}]}}),
                  layer("shader", {"preset": "nope"}), layer("counter", {"form": 1}), layer("code", {}))
    text = validate(bad).text()
    for want in ("layers[1].params.words", "start <= end", "needs text", "layers[2].params.data", "numbers or null",
                 "'preset' must be one of", "unknown param 'form'", "Did you mean 'from'", "required param 'code'"):
        assert want in text, (want, text)
    ok = comp_of(layer("captions", {"words": cap.parse(F.SRT)}), layer("chart", {"data": chartdata.parse(F.SALES_CSV)}),
                 layer("counter", {"to": 5}), layer("shader", {}), layer("code", {"code": F.CODE_BALL}))
    assert validate(ok).ok, validate(ok).text()


@pytest.mark.neutral
def test_bundled_fonts_and_options():
    fams = [f["family"] for f in bundled()]
    assert fams == ["Inter", "Bebas Neue", "JetBrains Mono", "EB Garamond", "Nunito", "Montserrat", "Kaushan Script",
                    "Noto Sans SC", "Noto Serif SC", "Long Cang"]
    for f in bundled():
        assert (FONTS_DIR / f["licence"]).read_text(encoding="utf-8").count("SIL Open Font License") >= 1
        assert all((FONTS_DIR / x["file"]).stat().st_size > 2_000 for x in f["files"])
    opts = font_options()
    assert opts[:len(fams)] == fams and "system: sans-serif" in opts
    assert font_css("Inter") == '"Inter", sans-serif' and font_css("JetBrains Mono") == '"JetBrains Mono", monospace'
    assert font_css("system: serif") == "serif"
    assert font_css("Inter", "Georgia, serif") == "Georgia, serif"
    assert font_css("input:fonts/Brand.otf") == '"input:fonts/Brand.otf", sans-serif'


@pytest.mark.neutral
def test_input_fonts_are_listed(resolver, monkeypatch):
    import code2video.fonts as fonts
    root = resolver.roots["input"]
    (root / "fonts" / "sub").mkdir(parents=True)
    for p in ("a.ttf", "b.png", "fonts/c.otf", "fonts/sub/d.woff2", "other/e.ttf"):
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_bytes(b"x")
    monkeypatch.setattr(fonts, "_comfy_roots", lambda: {"input": root})
    assert fonts.input_fonts() == ["input:a.ttf", "input:fonts/c.otf", "input:fonts/sub/d.woff2"]


@pytest.mark.neutral
def test_noto_serif_sc_covers_common_text():
    from fontTools.ttLib import TTFont
    cmap = TTFont(str(FONTS_DIR / "NotoSerifSC-GB2312-8105.woff2")).getBestCmap()
    text = ("晨舟海龟巽寮湾盐田渔网蚝壳疍家笠红树林渔歌海胆船阵平海古城瓦檐浪纹梅菜鱿鱼星沙黑排角莲花山折光海螺扣肉鱼鳞露珠"
            "鞋楦珊瑚浪花渔灯青花荔枝扇贝白鹭羽浮子沙丘茶果潮汐渔火双月湾惠东县，。、“”《》：；！？（）0-9 ABC abc")
    assert [c for c in text if ord(c) not in cmap] == []
    assert len(cmap) > 9000


def test_fonts_load_before_the_first_frame():
    words = "Hamburgefonstiv 中文"
    comp = comp_of(layer("text", {"text": words, "font": '"Noto Sans SC", sans-serif', "size": 0.15}),
                   layer("text", {"text": words, "font": font_css("Bebas Neue"), "size": 0.15},
                         chain=[entry("transform", {"y": 0.8})]))
    st = dom(comp, 0, "[...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/[\"']/g, ''))")
    assert "Noto Sans SC" in st and "Bebas Neue" in st and "Montserrat" not in st, st
    bundled_img = render_frames(comp, [0]).images[0]
    system = comp_of(layer("text", {"text": words, "font": "sans-serif", "size": 0.15}),
                     layer("text", {"text": words, "font": "sans-serif", "size": 0.15}, chain=[entry("transform", {"y": 0.8})]))
    assert np.abs(bundled_img.astype(int) - render_frames(system, [0]).images[0].astype(int)).mean() > 1


@pytest.mark.parametrize("font", [None, "sans-serif", "serif", "monospace", "cursive", "fantasy", "ui-rounded"])
def test_generic_fonts_are_the_same_on_both_backends(font):
    p = {"size": 0.12, "color": "#ffffff", **({"font": font} if font else {})}
    c = comp_of(*(layer("text", {"text": t, **p}, chain=[entry("transform", {"y": y})])
                  for t, y in (("Hamburg 0123", 0.17), ("ゴシック かな", 0.5), ("한국어 中文 國 ⭐", 0.83))))
    a, b = (render_frames(c, [0], backend=k).images[0][..., :3].max(-1) for k in ("native", "chrome"))
    third = len(a) // 3
    for i in range(3):
        (x, n), (y, m) = ((np.nonzero((im[i * third:(i + 1) * third] > 128).any(0))[0], int((im[i * third:(i + 1) * third] > 128).sum()))
                          for im in (a, b))
        assert abs(int(x[0]) - int(y[0])) <= 2 and abs(int(x[-1]) - int(y[-1])) <= 2 and abs(n - m) < 0.2 * n, (i, n, m)


def test_font_file_from_the_input_folder(resolver):
    import shutil
    (resolver.roots["input"] / "fonts").mkdir()
    shutil.copy(FONTS_DIR / "kaushan-script-latin-400-normal.woff2", resolver.roots["input"] / "fonts" / "Brand.woff2")

    def text(font):
        return comp_of(layer("text", {"text": "Hamburg", "font": font, "size": 0.3, "color": "#ffffff"}))
    own = render_frames(text(font_css("input:fonts/Brand.woff2")), [0], resolver=resolver).images[0].astype(int)
    same = render_frames(text('"Kaushan Script", sans-serif'), [0], resolver=resolver).images[0].astype(int)
    plain = render_frames(text("sans-serif"), [0], resolver=resolver).images[0].astype(int)
    assert np.abs(own - same).mean() < 0.5 and np.abs(own - plain).mean() > 2, (np.abs(own - same).mean(),
                                                                               np.abs(own - plain).mean())
    with pytest.raises(Exception, match="fonts/Gone.ttf"):
        render_frames(text('"input:fonts/Gone.ttf", serif'), [0], resolver=resolver)


def test_chinese_handwriting_comes_with_the_pack():
    from fontTools.ttLib import TTFont
    cmap = TTFont(FONTS_DIR / "LongCang-Regular.woff2").getBestCmap()
    assert all(ord(ch) in cmap for ch in "山雾茶一杯咖啡的旅程，。！？0123456789")
    hand, sans = (render_frames(comp_of(layer("text", {"text": "一杯咖啡", "font": font_css(f), "size": 0.3})), [0]).images[0].astype(int)
                  for f in ("Long Cang", "Noto Sans SC"))
    assert 200 < near(hand, (255, 255, 255)).sum() < 0.9 * near(sans, (255, 255, 255)).sum() and np.abs(hand - sans).mean() > 10


def test_noto_serif_sc_is_a_song_face():
    words = "惠东县双月湾"
    serif = render_frames(comp_of(layer("text", {"text": words, "font": font_css("Noto Serif SC"), "size": 0.2})),
                          [0]).images[0].astype(int)
    sans = render_frames(comp_of(layer("text", {"text": words, "font": font_css("Noto Sans SC"), "size": 0.2})),
                         [0]).images[0].astype(int)
    assert np.abs(serif - sans).mean() > 2 and (serif > 128).any()


def test_captions_pages_and_highlight_modes():
    words = cap.parse(F.SRT)
    base = {"words": words, "size": 0.09, "highlight_color": "#ffff00", "color": "#ffffff", "shadow_color": ""}
    imgs = {m: render_frames(comp_of(layer("captions", {**base, "highlight": m}), duration=3.5), [0.1, 0.4, 1.45, 2.0]).images
            for m in ("none", "color", "karaoke", "pop")}
    yellow = {m: [int(near(i, (255, 255, 0)).sum()) for i in v] for m, v in imgs.items()}
    white = [int(near(i, (255, 255, 255)).sum()) for i in imgs["none"]]
    assert white[0] == 0 and white[1] > 100 and white[3] > 100, f"nothing before 0.2 s, then pages: {white}"
    assert all(y == 0 for y in yellow["none"]), yellow
    assert yellow["color"][1] > 30 and yellow["color"][1] < white[1], yellow
    assert yellow["karaoke"][1] < yellow["karaoke"][2], f"karaoke fills up: {yellow['karaoke']}"
    assert near(imgs["karaoke"][2], (255, 255, 255)).sum() < 0.1 * white[2], "all of page 1 spoken at 1.45 s"
    assert yellow["karaoke"][3] < 0.5 * white[3], "page 2 starts unspoken"
    pop = bbox(near(imgs["pop"][1], (255, 255, 0))), bbox(near(imgs["color"][1], (255, 255, 0)))
    assert (pop[0][3] - pop[0][1]) > (pop[1][3] - pop[1][1]), f"pop enlarges the current word: {pop}"


@pytest.mark.parametrize("highlight", ["none", "color", "karaoke", "pop", "marker"])
def test_key_words_of_captions_are_bigger_and_in_their_own_colour(highlight):
    words = [{"text": x, "start": 0.2 * i, "end": 0.2 * i + 0.2} for i, x in enumerate(["get", "Free", "shipping,", "now"])]
    base = {"words": words, "size": 0.1, "highlight": highlight, "highlight_color": "#0000ff", "shadow_color": "", "key_color": "#00ff00", "pop_scale": 1.0}
    comp = comp_of(layer("captions", {**base, "key_words": "{{words}}", "key_scale": 1.5}), duration=1.5, params={"words": {"type": "string", "default": "free SHIPPING"}})
    assert validate(comp).ok, validate(comp).text()
    green, plain = (bbox(near(render_frames(c, [1.1]).images[0], (0, 255, 0))) for c in (
        comp, comp_of(layer("captions", {**base, "key_words": "free shipping", "key_scale": 1.0}), duration=1.5)))
    wide = [b[2] - b[0] for b in (green, plain)]
    assert 1.35 < wide[0] / wide[1] < 1.6 and (green[3] - green[1]) > 1.3 * (plain[3] - plain[1])
    assert not near(render_frames(comp_of(layer("captions", {**base, "key_words": "ship, get free now"})), [1.1]).images[0], (0, 255, 0)).any()


@pytest.mark.neutral
@pytest.mark.parametrize("texts, keys, on", [
    (["New", "York,", "new", "coffee"], "new york", [0, 1]), (["newer", "New"], "new", [1]), (["大", "模型", "很", "强"], "大模型", [0, 1]),
    (["这家", "咖啡馆", "。"], "咖啡、强", [1]), (["a", "-", "b"], "a b;\n", [0, 2]), (["a"], " , ", []), (["a"], "", [])])
def test_key_words_are_found_in_the_spoken_words(texts, keys, on):
    from code2video.render.native.kinds.captions import key_words
    assert [i for i, x in enumerate(key_words(texts, keys)) if x] == on


def test_captions_line_breaking_and_position():
    words = cap.parse("one two three four five six seven eight", 4.0)
    def box(**p):
        return bbox(render_frames(comp_of(layer("captions", {"words": words, "size": 0.05, "highlight": "none",
                                                             "max_width": 0.95, **p}), duration=4, w=640, h=360),
                                  [1.9]).images[0].max(-1) > 128)
    wide, narrow = box(max_chars=60, max_lines=3), box(max_chars=10, max_lines=3)
    assert (narrow[3] - narrow[1]) > 2 * (wide[3] - wide[1]) and (narrow[2] - narrow[0]) < (wide[2] - wide[0])
    top, bottom = box(position="top"), box(position="bottom")
    assert top[1] < 360 * 0.3 and bottom[3] > 360 * 0.7, (top, bottom)
    paged = render_frames(comp_of(layer("captions", {"words": words, "size": 0.08, "max_chars": 10, "max_lines": 1}),
                                  duration=4), [0.2, 3.8]).images
    a, b = (bbox(i.max(-1) > 128) for i in paged)
    assert a and b and max(a[3] - a[1], b[3] - b[1]) < 0.15 * H, "one line per page"


@pytest.mark.parametrize("kind", ["bar", "hbar", "line", "area", "pie", "donut"])
def test_chart_kinds_grow(kind):
    data = chartdata.parse(F.SALES_CSV)
    data["series"] = data["series"][:1]
    comp = comp_of(layer("chart", {"data": data, "chart": kind, "entrance_duration": 1.0, "easing": "linear",
                                   "colors": ["#ff0000", "#00ff00", "#0000ff", "#ffff00"], "width": 0.9, "height": 0.85,
                                   "values": False, "labels": False, "axis": False, "grid_color": ""}), duration=2)
    imgs = render_frames(comp, [0, 0.4, 1.5]).images
    color = [(i.max(-1).astype(int) - i.min(-1)) > 50 for i in imgs]
    if kind in ("line", "area"):
        tall = [np.ptp(np.nonzero(c.any(1))[0]) for c in color]
        assert tall[0] < 0.1 * H < tall[1] < tall[2], (kind, tall)
    else:
        n = [int(c.sum()) for c in color]
        assert n[0] * 5 < n[1] < n[2], (kind, n)


def test_chart_draw_count_and_progress():
    data = {"labels": ["a", "b", "c", "d"], "series": [{"name": "s", "values": [5, 5, 5, 5]}]}
    draw = render_frames(comp_of(layer("chart", {"data": data, "entrance": "draw", "easing": "linear", "colors": ["#ff0000"],
                                                 "values": False, "axis": False, "labels": False})), [0.5]).images[0]
    cols = [int(near(draw[:, int(W * x)], (255, 0, 0), 60).sum()) for x in (0.2, 0.4, 0.6, 0.8)]
    assert cols[0] > cols[3] and cols[0] > 0, f"draw: bars one after the other {cols}"
    comp = comp_of(layer("chart", {"data": data, "entrance": "count", "easing": "linear", "axis": False,
                                   "entrance_duration": 2.0, "suffix": "%"}), duration=3)
    texts = dom(comp, 30, "[...document.querySelectorAll('[data-kind=chart] text')].map(t => t.textContent)")
    assert "3%" in texts and "5%" not in texts, texts
    held = comp_of(layer("chart", {"data": data, "colors": ["#ff0000"], "progress": keyframes((0, 0), (1, 0), (2, 1))}))
    h = [int(near(i, (255, 0, 0), 60).sum()) for i in render_frames(held, [0.9, 1.9]).images]
    assert h[0] == 0 and h[1] > 100, h


def test_chart_race_orders_by_value():
    comp = comp_of(layer("chart", {"data": chartdata.parse(F.RACE_CSV), "chart": "race", "period": 1.0,
                                   "colors": ["#ff0000", "#00ff00", "#0000ff"], "width": 1, "height": 1}), duration=4)
    first, last = render_frames(comp, [1.0, 3.0]).images
    def top(img):
        ys = {c: np.nonzero(near(img, rgb, 60).any(1))[0] for c, rgb in (("A", (255, 0, 0)), ("B", (0, 255, 0)), ("G", (0, 0, 255)))}
        return sorted(ys, key=lambda c: ys[c].min() if len(ys[c]) else 1e9)
    assert top(first)[0] == "A", top(first)
    assert top(last)[0] == "G" and top(last)[-1] == "A", top(last)


@pytest.mark.neutral
def test_counter_formats():
    def text(at, **p):
        comp = comp_of(layer("counter", {"to": 1234567.891, "count_duration": 1.0, **p}), duration=2)
        return dom(comp, round(at * 30), "document.querySelector('[data-kind=counter]').textContent")
    assert text(0) == "0" and text(1.5) == "1,234,568"
    assert text(1.5, decimals=2, prefix="$", suffix=" USD") == "$1,234,567.89 USD"
    assert text(1.5, decimals=1, separator=" ", decimal_mark=",") == "1 234 567,9"
    assert text(1.5, decimals=2, locale="de-DE") == "1.234.567,89"
    assert text(0.5, easing="linear", **{"from": 100, "to": 200}) == "150"
    assert text(0.5, value=keyframes((0, 7), (1, 9))) == "8"
    tab = dom(comp_of(layer("counter", {"to": 5})), 0, "getComputedStyle(document.querySelector('[data-kind=counter]')).fontVariantNumeric")
    assert tab == "tabular-nums"


def test_lottie_seeks_exactly(resolver):
    F.write_lottie(resolver.roots["input"] / "box.json", frames=60, fps=30)
    def comp(**p):
        return comp_of(layer("lottie", {"src": "input:box.json", "width": 1, "height": 1, "fit": "fill", **p}), duration=3, w=200, h=200)
    times = [0, 0.5, 1.0, 1.5, 2.5]
    xs = [bbox(near(i, (255, 26, 26), 60)) for i in render_frames(comp(), times, resolver=resolver).images]
    cx = [(b[0] + b[2]) / 2 for b in xs]
    assert abs(cx[0] - 50) < 3 and abs(cx[2] - 100) < 3 and abs(cx[4] - cx[1]) < 2, cx
    held = [bbox(near(i, (255, 26, 26), 60)) for i in render_frames(comp(loop=False, speed=2), [1.0, 2.5], resolver=resolver).images]
    assert abs((held[0][0] + held[0][2]) / 2 - (held[1][0] + held[1][2]) / 2) < 1.5 and (held[0][0] + held[0][2]) / 2 > 140
    seg = [bbox(near(i, (255, 26, 26), 60)) for i in render_frames(comp(segment_start=30, segment_end=45), [0], resolver=resolver).images]
    assert abs((seg[0][0] + seg[0][2]) / 2 - 100) < 3
    remap = render_frames(comp(frame=keyframes((0, 15), (3, 15))), [0, 2], resolver=resolver).images
    assert np.array_equal(remap[0], remap[1])
    rep = check_determinism(comp(), resolver=resolver)
    assert rep["mismatches"] == [], rep


def test_shader_uniforms_time_and_keyframes():
    sh = layer("shader", {"code": F.SHADER_SOLID, "uniforms": {"tint": "#ff0000", "time": keyframes((0, 0), (2, 1))}})
    a, b = render_frames(comp_of(sh), [0.5, 1.5]).images
    frac = lambda img: near(img[H // 2], (255, 0, 0)).mean()  # noqa: E731
    assert abs(frac(a) - 0.25) < 0.02 and abs(frac(b) - 0.75) < 0.02, (frac(a), frac(b))
    animated = layer("shader", {"code": F.SHADER_SOLID, "uniforms": {"tint": "#ff0000"}}, chain=[
        entry("animate", {"property": "params.uniforms.time", "value": keyframes((0, 0), (2, 1))})])
    assert validate(comp_of(animated)).ok
    d = render_frames(comp_of(animated), [0.5]).images[0]
    assert abs(frac(d) - 0.25) < 0.02, "Animate on params.uniforms.<name>"
    builtin = layer("shader", {"code": F.SHADER_SOLID, "uniforms": {"tint": [0, 1, 0]}})
    c = render_frames(comp_of(builtin), [0.5]).images[0]
    assert abs(near(c[H // 2], (0, 255, 0)).mean() - 0.5) < 0.02, "u_time is layer seconds"


def test_shader_texture_orientation_and_shadertoy(resolver):
    im = np.zeros((64, 64, 3), np.uint8)
    im[:32] = (255, 0, 0)
    im[32:] = (0, 0, 255)
    Image.fromarray(im).save(resolver.roots["input"] / "split.png")
    tex = comp_of(layer("shader", {"code": F.SHADER_TEXTURE, "images": ["input:split.png"]}))
    img = render_frames(tex, [0], resolver=resolver).images[0]
    assert near(img[10, W // 2], (255, 0, 0)).all() and near(img[H - 10, W // 2], (0, 0, 255)).all(), "image top stays on top"
    toy = render_frames(comp_of(layer("shader", {"code": F.SHADERTOY})), [0.25, 0.75]).images
    assert toy[0][H // 2, W - 5, 0] > 200 and toy[0][H // 2, 5, 0] < 20, "fragCoord / iResolution"
    assert toy[0][H // 2, W // 2, 2] < 20 and toy[1][H // 2, W // 2, 2] > 200, "iTime"


@pytest.mark.parametrize("preset", SHADER_PRESETS)
def test_shader_presets_animate(preset):
    imgs = render_frames(comp_of(layer("shader", {"preset": preset})), [0, 1.5]).images
    assert imgs[0].mean() > 3 and np.abs(imgs[0].astype(int) - imgs[1].astype(int)).mean() > 0.5, preset


def test_shader_compile_error_names_the_line():
    with pytest.raises((PageError, ValueError)) as e:
        render_frames(comp_of(layer("shader", {"code": F.SHADER_BROKEN})), [0])
    assert "line 5" in str(e.value) and "undefinedThing" in str(e.value) and "shader layer 1" in str(e.value)
    with pytest.raises((PageError, ValueError), match=r"line 2: .*\n.*2 \| vec4 broken"):
        render_frames(comp_of(layer("shader", {"code": "void mainImage(out vec4 c, in vec2 p) {\nvec4 broken = ;\n}"})), [0])


def test_code_layer_params_and_seeding():
    ball = layer("code", {"code": F.CODE_BALL, "params": {"color": keyframes((0, "#ff0000"), (2, "#00ff00")),
                                                          "x0": 0.2, "x1": 0.8}})
    a, b = render_frames(comp_of(ball, duration=2.5), [0, 2.2]).images
    ba, bb = bbox(near(a, (255, 0, 0), 60)), bbox(near(b, (0, 255, 0), 60))
    assert abs((ba[0] + ba[2]) / 2 - 0.2 * W) < 3 and abs((bb[0] + bb[2]) / 2 - 0.8 * W) < 3, (ba, bb)
    rnd = """function renderAt(t) { const c = document.getElementById('stage'), g = c.getContext('2d');
      g.clearRect(0, 0, c.width, c.height); g.fillStyle = '#fff';
      g.fillRect(Math.random() * (c.width - 10), Date.now() / 1000 * 20, 10, 10); }"""
    comp = comp_of(layer("code", {"code": rnd}), duration=2)
    rep = check_determinism(comp)
    assert rep["mismatches"] == [], "Math.random and Date.now are frame-driven"
    x = render_frames(comp, [1.0]).images[0]
    assert bbox(x.max(-1) > 128)[1] == 20, "Date.now() reads the layer time"


@pytest.mark.chrome_only
def test_code_layer_has_no_network():
    r = render_frames(comp_of(layer("code", {"code": F.CODE_FETCH})), [0, 1.0])
    assert near(r.images[1], (0, 255, 0)).mean() > 0.9, "the fetch must fail"
    texts = " ".join(e["text"] or "" for e in r.page_errors)
    assert "blocked by the sandbox (connect-src): https://example.com/c2v-leak" in texts, r.page_errors


@pytest.mark.chrome_only
def test_code_layer_three_and_assets(resolver):
    Image.new("RGB", (32, 32), (255, 128, 0)).save(resolver.roots["input"] / "o.png")
    three = render_frames(comp_of(layer("code", {"code": F.CODE_THREE, "three": True})), [0.3, 1.3]).images
    lit = [int((i.max(-1) > 60).sum()) for i in three]
    assert min(lit) > 2000 and np.abs(three[0].astype(int) - three[1].astype(int)).mean() > 1, lit
    html = comp_of(layer("code", {"code": F.CODE_HTML_ASSET, "assets": ["input:o.png"], "width": 0.5, "height": 0.5}))
    img = render_frames(html, [0], resolver=resolver).images[0]
    assert near(img, (255, 128, 0)).sum() > 0.9 * (W / 4) * (H / 2) * 0.9


def test_code_layer_errors():
    with pytest.raises((PageError, ValueError), match="defines no renderAt"):
        render_frames(comp_of(layer("code", {"code": "const x = 1;"})), [0])
    with pytest.raises((PageError, ValueError), match="boom"):
        render_frames(comp_of(layer("code", {"code": "function renderAt(t) { if (t > 0.5) throw new Error('boom'); }"})), [1.0])


def test_stateful_code_layer_is_named(tmp_path):
    comp = comp_of(layer("shape", {"fill": "#00ff00"}), layer("code", {"code": F.CODE_STATEFUL}, name="leaky"))
    rep = check_determinism(comp)
    assert rep["mismatches"] and rep["layers"] == [2] and rep["names"] == ["layers[2] (code 'leaky')"], rep
    with pytest.raises(DeterminismError, match=r"layers\[2\] \(code 'leaky'\)"):
        render_video(comp, tmp_path / "x.mp4")


def test_all_new_kinds_render_deterministically(resolver):
    F.write_lottie(resolver.roots["input"] / "box.json")
    comp = composition([
        layer("shader", {"preset": "noise"}),
        layer("chart", {"data": chartdata.parse(F.RACE_CSV), "chart": "race", "width": 0.5, "height": 0.5}),
        layer("chart", {"data": chartdata.parse(F.SALES_CSV), "chart": "line", "width": 0.4, "height": 0.4},
              chain=[entry("transform", {"x": 0.7, "y": 0.3})]),
        layer("counter", {"to": 999}, chain=[entry("transform", {"y": 0.2})]),
        layer("lottie", {"src": "input:box.json", "width": 0.3, "height": 0.3}, chain=[entry("transform", {"x": 0.2})]),
        layer("code", {"code": F.CODE_BALL, "params": {"color": "#ff00ff", "x0": 0, "x1": 1}}, start=0.5),
        layer("captions", {"words": cap.parse(F.SRT), "highlight": "pop"}),
    ], width=480, height=270, duration=3)
    rep = check_determinism(comp, resolver=resolver)
    assert rep["mismatches"] == [], rep


@pytest.mark.neutral
def test_media_lists_are_checked_and_served(resolver):
    Image.new("RGB", (4, 4)).save(resolver.roots["input"] / "a.png")
    code = {"code": "function renderAt(t) {}"}
    good = prepare(comp_of(layer("code", {**code, "assets": ["a.png [input]", "input:a.png"]})), resolver=resolver)
    assert good.composition["layers"][-1]["params"]["assets"] == ["input:a.png"] * 2
    assert list(good.options["media"]) == ["input:a.png"]
    for assets, said in (("input:a.png", "a list of media references"), (["input:a.png", "b.png"], "assets[1]")):
        report = validate(comp_of(layer("code", {**code, "assets": assets})))
        assert any(said in i.text() for i in report.errors), report.text()
