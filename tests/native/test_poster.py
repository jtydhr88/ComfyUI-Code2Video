import math

import pytest

from code2video.preview import engine, film, poster
from code2video.render.native import thread
from tests.native.scenes import bg, comp

pytestmark = pytest.mark.native_only
CODE = """function renderAt(t) { const g = document.getElementById('stage').getContext('2d');
if (t < 1) return; g.fillStyle = '#ffffff'; g.font = '700 90px Inter';
for (let i = 0; i < 3; i++) g.fillText('Square waves', 60, 110 + i * 100); }"""


@pytest.fixture(autouse=True)
def close():
    yield
    from code2video.render.native.code.client import HOST
    thread.call(engine.close_idle, math.inf)
    HOST.stop()


def code(start=0.0):
    return {"v": 1, "kind": "code", "params": {"code": CODE, "width": 1, "height": 1}, "start": start, "chain": []}


def text(words, start=0.0, size=0.2):
    return {"v": 1, "kind": "text", "params": {"text": words, "size": size, "color": "#ffffff"}, "start": start, "chain": []}


def shown(*layers):
    return film.poster([(comp([bg("#101820"), *layers], w=640, h=360, duration=4.0), {})])["t"]


def test_words_drawn_by_a_script_count():
    assert 1.0 <= shown(code()) < 2.0


def test_words_in_a_nested_composition_count():
    inner = {"v": 1, "kind": "precomp", "params": {"composition": comp([bg("#101820"), code()], w=640, h=360, duration=4.0)},
             "duration": 4.0, "chain": []}
    assert 1.0 <= shown(inner) < 2.0


def test_a_small_caption_does_not_make_an_empty_picture_the_poster():
    assert 1.0 <= shown(text("a", size=0.03), code()) < 2.0


def test_the_moment_with_every_text_wins_when_the_picture_is_filled():
    assert shown(text("First"), text("Second line", start=2.4)) == 2.4


def test_an_edited_word_draws_nothing(monkeypatch):
    before = shown(text("One", start=0.5), code())
    monkeypatch.setattr(engine, "_draw", lambda *a: pytest.fail("drawn"))
    assert shown(text("Two", start=0.5), code()) == before


def test_no_session_stays_open_for_a_thumbnail():
    poster._seen.clear()
    shown(code())
    assert not engine._sessions


def test_a_film_that_cannot_be_drawn_keeps_the_moment_of_its_layers(monkeypatch):
    poster._seen.clear()
    monkeypatch.setattr(engine, "_draw", lambda *a: 1 / 0)
    assert shown(text("One", start=0.5)) == 0.5
