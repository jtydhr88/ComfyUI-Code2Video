import json
import shutil

import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import SCENES, media_dir, resolver_for
from tests.native.scenes_lottie import DATA

pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def comp_of(*layers, duration=3.0, w=200, h=200):
    return {"v": 1, "kind": "composition", "canvas": {"width": w, "height": h, "fps": 30, "duration": duration,
                                                      "background": "#000000"}, "params": {}, "layers": list(layers)}


def lottie(src, chain=(), **p):
    return {"v": 1, "kind": "lottie", "params": {"src": src, "width": 1, "height": 1, **p}, "chain": list(chain)}


def red_x(img):
    m = np.abs(img[..., :3].astype(int) - (255, 26, 26)).max(-1) < 60
    xs = np.nonzero(m)[1]
    return (xs.min() + xs.max()) / 2


def test_frame_rule_matches_lottie_js(resolver):
    from code2video.render import render_frames
    from tests.layer_fixtures import write_lottie
    write_lottie(resolver.roots["input"] / "box.json", frames=60, fps=30)

    def run(times, **p):
        c = comp_of(lottie("input:box.json", fit="fill", **p))
        return [red_x(i) for i in render_frames(c, times, backend="native", resolver=resolver).images]
    cx = run([0, 0.5, 1.0, 1.5, 2.5])
    assert abs(cx[0] - 50) < 3 and abs(cx[2] - 100) < 3 and abs(cx[4] - cx[1]) < 2, cx
    held = run([1.0, 2.5], loop=False, speed=2)
    assert abs(held[0] - held[1]) < 1.5 and held[0] > 140, held
    assert abs(run([0], segment_start=30, segment_end=45)[0] - 100) < 3
    from tests.native.scenes import kf
    c = comp_of(lottie("input:box.json", fit="fill", frame=kf((0, 15, None), (3, 15, None))))
    a, b = render_frames(c, [0, 2], backend="native", resolver=resolver).images
    assert np.array_equal(a, b)


@pytest.mark.parametrize("name", ["z_lottie_params", "z_lottie_la_laugh4", "z_lottie_sk_text_tracking"])
def test_order_independent(name, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call

    def session():
        return call(NativeSession, prepare(SCENES[name].build(media), resolver=resolver_for(media)))
    s = session()
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    assert Hn.order_independent(lambda f: call(s.frame, f), picks,
                                lambda: (lambda f, s2=session(): call(s2.frame, f))) == []


def test_layer_stays_sharp_under_scale(resolver):
    from code2video.render import render_frames
    from tests.layer_fixtures import write_lottie
    write_lottie(resolver.roots["input"] / "box.json", frames=60, fps=30)
    tr = {"v": 1, "kind": "transform", "params": {"scale": 4}}
    c = comp_of(lottie("input:box.json", [tr], width=0.25, height=0.25, frame=0), w=400, h=400)
    img = render_frames(c, [0], backend="native", resolver=resolver).images[0]
    row = img[200, :, 0].astype(int)
    ramp = int(((row > 40) & (row < 215)).sum())
    assert ramp <= 4, ramp


def test_text_in_a_variable_font_keeps_its_weight(resolver):
    from code2video.render import render_frames
    src = (DATA / "sk_text_tracking.json").read_text("utf-8").replace('"fFamily": "Arial"', '"fFamily": "Inter"')
    ink = {}
    for style in ("Regular", "Bold"):
        doc = src.replace("Arial-BoldMT", f"C2VInter{style}").replace('"fStyle": "Bold"', f'"fStyle": "{style}"')
        (resolver.roots["input"] / f"{style}.json").write_text(doc, "utf-8")
        img = render_frames(comp_of(lottie(f"input:{style}.json"), w=400, h=400), [1.0], backend="native",
                            resolver=resolver).images[0]
        ink[style] = int((img[..., :3].min(-1) < 180).sum())
    assert ink["Bold"] > 1.3 * ink["Regular"] > 0, ink


def test_unsupported_feature_is_named_and_auto_uses_chrome(resolver, monkeypatch):
    from code2video.render import prepare
    from code2video.render.backend import choose
    from code2video.render.native.check import media_of
    from code2video.render.native.errors import NotCovered
    monkeypatch.setattr("code2video.render.backend.chrome_available", lambda: True)
    shutil.copyfile(DATA / "sk_textpath.json", resolver.roots["input"] / "tp.json")
    prep = prepare(comp_of(lottie("input:tp.json")), resolver=resolver)
    with pytest.raises(NotCovered) as e:
        choose("native", prep.composition, [], media_of(prep))
    msg = str(e.value)
    assert "Lottie text on a path in input:tp.json" in msg and "The render nodes draw it with Chrome" in msg, msg
    warn: list[str] = []
    assert choose("auto", prep.composition, warn, media_of(prep)) == "chrome"
    assert "text on a path" in warn[0] and "rendered with Chrome" in warn[0]


def test_check_composition_findings(resolver):
    from code2video.render.native.check import lottie_notes, uncovered
    shutil.copyfile(DATA / "sk_textpath.json", resolver.roots["input"] / "tp.json")
    shutil.copyfile(DATA / "lw_starfish.json", resolver.roots["input"] / "sf.json")
    c = comp_of(lottie("input:tp.json"), lottie("input:sf.json"))
    items = uncovered(c, resolver.resolve)
    assert [(i["path"], i["what"]) for i in items] == [("0", "Lottie text on a path in input:tp.json")]
    notes = lottie_notes(c, resolver.resolve)
    assert notes == ["Lottie input:sf.json: expressions (neither backend runs them)"], notes


def test_a_broken_file_is_an_error_that_names_it(resolver, monkeypatch):
    from tests.prompts import register_nodes
    register_nodes()
    from code2video.nodes import render
    monkeypatch.setattr(render, "resolver", lambda: resolver)
    for text in ("{not json", '{"layers": []}'):
        (resolver.roots["input"] / "bad.json").write_text(text)
        found, report = render.composition_findings(comp_of(lottie("input:bad.json")), None, resolver.exists)
        (e,) = [f for f in found if f.level == "error"]
        assert e.problem.startswith("bad.json: not a Lottie animation") and e.problem in report


def test_a_lottie_over_4096_px_says_so(resolver):
    from code2video.render import render_frames
    from tests.layer_fixtures import write_lottie
    write_lottie(resolver.roots["input"] / "box.json", frames=60, fps=30)

    def warnings(scale):
        tr = {"v": 1, "kind": "transform", "params": {"scale": scale}}
        return render_frames(comp_of(lottie("input:box.json", [tr]), w=400, h=400), [0, 1], backend="native", resolver=resolver).warnings
    assert warnings(10) == []
    assert warnings(20) == ["layers[0] (lottie): the Lottie is 8000 px on its longer side; it is drawn at 4096 px and scaled up"]


def test_old_bodymovin_colours_and_expressions_are_normalised():
    from code2video.render.native.lottie_doc import read
    data, feats = read(DATA / "lw_gatin.json")
    fills = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("ty") == "fl":
                fills.append(o["c"]["k"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data["layers"])
    assert len(fills) > 5 and all(max(c) <= 1.0 for c in fills), fills
    data, feats = read(DATA / "lw_starfish.json")
    assert "expressions" in feats and '"x": "' not in json.dumps(data)
