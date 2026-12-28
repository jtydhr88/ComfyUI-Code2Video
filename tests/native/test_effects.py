import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import comp, media_dir, resolver_for, shape, tr
from tests.native.scenes_effects import SCENES, adjust, fx

pytestmark = pytest.mark.native_only
FEATURES = [n for n in SCENES if not n.startswith(("fx_", "tr_")) or n in ("fx_order", "fx_svg", "fx_hold",
                                                                          "fx_custom")]


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def session_of(c, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media)), False, "auto")


def frame(s, n):
    from code2video.render.native.thread import call
    return call(s.frame, n)


@pytest.mark.parametrize("name", list(SCENES))
def test_renders_in_any_order(name, media):
    sc = SCENES[name]
    s = session_of(sc.build(media), media)
    picks = sorted({min(round(t * s.fps), s.frames - 1) for t in sc.times} | {0, s.frames - 1})
    bad = Hn.order_independent(lambda f: frame(s, f), picks,
                               lambda: (lambda f, s2=session_of(sc.build(media), media): frame(s2, f)))
    assert bad == []


@pytest.mark.parametrize("name", [n for n, s in SCENES.items() if s.parity])
def test_matches_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    if sc.cross_skip and Hn.refs_cross():
        pytest.skip(sc.cross_skip)
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, frames = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    imgs = render_frames(sc.build(media), times, backend="native", resolver=resolver_for(media)).images
    for t, img, ref in zip(times, imgs, frames):
        Hn.assert_close(img, ref, sc.cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", FEATURES)
def test_golden(name, media):
    sc = SCENES[name]
    s = session_of(sc.build(media), media)
    bad = []
    for t in sc.times:
        n = min(round(t * s.fps), s.frames - 1)
        r = Hn.golden(name, n, frame(s, n))
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


def test_hold_steps(media):
    s = session_of(SCENES["fx_hold"].build(media), media)
    imgs = [frame(s, n) for n in range(0, 12)]
    for step in (imgs[0:4], imgs[4:8], imgs[8:12]):
        assert Hn.flicker(step) == 0
    assert not np.array_equal(imgs[3], imgs[4]) and not np.array_equal(imgs[7], imgs[8])


def test_hold_counts_from_layer_start(media):
    c = comp([shape([tr(x=0.5, y=0.5), fx("filmGrain", hold=3, amount=0.5)], shape="rect", width=0.8, height=0.8,
                    fill="#808080")], w=64, h=64, duration=1.0)
    c["layers"][0]["start"] = 0.1
    s = session_of(c, media)
    imgs = [frame(s, n) for n in range(3, 12)]
    assert Hn.flicker(imgs[0:3]) == 0 and Hn.flicker(imgs[3:6]) == 0
    assert not np.array_equal(imgs[2], imgs[3])


def test_adjustment_off_leaves_layers_below_unchanged(media):
    base = [shape([tr(x=0.3, y=0.5)], shape="ellipse", width=0.4, height=0.6, fill="#e63946"),
            shape([tr(x=0.7, y=0.5)], shape="rect", width=0.3, height=0.5, fill="#2a9d8f")]
    plain = session_of(comp(list(base), w=96, h=54, duration=1.0), media)
    adj = session_of(comp([*base, adjust([fx("vignette", intensity=1.0)], start=0.5, duration=0.2)], w=96, h=54,
                          duration=1.0), media)
    assert np.array_equal(frame(plain, 3), frame(adj, 3))
    assert not np.array_equal(frame(plain, 18), frame(adj, 18))


def test_two_gl_adjustments_keep_the_layers_below(media):
    base = shape([tr(x=0.5, y=0.5)], shape="rect", width=1.0, height=1.0, fill="#3a86ff")
    one = session_of(comp([base, adjust([fx("colorCorrection", temperature=0.3)])], w=64, h=36, duration=0.2), media)
    two = session_of(comp([base, adjust([fx("colorCorrection", temperature=0.0)]),
                           adjust([fx("colorCorrection", temperature=0.3)])], w=64, h=36, duration=0.2), media)
    a, b = frame(one, 0).astype(int), frame(two, 0).astype(int)
    assert a.mean() > 60 and np.abs(a - b).max() <= 1


def test_adjustment_skips_layers_above(media):
    top = shape([tr(x=0.75, y=0.5)], shape="rect", width=0.3, height=0.5, fill="#ff0000")
    s = session_of(comp([shape([tr(x=0.25, y=0.5)], shape="rect", width=0.3, height=0.5, fill="#ff0000"),
                         adjust([fx("grayscale")]), adjust([fx("vignette", intensity=0.0)]), top],
                        w=96, h=54, duration=0.2), media)
    img = frame(s, 0)
    left, right = img[27, 24].astype(int), img[27, 72].astype(int)
    assert abs(left[0] - left[1]) < 3 and tuple(right) == (255, 0, 0)


def test_custom_effect_compile_error_names_the_line(media):
    from code2video.render import render_frames
    bad = {"glsl": "vec4 effect(sampler2D t, vec2 uv, vec2 r) {\n  vec4 c = texture2D(t, uv);\n  return c * nope;\n}"}
    c = comp([shape([tr(x=0.5, y=0.5), {"v": 1, "kind": "effect", "params": {"name": "custom", "shader": bad}}],
                    shape="rect", width=0.5, height=0.5, fill="#ffffff")], w=64, h=64, duration=0.2)
    with pytest.raises(Exception) as e:
        render_frames(c, [0], backend="native")
    msg = str(e.value)
    assert "custom effect" in msg and "line 3" in msg and "nope" in msg, msg


def test_shader_compile_error_names_the_line(media):
    from code2video.render import render_frames
    src = "void mainImage(out vec4 f, in vec2 p) {\n  f = vec4(1.0);\n  f.x = undefinedThing;\n}\n"
    c = comp([{"v": 1, "kind": "shader", "params": {"code": src, "width": 0.5, "height": 0.5}, "chain": []}],
             w=64, h=64, duration=0.2)
    with pytest.raises(Exception) as e:
        render_frames(c, [0], backend="native")
    msg = str(e.value)
    assert "shader layer 0" in msg and "line 3" in msg and "undefinedThing" in msg, msg


def test_shader_output_is_straight_alpha(media):
    from code2video.render import render_frames
    src = "void mainImage(out vec4 f, in vec2 p) { f = vec4(1.0, 1.0, 1.0, 0.5); }"
    c = comp([{"v": 1, "kind": "shader", "params": {"code": src, "width": 1, "height": 1}, "chain": []}],
             w=32, h=32, duration=0.2, background="#000000")
    px = render_frames(c, [0], backend="native").images[0][16, 16]
    assert np.abs(px.astype(int) - 128).max() <= 1, px


def test_effect_pad_keeps_glow_outside_the_box(media):
    from code2video.render import render_frames
    c = comp([shape([tr(x=0.5, y=0.5), fx("glow", radius=0.05, color="#00ff00", intensity=2)], shape="rect",
                    width=0.3, height=0.3, fill="#ffffff")], w=100, h=100, duration=0.2)
    img = render_frames(c, [0], backend="native").images[0]
    assert img[50, 32, 1] > 40 and img[50, 32, 0] < img[50, 32, 1]


def test_zoom_in_out_never_fills_the_frame_with_one_colour():
    from code2video.render import render_frames
    from tests.native.scenes import comp
    scenes = [{"v": 1, "kind": "group", "params": {}, "duration": 2, "chain": [], "children": [
        {"v": 1, "kind": "background", "params": {"fill": fill}, "chain": []},
        {"v": 1, "kind": "text", "params": {"text": text, "size": 0.14, "color": ink}, "chain": []}]}
        for fill, text, ink in (("#1d3a8a", "FIRST", "#ffffff"), ("#f4e3c1", "SECOND", "#a02020"))]
    c = comp([{"v": 1, "kind": "sequence", "params": {"transitions": [{"preset": "zoomInOut", "duration": 1.0}]}, "chain": [],
               "children": scenes}], w=640, h=360, duration=3)
    for img in render_frames(c, [1.3, 1.4, 1.5, 1.6, 1.7], backend="native").images:
        edges = np.abs(np.diff(img.astype(int), axis=1)).max(-1) > 20
        assert edges.any(1).sum() > 40


@pytest.mark.parametrize("edge", ["left", "right", "top", "bottom"])
def test_mosaic_reveal_starts_at_the_edge_it_names(edge, media):
    mosaic = fx("mosaicReveal", progress=0.3, direction=edge, randomness=0.0, cell_size=0.05)
    lit = frame(session_of(comp([shape([tr(x=0.5, y=0.5), mosaic], shape="rect", width=1, height=1, fill="#ffffff")],
                                duration=0.2, w=160, h=160), media), 0)[..., 0] > 128
    shown = {"left": lit[:, :32], "right": lit[:, -32:], "top": lit[:32], "bottom": lit[-32:]}
    assert [k for k, v in shown.items() if v.all()] == [edge]
