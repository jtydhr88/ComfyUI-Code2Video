import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import bg, comp, enter, kf, media_dir, resolver_for, shape, tr
from tests.native.scenes_shape import CIRCLE, DOT, LOOP, ROUNDTRI, SCENES, STAR, TRI

pytestmark = pytest.mark.native_only
ROOT = Path(__file__).resolve().parents[2]
W, H = 320, 180


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def session(name, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(SCENES[name].build(media), resolver=resolver_for(media)), False, "auto")


def frames_of(s, ns):
    from code2video.render.native.thread import call
    return [call(s.frame, n) for n in ns]


@pytest.mark.parametrize("name", list(SCENES))
def test_golden(name, media):
    sc = SCENES[name]
    s = session(name, media)
    ns = [min(round(t * s.fps), s.frames - 1) for t in sc.times]
    bad = [f"f{n}: {r}" for n, img in zip(ns, frames_of(s, ns)) if not (r := Hn.golden(name, n, img)).ok]
    assert not bad, bad


@pytest.mark.parametrize("name", [n for n, s in SCENES.items() if s.parity])
def test_scene_matches_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, frames = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    imgs = render_frames(sc.build(media), times, backend="native", resolver=resolver_for(media)).images
    for t, img, ref in zip(times, imgs, frames):
        Hn.assert_close(img, ref, sc.cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", list(SCENES))
def test_order_independent(name, media):
    from code2video.render.native.thread import call
    s = session(name, media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    assert Hn.order_independent(lambda f: call(s.frame, f), picks,
                                lambda: (lambda f, s2=session(name, media): call(s2.frame, f))) == []


def test_static_shapes_stay_and_hold_does_not_flicker(media):
    s = session("shapes_gradients", media)
    assert Hn.static_region_changes(frames_of(s, range(0, 60, 4)), (0, 0, 640, 170)) == 0
    s = session("b01_shapes", media)
    assert Hn.flicker(frames_of(s, range(127, 135))) == 0, "the dot holds from 4.2 s"


def shots(c, times):
    from code2video.render import render_frames
    return [img[..., :3].astype(int) for img in render_frames(c, times, backend="native").images]


def one(*layers, duration=2.0):
    return shots(comp([{"v": 1, "kind": "background", "params": {"fill": "#000000"}}, *layers], w=W, h=H,
                      duration=duration), [0])[0]


def ink(img, thr=100):
    return img.max(-1) > thr


def box(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


def outline(chain=(), **p):
    return shape(chain, **{"shape": "rect", "width": 0.5, "height": 0.6, "radius": 0.05, "fill": "",
                           "stroke_width": 0.02, "stroke_color": "#ffffff", **p})


def test_trim_paths():
    full, none, wrap, first, second, shifted = [one(outline(**k)) for k in (
        {}, {"trim_end": 0}, {"trim_offset": 1.0}, {"trim_end": 0.5}, {"trim_start": 0.5, "trim_end": 1.0},
        {"trim_end": 0.5, "trim_offset": 0.5})]
    assert ink(none).sum() == 0
    assert ink(full).sum() > 0 and np.abs(full - wrap).max() <= 1, "an offset of a whole turn changes nothing"
    a, b = ink(first), ink(second)
    assert abs(int(a.sum()) - int(b.sum())) < 0.03 * ink(full).sum()
    assert (a & b).sum() < 0.02 * a.sum() + 40
    assert np.abs(shifted - second).max() <= 1 and (ink(shifted) ^ b).sum() < 40
    assert a[: H // 3, int(W * 0.6):].any() and not a[H // 2:, : int(W * 0.4)].any()
    assert b[H // 2:, : int(W * 0.4)].any() and not b[: H // 3, int(W * 0.6):].any()


def test_trim_modes_and_dashes():
    two = "M0 0.2 L1 0.2 M0 0.8 L1 0.8"

    def sh(**p):
        return shape([], **{"shape": "path", "path": two, "width": 0.8, "height": 0.8, "fill": "", "stroke_width": 0.02,
                            "stroke_color": "#ffffff", "trim_end": 0.5, **p})
    seq, sim = [ink(one(sh(trim_mode=m))) for m in ("sequential", "simultaneous")]
    top, bottom = slice(0, H // 2), slice(H // 2, H)
    assert seq[top].sum() > 0 and seq[bottom].sum() == 0
    assert sim[top].sum() > 0 and abs(int(sim[top].sum()) - int(sim[bottom].sum())) < 10
    assert abs(int(sim.sum()) - int(seq.sum())) < 20
    solid, dashed, moved = [ink(one(sh(trim_end=1.0, **k))) for k in
                            ({}, {"dash": [0.04, 0.04]}, {"dash": [0.04, 0.04], "dash_offset": 0.04})]
    assert 0.4 < dashed.sum() / solid.sum() < 0.6
    assert (dashed & moved).sum() < 0.1 * dashed.sum()


def test_caps_and_joins_change_the_ends_and_corners():
    line = {"shape": "line", "width": 0.6, "height": 0.2, "stroke_width": 0.06, "stroke_color": "#ffffff"}
    butt, rnd, sq = [ink(one(shape([], **line, line_cap=c))) for c in ("butt", "round", "square")]
    assert butt.sum() < rnd.sum() < sq.sum()
    assert box(sq)[2] - box(butt)[2] in (5, 6) and box(rnd)[2] - box(butt)[2] in (5, 6)
    star = {"shape": "star", "points": 5, "inner_radius": 0.3, "width": 0.5, "height": 0.9, "fill": "",
            "stroke_width": 0.03, "stroke_color": "#ffffff"}
    miter, bevel = [ink(one(shape([], **star, line_join=j))) for j in ("miter", "bevel")]
    assert box(miter)[1] < box(bevel)[1], "the miter at the top point reaches higher than the bevel"


def test_draw_preset_matches_trim():
    drawn = one(outline([enter("draw", 1, easing="linear")]))
    assert ink(drawn).sum() == 0
    mid = shots(comp([outline([enter("draw", 1, easing="linear")])], w=W, h=H, duration=2), [0.5])[0]
    half = one(outline(trim_end=0.5))
    assert (ink(mid) ^ ink(half)).sum() < 60


SQUARE = "M0.1 0.1 L0.9 0.1 L0.9 0.9 L0.1 0.9 Z"


def test_morph_ends_and_middle():
    m = shape([], shape="path", path={"v": 1, "kind": "keyframes", "params": {"keys": [
        {"t": 0, "value": SQUARE, "easing": "linear"}, {"t": 1, "value": TRI}]}}, width=0.5, height=0.8,
        fill="#ffffff")
    c = comp([m], w=W, h=H)
    a, mid, b = shots(c, [0, 0.5, 1.5])
    sa = one(shape([], shape="path", path=SQUARE, width=0.5, height=0.8, fill="#ffffff"))
    sb = one(shape([], shape="path", path=TRI, width=0.5, height=0.8, fill="#ffffff"))
    assert np.abs(a - sa).max() <= 2 and np.abs(b - sb).max() <= 2
    areas = [ink(x).sum() for x in (a, mid, b)]
    assert min(areas[0], areas[2]) < areas[1] < max(areas[0], areas[2])
    steps = [ink(x).sum() for x in shots(c, [i / 15 for i in range(16)])]
    assert max(abs(x - y) for x, y in zip(steps, steps[1:])) < 0.15 * steps[0]


def test_conic_stroke_and_background():
    c = one(shape([], shape="ellipse", width=0.5, height=0.89, fill="", stroke_width=0.05, stroke_color={
        "type": "conic", "stops": [[0, "#ff0000"], [0.5, "#00ff00"], [1, "#ff0000"]]}))
    top, bottom = c[: H // 4], c[3 * H // 4:]
    assert top[..., 0].max() > 200 and bottom[..., 1].max() > 200 and bottom[..., 0][ink(bottom)].mean() < 120
    g = shots(comp([{"v": 1, "kind": "background", "params": {"fill": {"type": "conic", "angle": 90, "stops": [
        [0, "#ff0000"], [0.5, "#0000ff"], [1, "#ff0000"]]}}}], w=W, h=H), [0])[0]
    assert g[H // 2, W - 5, 0] > 200 and g[H // 2, 5, 2] > 200, "from 90deg: red at the right, blue at the left"


def test_text_outline_matches_text():
    kw = {"text": "Rag", "font": "Inter", "weight": 700}
    filled = one(shape([], shape="text", font_size=0.3, fill="#ffffff", **kw))
    from code2video.render import render_frames
    txt = render_frames(comp([{"v": 1, "kind": "text", "params": {"size": 0.3, "color": "#ffffff", "line_height": 1.2,
                                                                  **kw}}], w=W, h=H), [0], backend="native").images[0]
    a, b = ink(filled, 128), ink(txt[..., :3].astype(int), 128)
    assert max(abs(x - y) for x, y in zip(box(a), box(b))) <= 1, (box(a), box(b))
    assert (a ^ b).sum() < 0.16 * b.sum()
    h = ink(one(shape([], shape="text", font_size=0.3, fill="", stroke_width=0.006, stroke_color="#ffffff",
                      trim_end=0.34, **kw)))
    bx = box(b)
    assert np.nonzero(h.any(0))[0].max() < bx[0] + (bx[2] - bx[0]) * 0.45


def test_head_and_tail_anchors():
    from code2video.render import prepare
    from code2video.render.native import NativeSession, geometry as G
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call
    c = comp([shape([tr()], shape="path", path="M0 1 C0.2 -0.5, 0.8 1.5, 1 0", width=0.5, height=0.5, fill="",
                    stroke_width=0.01, stroke_color="#fff", trim_end=0.6)], w=W, h=H, duration=1)

    def run():
        s = NativeSession(prepare(c))
        return evaluate_frame(s, s.roots, 0)[0].st.anchors
    an = call(run)
    subs = G.scale(G.parse("M0 1 C0.2 -0.5, 0.8 1.5, 1 0"), 160, 90)
    hx, hy, ha = G.at(subs, 0.6 * G.length(subs))
    assert abs(an["head"]["x"] - hx) < 1e-9 and abs(an["head"]["y"] - hy) < 1e-9 and an["head"]["angle"] == ha
    assert (an["tail"]["x"], an["tail"]["y"]) == (0.0, 90.0)


def test_draw_and_conic_are_covered():
    from code2video.render.native.check import uncovered
    c = comp([shape([enter("draw")], fill={"type": "conic", "stops": [[0, "red"], [1, "blue"]]})])
    assert uncovered(c) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run geometry.js")
def test_geometry_matches_geometry_js(tmp_path):
    from code2video.render.native import geometry as G
    js = tmp_path / "geo.js"
    js.write_text("""const fs = require('fs');
global.c2v = { util: { registerLerp() {} }, registerAnim() {} };
eval(fs.readFileSync(process.argv[2], 'utf8'));
const P = c2v.paths;
console.log(JSON.stringify(JSON.parse(fs.readFileSync(process.argv[3], 'utf8')).map(c => {
  if (c.op === 'trim') return P.toD(P.trim(P.parse(c.d), c.s, c.e, c.o, c.m));
  if (c.op === 'morph') return P.morph(c.a, c.b, c.k);
  const s = P.parse(c.d), r = P.at(s, P.length(s) * c.f); return [r.x, r.y, r.angle];
})));""", "utf-8")
    two = "M0 20 L100 20 M0 80 L100 80"
    arc = "M10 10 A30 20 15 1 1 80 60 a10 10 0 0 0 -20 0 z m5 5 l3 3"
    cases = []
    for d in (LOOP, two, G.rect_d(5, 5, 150, 90, 12), arc):
        for s, e, o in ((0, .5, 0), (.2, .9, .5), (.7, .3, .45), (0, .999, .3)):
            cases += [{"op": "trim", "d": d, "s": s, "e": e, "o": o, "m": m} for m in ("sequential", "simultaneous")]
        cases += [{"op": "at", "d": d, "f": f} for f in (0, .13, .5, .77, 1)]
    for a, b in ((LOOP, ROUNDTRI), (ROUNDTRI, DOT), (DOT, STAR), (CIRCLE, TRI), (two, STAR)):
        cases += [{"op": "morph", "a": a, "b": b, "k": k} for k in (.1, .5, .93)]
    (tmp_path / "cases.json").write_text(json.dumps(cases), "utf-8")
    out = json.loads(subprocess.run(["node", str(js), str(ROOT / "web/runtime/kinds/geometry.js"),
                                     str(tmp_path / "cases.json")], capture_output=True, text=True,
                                    check=True).stdout)
    for c, j in zip(cases, out):
        if c["op"] == "trim":
            assert G.to_d(G.trim(G.parse(c["d"]), c["s"], c["e"], c["o"], c["m"])) == j, c
        elif c["op"] == "morph":
            assert G.morph(c["a"], c["b"], c["k"]) == j, c
        else:
            s = G.parse(c["d"])
            assert np.allclose(G.at(s, G.length(s) * c["f"]), j, atol=1e-9), c


@pytest.fixture(scope="module")
def comfy(comfy_session, tmp_path_factory):
    from tests.native.api_frames import upload_test_media
    upload_test_media(comfy_session, tmp_path_factory.mktemp("media"))
    return comfy_session


def near(f, rgb, tol=40):
    return np.abs(f[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


@pytest.mark.api
def test_trim_draw_example_native(comfy, tmp_path):
    from tests.native.test_native_api import run_native
    info, f = run_native(comfy, "shapes_trim_draw", tmp_path)
    assert info["codec"] == "h264" and (info["width"], info["height"]) == (640, 360) and len(f) == 90
    top = slice(0, 180)
    warm = [int((f[i][top, :320, 0] > 150).sum() - (f[i][top, :320, 2] > 150).sum()) for i in range(0, 90, 6)]
    assert warm[0] < 20 and warm[-1] > 1000 and abs(warm[9] - warm[-1]) < 20, warm
    assert all(b >= a - 15 for a, b in zip(warm, warm[1:])), warm
    cyan = [int(near(f[i][top, 330:], (127, 233, 255), 60).sum()) for i in (0, 18, 45)]
    assert cyan[0] < 10 < cyan[1] < cyan[2], cyan
    a, b = near(f[50][top, 330:], (127, 233, 255), 60), near(f[80][top, 330:], (127, 233, 255), 60)
    assert (a ^ b).sum() > 100, "dashes march"
    gold = [int(near(f[i][200:], (255, 209, 102), 60).sum()) for i in (0, 30, 60, 89)]
    assert gold[0] < 10 < gold[1] < gold[2] < gold[3], gold


def test_text_shape_as_track_matte_gets_its_outlines():
    from code2video.render import render_frames
    from tests.native.scenes_data import lay
    src = lay("shape", shape="text", fill="#000000", text="fern", font="Inter", font_size=0.3, weight=800)
    plain = comp([bg("#ffffff"), lay("shape", shape="text", fill="#ff0000", text="fern", font="Inter", font_size=0.3,
                                     weight=800)], duration=1.0)
    matted = comp([bg("#ffffff"), lay("shape", [{"v": 1, "kind": "mask", "params": {"mode": "layer", "source": src}}],
                                      shape="rect", fill="#ff0000", width=1, height=1)], duration=1.0)
    red = [int(((im[..., 0] > 200) & (im[..., 1] < 80)).sum()) for im in
           (np.asarray(render_frames(c, [0.5], backend="native").images[0]).astype(int) for c in (plain, matted))]
    assert red[1] > 0.95 * red[0], red


def test_gradient_angle_runs_as_documented():
    from code2video.catalogue import _comfy_on_path
    from code2video.render import render_frames
    from code2video.schema.build import composition, layer
    _comfy_on_path()
    from code2video.nodes.common import param_input
    for angle, start, end in ((180, (2, 50), (97, 50)), (90, (50, 2), (50, 97)), (0, (97, 50), (2, 50))):
        fill = {"type": "linear", "angle": angle, "stops": [[0, "#ff0000"], [1, "#0000ff"]]}
        c = composition([layer("background", {"fill": fill})], width=100, height=100, duration=0.2)
        img = render_frames(c, [0], backend="native").images[0]
        assert img[start][0] > 230 and img[end][2] > 230, angle
    assert "180 runs top to bottom, 90 left to right" in param_input("layer", "background", "fill").tooltip
