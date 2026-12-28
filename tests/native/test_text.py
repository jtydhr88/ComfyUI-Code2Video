import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import SCENES, anim, bg, comp, kf, media_dir, resolver_for, text, tr
from tests.native.scenes_text import KERNING, KERNING_CROSS, captions, ta

pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def call(fn, *a):
    from code2video.render.native.thread import call as c
    return c(fn, *a)


def session_of(c, media=None):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    prep = prepare(c, resolver=resolver_for(media)) if media else prepare(c)
    return call(NativeSession, prep)


def lay(t, **kw):
    from code2video.render.native.text import Style, layout
    return call(layout, t, Style(**{"font": "Inter", "size": 40.0, **kw}))


def test_bidi_levels_and_order():
    from code2video.render.native.text import bidi
    assert bidi.levels("abc") == [0, 0, 0]
    assert bidi.levels("שלום") == [1, 1, 1, 1]
    s = "(قوس) نص: 42%"
    lv = bidi.levels(s)
    assert lv[0] == 0 and lv[4] == 0, "paired brackets round RTL text after a start of paragraph stay LTR (N0)"
    assert lv[-1] == 0, "a percent sign after Arabic digits is neutral (W2 makes them AN)"
    order = bidi.visual_order(bidi.levels("ab אבג cd"))
    assert order == [0, 1, 2, 5, 4, 3, 6, 7, 8]
    with pytest.raises(bidi.BidiControls):
        bidi.levels("a\u202eb")


def test_rtl_runs_are_shaped_right_to_left():
    L = lay("Hello עולם", font="Segoe UI, sans-serif")
    runs = L.lines[0].runs
    rtl = [r for r in runs if r.level % 2]
    assert rtl and rtl[0].graphemes == sorted(rtl[0].graphemes, reverse=True)
    assert all(b >= a for r in runs for a, b in zip(r.xs, r.xs[1:]))


def test_line_breaks_follow_uax14_and_kinsoku():
    from code2video.render.native.text.breaker import breaks
    g = list("see https://example.com/a now")
    br = breaks(g)
    assert br == {4, 26}, sorted(br)
    cjk = list("中文。「引号」")
    br = breaks(cjk)
    assert 2 not in br, "no line starts with 。"
    assert 4 not in br, "no line ends with 「"
    assert 1 in br


def test_wrap_hangs_spaces_and_keeps_words():
    L = lay("alpha beta gamma delta", max_width=200.0, align="left")
    texts = ["".join(L.graphemes[ln.first:ln.end]).strip() for ln in L.lines]
    assert len(L.lines) > 1 and all(" " not in t or t.count(" ") < 3 for t in texts)
    assert all(ln.width <= 200 + 1e-6 for ln in L.lines)
    assert L.lines[1].top == pytest.approx(L.lines[0].top + L.lines[0].height)


def test_trailing_newline_adds_no_line():
    assert len(lay("a\n").lines) == 1 and len(lay("a\n\nb").lines) == 3


def test_features_and_variation():
    from code2video.render.native.text.shape import parse_features
    assert parse_features('tnum, "ss01" 1, liga 0, salt 2, kern off') == {"tnum": True, "ss01": True, "liga": False,
                                                                           "salt": 2, "kern": False}
    prop = lay("1111").content_w
    tab = lay("1111", features="tnum").content_w
    assert tab > prop + 1, "tabular figures are wider than Inter's proportional ones"
    thin = lay("Weight", variation=(("wght", 100),)).content_w
    bold = lay("Weight", variation=(("wght", 900),)).content_w
    assert bold > thin + 5
    assert lay("Weight", variation=(("wght", 5000),)).content_w == pytest.approx(bold), "axis values are clamped"


def test_words_as_the_runtime_counts_them():
    from code2video.render.native.text import words
    L = lay("Hello, world! e-mail")
    w = call(words, L)
    assert w[:6] == [0] * 6 and w[6] == -1 and w[7:13] == [1] * 6 and w[14] == 2 and w[15] == 2 and w[16:] == [3] * 4


def test_emoji_and_fallback_faces():
    L = lay("ab 中 👍🏽", font="Inter")
    fams = {r.face.family for r in L.lines[0].runs}
    assert "Inter" in fams and "Noto Sans SC" in fams and any("Emoji" in f for f in fams), fams
    assert len(L.graphemes) == 6


@pytest.mark.parametrize("string, colour", [
    ("✅❌⚡⭐⏰❗😀🎉🚀", True), ("❤️☀️✔️🌶️©️", True), ("1️⃣#️⃣", True), ("🇯🇵🇨🇦", True), ("👍🏽☝🏽👨‍👩‍👧❤️‍🔥🏳️‍🌈", True),
    ("1#*©™→", False), ("⭐︎⚡︎☀︎", False)])
def test_emoji_presentation_picks_the_colour_face(string, colour):
    for r in lay(string, font="Inter").lines[0].runs:
        assert ("emoji" in r.face.family.lower()) == colour, (string, r.face.family)


def test_a_bare_keycap_and_text_symbols_have_glyphs():
    for string in ("1⃣", "❤", "✔", "⭐︎"):
        L = lay(string, font="Inter")
        r = L.lines[0].runs[0]
        assert "Unifont" not in r.face.family and r.glyphs[0] != 0, (string, r.face.family)


def test_system_weight_names():
    from code2video.render.native.text import book
    f = call(lambda: book().system("Arial Black", 400, False))
    if f is None:
        pytest.skip("no Arial on this machine")
    assert f.family == "Arial" and f.weight == 900


def test_layout_cache_and_blobs_are_reused():
    from code2video.render.native.text import blob
    a, b = lay("cached"), lay("cached")
    assert a is b
    assert call(blob, a, "k") is call(blob, a, "k")


def frames(c, ts, media=None):
    from code2video.render import render_frames
    return render_frames(c, ts, backend="native", **({"resolver": resolver_for(media)} if media else {})).images


def test_same_words_with_other_coloured_spans():
    words = ["we", "ship", "on", "Friday"]

    def step(k):
        t = " ".join(f'<span color="#ff0000">{w}</span>' if i == k else w for i, w in enumerate(words))
        layer = text(t, [tr(x=0.5, y=0.5)], font="Inter", size=0.2, color="#ffffff", markup=True)
        return {**layer, "start": float(k), "duration": 1.0}

    imgs = frames(comp([bg("#000000"), *map(step, range(4))], w=480, h=270, duration=4.0), [0.5, 1.5, 2.5, 3.5])
    lit = [np.nonzero((f[..., 0] > 80).any(0))[0] for f in imgs]
    red = [np.nonzero(((f[..., 0] > 150) & (f[..., 1] < 80)).any(0))[0] for f in imgs]
    assert all(abs(x.min() - lit[0].min()) <= 1 and abs(x.max() - lit[0].max()) <= 1 for x in lit)
    assert all(a.max() < b.min() for a, b in zip(red, red[1:]))


def test_caret_blinks_after_typing_and_is_steady_while_typing():
    c = comp([bg("#000000"), text("abc", [tr(x=0.5, y=0.5), {"v": 1, "kind": "enter", "params": {
        "preset": "typewriter", "duration": 0.6}}], font="JetBrains Mono", size=0.2, caret="block",
        caret_color="#ff0000", caret_blink=0.4)], w=320, h=180, duration=2.0)
    imgs = frames(c, [0.1, 0.3, 0.5, 1.0, 1.2, 1.4, 1.6])
    red = [int(((f[..., 0] > 150) & (f[..., 1] < 80)).sum()) for f in imgs]
    assert all(r > 50 for r in red[:3]), red
    on = [r > 50 for r in red[3:]]
    assert on != [on[0]] * len(on), f"the caret blinks after typing: {red}"


def test_autofit_scale_and_shrink():
    from code2video.render.native.evaluate import evaluate_frame
    c = comp([text("FIT", [tr(x=0.5, y=0.3)], font="Inter", size=0.05, auto_fit="scale", fit_width=0.5),
              text("way too long to fit in a quarter", [tr(x=0.5, y=0.7)], font="Inter", size=0.05, auto_fit="shrink",
                   fit_width=0.25),
              text("short", [tr(x=0.5, y=0.9)], font="Inter", size=0.05, auto_fit="shrink", fit_width=0.9)],
             w=640, h=360, duration=0.2)
    s = session_of(c)
    a, b, d = [it.st for it in call(evaluate_frame, s, s.roots, 0)]
    assert abs(a.w - 320) <= 1 and abs(b.w - 160) <= 1, (a.w, b.w)
    assert d.data["layout"].style.size == pytest.approx(0.05 * 360), "shrink never grows"

def test_explicit_bidi_controls_are_refused_before_render():
    from code2video.render.native import NotCovered
    c = comp([text("a\u202eb")], w=64, h=64, duration=0.2)
    c["layers"][0]["name"] = "T"
    with pytest.raises(NotCovered) as e:
        frames(c, [0.0])
    assert "layers[0] (text 'T')" in str(e.value) and "bidi" in str(e.value)


def test_text_anchors():
    from code2video.render.native.evaluate import evaluate_frame
    c = comp([text("ab cd\nef", [tr(x=0.5, y=0.5)], font="Inter", size=0.1, align="left")], w=320, h=180,
             duration=0.2)
    s = session_of(c)
    st = call(evaluate_frame, s, s.roots, 0)[0].st
    a = st.anchors
    c0, c3, c4, last, l1 = a["char0"], a["char3"], a["char4"], a["last"], a["line1"]
    assert c0[0] < c3[0] and c0[1] == c3[1] and c4[1] > c0[1] and last[1] == c4[1] and l1[1] == c4[1]
    assert "char5" in a and "char6" not in a, "whitespace and newlines are not characters"


@pytest.mark.parametrize("name", ["text_style", "text_path", "text_animator", "text_animator_units",
                                  "text_animator_3d", "captions_modes"])
def test_order_independent(name, media):
    s = session_of(SCENES[name].build(media), media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    bad = Hn.order_independent(lambda f: call(s.frame, f), picks,
                               lambda: (lambda f, s2=session_of(SCENES[name].build(media), media): call(s2.frame, f)))
    assert bad == []


def test_hold_and_static_text_beside_an_animator():
    c = comp([bg("#0b132b"),
              text("STATIC", [tr(x=0.25, y=0.5)], font="Inter", size=0.1, weight=800),
              text("MOVES", [tr(x=0.75, y=0.5), ta(split="char", preset="rise", duration=0.4, stagger=0.05)],
                   font="Inter", size=0.1, weight=800, color={"type": "linear", "angle": 90, "stops": [
                       [0, "#ff006e"], [1, "#3a86ff"]]})], w=640, h=360, duration=2.0)
    s = session_of(c)
    moving = [call(s.frame, n) for n in range(0, 20, 2)]
    assert Hn.static_region_changes(moving, (40, 140, 280, 220)) == 0
    hold = [call(s.frame, n) for n in range(40, 52)]
    assert Hn.flicker(hold) == 0


@pytest.mark.parametrize("name", sorted(KERNING))
def test_kerning_scenes_close_to_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    imgs = render_frames(sc.build(media), times, backend="native", resolver=resolver_for(media)).images
    for t, img, r in zip(times, imgs, ref):
        m = Hn.compare(img, r, "text").metrics
        lim = (KERNING_CROSS if Hn.refs_cross() else KERNING)[name]
        assert not Hn.check(m, lim), (name, t, m)


def test_captions_pages_and_highlight():
    words = [{"text": "one", "start": 0.0, "end": 0.4}, {"text": "two", "start": 0.4, "end": 0.8},
             {"text": "three", "start": 2.0, "end": 2.4}]
    c = comp([bg("#000000"), captions(words, font="Inter", size=0.1, highlight="color", highlight_color="#ff0000",
                                      position="center", page_gap=0.5, linger=0.2, shadow_color="")],
             w=320, h=180, duration=3.0)
    f = frames(c, [0.2, 0.6, 1.5, 2.2])
    red = [int(((x[..., 0] > 150) & (x[..., 1] < 80)).sum()) for x in f]
    white = [int((x.min(-1) > 200).sum()) for x in f]
    assert red[0] > 20 and red[1] > 20 and white[0] > 20, (red, white)
    assert red[2] == 0 and white[2] == 0, "between pages nothing shows"
    assert red[3] > 20
    a, b = f[0][..., 0] > 150, f[1][..., 0] > 150
    assert Hn.content_bbox(np.dstack([a * 255] * 3).astype(np.uint8))[0] < \
        Hn.content_bbox(np.dstack([(b & (f[1][..., 1] < 80)) * 255] * 3).astype(np.uint8))[0]


def test_karaoke_fills_left_to_right():
    words = [{"text": "KARAOKE", "start": 0.0, "end": 1.0}]
    c = comp([bg("#000000"), captions(words, font="Inter", size=0.15, highlight="karaoke",
                                      highlight_color="#ffff00", color="#0000ff", position="center",
                                      shadow_color="")], w=320, h=180, duration=1.5)
    f = frames(c, [0.25, 0.75])
    yel = [((x[..., 0] > 150) & (x[..., 2] < 100)) for x in f]
    cols = [np.nonzero(y.any(0))[0] for y in yel]
    assert cols[0].max() < cols[1].max() and abs(cols[0].min() - cols[1].min()) < 3


def test_typewriter_preset_matches_animator_typewriter():
    base = dict(font="Inter", size=0.12, color="#ffffff")
    a = comp([bg("#000000"), text("TYPED", [tr(x=0.5, y=0.5), {"v": 1, "kind": "enter", "params": {
        "preset": "typewriter", "duration": 1.0}}], **base)], w=320, h=180, duration=1.5)
    typer = ta(split="char", preset="typewriter", duration=0.0, stagger=0.2, delay=0.2)
    b = comp([bg("#000000"), text("TYPED", [tr(x=0.5, y=0.5), typer], **base)], w=320, h=180, duration=1.5)
    for t in (0.1, 0.5, 0.9, 1.2):
        x, y = frames(a, [t])[0], frames(b, [t])[0]
        assert np.abs(x.astype(int) - y).mean() < 0.5, t


def test_moving_text_steps_no_more_than_chrome_does():
    c = comp([bg("#000000"), text("Slow rise", [tr(x=0.5), anim("y", kf((0, 0.5, None), (2, 0.52, None)))],
                                  font="Inter", size=0.08)], w=640, h=360, duration=2.0)
    imgs = frames(c, [i / 30 for i in range(60)])
    ys = np.arange(360)[:, None]
    cy = np.array([(f.mean(-1) * ys).sum() / f.mean(-1).sum() for f in imgs])
    d2 = np.abs(cy[2:] - 2 * cy[1:-1] + cy[:-2])
    assert d2.max() <= 1.05 and d2.mean() < 0.3, (d2.max(), d2.mean())


def test_animated_word_keeps_its_width():
    from code2video.render import render_frames
    from tests.native.scenes import bg, comp, text, tr
    word = dict(font="Inter", size=0.12, weight=800, color="#ffffff")

    def cols(img):
        return set(np.nonzero((img[..., :3].max(-1) > 0).any(0))[0].tolist())
    plain = cols(render_frames(comp([bg("#000000"), text("AVATAR To Wa", [tr(x=0.5, y=0.5)], **word)], w=960, h=540),
                               [0.0], backend="native").images[0])
    for mode, times in (("in", [0.5, 0.55, 1.5]), ("out", [0.1, 0.45, 0.5])):
        c = comp([bg("#000000"), text("AVATAR To Wa", [tr(x=0.5, y=0.5), ta(split="char", preset="fade", mode=mode,
                                                                          duration=0.3, delay=0.3, stagger=0)], **word)],
                 w=960, h=540)
        for t, img in zip(times, render_frames(c, times, backend="native").images):
            assert cols(img) == plain, (mode, t)

