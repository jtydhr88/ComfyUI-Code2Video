import threading

import numpy as np
import pytest

from code2video.render import check_determinism, render_frames, render_range
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer
from tests.shapes_text_fixtures import H, W, box, comp_of, errors, ink, ref, shots, tr

BOTH_BACKENDS = True


@pytest.mark.neutral
def test_validation_errors():
    s = lambda **p: layer("shape", p)  # noqa: E731
    assert any("dash must be a list" in e for e in errors(comp_of(s(dash=0.1))))
    assert any("below the minimum 0" in e for e in errors(comp_of(s(dash=[0.1, -1]))))
    assert any("not SVG path data" in e for e in errors(comp_of(s(shape="path", path="M0 0 X1 1"))))
    assert any("must start with M" in e for e in errors(comp_of(s(shape="path", path="L0 0 1 1"))))
    assert any("needs a text" in e for e in errors(comp_of(s(shape="text"))))
    assert any("not a bundled font" in e for e in errors(comp_of(s(shape="text", text="a", font="No Such Font"))))
    assert any("gradient type must be" in e for e in errors(comp_of(s(fill={"type": "spiral", "stops": [[0, "red"], [1, "blue"]]}))))
    assert errors(comp_of(s(fill={"type": "conic", "angle": 30, "stops": [[0, "red"], [1, "blue"]]}))) == []
    t = lambda **p: layer("text", {"text": "x", **p})  # noqa: E731
    assert any("4 characters" in e for e in errors(comp_of(t(variation={"weight": 700}))))
    assert any("4-character tag" in e for e in errors(comp_of(t(font_features="tnum, ss1"))))
    assert errors(comp_of(t(variation={"wght": keyframes((0, 300), (1, 800))}, font_features="tnum, liga 0",
                            color={"type": "linear", "stops": [[0, "red"], [1, "blue"]]}))) == []
    assert any("auto_fit is off" in w.text() for w in validate(comp_of(t(auto_fit="shrink", fit_width=0.3, max_width=0.2))).warnings)
    g = layer("group", {"layout": "grid", "area": [0, 0, 1]}, children=[t()])
    assert any("area is [left, top, width, height]" in e for e in errors(comp_of(g)))
    rep = layer("shape", {}, chain=[entry("repeater", {"vary": [{"property": "params.nope", "from": 0, "to": 1}]})])
    assert any("no param 'nope'" in e for e in errors(comp_of(rep)))
    assert any("unknown field 'step'" in e for e in errors(comp_of(layer("shape", {}, chain=[entry(
        "repeater", {"vary": [{"property": "x", "from": 0, "to": 1, "step": 2}]})]))))
    assert any("adjustment layer" in e for e in errors(comp_of(layer("adjustment", {}, chain=[entry("echo", {})]))))
    late = lambda p: errors(comp_of(layer("shape", {}, chain=[entry("echo", {}, id="e"), entry(  # noqa: E731
        "animate", {"property": f"@e.{p}", "value": keyframes((0, 0), (1, 1))})])))
    assert late("intensity") == [] and any("'time' cannot be animated" in e for e in late("time"))


@pytest.mark.neutral
def test_ref_validation():
    a = layer("text", {"text": "a"}, id="a", chain=[tr(x=ref("b", "right"))])
    b = layer("text", {"text": "b"}, id="b", chain=[tr(x=ref("a", "right"))])
    assert any("cycle" in e for e in errors(comp_of(a, b)))
    assert any("unknown layer id 'zz'" in e for e in errors(comp_of(layer("shape", {"width": ref("zz", "width")}))))
    grp = layer("group", {}, id="g", chain=[tr(x=ref("kid", "x"))], children=[layer("text", {"text": "k"}, id="kid")])
    assert any("inside it" in e for e in errors(comp_of(grp)))
    dup = [layer("text", {"text": "a"}, id="d"), layer("text", {"text": "b"}, id="d"),
           layer("shape", {"width": ref("d", "width")})]
    assert any("used by 2 layers" in e for e in errors(comp_of(*dup)))
    ok = [layer("text", {"text": "a"}, id="t"), layer("shape", {"width": ref("t", "width"), "height": 0.01},
                                                       chain=[tr(x=ref("t", "centerX"))])]
    assert errors(comp_of(*ok)) == []


def outline(**p):
    return layer("shape", {"shape": "rect", "width": 0.5, "height": 0.6, "radius": 0.05, "fill": "", "stroke_width": 0.02,
                           "stroke_color": "#ffffff", **p})


def test_trim_paths_exact():
    imgs = [shots(comp_of(x), [0])[0] for x in (outline(), outline(trim_end=0), outline(trim_offset=1.0),
                                                 outline(trim_end=0.5), outline(trim_start=0.5, trim_end=1.0),
                                                 outline(trim_end=0.5, trim_offset=0.5))]
    full, none, wrap, first, second, shifted = imgs
    assert ink(none).sum() == 0
    assert np.abs(full - wrap).max() == 0, "an offset of a whole turn changes nothing"
    a, b = ink(first), ink(second)
    assert abs(int(a.sum()) - int(b.sum())) < 0.03 * ink(full).sum(), "the halves have the same length"
    assert (a & b).sum() < 0.02 * a.sum() + 40, "the halves meet only at the ends"
    assert np.abs(shifted - second).max() <= 1 and (ink(shifted) ^ b).sum() < 40, "offset 0.5 moves the first half"
    assert a[: H // 3, int(W * 0.6):].any() and not a[H // 2:, : int(W * 0.4)].any()
    assert b[H // 2:, : int(W * 0.4)].any() and not b[: H // 3, int(W * 0.6):].any()


def test_trim_multiple_subpaths_and_dashes():
    two = "M0 0.2 L1 0.2 M0 0.8 L1 0.8"
    sh = lambda **p: layer("shape", {"shape": "path", "path": two, "width": 0.8, "height": 0.8, "fill": "",  # noqa: E731
                                      "stroke_width": 0.02, "stroke_color": "#ffffff", "trim_end": 0.5, **p})
    seq, sim = [ink(shots(comp_of(sh(trim_mode=m)), [0])[0]) for m in ("sequential", "simultaneous")]
    top, bottom = slice(0, H // 2), slice(H // 2, H)
    assert seq[top].sum() > 0 and seq[bottom].sum() == 0, "sequential: the first line, then the second"
    assert sim[top].sum() > 0 and abs(int(sim[top].sum()) - int(sim[bottom].sum())) < 10
    assert abs(int(sim.sum()) - int(seq.sum())) < 20
    solid, dashed, moved = [ink(shots(comp_of(sh(trim_end=1.0, **k)), [0])[0]) for k in
                            ({}, {"dash": [0.04, 0.04]}, {"dash": [0.04, 0.04], "dash_offset": 0.04})]
    assert 0.4 < dashed.sum() / solid.sum() < 0.6
    assert (dashed & moved).sum() < 0.1 * dashed.sum(), "dash_offset of one dash swaps dashes and gaps"


def test_head_anchor_follows_drawn_end():
    line = layer("shape", {"shape": "path", "path": "M0 1 C0.2 -0.5, 0.8 1.5, 1 0", "width": 0.7, "height": 0.6, "fill": "",
                           "stroke_width": 0.008, "stroke_color": "#ffffff", "trim_end": keyframes((0, 0.02), (1.5, 1, "easeOutCubic"))},
                 id="line")
    dot = layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.0533, "fill": "#ff0000"},
                chain=[tr(x=ref("line", "x", anchor="head"), y=ref("line", "y", anchor="head"))])
    probe = layer("shape", {"shape": "path", "path": "M0 1 C0.2 -0.5, 0.8 1.5, 1 0", "width": 0.7, "height": 0.6, "fill": "",
                            "stroke_width": 0.008, "stroke_color": "#00ff00", "trim_end": keyframes((0, 0.02), (1.5, 1, "easeOutCubic"))})
    times = [0.1, 0.4, 0.8, 1.2, 1.6]
    with_dot = shots(comp_of(line, dot), times)
    plain = shots(comp_of(probe), times)
    for a, b in zip(with_dot, plain):
        red = (a[..., 0] > 200) & (a[..., 1] < 80)
        cy, cx = np.argwhere(red).mean(0)
        g = np.argwhere(b[..., 1] > 120)
        d = np.hypot(g[:, 0] - cy, g[:, 1] - cx).min()
        assert d < 3, (cx, cy, d)


def test_draw_preset_matches_trim():
    a = shots(comp_of(outline(), duration=2), [0.3])[0]
    drawn = shots(comp_of(layer("shape", outline()["params"], chain=[entry("enter", {"preset": "draw", "duration": 1, "easing": "linear"})])), [0.5])[0]
    half = shots(comp_of(outline(trim_end=0.5)), [0])[0]
    assert ink(a).sum() > ink(drawn).sum()
    assert (ink(drawn) ^ ink(half)).sum() < 60, "draw at half way = trim_end 0.5"


SQUARE = "M0.1 0.1 L0.9 0.1 L0.9 0.9 L0.1 0.9 Z"
TRI = "M0.5 0 L1 1 L0 1 Z"


def test_morph_ends_and_middle():
    m = layer("shape", {"shape": "path", "path": keyframes((0, SQUARE, "linear"), (1, TRI)), "width": 0.5, "height": 0.8,
                        "fill": "#ffffff"})
    a, mid, b = shots(comp_of(m), [0, 0.5, 1.5])
    sa = shots(comp_of(layer("shape", {"shape": "path", "path": SQUARE, "width": 0.5, "height": 0.8, "fill": "#ffffff"})), [0])[0]
    sb = shots(comp_of(layer("shape", {"shape": "path", "path": TRI, "width": 0.5, "height": 0.8, "fill": "#ffffff"})), [0])[0]
    assert np.abs(a - sa).max() <= 2 and np.abs(b - sb).max() <= 2
    areas = [ink(x).sum() for x in (a, mid, b)]
    assert areas[0] > areas[1] > areas[2] or areas[0] < areas[1] < areas[2] or abs(areas[1] - (areas[0] + areas[2]) / 2) < 0.2 * areas[0]
    steps = [ink(x).sum() for x in shots(comp_of(m), [i / 15 for i in range(16)])]
    assert max(abs(x - y) for x, y in zip(steps, steps[1:])) < 0.15 * steps[0], "no frame jumps to another shape"


def test_gradients_on_text_and_stroke():
    grad = {"type": "linear", "angle": 90, "stops": [[0, "#ff0000"], [1, "#0000ff"]]}
    txt = lambda chain=(): layer("text", {"text": "MMMMMM", "size": 0.25, "weight": 900, "font": "Inter", "color": grad}, chain=list(chain))  # noqa: E731
    still, anim = shots(comp_of(txt()), [0])[0], shots(comp_of(txt([entry("textAnimator", {"preset": "rise", "duration": 0.3, "stagger": 0.05})])), [1.5])[0]
    m = ink(still, 60)
    xs = np.nonzero(m.any(0))[0]
    left, right = still[:, xs[0]:xs[0] + 10][m[:, xs[0]:xs[0] + 10]], still[:, xs[-1] - 10:xs[-1]][m[:, xs[-1] - 10:xs[-1]]]
    assert left[:, 0].mean() > 150 > left[:, 2].mean() and right[:, 2].mean() > 150 > right[:, 0].mean()
    assert np.abs(anim - still).mean() < 1.0, "per-character gradient lands where the whole-text gradient is"
    conic = layer("shape", {"shape": "ellipse", "width": 0.5, "height": 0.89, "fill": "",
                            "stroke_width": 0.05, "stroke_color": {"type": "conic", "stops": [[0, "#ff0000"], [0.5, "#00ff00"], [1, "#ff0000"]]}})
    c = shots(comp_of(conic), [0])[0]
    top, bottom = c[: H // 4], c[3 * H // 4:]
    assert top[..., 0].max() > 200 and bottom[..., 1].max() > 200 and bottom[..., 0][ink(bottom)].mean() < 120


def test_gradient_text_shadow_is_as_soft_as_the_solid_one():
    def sigma(color):
        t = layer("text", {"text": "\u2588\u2588\u2588", "size": 0.5, "color": color, "shadow_color": "#000000",
                           "shadow_y": 0.12, "shadow_blur": 0.03})
        c = composition([layer("background", {"fill": "#ffffff"}), t], width=640, height=360, fps=30, duration=0.2)
        col = shots(c, [0])[0][:, 320, 0].astype(float)
        d = np.clip(np.diff(col[np.argmin(col):]), 0, None)
        x = np.arange(len(d))
        m = (d * x).sum() / d.sum()
        return np.sqrt((d * (x - m) ** 2).sum() / d.sum())
    white = {"type": "linear", "angle": 0, "stops": [[0, "#ffffff"], [1, "#ffffff"]]}
    solid, grad = sigma("#ffffff"), sigma(white)
    assert solid == pytest.approx(5.4, abs=0.6) and grad == pytest.approx(solid, abs=0.4), (solid, grad)


def test_text_outline_matches_text():
    kw = {"text": "Rag", "font": "Inter", "weight": 700}
    filled = layer("shape", {"shape": "text", "font_size": 0.3, "fill": "#ffffff", **kw})
    text = layer("text", {"size": 0.3, "color": "#ffffff", "line_height": 1.2, **kw})
    a, b = ink(shots(comp_of(filled), [0])[0], 128), ink(shots(comp_of(text), [0])[0], 128)
    assert max(abs(x - y) for x, y in zip(box(a), box(b))) <= 1, (box(a), box(b))
    assert (a ^ b).sum() < 0.16 * b.sum(), ((a ^ b).sum(), b.sum())
    half = layer("shape", {"shape": "text", "font_size": 0.3, "fill": "", "stroke_width": 0.006, "stroke_color": "#ffffff",
                           "trim_end": 0.34, **kw})
    h = ink(shots(comp_of(half), [0])[0])
    xs = np.nonzero(h.any(0))[0]
    bx = box(b)
    assert xs.max() < bx[0] + (bx[2] - bx[0]) * 0.45, "sequential trim writes letter after letter"


@pytest.mark.neutral
def test_text_outlines_from_many_threads():
    from code2video.kinds import shapes_text as st
    failed = []
    for _ in range(10):
        st._font.cache_clear()
        for f in ("inter-latin-wght-normal.woff2", "inter-latin-ext-wght-normal.woff2"):
            st._font(f)
        start = threading.Barrier(8)

        def outline(i):
            start.wait()
            try:
                st.glyph_outlines(["Hello World 123"], "Inter", 300 + 50 * i)
            except Exception as e:
                failed.append(repr(e))

        ts = [threading.Thread(target=outline, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    assert not failed, failed[:3]


def test_sketch_strokes_and_hatch():
    def rect(**p):
        return layer("shape", {"shape": "rect", "width": 0.5, "height": 0.6, "fill": "#000000", "stroke_width": 0.01,
                               "stroke_color": "#000000", "hatch_width": 0.008, "hatch_gap": 0.04, **p},
                     chain=[tr(x=0.5, y=0.5)])

    def comp(*ls):
        return comp_of(*ls, bg="#ffffff")

    dark = lambda img: img.min(-1) < 160  # noqa: E731
    inner = (slice(H // 2 - 40, H // 2 + 40), slice(W // 2 - 60, W // 2 + 60))
    solid = shots(comp(rect()), [0])[0]
    assert dark(solid)[inner].mean() > 0.99
    a, b = shots(comp(rect(stroke_style="pencil", fill_style="hatch", seed=3)), [0.2, 1.4])
    c = shots(comp(rect(stroke_style="pencil", fill_style="hatch", seed=4)), [0])[0]
    assert np.array_equal(a, b), "the same seed draws the same lines on every frame"
    assert np.abs(a - c).max() > 100, "another seed draws other lines"
    h = dark(a)[inner].mean()
    x = dark(shots(comp(rect(fill_style="crosshatch")), [0])[0])[inner].mean()
    assert 0.05 < h < 0.6 and x > 1.4 * h, (h, x)
    assert not dark(a)[:, : W // 4 - 6].any() and not dark(a)[:, 3 * W // 4 + 6:].any(), "hatch stays inside the shape"
    half = dark(shots(comp(rect(stroke_style="chalk", fill_style="hatch", trim_end=0.5)), [0])[0])[inner].mean()
    assert 0 < half < 0.8 * dark(shots(comp(rect(stroke_style="chalk", fill_style="hatch")), [0])[0])[inner].mean()
    edge = (slice(H // 2 - 40, H // 2 + 40), slice(W // 4 - 6, W // 4 + 6))
    for style in ("pencil", "crayon", "chalk"):
        o = shots(comp(rect(fill="", stroke_style=style)), [0])[0]
        assert 0.05 < dark(o)[edge].mean() < 0.9, style
    b0, b1, b2 = shots(comp(rect(fill="", stroke_style="pencil", boil=4)), [0.05, 0.2, 0.3])
    assert np.array_equal(b0, b1) and not np.array_equal(b1, b2), "boil 4 redraws every quarter second"


def test_text_on_path_follows_path():
    path = "M0.1 0.8 L0.9 0.2"
    t = layer("text", {"text": "IIIIIIIIII", "size": 0.08, "font": "Inter", "weight": 900, "color": "#ffffff", "align": "left",
                       "path": path, "path_offset": keyframes((0, 0), (1, 0.4)), "path_shift": -0.35})
    a, b = shots(comp_of(t), [0, 1])
    for img in (a, b):
        ys, xs = np.nonzero(ink(img))
        on = 0.8 * H - (xs / W - 0.1) / 0.8 * 0.6 * H
        assert np.abs(ys - on).mean() < 6
    assert np.nonzero(ink(b))[1].mean() > np.nonzero(ink(a))[1].mean() + 0.2 * W


def test_caret_and_typewriter():
    t = layer("text", {"text": "abcdef", "size": 0.15, "font": "JetBrains Mono", "color": "#ffffff", "caret": "bar",
                       "caret_color": "#ff0000", "caret_blink": 0.5},
              chain=[entry("enter", {"preset": "typewriter", "duration": 0.6, "easing": "linear"})])
    imgs = shots(comp_of(t), [0.3, 1.0, 1.25, 1.5])
    red = [(x[..., 0] > 120) & (x[..., 1] < 60) for x in imgs]
    white = ink(imgs[0], 150) & ~red[0]
    assert red[0].any() and abs(box(red[0])[0] - box(white)[2]) < 6, "caret right after the last typed letter"
    assert red[1].any() and not red[2].any() and red[3].any(), "blinks with a 0.5 s period once typed"


def test_variation_features_autofit_3d():
    v = lambda w: layer("text", {"text": "Weight", "size": 0.2, "font": "Inter", "color": "#ffffff", "variation": {"wght": w}})  # noqa: E731
    thin, bold = [ink(shots(comp_of(v(w)), [0])[0]).sum() for w in (100, 900)]
    assert bold > 2.5 * thin
    n = lambda s, f="": layer("text", {"text": s, "size": 0.2, "font": "Inter", "color": "#ffffff", "font_features": f})  # noqa: E731
    wid = lambda lyr: (lambda b: b[2] - b[0])(box(ink(shots(comp_of(lyr), [0])[0])))  # noqa: E731
    assert wid(n("1111")) < wid(n("0000")) - 5 and abs(wid(n("1111", "tnum")) - wid(n("0000", "tnum"))) <= 3
    fit = layer("text", {"text": "fits", "size": 0.1, "font": "Inter", "color": "#ffffff", "auto_fit": "scale", "fit_width": 0.6})
    assert abs(wid(fit) - 0.6 * W) < 0.04 * W
    flip = lambda a: layer("text", {"text": "H", "size": 0.3, "font": "Inter", "weight": 900, "color": "#ffffff"},  # noqa: E731
                           chain=[entry("textAnimator", {"preset": "none", "properties": {"rotation_y": a}, "space": "layer"})])
    assert wid(flip(70)) < 0.6 * wid(flip(0))


def test_layout_row_and_grid():
    sizes = [0.05, 0.12, 0.08]
    kids = [layer("shape", {"width": s, "height": 0.1, "fill": "#ffffff"}) for s in sizes]
    row = layer("group", {"layout": "row", "gap": 0.05, "justify": "center", "area": [0, 0.4, 1, 0.2]}, children=kids)
    img = ink(shots(comp_of(row), [0])[0])
    cols = np.nonzero(img.any(0))[0]
    runs = np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1)
    assert [round(len(r) / W, 2) for r in runs] == pytest.approx(sizes, abs=0.01)
    gaps = [b[0] - a[-1] - 1 for a, b in zip(runs, runs[1:])]
    assert max(gaps) - min(gaps) <= 1 and abs(gaps[0] - 0.05 * H) <= 1.5
    assert abs((runs[0][0] + runs[-1][-1]) / 2 - W / 2) <= 1.5
    cells = [layer("shape", {"fill": c}) for c in ("#ff0000", "#00ff00", "#0000ff")]
    grid = layer("group", {"layout": "grid", "columns": 3, "gap": 0, "fill": True}, children=cells)
    g = shots(comp_of(grid), [0])[0]
    assert g[H // 2, W // 6, 0] > 200 and g[H // 2, W // 2, 1] > 200 and g[H // 2, 5 * W // 6, 2] > 200


def test_refs_rule_follows_text():
    t = layer("text", {"text": keyframes((0, "Hi"), (1, "Hello world", "hold")), "size": 0.12, "font": "Inter",
                       "color": "#ffffff"}, id="t", chain=[tr(x=0.4)])
    rule = layer("shape", {"width": ref("t", "width"), "height": 0.02, "fill": "#ff0000"},
                 chain=[tr(x=ref("t", "centerX"), y=ref("t", "bottom", offset=0.03))])
    for img in shots(comp_of(rule, t), [0.5, 1.5]):
        r = box((img[..., 0] > 200) & (img[..., 1] < 80))
        w = box((img > 200).all(-1))
        assert abs(r[0] - w[0]) <= 3 and abs(r[2] - w[2]) <= 3 and r[1] > w[3], (r, w)


def test_seamless_scroll_repeats_exactly():
    loop = {"v": 1, "kind": "math", "params": {"op": "loop", "a": keyframes((0, -0.2), (1, -0.52)), "period": 1.0}}
    col = layer("text", {"text": "\n".join(["TAKE", "ACTION!"] * 6), "size": 0.16, "line_height": 1.0, "font": "Inter",
                         "weight": 900, "color": "#ffffff"},
                chain=[tr(x=0.5, anchor=[0.5, 0.0]), entry("animate", {"property": "y", "value": loop})])
    a, b, c, d = shots(comp_of(col, duration=3), [0, 1, 2, 1.5])
    assert np.abs(a - b).max() == 0 and np.abs(a - c).max() == 0 and np.abs(a - d).max() > 0


def test_shader_blend_modes_mix_with_what_is_below():
    below, over = np.array([200, 120, 40]) / 255, np.array([90, 160, 230]) / 255
    want = {"linear-burn": below + over - 1, "vivid-light": [np.where(o <= 0.5, 1 - (1 - b) / (2 * o), b / (2 - 2 * o)) for b, o in zip(below, over)],
            "pin-light": np.where(over > 0.5, np.maximum(below, 2 * over - 1), np.minimum(below, 2 * over)),
            "linear-light": below + 2 * over - 1, "hard-mix": below + over >= 1, "subtract": below - over, "divide": below / over,
            "grain-extract": below - over + 0.5, "grain-merge": below + over - 0.5}
    for mode, v in want.items():
        box = {"shape": "rect", "width": 0.3, "height": 0.5, "fill": "rgb(90,160,230)"}
        comp = comp_of(layer("shape", box, chain=[tr(x=keyframes((0, 0.2), (1, 0.6)), blend=mode)], start=0.5),
                       layer("shape", {**box, "width": 0.05, "height": 0.05, "fill": "#ffffff"}, chain=[tr(x=0.4, y=0.3)]),
                       bg="rgb(200,120,40)")
        off, on = shots(comp, [0.2, 1.0])
        assert np.abs(off[H // 2, round(0.4 * W)] - [200, 120, 40]).max() <= 1, mode
        assert np.abs(on[H // 2, round(0.4 * W)] - 255 * np.clip(np.array(v, float), 0, 1)).max() <= 2, (mode, on[H // 2, round(0.4 * W)])
        assert on[round(0.3 * H), round(0.4 * W)].min() > 250 and np.abs(on[5, 5] - [200, 120, 40]).max() <= 1, mode
    assert errors(comp) == [] and not [i for i in validate(comp).warnings if "blend" in i.text()]


def test_none_paints_nothing():
    rect = {"shape": "rect", "width": 0.5, "height": 0.5, "stroke_width": 0.04, "stroke_color": "#ffcc00", "fill": "none"}
    comp = comp_of(layer("shape", rect, duration=1.0), layer("shape", {**rect, "fill": "#3366cc", "stroke_color": "None"}, start=1.0, duration=1.0),
                   layer("text", {"text": "MM", "size": 0.5, "weight": 900, "color": "none"}, start=2.0),
                   layer("spectrum", {"mode": "waveform", "waveform": [1.0] * 8, "wave_duration": 60.0, "width": 0.6, "dim_color": "none",
                                      "playhead_color": "", "fill": {"type": "linear", "stops": [[0, "none"], [1, "none"]]}}, start=2.0),
                   bg="#808080", duration=3)
    assert errors(comp) == []
    outline, fill, nothing = shots(comp, [0.5, 1.5, 2.5])
    assert np.abs(outline[H // 2, W // 2] - 128.0).max() <= 1 and np.abs(outline[H // 2, W // 4 + 3] - [255.0, 204, 0]).max() <= 2
    assert np.abs(fill[H // 2, W // 2] - [51.0, 102, 204]).max() <= 2 and np.abs(fill[H // 2, W // 4 + 40] - [51.0, 102, 204]).max() <= 2
    assert not ((fill[..., 0] > 200) & (fill[..., 2] < 60)).any()
    assert np.abs(nothing - 128.0).max() <= 1


def test_canvas_background_lies_over_black():
    def shape(x, fill, **t):
        return layer("shape", {"shape": "rect", "width": 0.2, "height": 0.5, "fill": fill}, chain=[tr(x=x, y=0.5, **t)])

    def at(img):
        return [img[H // 2, round(x * W)].astype(int).tolist() for x in (0.04, 0.2, 0.5, 0.8)]

    def near(got, want):
        return np.abs(np.array(got) - want).max() <= 2

    layers = [shape(0.2, "rgba(255,0,0,0.5)"), shape(0.5, "#3366cc", blend="multiply"), shape(0.8, "#3366cc", blend="subtract")]
    for bg in ("none", "transparent", "#00000080", "rgba(255,0,0,0.5)"):
        inner = composition(layers, width=W, height=H, duration=1.0, background=bg)
        outer = composition([layer("background", {"fill": "#808080"}), layer("precomp", {"composition": inner})], width=W, height=H, duration=1.0)
        flat = at(render_frames(inner, [0.5]).images[0][..., :3])
        if bg == "rgba(255,0,0,0.5)":
            assert near(flat[:2], [[128, 0, 0], [192, 0, 0]]), (bg, flat)
        else:
            assert near(flat[:2], [[0, 0, 0], [128, 0, 0]]), (bg, flat)
        if bg in ("none", "transparent"):
            assert near(flat[2:], [[51, 102, 204]] * 2), (bg, flat)
        clear = at(render_range(inner, [5], transparent=True).images[0])
        assert near(clear, [[0, 0, 0, 0], [255, 0, 0, 128], [51, 102, 204, 255], [51, 102, 204, 255]]), (bg, clear)
        nested = at(render_frames(outer, [0.5]).images[0][..., :3])
        assert near(nested[:2], [[128, 128, 128], [192, 64, 64]]), (bg, nested)


def test_animate_drives_repeater_and_echo_by_id():
    def drive(prop, *keys):
        return entry("animate", {"property": prop, "value": keyframes(*keys)})

    dot = {"shape": "rect", "width": 0.05, "height": 0.1, "fill": "#ffffff"}
    rep = layer("shape", dot, chain=[tr(x=0.2, y=0.2), entry("repeater", {"copies": 3, "x": 0.0}, id="a"),
                                     entry("repeater", {"copies": 2, "x": 0.0, "y": 0.3}, id="b"),
                                     drive("@a.x", (0, 0.1), (1, 0.3)), drive("@b.y", (0, 0.2), (1, 0.6))])
    trail = layer("shape", dot, chain=[tr(x=keyframes((0, 0.1), (1, 0.6)), y=0.5), entry("echo", {
        "count": 1, "time": -0.5, "intensity": 1.0, "decay": 1.0}, id="e"), drive("@e.intensity", (0, 1), (0.5, 0.5))])
    from scipy import ndimage
    f = shots(comp_of(rep), [0.0, 1.0])
    for img, x, y in ((f[0], 0.1, 0.2), (f[1], 0.3, 0.6)):
        spots, n = ndimage.label(ink(img))
        at = {(round(cx / W, 2), round(cy / H, 2)) for cy, cx in ndimage.center_of_mass(ink(img), spots, range(1, n + 1))}
        assert at == {(round(0.2 + i * x, 2), round(0.2 + j * y, 2)) for i in range(3) for j in range(2)}
    g = shots(comp_of(trail), [0.5, 1.0])
    row = [img[H // 2, round(x * W)].max() for img, x in ((g[0], 0.1), (g[1], 0.35))]
    assert abs(row[0] - 255) <= 2 and abs(row[1] - 128) <= 2, row


def test_repeater_echo_layout_refs_are_seek_exact():
    dot = layer("shape", {"shape": "ellipse", "width": 0.04, "height": 0.07, "fill": "#ffffff"},
                chain=[tr(x=keyframes((0, 0.1), (2, 0.5)), y=0.2), entry("echo", {"count": 4, "time": -0.1})])
    petals = layer("shape", {"shape": "ellipse", "width": 0.02, "height": 0.06, "fill": "#ff8800"},
                   chain=[tr(x=0.75, y=0.3), entry("repeater", {"copies": 6, "mode": "radial", "center": [0.75, 0.5], "delay": 0.1,
                                                                 "vary": [{"property": "params.fill", "from": "#ff8800", "to": "#0088ff"}]}),
                          entry("enter", {"preset": "scale", "duration": 0.3})], id="petals")
    words = layer("group", {"layout": "column", "area": [0.05, 0.5, 0.4, 0.45], "gap": 0.02},
                  children=[layer("text", {"text": w, "size": 0.07, "color": "#ffffff"}, chain=[entry("enter", {"preset": "slideUp", "delay": i * 0.3})])
                            for i, w in enumerate(("one", "two", "three"))])
    tag = layer("shape", {"width": 0.02, "height": 0.03, "fill": "#00ff00"}, chain=[tr(x=ref("petals", "right"), y=0.85)])
    comp = comp_of(dot, petals, words, tag)
    rep = check_determinism(comp, samples=[0, 7, 19, 33, 47, 58])
    assert not rep["mismatches"] and not rep["noise"], rep
    seq = shots(comp, [0.25, 0.5, 0.75, 1.0])
    alone = shots(comp, [0.75])[0]
    assert np.abs(seq[2] - alone).max() == 0
    from scipy import ndimage
    assert ndimage.label(ink(seq[3][:, int(0.55 * W):], 60))[1] >= 6, "six petals"
    trail = seq[3][: H // 2, : W // 2]
    assert ((trail.max(-1) > 20) & (trail.max(-1) < 200)).sum() > 100, "fainter echoes behind the dot"
