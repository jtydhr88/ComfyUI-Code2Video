import asyncio

import numpy as np
import pytest

from code2video.render import Session, prepare, render_frames
from code2video.schema import EASINGS, registry
from code2video.schema.build import composition, entry, keyframes, layer
from code2video.schema.presets import presets
from tests.media_fixtures import make_video, read_code

W, H = 320, 180


def comp_of(*layers, duration=2.0, w=W, h=H, **kw):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=w, height=h, duration=duration, **kw)


def box(**chain_tr):
    return layer("shape", {"width": 0.4, "height": 0.4, "fill": "#ffffff"},
                 chain=[entry("transform", chain_tr)] if chain_tr else [])


def bbox(img, thr=128):
    m = img[..., :3].max(-1) > thr
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


def shots(comp, times, **kw):
    return render_frames(comp, times, **kw).images


@pytest.mark.parametrize("preset", list(presets()["enter_exit"]))
def test_enter_exit_preset(preset):
    still = entry("transform", {"opacity": keyframes((0, 1), (2, 1))})
    if preset == "typewriter":
        subject = lambda chain: layer("text", {"text": "MMMMMM", "size": 0.2, "weight": 900}, chain=chain)  # noqa: E731
    else:
        subject = lambda chain: layer("shape", {"width": 0.4, "height": 0.4, "fill": "#ffffff"}, chain=chain)  # noqa: E731
    anim = comp_of(subject([still, entry("enter", {"preset": preset, "duration": 0.8}),
                            entry("exit", {"preset": preset, "duration": 0.8})]))
    ref = comp_of(subject([still]))
    a, r = shots(anim, [0, 0.4, 1.0, 1.9]), shots(ref, [0, 0.4, 1.0, 1.9])
    d = [np.abs(x.astype(int) - y.astype(int)) for x, y in zip(a, r)]
    assert d[2].max() <= 2, f"{preset}: middle frame should be untouched (max diff {d[2].max()})"
    assert d[0].mean() > 1 and d[3].mean() > 0.3, f"{preset}: start {d[0].mean():.2f} end {d[3].mean():.2f}"
    assert d[1].mean() > 0.05, f"{preset}: no motion at 0.4 s"


def test_transform_3d_and_anchor():
    flat, turned, persp, anchored = shots(comp_of(box()), [0])[0], None, None, None
    turned = shots(comp_of(box(rotation_y=60)), [0])[0]
    persp = shots(comp_of(box(rotation_y=45, perspective=1)), [0])[0]
    anchored = shots(comp_of(box(x=0.25, y=0.25, anchor=[0, 0], rotation=90)), [0])[0]
    fb, tb = bbox(flat), bbox(turned)
    assert abs((tb[2] - tb[0] + 1) / (fb[2] - fb[0] + 1) - 0.5) < 0.04, (fb, tb)
    m = persp[..., 0] > 128
    cols = np.nonzero(m.any(0))[0]
    left, right = m[:, cols[0] + 1].sum(), m[:, cols[-1] - 1].sum()
    assert abs(left - right) > 6, (left, right)
    ab = bbox(anchored)
    assert abs(ab[2] - 80) <= 1 and abs(ab[1] - 45) <= 1, ab


def test_blend_modes():
    red = layer("background", {"fill": "#ff0000"})
    mult = composition([red, box(blend="multiply")], width=W, height=H, duration=1)
    scr = composition([red, layer("shape", {"width": 0.4, "height": 0.4, "fill": "#0000ff"},
                                  chain=[entry("transform", {"blend": "screen"})])], width=W, height=H, duration=1)
    m, s = shots(mult, [0])[0], shots(scr, [0])[0]
    assert tuple(m[90, 160]) == (255, 0, 0)
    assert tuple(s[90, 160]) == (255, 0, 255)


def test_sequence_crossfade():
    seq = layer("sequence", {"transitions": [{"preset": "crossfade", "duration": 0.5, "easing": "linear"}]},
                children=[layer("background", {"fill": "#ff0000"}, duration=1.5),
                          layer("background", {"fill": "#0000ff"}, duration=1.5)])
    a, b, c = shots(comp_of(seq, duration=2.5), [0.25, 1.25, 2.25])
    assert tuple(a[90, 160]) == (255, 0, 0) and tuple(c[90, 160]) == (0, 0, 255)
    assert b[90, 160, 0] > 40 and b[90, 160, 2] > 100, b[90, 160]


def test_params_python_and_runtime_agree():
    inner = composition([layer("shape", {"width": 0.5, "height": 0.5, "fill": "{{accent}}"}),
                         layer("text", {"text": "{{t}}", "size": {"$param": "size"}, "color": "#ffffff"})],
                        width=160, height=90, duration=2,
                        params={"t": {"type": "string", "default": "A"}, "accent": {"type": "color", "default": "#ff0000"},
                                "size": {"type": "number", "default": 0.3}})
    comp = comp_of(layer("precomp", {"composition": inner, "values": {"t": "{{word}}", "accent": "#00aa44"}}),
                   params={"word": {"type": "string", "default": "Hey"}})
    py = render_frames(comp, [0.5], values={"word": "Yo"}).images[0]

    async def go():
        async with Session(comp, values={"word": "Yo"}) as s:
            return await s.frame(15)
    js = asyncio.run(go())
    assert np.array_equal(py, js)
    assert tuple(py[45 + 10, 80 + 10]) != (0, 0, 0) and py[:, :, 1].max() > 150


def test_animate_targets():
    lyr = layer("shape", {"width": 0.1, "height": 0.1, "fill": "#ffffff"}, chain=[
        entry("transform", {"x": 0.5}, id="t"),
        entry("animate", {"property": "@t.x", "value": keyframes((0, 0.2), (1, 0.8))}),
        entry("animate", {"property": "params.height", "value": keyframes((0, 0.1), (1, 0.5))})])
    a, b = shots(comp_of(lyr, duration=1.1), [0, 1.0])
    ba, bb = bbox(a), bbox(b)
    assert abs((ba[0] + ba[2]) / 2 - 64) <= 2 and abs((bb[0] + bb[2]) / 2 - 256) <= 2, (ba, bb)
    assert (bb[3] - bb[1]) > 4 * (ba[3] - ba[1]), (ba, bb)


def test_text_wrap_and_typewriter_layout():
    long = "the quick brown fox jumps over the lazy dog"
    one = bbox(shots(comp_of(layer("text", {"text": long, "size": 0.06})), [0])[0])
    wrapped = bbox(shots(comp_of(layer("text", {"text": long, "size": 0.06, "max_width": 0.4})), [0])[0])
    assert (wrapped[3] - wrapped[1]) > 1.8 * (one[3] - one[1])
    tw = comp_of(layer("text", {"text": "ABCDEFGH", "size": 0.15},
                       chain=[entry("enter", {"preset": "typewriter", "duration": 1, "easing": "linear"})]))
    half, full = shots(tw, [0.5, 1.5])
    hb, fb = bbox(half), bbox(full)
    assert hb[0] == fb[0] and hb[2] < fb[0] + 0.6 * (fb[2] - fb[0]), (hb, fb)


def test_video_layer_trim_and_loop(resolver):
    make_video(resolver.roots["input"] / "v.mp4", seconds=3.0)
    vid = layer("video", {"src": "input:v.mp4", "fit": "fill", "trim_start": 0.5, "loop": True})
    comp = composition([vid], width=640, height=360, fps=30, duration=4)
    times = [0, 0.5, 2.4, 2.5, 3.9]
    imgs = render_frames(comp, times, resolver=resolver).images
    got = [read_code(i) for i in imgs]
    want = [15 + (round(t * 30) % 75) for t in times]
    assert got == want, (got, want)


def test_load_reports_unknown_params():
    comp = comp_of(layer("text", {"txt": "x"}))
    r = render_frames(comp, [0], validate=False)
    assert any("unknown param txt" in w for w in r.warnings), r.warnings


def test_prepare_extracts_frames_once(resolver):
    make_video(resolver.roots["input"] / "v.mp4", seconds=1.0)
    comp = composition([layer("video", {"src": "input:v.mp4"})], width=640, height=360, duration=1)
    a = prepare(comp, resolver=resolver)
    b = prepare(comp, resolver=resolver)
    assert a.options["videoFrames"] == b.options["videoFrames"]
    info = a.options["videoFrames"]["0"]
    assert info["count"] >= 30 and info["fps"] == 30 and a.composition["layers"][0]["duration"] == pytest.approx(1.0)
