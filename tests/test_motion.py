import asyncio
import json

import numpy as np
import pytest

from code2video.render import Session, check_determinism, render_frames
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer
from code2video.schema.keyframes import KeyframeSyntaxError, parse_text
from tests.media_fixtures import make_video, read_code

BOTH_BACKENDS = True

W, H = 320, 180


def comp_of(*layers, duration=2.0, w=W, h=H, **kw):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=w, height=h, duration=duration, **kw)


def anim(kind, **params):
    return {"v": 1, "kind": kind, "params": params}


def errors(comp):
    return [i.text() for i in validate(comp).errors]


def centroid(img, thr=128):
    ys, xs = np.nonzero(img[..., :3].max(-1) > thr)
    return (xs.mean(), ys.mean(), len(xs)) if len(xs) else (None, None, 0)


def dot(chain, fill="#ffffff", size=0.06):
    return layer("shape", {"shape": "ellipse", "width": size, "height": size * W / H, "fill": fill}, chain=chain)


OSC = [anim("oscillator", wave=w, frequency=1.3, amplitude=2, offset=1, phase=0.1, seed=5)
       for w in ("sine", "triangle", "square", "saw", "noise", "wiggle")]
SPRING = anim("spring", **{"from": -1, "to": 2, "start": 0.2, "stiffness": 150, "damping": 5, "velocity": 3,
                           "targets": [[0.9, 0.5], [1.4, 1.5]]})
SOURCES = [*OSC, SPRING,
           anim("math", op="add", a=OSC[0], b=SPRING),
           anim("math", op="multiply", a=[OSC[4], 2], b=3),
           anim("math", op="remap", a=OSC[1], in_min=-1, in_max=3, out_min=0, out_max=10),
           anim("math", op="clamp", a=OSC[0], min=0, max=1.5),
           anim("math", op="delay", a=SPRING, delay=0.3),
           anim("math", op="loop", a=keyframes((0, 0), (0.7, 1, "steps(3)"), (1, 2)), period=0.6, loop_start=0.2),
           keyframes((0, 0, "steps(4)"), (1, 1, "spring(200, 8, 1)"), (2, 0, "steps(2, start)"), (3, 1))]


@pytest.mark.neutral
def test_sources_validate():
    lyr = dot([entry("transform", {"x": OSC[0], "y": SPRING, "rotation": SOURCES[7]})])
    assert errors(comp_of(lyr)) == []
    bad = anim("spring", targets=[[1, 0], [0.5, 1]])
    assert any("must not decrease" in e for e in errors(comp_of(dot([entry("transform", {"x": bad})]))))
    assert any("unknown param 'freq'" in e for e in errors(comp_of(dot([entry("transform", {"x": anim(
        "oscillator", freq=2)})]))))


@pytest.mark.neutral
def test_easing_forms():
    keys = parse_text("0: 0 steps(4)\n1: 1 spring(200,12)\n2: 0 bezier(0.4, 0, 0.2, 1)\n3: 1")
    assert [k.get("easing") for k in keys] == ["steps(4)", "spring(200, 12)", [0.4, 0, 0.2, 1], None]
    with pytest.raises(KeyframeSyntaxError):
        parse_text("0: 0 steps(0)\n1: 1")
    ok = comp_of(dot([entry("transform", {"x": keyframes((0, 0, "steps(3, start)"), (1, 1))})]))
    assert errors(ok) == []
    bad = comp_of(dot([entry("transform", {"x": keyframes((0, 0, "spring(0, 1)"), (1, 1))})]))
    assert any("spring needs" in e for e in errors(bad))
    assert errors(comp_of(dot([entry("enter", {"preset": "fade", "easing": "steps(5)"})]))) == []


@pytest.mark.neutral
def test_new_chain_kinds_validate():
    txt = layer("text", {"text": "hi"}, chain=[entry("textAnimator", {"properties": {"dy": [1, 0], "wobble": 1}})])
    assert any("unknown text animator channel 'wobble'" in e for e in errors(comp_of(txt)))
    shape = dot([entry("textAnimator", {})])
    assert any("text layers only" in w.text() for w in validate(comp_of(shape)).warnings)
    assert any("needs path" in e for e in errors(comp_of(dot([entry("motionPath", {})]))))
    assert any("at least 2 points" in e for e in errors(comp_of(dot([entry("motionPath", {"points": [[0, 0]]})]))))
    ok = dot([entry("motionPath", {"path": "M0 0 L1 1", "progress": OSC[0]}),
              entry("timeRemap", {"curve": keyframes((0, 0), (1, 2))}), entry("camera", {"preset": "kenBurns"})])
    assert errors(comp_of(ok)) == []


SAMPLE = """(() => {
  const S = SOURCES, T = TIMES, scope = {W: 320, H: 180, values: {}, fps: 30};
  const r = c2v.util.resolve;
  const fwd = T.map(t => S.map(s => r(s, t, scope)));
  const rev = [...T].reverse().map(t => S.map(s => r(s, t, scope))).reverse();
  return {fwd, rev};
})()"""


def _sample_page(times, comp=None):
    async def go():
        async with Session(comp or comp_of()) as s:
            out = await s.page.evaluate(SAMPLE.replace("SOURCES", json.dumps(SOURCES)).replace("TIMES", json.dumps(times)))
            alone = []
            for t in times[::7]:
                await s.page.evaluate("c2v.load(" + json.dumps(comp_of()) + ")")
                alone.append(await s.page.evaluate(f"({json.dumps(SOURCES)}).map(x => c2v.util.resolve(x, {t}, "
                                                   "{W: 320, H: 180, values: {}, fps: 30}))"))
            return out, alone
    return asyncio.run(go())


@pytest.mark.neutral
def test_sources_same_in_any_order():
    times = [round(i / 30, 6) for i in range(0, 120)]
    out, alone = _sample_page(times)
    assert out["fwd"] == out["rev"]
    assert alone == out["fwd"][::7]
    per = [np.array([row[i] for row in out["fwd"]], dtype=float) for i in range(len(SOURCES))]
    assert all(np.isfinite(v).all() and np.ptp(v) > 0.1 for v in per), "every source moves"
    assert set(np.round(per[2], 6)) == {-1.0, 3.0}, "square wave is offset +/- amplitude"


@pytest.mark.chrome_only
def test_spring_matches_numerical_integration():
    k, c, m, v0 = 150.0, 5.0, 1.0, 3.0
    times = [round(i / 60, 6) for i in range(0, 120)]

    async def go():
        async with Session(comp_of()) as s:
            return await s.page.evaluate(f"{json.dumps(times)}.map(t => c2v.util.resolve({json.dumps(SPRING)}, t, "
                                         "{W: 1, H: 1, values: {}, fps: 60}))")
    got = asyncio.run(go())
    x, v, target, t, dt = -1.0, v0, 2.0, 0.2, 1e-4
    ref = {}
    marks = sorted(times)
    steps = [(0.9, 0.5), (1.4, 1.5)]
    for tm in marks:
        if tm < 0.2:
            ref[tm] = -1.0
            continue
        while t < tm - 1e-12:
            h = min(dt, tm - t)
            for st, val in steps:
                if t < st <= t + h:
                    h = st - t
            def acc(xx, vv):
                return -k / m * (xx - target) - c / m * vv
            k1x, k1v = v, acc(x, v)
            k2x, k2v = v + h / 2 * k1v, acc(x + h / 2 * k1x, v + h / 2 * k1v)
            k3x, k3v = v + h / 2 * k2v, acc(x + h / 2 * k2x, v + h / 2 * k2v)
            k4x, k4v = v + h * k3v, acc(x + h * k3x, v + h * k3v)
            x += h / 6 * (k1x + 2 * k2x + 2 * k3x + k4x)
            v += h / 6 * (k1v + 2 * k2v + 2 * k3v + k4v)
            t += h
            for st, val in steps:
                if abs(t - st) < 1e-9:
                    target = val
        ref[tm] = x
    diff = max(abs(g - ref[tm]) for g, tm in zip(got, times))
    assert diff < 1e-4, diff


@pytest.mark.chrome_only
def test_easing_table_and_forms():
    async def go():
        async with Session(comp_of()) as s:
            return await s.page.evaluate("""(() => {
              const f = c2v.util.easingFn, xs = [0, 0.1, 0.24, 0.26, 0.5, 0.74, 0.76, 0.99, 1];
              const spring = f('spring(120, 6, 1)'), crit = f('spring(100, 20)');
              const sx = Array.from({length: 101}, (_, i) => spring(i / 100));
              const cx = Array.from({length: 101}, (_, i) => crit(i / 100));
              return {steps: xs.map(f('steps(4)')), start: xs.map(f('steps(4, start)')),
                      sMax: Math.max(...sx), sEnd: sx[100], sStart: sx[0], cMax: Math.max(...cx), cMono: cx.every((v, i) => !i || v >= cx[i - 1] - 1e-9)};
            })()""")
    r = asyncio.run(go())
    assert r["steps"] == [0, 0, 0, 0.25, 0.5, 0.5, 0.75, 0.75, 1]
    assert r["start"] == [0, 0.25, 0.25, 0.5, 0.5, 0.75, 1, 1, 1]
    assert r["sStart"] == 0 and r["sEnd"] == 1 and r["sMax"] > 1.1
    assert r["cMax"] <= 1 + 1e-9 and r["cMono"]


@pytest.mark.chrome_only
def test_hash_matches_python():
    from code2video.kinds.motion import hash01
    pairs = [(0, 0), (0, 1), (7, 3), (123456, 99), (2 ** 31 - 1, 5)]

    async def go():
        async with Session(comp_of()) as s:
            return await s.page.evaluate(f"{json.dumps(pairs)}.map(([a, b]) => c2v.util.hash01(a, b))")
    assert asyncio.run(go()) == [hash01(a, b) for a, b in pairs]


def test_render_determinism_all_kinds():
    txt = layer("text", {"text": "Wiggle 文字 ok", "size": 0.12}, chain=[
        entry("textAnimator", {"preset": "scramble", "stagger": 0.05, "seed": 3}),
        entry("textAnimator", {"split": "word", "preset": "wave", "mode": "loop", "duration": 0.3}),
        entry("transform", {"x": OSC[5], "y": 0.3})])
    grp = layer("group", {}, children=[dot([entry("transform", {"x": OSC[4], "y": SPRING, "depth": 1})]),
                                       dot([entry("motionPath", {"points": [[0.1, 0.9], [0.5, 0.5], [0.9, 0.9]],
                                                                 "auto_orient": True})], "#ff0000")],
                chain=[entry("camera", {"preset": "pushIn", "shake": 0.02, "shake_rotation": 3, "parallax": True}),
                       entry("timeRemap", {"curve": SOURCES[8]})])
    rep = check_determinism(comp_of(txt, grp, duration=3), samples=[0, 13, 29, 44, 61, 77, 89])
    assert rep["mismatches"] == [], rep


def test_text_animator_keeps_layout():
    text = "The quick brown fox jumps over the lazy dog, 你好世界 👍🏽"
    base = {"text": text, "size": 0.07, "max_width": 0.6}
    plain = render_frames(comp_of(layer("text", base)), [1.9]).images[0]
    for split in ("char", "word", "line"):
        done = render_frames(comp_of(layer("text", base, chain=[entry("textAnimator", {
            "split": split, "preset": "rise", "stagger": 0.02, "duration": 0.3})])), [1.9]).images[0]
        a, b = plain[..., :3].max(-1) > 100, done[..., :3].max(-1) > 100
        rows_a, rows_b = a.any(1), b.any(1)
        assert (rows_a != rows_b).sum() <= 2, (split, "line positions moved")
        cols_a, cols_b = np.nonzero(a.any(0))[0], np.nonzero(b.any(0))[0]
        assert abs(cols_a.min() - cols_b.min()) <= 3 and abs(cols_a.max() - cols_b.max()) <= 3, split


def test_text_animator_lines_follow_chromium():
    text = "alpha beta gamma delta epsilon zeta eta theta"
    lyr = layer("text", {"text": text, "size": 0.08, "max_width": 0.5}, chain=[entry("textAnimator", {
        "split": "line", "preset": "fade", "stagger": 1.0, "duration": 0.01, "easing": "linear"})])
    plain = render_frames(comp_of(layer("text", {"text": text, "size": 0.08, "max_width": 0.5}), duration=5), [0]).images[0]
    rows = np.nonzero((plain[..., :3].max(-1) > 100).any(1))[0]
    bands = np.split(rows, np.nonzero(np.diff(rows) > 1)[0] + 1)
    n = len(bands)
    assert n >= 3
    imgs = render_frames(comp_of(lyr, duration=5), [0.5 + i for i in range(n)]).images
    for i, img in enumerate(imgs):
        on = [(img[b[0]:b[-1] + 1, :, :3].max(-1) > 100).any() for b in bands]
        assert on == [j <= i for j in range(n)], (i, on)


@pytest.mark.chrome_only
def test_text_animator_units_grapheme_safe():
    text = "你好👍🏽e\u0301 ok!\n第二行"

    async def go():
        lyr = layer("text", {"text": text, "size": 0.1}, chain=[entry("textAnimator", {"split": "char"}),
                                                                 entry("textAnimator", {"split": "word"})])
        async with Session(comp_of(lyr)) as s:
            await s.frame(30)
            return await s.page.evaluate("""(() => { const e = document.querySelector('[data-kind=text]')._ta;
              return {chars: e.chars.map(u => u.el.textContent), words: e.words.map(u => u.el.textContent),
                      lines: e.lines.length}; })()""")
    r = asyncio.run(go())
    assert r["chars"] == ["你", "好", "👍🏽", "e\u0301", "o", "k", "!", "第", "二", "行"]
    assert r["lines"] == 2 and "ok!" in r["words"] and "".join(r["words"][-2:]).endswith("行")


def test_text_animator_properties_keyframes():
    props = {"dy": keyframes((0, 2), (0.5, 0)), "opacity": [0, 1], "rotation": 0}
    lyr = layer("text", {"text": "ABCD", "size": 0.15}, chain=[entry("textAnimator", {
        "preset": "none", "stagger": 0.5, "duration": 0.5, "easing": "linear", "properties": props})])
    early, late = render_frames(comp_of(lyr), [0.25, 1.9]).images
    lit = lambda img: (img[..., :3].max(-1) > 60)  # noqa: E731
    a, b = lit(early), lit(late)
    cols = np.nonzero(b.any(0))[0]
    first = slice(cols.min(), cols.min() + (cols.max() - cols.min()) // 4)
    assert np.nonzero(a[:, first].any(1))[0].mean() > np.nonzero(b[:, first].any(1))[0].mean() + 10
    assert a[:, cols.min() + (cols.max() - cols.min()) // 2:].sum() == 0


def test_typewriter_matches_enter_preset():
    text, d = "ABCDEFGH", 1.6
    base = {"text": text, "size": 0.12, "font": "monospace"}
    enter = comp_of(layer("text", base, chain=[entry("enter", {"preset": "typewriter", "duration": d})]))
    step = d / len(text)
    ta = comp_of(layer("text", base, chain=[entry("textAnimator", {"preset": "typewriter", "stagger": step,
                                                                   "delay": step})]))
    times = [0.1, 0.3, 0.5, 0.7, 1.1, 1.3, 1.7]
    a, b = render_frames(enter, times).images, render_frames(ta, times).images
    right = lambda img: (np.nonzero((img[..., :3].max(-1) > 100).any(0))[0].max(initial=-1))  # noqa: E731
    assert [right(x) for x in a] == pytest.approx([right(y) for y in b], abs=2)
    assert len({right(x) for x in a}) == len(times)
    both = comp_of(layer("text", base, chain=[entry("enter", {"preset": "typewriter", "duration": d}),
                                              entry("textAnimator", {"preset": "fade", "duration": 0.01})]))
    c = render_frames(both, times).images
    assert [right(x) for x in a] == pytest.approx([right(y) for y in c], abs=2)


def test_time_remap_video(resolver):
    make_video(resolver.roots["input"] / "v.mp4", seconds=3.0)
    vid = lambda chain, **kw: layer("video", {"src": "input:v.mp4", "fit": "fill"}, chain=chain, **kw)  # noqa: E731
    cases = {
        "speed2": (vid([entry("timeRemap", {"speed": 2})], duration=1.5), lambda i: 2 * i),
        "reverse": (vid([entry("timeRemap", {"reverse": True})], duration=3), lambda i: 89 - i),
        "hold": (vid([entry("timeRemap", {"curve": keyframes((0, 1.0))})], duration=3), lambda i: 30),
        "curve": (vid([entry("timeRemap", {"curve": keyframes((0, 0), (1, 0.5), (2, 2.5))})], duration=3),
                  lambda i: min(round(15 * i / 30) if i <= 30 else round(15 + 60 * (i - 30) / 30), 89) if i <= 60 else 75),
        "inGroup": (layer("group", {}, children=[vid([])], duration=1.5,
                          chain=[entry("timeRemap", {"speed": 2})]), lambda i: 2 * i),
    }
    frames = [0, 1, 7, 15, 29, 30, 44]
    for name, (lyr, want) in cases.items():
        comp = composition([lyr], width=640, height=360, fps=30, duration=1.5 if name in ("speed2", "inGroup") else 3)
        n = round(comp["canvas"]["duration"] * 30)
        fr = [f for f in frames if f < n] + ([n - 1] if name != "curve" else [45, 60, 89])
        imgs = render_frames(comp, [f / 30 for f in fr], resolver=resolver).images
        got = [read_code(i) for i in imgs]
        exp = [want(f) for f in fr]
        if name == "curve":
            assert all(abs(g - e) <= 1 for g, e in zip(got, exp)), (name, got, exp)
        else:
            assert got == exp, (name, got, exp)


def test_time_remap_precomp():
    inner = composition([layer("background", {"fill": "#000000"}),
                         dot([entry("transform", {"x": keyframes((0, 0.1), (2, 0.9)), "y": 0.5})])],
                        width=W, height=H, duration=2)
    pc = layer("precomp", {"composition": inner}, chain=[entry("timeRemap", {"reverse": True})])
    imgs = render_frames(comp_of(pc), [0, 1, 1.9]).images
    xs = [centroid(i)[0] / W for i in imgs]
    assert xs[0] > 0.85 and abs(xs[1] - 0.5) < 0.03 and xs[2] < 0.15, xs


def test_motion_path_arc_length_and_orient():
    path = "M 0.1 0.8 C 0.3 0.0, 0.7 0.0, 0.9 0.8"
    pts, angles = [], []
    for q in (0.0, 0.25, 0.5, 0.75, 1.0):
        bar = layer("shape", {"width": 0.15, "height": 0.02, "fill": "#ffffff"},
                    chain=[entry("motionPath", {"path": path, "progress": q, "auto_orient": True})])
        img = render_frames(comp_of(bar, w=640, h=360, duration=1), [0]).images[0]
        ys, xs = np.nonzero(img[..., 0] > 128)
        pts.append((xs.mean(), ys.mean()))
        w, v = np.linalg.eigh(np.cov(np.stack([xs - xs.mean(), ys - ys.mean()])))
        angles.append(np.degrees(np.arctan2(v[1, 1], v[0, 1])) % 180)
    assert abs(pts[0][0] - 64) < 2 and abs(pts[0][1] - 288) < 2 and abs(pts[4][0] - 576) < 2
    gaps = [np.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(4)]
    assert max(gaps) / min(gaps) < 1.15, gaps
    assert abs(angles[0] - (180 - 66.04)) < 3 and (angles[2] < 2 or angles[2] > 178) and abs(angles[4] - 66.04) < 3


def test_camera_pan_zoom_parallax():
    kids = [dot([entry("transform", {"x": 0.3, "y": 0.5, "depth": 0})], "#ff0000"),
            dot([entry("transform", {"x": 0.7, "y": 0.5, "depth": 1})], "#00ff00")]
    still = render_frames(comp_of(layer("group", {}, children=kids)), [0]).images[0]
    cam = layer("group", {}, children=kids, chain=[entry("camera", {"x": 0.6, "zoom": 2, "parallax": True})])
    img = render_frames(comp_of(cam), [0]).images[0]
    red = lambda im: centroid(np.where((im[..., 0] > 128)[..., None] & (im[..., 1] < 100)[..., None], im, 0))  # noqa: E731
    green = lambda im: centroid(np.where((im[..., 1] > 128)[..., None] & (im[..., 0] < 100)[..., None], im, 0))  # noqa: E731
    g0, r1, g1 = green(still), red(img), green(img)
    assert r1[2] == 0 or r1[0] < 5
    assert abs(g1[0] / W - 0.725) < 0.01 and g1[2] > g0[2] * 1.8, (g0, g1)
    flat = layer("group", {}, children=kids, chain=[entry("camera", {"rotation": 90})])
    rot = render_frames(comp_of(flat, w=360, h=360), [0]).images[0]
    assert abs(red(rot)[1] - (180 + 0.2 * 360)) < 3 and abs(red(rot)[0] - 180) < 3


def remapped_dot(remap, span, duration, times):
    dot = layer("shape", {"shape": "ellipse", "width": 0.2, "height": 0.35, "fill": "#ffffff"}, duration=duration, chain=[
        entry("transform", {"x": keyframes((0, 0.2), (2, 0.8))}), entry("exit", {"preset": "fade", "duration": 0.6, "easing": "linear"})])
    group = layer("group", {}, children=[dot], duration=span, chain=[entry("timeRemap", remap)])
    return render_frames(composition([group], width=320, height=180, duration=span), times).images


HOLD, LOOP = keyframes((0, 0), (1, 1), (2, 1)), keyframes((0, 0), (0.999, 1), (1, 0), (2, 1))


@pytest.mark.parametrize("remap,span,end", [({}, 2, 2), ({"speed": 2}, 1, 2), ({"speed": 0.5}, 2, 1), ({"reverse": True}, 2, 2),
                                            ({"posterize": 3}, 1.9, 1.9), ({"curve": keyframes((0, 0), (1, 2))}, 1, 2),
                                            ({"curve": HOLD}, 2, 2), ({"curve": LOOP}, 2, 2)])
def test_a_child_without_an_end_under_a_time_remap_lasts_as_long_as_its_parent_was_made_for(remap, span, end):
    times = [0, span / 2, span - 1 / 30]
    a, b = remapped_dot(remap, span, None, times), remapped_dot(remap, span, end, times)
    assert max(int(np.abs(x.astype(int) - y).max()) for x, y in zip(a, b)) <= 1 and max(x[..., :3].max() for x in a) == 255


@pytest.mark.parametrize("remap,span", [({"curve": HOLD}, 2), ({"curve": LOOP}, 2), ({"curve": keyframes((0, 1.5))}, 1),
                                        ({"speed": 0, "offset": 1.5}, 1)])
def test_a_held_or_looped_child_without_an_end_stays_fully_visible(remap, span):
    assert [int(x[..., :3].max()) for x in remapped_dot(remap, span, None, [0, span / 2, span - 1 / 30])] == [255, 255, 255]
