import json
import math
from pathlib import Path

import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import H, SCENES, W, anim, bg, comp, kf, media_dir, resolver_for, shape, text, tr
from tests.native.scenes_structure import SCENES as SCENES_STRUCTURE, e, group, ided, particles, ref

pytestmark = pytest.mark.native_only

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def session(c, media=None, check=True):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media) if media else None, check=check))


def frame(s, n):
    from code2video.render.native.thread import call
    return call(s.frame, n)


def states(s, n) -> dict:
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call
    out = {}

    def walk(items):
        for it in items:
            out[it.node.path] = it.st
            walk(it.children)
    walk(call(evaluate_frame, s, s.roots, float(n)))
    return out


def test_particles_match_chrome_runtime():
    from code2video.render.native.kinds import load_all
    load_all()
    from code2video.render.native.kinds.particles_sim import effective, simulate
    from code2video.render.native.values import kind_defaults
    from tests.native.test_integration_z import moved
    cases = json.loads((DATA / "particles_cases.json").read_text("utf-8"))
    js = {d["name"]: np.array(d["rows"], np.float64).reshape(-1, 11)
          for d in json.loads((DATA / "particles_js.json").read_text("utf-8"))}
    for c in cases:
        p = effective({**kind_defaults("layer", "particles"), **c["params"]}, c["params"])
        for cache in (None, {}):
            rows = simulate(p, c["W"], c["H"], c["t"], c["duration"], {}, None, cache)
            if p["turbulence"] > 0:
                rows = moved(rows, (p["turbulence"] * c["H"], 1 / max(p["turbulence_scale"] * c["H"], 1e-6),
                                    c["t"] * p["turbulence_speed"], int(p["seed"]) * 7919))
            assert rows.shape == js[c["name"]].shape, c["name"]
            assert np.abs(rows - js[c["name"]]).max() < 1e-9, c["name"]


def test_particle_hash_is_the_runtime_hash():
    from code2video.kinds.motion import hash01 as ref_hash
    from code2video.render.native.kinds.particles_sim import hash01, vnoise
    rng = np.random.default_rng(1)
    ids = np.concatenate([rng.integers(-2 ** 33, 2 ** 33, 500), [0, 1, -1, 2 ** 31 - 1, -2 ** 31, 10_000_000]])
    for seed in (0, 7919, -5, 987654321 * 7919 + 12, 2 ** 40 + 3):
        got = hash01(seed, ids)
        assert all(got[k] == ref_hash(seed, int(i)) for k, i in enumerate(ids)), seed
    x = rng.uniform(-50, 50, 3000)
    y = rng.uniform(-50, 50, 3000)
    dense, sparse = vnoise(3, x, y), vnoise(3, x * 1e4, y * 1e4)
    assert np.all((dense >= 0) & (dense <= 1)) and np.all((sparse >= 0) & (sparse <= 1))
    assert np.array_equal(vnoise(3, x[:5], y[:5]), dense[:5]), "the cell table gives the hashes of the cells"


def test_particle_cache_follows_any_seek_order():
    from code2video.render.native.kinds.particles_sim import simulate
    from code2video.render.native.values import kind_defaults
    p = {**kind_defaults("layer", "particles"), "rate": 300, "emitter": "box", "emitter_width": 0.8, "seed": 2}
    cache: dict = {}
    times = [1.9, 0.2, 1.0, 1.01, 0.5, 2.9, 0.0]
    for t in times:
        assert np.array_equal(simulate(p, 640, 360, t, 3, {}, None, cache), simulate(p, 640, 360, t, 3, {}, None))


def test_particles_order_hold_and_static_neighbour(media):
    c = comp([bg("#101418"), particles(preset="sparks", seed=3, x=0.6, y=0.9),
              particles(preset="snow", seed=1, rate=30),
              text("STILL", [tr(x=0.2, y=0.15)], font="Inter", size=0.08, weight=800, background="#333333",
                   padding=0.02)], duration=2.0)
    s = session(c)
    assert Hn.order_independent(lambda f: frame(s, f), [0, 7, 21, 33, 48, 59], lambda: (lambda f, s2=session(c):
                                                                                     frame(s2, f))) == []
    fr = [frame(s, f) for f in range(0, 60, 4)]
    assert Hn.static_region_changes(fr, (100, 45, 160, 65)) == 0, "a still layer above moving particles"
    d = [float(np.abs(a.astype(int) - b.astype(int)).mean()) for a, b in zip(fr, fr[1:])]
    assert min(d) > 0.05, "particles move on every frame"


def test_particles_blend_sprites_and_emitters(media):
    base = {"rate": 600, "lifetime": 1.0, "speed": 0.15, "spread": 360, "size": 0.03, "sprite": "glow",
            "softness": 0.5, "colors": ["#3a86ff"], "seed": 4}
    n = frame(session(comp([bg("#000000"), particles(**base)], duration=1.0)), 20)
    a = frame(session(comp([bg("#000000"), particles(**base, blend="add")], duration=1.0)), 20)
    assert n[..., 0].max() <= 60 < 120 < a[..., 0].max(), "add sums overlapping light"
    spr = dict(rate=10, speed=0.1, size=0.15, seed=2, colors=["#ffffff"])
    img = frame(session(comp([bg("#000000"), particles(sprite="image", sprite_image="input:c2v_test_image.png",
                                                       **spr)], duration=1.0), media), 20)
    sq = frame(session(comp([bg("#000000"), particles(sprite="square", **spr)], duration=1.0)), 20)
    on = sq.max(-1) > 250
    assert on.sum() > 2000 and len(np.unique(img[on], axis=0)) > 8, "image sprites carry the picture's colours"
    assert ((img.max(-1) > 0) & ~(sq.max(-1) > 0)).sum() < 0.02 * on.sum(), "in the same places as square sprites"
    wire = ided(shape([tr(y=0.3), anim("x", kf((0, 0.25, None), (2, 0.75, None)))], shape="line", width=0.3,
                      height=0.1, stroke_width=0.004, stroke_color="#333333"), "wire")
    s = session(comp([bg("#000000"), wire, particles(emitter="layer", emitter_layer="wire", rate=400,
                                                     lifetime=0.2, speed=0.0, size=0.01, colors=["#ffffff"])],
                     duration=2.0))
    for f, cx in ((6, 0.3), (54, 0.7)):
        ys, xs = np.nonzero(frame(s, f)[..., 0] > 128)
        assert abs(xs.mean() / 640 - cx) < 0.02 and abs(ys.mean() / 360 - 0.3) < 0.01, (f, xs.mean(), ys.mean())
        assert xs.max() - xs.min() > 0.25 * 640, "along the whole line"


def test_particles_animated_rate_follows_its_integral():
    p = particles(emitter="point", lifetime=5, speed=0.0, seed=1, rate=0, fade_in=0)
    p["chain"] = [anim("params.rate", kf((0, 0, None), (1, 100, None), (2, 0, None)))]
    s = session(comp([bg("#000000"), p], duration=2.0))
    counts = [len(states(s, f)["1"].data["particles"]) for f in (0, 15, 30, 45, 59)]
    assert all(abs(c - w) <= 1 for c, w in zip(counts, [0, 12.5, 50, 87.5, 99.9])), counts


def test_ref_measures_in_the_consumer_frame():
    plate = ided(shape([tr(x=0.3, y=0.4)], shape="rect", width=0.2, height=0.1, fill="#ffffff"), "plate")
    inner = shape([anim("x", ref("plate", "left")), anim("y", ref("plate", "bottom")),
                   anim("params.width", ref("plate", "width"))], shape="rect", height=0.01, fill="#ff0000")
    outer = shape([anim("x", ref("plate", "centerX")), anim("y", ref("plate", "centerY")),
                   anim("params.width", ref("plate", "width"))], shape="rect", height=0.01, fill="#00ff00")
    g = group([plate, inner], [tr(x=0.6, y=0.5, rotation=30, scale=0.5)])
    s = session(comp([bg("#000000"), g, outer], duration=1.0))
    st = states(s, 3)
    assert abs(st["1/1"].tr["x"] - 0.2) < 1e-6 and abs(st["1/1"].tr["y"] - 0.45) < 1e-6
    assert abs(st["1/1"].params["width"] - 0.2) < 1e-6, "inside the turned group: the plate's own size"
    W, H = 640, 360
    cx, cy = (0.3 - 0.5) * W * 0.5, (0.4 - 0.5) * H * 0.5
    a = math.radians(30)
    px, py = 0.6 * W + cx * math.cos(a) - cy * math.sin(a), 0.5 * H + cx * math.sin(a) + cy * math.cos(a)
    assert abs(st["2"].tr["x"] - px / W) < 1e-6 and abs(st["2"].tr["y"] - py / H) < 1e-6
    w, h = 0.2 * W * 0.5, 0.1 * H * 0.5
    aabb = abs(w * math.cos(a)) + abs(h * math.sin(a))
    assert abs(st["2"].params["width"] - aabb / W) < 1e-6, "outside: the turned box's extent on the canvas"


def test_ref_order_defaults_and_point():
    c = comp([bg("#000000"),
              ided(shape([anim("x", ref("b", "right", offset=0.01)), tr(y=0.2)], shape="rect", width=0.1,
                         height=0.1), "c"),
              ided(shape([anim("x", ref("a", "right", offset=0.01)), tr(y=0.2)], shape="rect", width=0.1,
                         height=0.1), "b"),
              ided(shape([tr(x=0.2, y=0.2)], shape="rect", width=0.1, height=0.1), "a"),
              {**ided(shape([tr(x=0.5, y=0.8)], shape="rect", width=0.1, height=0.1), "late"), "start": 0.5},
              shape([anim("x", ref("late", "x", default=0.123)),
                     anim("params.width", ref("late", "width", scale=2, offset=0.01))], shape="rect", height=0.1),
              {"v": 1, "kind": "group", "params": {}, "children": [], "chain": [
                  e("motionPath", points=[[0.1, 0.1], [0.2, 0.2]], progress=0)]}],
             duration=1.0)
    s = session(c)
    st = states(s, 0)
    assert abs(st["2"].tr["x"] - 0.26) < 1e-6 and abs(st["1"].tr["x"] - 0.32) < 1e-6, "c after b after a"
    assert st["5"].tr["x"] == 0.123, "the default while the measured layer is off"
    st = states(s, 20)
    assert abs(st["5"].tr["x"] - 0.5) < 1e-6 and abs(st["5"].params["width"] - 0.21) < 1e-6
    from code2video.render.native.kinds.refs import sample
    from code2video.render.native.evaluate import CURRENT
    CURRENT[0] = None
    assert sample({"layer": "a", "measure": "point", "default": 0.4}, 0, {}) == [0.4, 0.4]


def _errors(c):
    from code2video.schema.validate import validate
    return [i.text() for i in validate(c).errors]


@pytest.mark.parametrize("case", ["unknown", "self", "inside", "cycle"])
def test_ref_errors_name_the_layer_like_validation(case):
    lay = {
        "unknown": [shape([anim("x", ref("nope", "x"))], shape="rect")],
        "self": [ided(shape([anim("x", ref("me", "x"))], shape="rect"), "me")],
        "inside": [ided(group([ided(shape([], shape="rect"), "kid")], [anim("x", ref("kid", "x"))]), "g")],
        "cycle": [ided(shape([anim("x", ref("q", "x"))], shape="rect"), "p"),
                  ided(shape([anim("x", ref("p", "x"))], shape="rect"), "q")],
    }[case]
    c = comp([bg("#000000"), *lay], duration=0.5)
    inside = "a layer cannot ref itself or a layer inside it"
    want = {"unknown": "ref to unknown layer id 'nope'", "self": f"{inside} ('me')", "inside": f"{inside} ('kid')",
            "cycle": "layer refs form a cycle"}[case]
    assert any(want in m for m in _errors(c))
    from code2video.render.native.thread import call
    s = session(c, check=False)
    with pytest.raises(ValueError) as ex:
        call(s.frame, 0)
    assert want in str(ex.value) and str(ex.value).startswith("layers[1] ("), str(ex.value)


def test_named_anchors_and_publishing_formats():
    from code2video.render.native.kinds.refs import anchor_box
    from code2video.render.native.evaluate import State
    st = State({}, {}, {}, 0, 0, 0, 0)

    class N:
        kind = "chart"
    st.anchors = {"p": {"x": 10, "y": 20}, "b": {"x": 10, "y": 20, "w": 4, "h": 6}, "t": (1, 2, 3, 4)}
    assert anchor_box(N, st, "p") == (10, 20, 10, 20) and anchor_box(N, st, "b") == (8, 17, 12, 23)
    assert anchor_box(N, st, "t") == (1, 2, 3, 4) and anchor_box(N, st, "zz") is None
    title = ided(text("Hello world", [tr(x=0.4, y=0.3)], font="Inter", size=0.1, weight=700), "t")
    probes = [shape([anim("x", ref("t", "right", anchor=a)), anim("y", ref("t", "bottom", anchor=a))],
                    shape="rect", width=0.01, height=0.01) for a in ("last", "char0", "line0", "char99")]
    s = session(comp([bg("#000000"), title, *probes], duration=0.5))
    st = states(s, 0)
    box = st["1"]
    right, left = 0.4 + box.w / 640 / 2, 0.4 - box.w / 640 / 2
    assert abs(st["2"].tr["x"] - right) < 0.01, "last: the d"
    assert left < st["3"].tr["x"] < left + 0.06, "char0: the H"
    assert abs(st["4"].tr["x"] - right) < 0.01 and st["5"].tr["x"] == 0.0, "line0; char99 does not exist: default"
    line = ided(shape([tr(x=0.5, y=0.5)], shape="line", width=0.4, height=0.1, stroke_width=0.01,
                      stroke_color="#ffffff"), "l")
    heads = [shape([anim("x", ref("l", "x", anchor=a))], shape="rect", width=0.01, height=0.01)
             for a in ("head", "tail")]
    st = states(session(comp([bg("#000000"), line, *heads], duration=0.5)), 0)
    assert abs(st["2"].tr["x"] - 0.7) < 1e-6 and abs(st["3"].tr["x"] - 0.3) < 1e-6


def test_ref_to_a_static_bottom_layer():
    c = comp([bg("#000000"), ided(text("Title", [tr(x=0.3, y=0.3)], font="Inter", size=0.1, weight=800), "t"),
              shape([anim("params.width", ref("t", "width")), anim("x", ref("t", "x")), tr(y=0.5),
                     anim("rotation", kf((0, 0, None), (1, 10, None)))], shape="rect", height=0.02,
                    fill="#ff0000")], duration=1.0)
    s = session(c)
    assert s.static_prefix() == 2
    a, b = frame(s, 0), frame(s, 15)
    from code2video.render.native.thread import call
    st = call(lambda: s.roots[1].cache["st"])
    for img in (a, b):
        ys, xs = np.nonzero(img[160:200, :, 0] > 128)
        assert abs((xs.max() - xs.min() + 1) - st.w) < 3, (xs.min(), xs.max(), st.w)


def test_grid_layout_cells_fill_and_reflow():
    kids = [shape([], shape="rect", fill="#ffffff") for _ in range(3)] + \
           [{**shape([tr(y=0.95)], shape="rect", fill="#ff0000", width=0.05, height=0.05), "start": 0.5}]
    for reflow in (False, True):
        g = group(kids, layout="grid", columns=2, gap=0.02, area=[0.1, 0.1, 0.8, 0.8], fill=True, reflow=reflow)
        st = states(session(comp([bg("#000000"), g], duration=1.0)), 0)
        W, H = 640, 360
        gap = 0.02 * H
        cw, ch = (0.8 * W - gap) / 2, (0.8 * H - gap) / 2
        for k in range(3):
            c = st[f"1/{k}"]
            assert abs(c.w - cw) < 1e-6 and abs(c.h - ch) < 1e-6
            assert abs(c.tr["x"] * W - (0.1 * W + (k % 2) * (cw + gap) + cw / 2)) < 1e-6
            assert abs(c.tr["y"] * H - (0.1 * H + (k // 2) * (ch + gap) + ch / 2)) < 1e-6
    st = states(session(comp([bg("#000000"), group(kids, layout="grid", columns=2, fill=True, reflow=False)],
                             duration=1.0)), 20)
    assert st["1/3"].tr["y"] == 0.95, "an axis the child sets itself is kept"


def test_row_justify_align_and_camera():
    W, H = 640, 360
    kids = [shape([], shape="rect", width=w, height=h) for w, h in ((0.1, 0.1), (0.2, 0.2), (0.05, 0.05))]
    widths = [0.1 * W, 0.2 * W, 0.05 * W]
    room, gap = 0.8 * W, 0.02 * H
    for j in ("start", "center", "end", "spaceBetween", "spaceAround", "spaceEvenly"):
        g = group(kids, layout="row", gap=0.02, area=[0.1, 0.2, 0.8, 0.4], justify=j, align="end")
        st = states(session(comp([bg("#000000"), g], duration=0.5)), 0)
        lefts = [st[f"1/{k}"].tr["x"] * W - widths[k] / 2 for k in range(3)]
        total = sum(widths)
        steps = [lefts[1] - lefts[0] - widths[0], lefts[2] - lefts[1] - widths[1]]
        first = lefts[0] - 0.1 * W
        exp_gap = {"spaceBetween": (room - total) / 2, "spaceAround": (room - total) / 3,
                   "spaceEvenly": (room - total) / 4}.get(j, gap)
        exp_first = {"start": 0, "center": (room - total - 2 * gap) / 2, "end": room - total - 2 * gap,
                     "spaceBetween": 0, "spaceAround": (room - total) / 6, "spaceEvenly": (room - total) / 4}[j]
        assert all(abs(s - exp_gap) < 1e-6 for s in steps) and abs(first - exp_first) < 1e-6, j
        bottoms = [st[f"1/{k}"].tr["y"] * H + st[f"1/{k}"].h / 2 for k in range(3)]
        assert all(abs(b - 0.6 * H) < 1e-6 for b in bottoms), "align end: on the area's bottom"
    cam = group([shape([tr(depth=d)], shape="rect", width=0.1, height=0.1) for d in (0, 1)],
                [e("camera", x=0.6, parallax=True)], layout="row", area=[0, 0, 1, 1], justify="spaceEvenly")
    st = states(session(comp([bg("#000000"), cam], duration=0.5)), 0)
    flat = states(session(comp([bg("#000000"), {**cam, "chain": []}], duration=0.5)), 0)
    pan = 0.1 * W
    for k, d in enumerate((0, 1)):
        assert abs((flat[f"1/{k}"].tr["x"] - st[f"1/{k}"].tr["x"]) * W - pan / (1 + d)) < 1e-6


def test_layout_children_measured_after_shaping():
    a = text("short", font="Inter", size=0.05)
    b = text("a much longer line of text", font="Inter", size=0.05)
    st = states(session(comp([bg("#000000"), group([a, b], layout="column", align="start", gap=0.0,
                                                   area=[0.1, 0.1, 0.8, 0.8])], duration=0.5)), 0)
    for k in (0, 1):
        assert abs(st[f"1/{k}"].tr["x"] * 640 - st[f"1/{k}"].w / 2 - 64) < 1e-6
    assert abs((st["1/1"].tr["y"] - st["1/0"].tr["y"]) * 360 - (st["1/0"].h + st["1/1"].h) / 2) < 1e-6


def test_repeater_copies_run_behind_and_stack():
    rp = shape([tr(x=0.2, y=0.5), anim("rotation", kf((0, 0, None), (2, 120, None))),
                e("repeater", copies=4, x=0.1, delay=0.25, rotation=10, scale=0.9, start_opacity=1,
                  end_opacity=0.4, stack="below")], shape="rect", width=0.05, height=0.05)
    s = session(comp([bg("#000000"), rp], duration=2.0))
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call
    items = call(evaluate_frame, s, s.roots, 30.0)
    paths = [it.node.path for it in items[1:]]
    assert paths == ["1~r3.0", "1~r2.0", "1~r1.0", "1"], "stack below: each copy under the one before"
    st = {it.node.path: it.st for it in items}
    for i in range(1, 4):
        c = st[f"1~r{i}.0"]
        assert abs(c.t - (1.0 - 0.25 * i)) < 1e-9
        assert abs(c.tr["rotation"] - (120 * c.t / 2 + 10 * i)) < 1e-6
        assert abs(c.tr["x"] - (0.2 + 0.1 * i)) < 1e-9 and abs(c.tr["scale"] - 0.9 ** i) < 1e-12
        assert abs(c.tr["opacity"] - (1 + (0.4 - 1) * i / 3)) < 1e-12
    early = {it.node.path for it in call(evaluate_frame, s, s.roots, 10.0)}
    assert "1~r1.0" in early and "1~r2.0" not in early, "a copy starts its delay after the original"


def test_repeater_vary_and_group_copies():
    from code2video.kinds.motion import hash01
    vary = [{"property": "params.fill", "from": "#000000", "to": "#ffffff", "mode": "pingpong"},
            {"property": "y", "from": 0.2, "to": 0.8, "mode": "random", "seed": 9}]
    rp = shape([tr(x=0.5, y=0.5), e("repeater", copies=5, vary=vary)], shape="rect", width=0.05, height=0.05)
    g = group([shape([tr(x=0.5, y=0.5)], shape="ellipse", width=0.05, height=0.05)],
              [e("repeater", copies=3, x=0.2)])
    st = states(session(comp([bg("#000000"), rp, g], duration=1.0)), 0)
    fills = [st["1" if i == 0 else f"1~r{i}.0"].params["fill"] for i in range(5)]
    assert fills[0] == fills[4] and fills[2] == "rgba(255,255,255,1)" and fills[1] == fills[3]
    ys = [st["1" if i == 0 else f"1~r{i}.0"].tr["y"] for i in range(5)]
    assert all(abs(y - (0.2 + 0.6 * hash01(9, i))) < 1e-12 for i, y in enumerate(ys))
    assert {"2/0", "2~r1.0/0", "2~r2.0/0"} <= set(st), "a group copy has its own children"


def test_echo_opacity_times_and_presence():
    ec = shape([tr(y=0.5), anim("x", kf((0, 0.1, None), (2, 0.9, None))),
                e("echo", count=3, time=-0.1, intensity=0.6, decay=0.5, blend="screen")],
               shape="rect", width=0.05, height=0.05)
    s = session(comp([bg("#000000"), ec], duration=2.0))
    st = states(s, 30)
    for k in (1, 2, 3):
        c = st[f"1~e{k}.0"]
        assert abs(c.tr["opacity"] - 0.6 * 0.5 ** k) < 1e-12 and c.tr["blend"] == "screen"
        assert abs(c.t - (1.0 - 0.1 * k)) < 1e-9
    assert "1~e1.0" not in states(s, 2) and "1~e1.0" in states(s, 3), "no echo before it has a past"
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call
    assert [it.node.path for it in call(evaluate_frame, s, s.roots, 30.0)][1:] == \
        ["1~e3.0", "1~e2.0", "1~e1.0", "1"]


def test_blend_reaches_the_layers_and_background_below():
    def lit(below, chain, x):
        box = shape(chain, shape="rect", width=0.2, height=0.4, fill="#80ff80")
        img = frame(session(comp([*below, box], duration=2.0, background="#ff8040")), 30)
        return img[H // 2, round(x * W), :3].astype(int)
    move = anim("x", kf((0, 0, None), (2, 1, None)))
    trail = e("echo", count=1, time=-0.1, intensity=1, decay=1, blend="multiply")
    for below in ([], [bg("#ff8040")]):
        for chain, x in (([tr(x=0.5, y=0.5, blend="multiply")], 0.5), ([tr(y=0.5, blend="multiply"), move], 0.5),
                         ([tr(y=0.5), move, trail], 0.37)):
            assert np.abs(lit(below, chain, x) - [128, 128, 32]).max() <= 2, (below, chain)


def test_video_copies_find_their_frames(media):
    from tests.native.scenes_structure import VID
    v = {"v": 1, "kind": "video", "params": {"src": VID, "width": 0.3, "height": 0.3},
         "chain": [tr(x=0.2, y=0.5), e("repeater", copies=2, x=0.5, delay=0.5)]}
    s = session(comp([bg("#000000"), v], duration=1.5), media)
    img = frame(s, 30)
    assert img[:, 320:].max() > 100, "the copy draws its video"


@pytest.mark.parametrize("name", list(SCENES_STRUCTURE))
def test_order_independent(name, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call

    def fresh():
        s = call(NativeSession, prepare(SCENES[name].build(media), resolver=resolver_for(media)))
        return lambda f: call(s.frame, f)
    n = round(SCENES[name].build(media)["canvas"]["duration"] * 30)
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    assert Hn.order_independent(fresh(), picks, fresh) == []


def test_layout_hold_has_no_flicker(media):
    s = session(SCENES["h_layout_grid"].build(media), media)
    hold = [frame(s, f) for f in range(40, 60, 3)]
    assert Hn.flicker(hold) == 0


@pytest.mark.parametrize("trim", [1.0, 0.5])
def test_particles_emit_along_the_trimmed_outline(trim):
    box = ided(shape([tr(x=0.5, y=0.5)], shape="rect", width=0.8, height=0.5, fill="#000000", trim_end=trim), "wire")
    sparks = particles(emitter="layer", emitter_layer="wire", rate=400, lifetime=3.0, speed=0.0, sprite="dot",
                       size=0.01, colors=["#ffffff"], seed=1)
    img = frame(session(comp([bg("#000000"), box, sparks], duration=1.0, w=320, h=180)), 20)
    lit = img[..., :3].min(-1) > 128
    top, bottom, left = lit[35:55, 60:260].sum(), lit[125:145, 60:260].sum(), lit[60:120, 20:45].sum()
    assert top > 5
    if trim == 1.0:
        assert bottom > 5 and left > 2, (bottom, left)
    else:
        assert bottom == 0 and left == 0, (bottom, left)


def test_refs_to_the_other_packages_kinds():
    from tests.native.scenes_data import Q, lay
    W, H = 640, 360
    btn = ided(shape([tr(x=0.7, y=0.3)], shape="rect", width=0.1, height=0.06, fill="#3a86ff"), "btn")
    cur = lay("cursor", style="arrow", path=[[0, 0.1, 0.9], {"t": 0.5, "at": ref("btn", "point")}], size=0.05)
    call = lay("callout", style="line", target=ref("btn", "point"), elbow=[0.4, 0.6], text="Here", font="Inter")
    title = ided(text("Quarterly report", [tr(x=0.3, y=0.1)], font="Inter", size=0.06, weight=700), "title")
    rule = shape([anim("params.width", ref("title", "width")), anim("x", ref("title", "x")),
                  anim("y", ref("title", "bottom", offset=0.01))], shape="rect", height=0.004, fill="#ffffff")
    chart = ided(lay("chart", [tr(x=0.3, y=0.6)], chart="bar", data=Q, width=0.4, height=0.5, font="Inter",
                     font_size=0.03, entrance_duration=0.1), "ch")
    label = text("top", [anim("x", ref("ch", "x", anchor="tip1_3")), anim("y", ref("ch", "y", anchor="tip1_3"))],
                 font="Inter", size=0.03)
    kid = ided(shape([tr(x=0.25, y=0.5, rotation=20)], shape="rect", width=0.2, height=0.1, fill="#ffffff"), "kid")
    mate = shape([anim("x", ref("kid", "x")), anim("y", ref("kid", "bottom"))], shape="rect", width=0.1, height=0.01)
    dev = lay("device", [tr(x=0.7, y=0.7)], device="phone", width=0.2, children=[kid, mate])
    zoomed = ided(shape([tr(x=0.9, y=0.15)], shape="ellipse", width=0.02, height=0.02, fill="#ffffff"), "zoomed")
    lens = lay("callout", style="lens", target=[0.9, 0.15], elbow=[0.55, 0.45], text="", zoom=2.0, progress=1,
               children=[zoomed])
    probes = [shape([anim("x", ref(i, "x")), anim("y", ref(i, "y")), anim("params.width", ref(i, "width"))],
                    shape="rect", height=0.01) for i in ("zoomed",)]
    s = session(comp([bg("#000000"), btn, title, rule, chart, cur, call, label, dev, lens, *probes], duration=1.0))
    st = states(s, 20)
    assert np.allclose(st["5"].params["path"][1]["at"], [0.7, 0.3], atol=1e-6), "cursor waypoint on the button"
    assert np.allclose(st["6"].params["target"], [0.7, 0.3], atol=1e-6), "callout target on the button"
    t = st["2"]
    assert abs(st["3"].params["width"] - t.w / W) < 1e-6 and abs(st["3"].tr["x"] - 0.3) < 1e-6
    ch = st["4"]
    tip = ch.anchors["tip1_3"]
    want = ((0.3 * W - ch.w / 2 + tip["x"]) / W, (0.6 * H - ch.h / 2 + tip["y"]) / H)
    assert np.allclose([st["7"].tr["x"], st["7"].tr["y"]], want, atol=1e-6), "label on the chart's tip anchor"
    k = st["8/0"]
    a = math.radians(20)
    half = (abs(k.w * math.sin(a)) + abs(k.h * math.cos(a))) / 2
    sh = k.h / 0.1
    assert abs(st["8/1"].tr["x"] - 0.25) < 1e-6 and abs(st["8/1"].tr["y"] - (0.5 + half / sh)) < 1e-6, \
        "inside the device screen: in the screen's frame"
    assert np.allclose([st["10"].tr["x"], st["10"].tr["y"]], [0.55, 0.45], atol=1e-6), "in the lens, at its centre"
    assert abs(st["10"].params["width"] - 0.02 * 2.0) < 1e-6, "enlarged by the zoom"


def test_ref_inside_value_math():
    plate = ided(shape([tr(x=0.3, y=0.3)], shape="rect", width=0.4, height=0.1, fill="#ffffff"), "plate")
    k = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": 0}, {"t": 1, "value": 1}]}}
    width = {"v": 1, "kind": "math", "params": {"op": "multiply", "a": ref("plate", "width"), "b": k}}
    rule = shape([tr(x=0.3, y=0.6), anim("params.width", width)], shape="rect", height=0.01, fill="#ff0000")
    st = states(session(comp([bg("#000000"), plate, rule], duration=1.0)), 15)
    assert abs(st["2"].params["width"] - 0.4 * 0.5) < 1e-6, st["2"].params["width"]

