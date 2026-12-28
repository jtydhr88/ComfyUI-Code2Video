from __future__ import annotations

import numpy as np

from code2video import audiofeatures as af
from code2video.kinds import load_all
from code2video.render import check_determinism, prepare, render_frames
from code2video.schema.build import layer
from tests import audio_fixtures as fx
from tests.audio_layers import FPS, comp

BOTH_BACKENDS = True

load_all()


def _spectrum(**p):
    return layer("spectrum", {"width": 0.8, "height": 0.6, "fill": "#ffffff", "gap": 0.5, "rounded": False,
                              "min_height": 0.0, **p})


def _cols(img, thr=128):
    return (img.min(-1) > thr).sum(0)


def test_spectrum_bars_and_styles():
    c = comp(1.0, layers=[layer("background", {"fill": "#000000"}),
                          _spectrum(levels=[0.25, 0.5, 1.0, 0.75])], w=400, h=200)
    img = render_frames(c, [0.5]).images[0]
    col = _cols(img)
    heights = [int(col[int(40 + 320 * (k + 0.5) / 4)]) for k in range(4)]
    assert [round(h / 120, 2) for h in heights] == [0.25, 0.5, 1.0, 0.75], heights
    for style in ("mirror", "line", "circle"):
        c = comp(1.0, layers=[layer("background", {"fill": "#000000"}),
                              _spectrum(levels=[0.3, 0.9, 0.5, 0.7, 0.2, 1.0], style=style, bands=12)], w=400, h=200)
        img = render_frames(c, [0.5]).images[0]
        assert (img.min(-1) > 128).sum() > 300, style
        if style == "mirror":
            ys = np.flatnonzero((img.min(-1) > 128).any(1))
            assert abs((ys.min() + ys.max()) / 2 - 100) < 2


def test_spectrum_follows_bands_with_peaks_and_is_deterministic():
    rows = [[1.0 if k == (i // 5) % 8 else 0.1 for k in range(8)] for i in range(60)]
    lv = {"v": 1, "kind": "audio", "params": {"values": rows, "rate": 30, "start": 0.0}}
    c = comp(2.0, layers=[layer("background", {"fill": "#000000"}),
                          _spectrum(levels=lv, peak_hold=0.3, peak_fall=1.0, peak_color="#ff0000")], w=400, h=200)
    r = render_frames(c, [0.1, 0.5, 0.9])
    for img, k in zip(r.images, (0, 3, 5)):
        col = _cols(img)
        tall = int(np.argmax([col[int(40 + 320 * (j + 0.5) / 8)] for j in range(8)]))
        assert tall == k
    red = (r.images[1][..., 0] > 200) & (r.images[1][..., 1] < 80)
    ys = lambda k: np.flatnonzero(red[:, int(40 + 320 * (k + 0.5) / 8)])  # noqa: E731
    assert len(ys(2)) and ys(2).max() < 55, "band 2 was loud 0.03 s ago: its marker still holds at the top"
    assert len(ys(6)) and ys(6).min() > 140, "band 6 was never loud: its marker sits on its bar"
    rep = check_determinism(c)
    assert rep["mismatches"] == []


def test_waveform_mode_playhead(resolver):
    x = fx.tone(220, 2.0) * np.linspace(0.1, 1, int(2.0 * fx.SR), dtype=np.float32)
    peaks = af.waveform_peaks(x, 100)
    lyr = _spectrum(mode="waveform", style="mirror", waveform=peaks, wave_start=1.0, wave_duration=2.0,
                    dim_color="#404040", playhead_color="#ff0000", gap=0.2)
    lyr["start"] = 1.0
    c = comp(3.0, layers=[layer("background", {"fill": "#000000"}), lyr], w=400, h=200)
    r = render_frames(c, [1.5, 2.5])
    heads = [int(np.flatnonzero(((i[..., 0] > 200) & (i[..., 1] < 80)).any(0)).mean()) for i in r.images]
    assert abs(heads[0] - (40 + 0.25 * 320)) <= 2 and abs(heads[1] - (40 + 0.75 * 320)) <= 2, heads
    bright = (r.images[1].min(-1) > 200).any(0)
    assert bright[60:150].any() and not bright[300:350].any(), "played part bright, the rest dim"


def test_audio_value_drives_a_property(resolver):
    vals = [0.0] * 300
    for t in (0.5, 1.2, 1.9):
        vals[int(t * 100)] = 1.0
    av_ = {"v": 1, "kind": "audio", "params": {"values": vals, "rate": 100, "start": 0.0, "rest": 0.0}}
    box = layer("shape", {"shape": "rect", "width": 0.2, "height": 0.2, "fill": "#ffffff"}, start=0.4,
                chain=[{"v": 1, "kind": "animate", "params": {"property": "opacity", "value": av_}}])
    c = comp(2.5, layers=[layer("background", {"fill": "#000000"}), box])
    prep = prepare(c, resolver=resolver)
    v = prep.composition["layers"][1]["chain"][0]["params"]["value"]["params"]
    assert v["rate"] == FPS and v["layer_start"] == 0.4 and len(v["values"]) == 90
    lit = [n for n, x in enumerate(v["values"]) if x > 0.5]
    assert lit == [15, 36, 57]
    r = render_frames(c, [n / FPS for n in range(12, 60)], resolver=resolver)
    on = [n for n, img in zip(r.frames, r.images) if img.mean() > 5]
    assert on == [15, 36, 57]
