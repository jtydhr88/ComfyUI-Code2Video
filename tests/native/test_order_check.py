import numpy as np
import pytest

from tests.native.scenes import bg, comp

pytestmark = pytest.mark.native_only


def report(change, layers=None):
    from code2video.render import prepare
    from code2video.render.native import NativeSession, thread

    def go():
        s = NativeSession(prepare(comp(layers or [bg("#404040")], w=640, h=360, duration=1.0)))
        draw, drawn = s.frame, []

        def frame(n):
            img = draw(n).copy()
            drawn.append(n)
            return change(img, n, drawn.count(n) - 1, len(drawn))
        s.frame = frame
        try:
            return s.check_determinism()
        finally:
            s.close()
    return thread.call(go)


def add(img, amount, pixels):
    flat = img.reshape(-1, 3)
    flat[:: max(len(flat) // pixels, 1)][:pixels] += np.uint8(amount)
    return img


@pytest.mark.parametrize("amount, pixels", [(1, 1), (1, 4000), (60, 1)])
def test_a_frame_that_changes_is_refused(amount, pixels):
    rep = report(lambda img, n, again, _: add(img, amount, pixels) if again else img)
    assert [(x["pixels"], x["max"]) for x in rep["mismatches"]] == [(pixels, amount)] * 5 and rep["layers"] == []


def test_the_same_frames_pass():
    rep = report(lambda img, *_: img)
    assert rep["mismatches"] == [] and rep["noise"] == []


def test_a_layer_that_drifts_by_what_was_drawn_before_is_refused():
    code = ("let n = 0; function renderAt(t) { const g = document.getElementById('stage').getContext('2d'); "
            "g.fillStyle = '#ffffff'; g.fillRect(100 + (n++) * 0.25, 100, 60, 60); }")
    rep = report(lambda img, *_: img, [bg("#404040"), {"v": 1, "kind": "code", "params": {
        "code": code, "width": 1, "height": 1}, "chain": []}])
    assert rep["mismatches"] and rep["layers"] == [1]
