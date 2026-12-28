import pytest

from code2video.agent import brief, look
from code2video.schema.build import composition, entry, layer

pytestmark = pytest.mark.native_only
BG = layer("background", {"fill": "#101018"})


def text(words, x=0.5, y=0.5, size=0.1, start=0.0, duration=None, chain=(), **kw):
    return layer("text", {"text": words, "size": size, "color": "#ffffff", **kw}, start=start, duration=duration,
                 chain=[entry("transform", {"x": x, "y": y}), *chain])


def code(body, **kw):
    return layer("code", {"code": "function renderAt(t) { const g = document.getElementById('stage').getContext('2d');"
                                  "g.fillStyle = '#ffffff'; g.font = '700 40px Inter';" + body + "}", "width": 1, "height": 1, **kw})


def film(*layers, seconds=3.0, k=1):
    return composition([BG, *layers], width=640 * k, height=360 * k, duration=seconds)


def about(rep, words):
    return [f for f in rep.findings if words in f.problem]


def strange(comp, **b):
    return [f.problem for f in brief.check(comp, b, look.run(comp)) if "is not in the brief" in f.problem]


def test_a_title_typed_by_a_script_is_read_when_it_is_whole():
    typed = "const s = %r; for (let i = 0; i < Math.min(s.length, t * 8); i++) g.fillText(s[i], 60 + i * 34, 180);"
    comp = film(code(typed % "Rolling round"))
    assert strange(comp, copy=["Rolling round"]) == []
    other, = strange(comp, copy=["Another title"])
    assert '"Rollinground"' in other


def test_single_signs_the_brief_allows_may_stand_side_by_side():
    marks = "for (let i = 0; i < 3; i++) { g.fillText('abc'[i], 60 + i * 80, 300); g.fillText('321'[i], 20, 60 + i * 80); }"
    assert strange(film(code(marks)), copy=["Move one"], allow=[*"abc123"]) == []
    assert strange(film(code(marks)), copy=["Move one"], allow=[*"ab123"])


def test_running_numbers_count_and_an_invented_figure_is_named_once():
    race = "g.fillText('Brazil', 40, 100); g.fillText(String(Math.round(Math.min(t / 2, 1) * 398)), 300, 100);"
    assert strange(film(code(race)), copy=["Brazil"], allow=["398"]) == []
    assert strange(film(code(race + "g.fillText('Best ever', 40, 250);")), copy=["Brazil"], allow=["398"]) == \
        ['text "Best ever" is not in the brief']
    assert strange(film(code(race.replace("398", "500"))), copy=["Brazil"], allow=["398"]) == \
        ['number "500" is not in the brief or its data']


def test_coloured_code_is_its_words():
    source = '<span color="#C678DD">import</span> numpy\n<span color="#888888">y</span> = 0'
    lines = text(source, markup=True, size=0.06)
    assert strange(film(lines), copy=["import numpy", "y = 0"]) == []
    assert strange(film(lines), copy=["import numpy"]) == ['text "import numpy y = 0" is not in the brief']


def test_a_reflection_of_a_text_is_no_overlap():
    def rep(chain):
        copy = layer("group", {}, chain=[entry("transform", {"scale": [1, -1]}), *chain], children=[text("Every Road")])
        return about(look.run(film(text("Every Road"), copy)), "two texts overlap")
    assert rep([]) == []
    assert about(look.run(film(text("Every Road"), text("Every Road", x=0.55))), "two texts overlap")
    assert about(look.run(film(text("Every Road"), text("Other words"))), "two texts overlap")


def test_words_of_a_script_are_measured_one_by_one():
    corners = code("g.fillText('Top', 40, 60); g.fillText('Bottom', 440, 330);")
    assert about(look.run(film(corners, text("Middle"))), "two texts overlap") == []
    assert about(look.run(film(corners, text("Middle", x=0.12, y=0.14))), "two texts overlap")


WORDS = [{"text": w, "start": a, "end": b} for w, a, b in (("on", 0.5, 0.9), ("your", 0.9, 1.3), ("screen,", 1.3, 1.9),
                                                          ("one", 2.0, 2.4), ("word", 2.4, 2.8))]


def test_the_next_caption_shown_while_a_word_ends_is_no_gap():
    first, second = text("on your", start=0.4, duration=1.0), text("one word", start=1.4)
    assert about(look.run(film(first, second), words=WORDS), "no caption on screen") == []
    late = text("one word", start=2.0)
    gap, = about(look.run(film(first, late), words=WORDS), "no caption on screen")
    assert "from 1.40 s to 1.90 s" in gap.problem


@pytest.mark.parametrize("step", [0.5, 0.25])
def test_a_caption_that_comes_with_its_word_between_two_samples_is_no_gap(step):
    words = [{"text": "Sing", "start": 1.05, "end": 1.9}]
    assert about(look.run(film(text("Sing it", start=1.05)), words=words, step=step), "no caption on screen") == []


def test_thin_strokes_being_written_are_motion_and_a_blinking_caret_is_not():
    corners = "g.fillRect(0, 0, 2, 2); g.fillRect(1918, 1078, 2, 2);"
    pen = corners + "g.strokeStyle = '#ffffff'; g.lineWidth = 3; g.beginPath(); for (let i = 0; i < t * 40; i++) " \
          "g.lineTo(90 + i * 7, 540 + 30 * Math.sin(i * 0.9)); g.stroke();"
    caret = corners + "if (Math.floor(t * 2) % 2) g.fillRect(900, 510, 5, 50);"
    written, blinking = (look.run(film(code(body), seconds=5.0, k=3)) for body in (pen, caret))
    assert about(written, "moves visibly") == [] and written.motion["max_gap"] < 1.5
    assert about(blinking, "nothing enters, leaves or moves visibly")


@pytest.mark.parametrize("backend", ["native", "chrome"])
def test_a_line_in_the_empty_room_under_capitals_is_no_overlap(backend):
    def overlap(y):
        comp = film(text("NIGHT SHIFT", y=0.4, size=0.36, font="Bebas Neue"), text("a radio play in five parts", y=y, size=0.062, font="EB Garamond"), seconds=1.0)
        return about(look.run(comp, step=0.5, backend=backend), "two texts overlap")
    assert overlap(0.575) == [] and overlap(0.5)


@pytest.mark.parametrize("backend", ["native", "chrome"])
def test_the_box_of_a_text_is_what_is_drawn_of_it(backend):
    import asyncio
    import numpy as np
    from code2video.media import MediaResolver
    from code2video.render.prepare import prepare
    seen = []
    for words, font in (("NIGHT", "Bebas Neue"), ("gypsy", "EB Garamond"), ("Halt\nHalt", "Inter")):
        prep = prepare(composition([BG, text(words, size=0.25, font=font)], width=640, height=360, duration=0.1), resolver=MediaResolver(allow_files=False))
        keep = lambda i, img, texts, layers: seen.append((img.max(-1) > 90, texts[0]))  # noqa: E731
        look._sample_native(prep, [0], keep) if backend == "native" else asyncio.run(look._sample(prep, [0], keep))
    for drawn, box in seen:
        y, x = np.nonzero(drawn)
        assert box["y0"] == pytest.approx(y.min(), abs=2) and box["y1"] == pytest.approx(y.max() + 1, abs=2)
        assert box["x0"] <= x.min() + 2 and box["x1"] >= x.max() - 1
