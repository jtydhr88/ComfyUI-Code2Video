import numpy as np
import pytest

from code2video.render import render_frames
from code2video.schema import validate
from code2video.schema.build import entry, layer
from tests.shapes_text_fixtures import comp_of, errors, tr

BOTH_BACKENDS = True


@pytest.mark.neutral
def test_markup_parses_spans_and_reports_errors():
    from code2video.schema.markup import MarkupError, parse
    runs = parse('a <span color="#f00" weight="bold">b <i>c</i></span> &lt;d&gt; <u>e</u> <x>')
    assert [s for s, _ in runs] == ["a ", "b ", "c", " <d> ", "e", " <x>"]
    assert runs[1][1] == {"color": "#f00", "weight": 700} and runs[2][1] == {"color": "#f00", "weight": 700,
                                                                             "italic": True}
    assert runs[4][1] == {"underline": True, "underlineColor": None}
    for bad, msg in (("<b>x", "not closed"), ("<b>x</i>", "does not close"), ('<span colour="red">x</span>',
                     "unknown attribute 'colour'"), ('<span weight="heavy">x</span>', "weight is 100-900"),
                     ("<span>x</span>", "no attributes")):
        with pytest.raises(MarkupError, match=msg):
            parse(bad)
    bad = comp_of(layer("text", {"text": "<b>open", "markup": True}))
    assert any("markup: <b> is not closed" in e for e in errors(bad))


def test_markup_colours_words_without_moving_them():
    def one(text, markup):
        r = render_frames(comp_of(layer("text", {"text": text, "markup": markup, "size": 0.12, "color": "#ffffff",
                                                 "font": "Inter", "weight": 700})), [0.0])
        return r.images[0].astype(int)
    plain = one("one two three", False)
    styled = one('one <span color="#ff0000">two</span> three', True)
    box = lambda img: np.argwhere(img.max(-1) > 100)[:, ::-1]  # noqa: E731
    assert np.abs(box(plain).min(0) - box(styled).min(0)).max() <= 1
    assert np.abs(box(plain).max(0) - box(styled).max(0)).max() <= 1
    red = (styled[..., 0] > 150) & (styled[..., 1] < 80)
    xs = np.nonzero(red.any(0))[0]
    white = np.nonzero(((styled.min(-1) > 150)).any(0))[0]
    assert red.sum() > 100 and white.min() < xs.min() and white.max() > xs.max()


def test_markup_sizes_fonts_and_boxes():
    def one(text, chain=()):
        c = comp_of(layer("text", {"text": text, "markup": True, "size": 0.08, "color": "#ffffff", "font": "Inter",
                                   "align": "left"}, chain=[tr(x=0.05, anchor=[0, 0.5]), *chain]))
        return render_frames(c, [1.9]).images[0].astype(int)
    small = one("ab cd")
    big = one('ab <span size="0.16">cd</span>')
    rows = lambda img: np.nonzero((img.max(-1) > 128).any(1))[0]  # noqa: E731
    assert np.ptp(rows(big)) > np.ptp(rows(small)) * 1.5
    boxed = one('ab <span background="#0000ff">cd</span> <u>ef</u>')
    blue = (boxed[..., 2] > 200) & (boxed[..., 0] < 60)
    assert blue.sum() > 150
    under = one("<u>underlined</u>")
    plain = one("underlined")
    extra = (under.max(-1) > 128) & ~(plain.max(-1) > 128)
    ys = np.nonzero(extra.any(1))[0]
    assert extra.sum() > 50 and ys.min() > rows(plain).min() + 10
    animated = one('ab <span color="#ff0000">cd</span>', [entry("textAnimator", {"split": "word", "preset": "rise",
                                                                                 "duration": 0.3, "stagger": 0.2})])
    assert ((animated[..., 0] > 150) & (animated[..., 1] < 80)).sum() > 20


@pytest.mark.neutral
def test_source_code_highlights_lines():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.layers import SourceCode
    from code2video.schema.markup import parse
    code = "\n".join(f"x{i} = {i}  # note" for i in range(15))
    lay = SourceCode.execute(code, "python", "monokai", 0.03).result[0]
    p = lay["params"]
    assert p["markup"] is True and p["align"] == "left" and p["background"] == "#272822"
    text = "".join(s for s, _ in parse(p["text"]))
    assert text.split("\n")[0] == " 1  x0 = 0  # note" and len(text.split("\n")) == 15
    colours = {a.get("color") for _, a in parse(p["text"])}
    assert len(colours) >= 3
    assert validate(comp_of(lay)).ok


@pytest.mark.neutral
def test_source_code_text_stands_out_in_every_theme():
    from PIL import ImageColor
    from code2video.nodes.layers import THEMES

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.layers import highlight
    for theme in THEMES:
        _, color, back = highlight("a", "text", theme, False)
        a, b = (sum(ImageColor.getrgb(c)) / 3 for c in (color, back))
        assert abs(a - b) > 80, (theme, color, back)


@pytest.mark.neutral
def test_source_code_takes_every_language_in_every_theme():
    from code2video.nodes.layers import THEMES

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.layers import LANGUAGES, highlight
    from code2video.schema.markup import plain
    code = 'name: demo\non: [push, 1, true]\njobs:\n  - run: |\n      echo "$HOME"  # note\n@a <b c="d">{ x; } &amp;'
    for language in LANGUAGES:
        for theme in THEMES:
            assert plain(highlight(code, language, theme, False)[0]) == code, (language, theme)
