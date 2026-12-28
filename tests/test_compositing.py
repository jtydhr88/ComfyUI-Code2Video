import asyncio
import functools
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from code2video import chartdata
from code2video.render import Session, prepare, render_frames
from code2video.render.page import Page
from code2video.render.renderer import contact_sheet, edge_noise
from code2video.schema.build import composition, entry, keyframes, layer
from tests import layer_fixtures as F
from tests.media_fixtures import make_video
from tests.native import harness as Hn
from tests.native.scenes import SCENES, media_dir, resolver_for

W, H, FPS, DUR = 320, 180, 30, 2.0
FRAMES = [0, 8, 16, 24, 32, 40, 48, 56, 59]
KINDS = ("chart", "counter", "text", "shape")
MOTIONS = ("static", "moving", "scale", "param")
GRADIENT = {"type": "linear", "angle": 120, "stops": [[0, "#203060"], [1, "#802040"]]}
FLAT = "#1b2233"
GLOW = entry("effect", {"name": "glow", "radius": 0.02, "intensity": 1.2, "color": "#00e5ff"})


def _kind(kind: str) -> dict:
    if kind == "chart":
        return layer("chart", {"data": chartdata.parse(F.SALES_CSV), "chart": "bar", "width": 0.2, "height": 0.2,
                               "axis": False, "labels": False, "legend": False, "entrance_duration": 1.5})
    if kind == "counter":
        return layer("counter", {"from": 0, "to": 900, "size": 0.1, "count_duration": 1.8})
    if kind == "text":
        return layer("text", {"text": "Ag", "size": 0.11, "weight": 700, "color": "#ffffff"})
    return layer("shape", {"width": 0.14, "height": 0.16, "radius": 0.02, "fill": "#ffd166"})


PARAM = {"chart": ("params.height", 0.12, 0.22), "counter": ("params.color", "#ffffff", "#ff4060"),
         "text": ("params.color", "#ffffff", "#40ff90"), "shape": ("params.width", 0.06, 0.16)}


def cell(kind: str, motion: str, fx: bool) -> dict:
    lyr = _kind(kind)
    cx, cy = (KINDS.index(kind) + 0.5) / 4, (MOTIONS.index(motion) + 0.5) / 4
    chain = [entry("transform", {"x": cx, "y": cy})]
    if motion == "moving":
        chain.append(entry("animate", {"property": "x", "value": keyframes((0, cx - 0.04), (DUR, cx + 0.04))}))
    elif motion == "scale":
        chain[0]["params"]["scale"] = keyframes((0, 0.7), (DUR, 1.15))
    elif motion == "param":
        prop, a, b = PARAM[kind]
        chain.append(entry("animate", {"property": prop, "value": keyframes((0, a), (DUR, b))}))
    if fx:
        chain.append(GLOW)
    return {**lyr, "chain": chain}


def case(bg: str, camera: str, fx: bool) -> dict:
    layers = [layer("background", {"fill": GRADIENT if bg == "gradient" else FLAT})]
    layers += [cell(k, m, fx) for m in MOTIONS for k in KINDS]
    if camera != "none":
        cam = {"preset": "panRight", "amount": 0.1} if camera == "pan" else {"preset": "pushIn", "amount": 0.25}
        layers = [layer("group", {}, children=layers, chain=[entry("camera", cam)])]
    return composition(layers, width=W, height=H, fps=FPS, duration=DUR)


def render(comp: dict) -> tuple[dict, dict, list, list]:
    async def go():
        async with Session(prepare(comp)) as s:
            fwd = {f: await s.frame(f) for f in FRAMES}
            rev = {f: await s.frame(f) for f in reversed(FRAMES)}
            promoted = await s.page.evaluate(
                "[...document.querySelectorAll('.c2v-layer')].map(e => [e.dataset.path, e.dataset.kind, "
                "getComputedStyle(e).willChange, 'c2vScaled' in e.dataset])")
            return fwd, rev, list(s.page.errors), promoted

    async def fresh():
        async with Session(prepare(comp)) as s:
            order = FRAMES[1::2][::-1] + FRAMES[0::2]
            return {f: await s.frame(f) for f in order}
    fwd, rev, errors, promoted = asyncio.run(go())
    other = asyncio.run(fresh())
    for f in FRAMES:
        rev[f] = rev[f] if not np.array_equal(fwd[f], rev[f]) else other[f]
    return fwd, rev, errors, promoted


def cells_of(diff: np.ndarray) -> dict[str, int]:
    out = {}
    ys, xs = np.nonzero(diff)
    for y, x in zip(ys, xs):
        k = f"{KINDS[min(int(x * 4 / W), 3)]}/{MOTIONS[min(int(y * 4 / H), 3)]}"
        out[k] = out.get(k, 0) + 1
    return out


CASES = [(bg, cam, fx) for bg in ("gradient", "flat") for cam in ("none", "pan", "push") for fx in (False, True)]


@pytest.mark.parametrize("bg,camera,fx", CASES, ids=[f"{b}-{c}-{'fx' if f else 'plain'}" for b, c, f in CASES])
def test_compositing_matrix(bg, camera, fx):
    fwd, rev, errors, promoted = render(case(bg, camera, fx))
    assert not errors, errors
    name = f"compositing_{bg}_{camera}_{'fx' if fx else 'plain'}"
    if os.environ.get("C2V_KEEP"):
        d = Path(os.environ["C2V_KEEP"])
        d.mkdir(parents=True, exist_ok=True)
        Image.fromarray(contact_sheet([fwd[f] for f in FRAMES], [f"f{f}" for f in FRAMES])).save(d / f"{name}.png")
    bad = {}
    for f in FRAMES:
        d = np.abs(fwd[f].astype(int) - rev[f].astype(int)).max(-1)
        row = int(H * MOTIONS.index("scale") / 4), int(H * (MOTIONS.index("scale") + 1) / 4)
        rest = np.concatenate([d[:row[0]], d[row[1]:]])
        if rest.any() or not edge_noise(fwd[f], rev[f]):
            bad[f] = (int(d.max()), int((d > 0).sum()), cells_of(d > 0))
    assert not bad, f"{name}: forward / reverse differ (max level, pixels, cells): {bad}"
    on = {p for p, k, wc, sc in promoted if wc == "transform"}
    if camera != "none":
        assert not on, promoted
    else:
        scaled = {p for p, k, wc, sc in promoted if sc}
        repaint = {p for p, k, wc, sc in promoted if k in ("chart", "counter") and p not in scaled}
        assert len(scaled) == 4, promoted
        assert repaint and repaint <= on, promoted


def test_scaling_enter_preset_is_not_promoted():
    pop = layer("text", {"text": "POP", "size": 0.2, "weight": 800}, chain=[
        entry("transform", {"x": 0.3}), entry("enter", {"preset": "pop", "duration": 1.2})])
    slide = layer("text", {"text": "UP", "size": 0.2, "weight": 800}, chain=[
        entry("transform", {"x": 0.7}), entry("enter", {"preset": "slideUp", "duration": 1.2})])
    chart = _kind("chart")
    chart["chain"] = [entry("transform", {"x": 0.5, "y": 0.75})]
    comp = composition([layer("background", {"fill": GRADIENT}), pop, slide, chart], width=W, height=H, fps=FPS,
                       duration=DUR)
    fwd, rev, errors, promoted = render(comp)
    assert not errors, errors
    for f in FRAMES:
        assert np.array_equal(fwd[f], rev[f]), (f, int(np.abs(fwd[f].astype(int) - rev[f].astype(int)).max()))
    state = {p: (wc, sc) for p, k, wc, sc in promoted}
    assert state["1"] == ("auto", True) and state["2"] == ("transform", False), state


def _sessions(comp, orders, resolver=None):
    async def go(order):
        async with Session(prepare(comp, resolver=resolver)) as s:
            return {f: await s.frame(f) for f in order}
    return [asyncio.run(go(o)) for o in orders]


@pytest.mark.parametrize("where", ["self", "parent", "camera"])
def test_turned_layers_are_not_promoted(where):
    turn = keyframes((0.5, 0), (1.0, -6))
    txt = layer("text", {"text": "Mara Lindqvist", "size": 0.1, "weight": 800, "background": "#0b0b0f",
                         "padding": 0.02}, chain=[entry("transform", {"x": 0.3, "y": 0.6}),
                                                  entry("enter", {"preset": "wipeRight", "duration": 0.3})])
    if where == "self":
        txt["chain"].append(entry("animate", {"property": "rotation", "value": turn}))
        top = txt
    elif where == "parent":
        top = layer("group", {}, children=[txt], chain=[entry("animate", {"property": "rotation", "value": turn})])
    else:
        top = layer("group", {}, children=[txt], chain=[entry("camera", {"rotation": turn})])
    comp = composition([layer("background", {"fill": "#334455"}), top], width=640, height=360, fps=30, duration=2)
    a, b = _sessions(comp, [[5, 20, 50], [50, 20, 5]])
    for f in (5, 20, 50):
        assert np.array_equal(a[f], b[f]), (where, f, int(np.abs(a[f].astype(int) - b[f].astype(int)).max()))


def test_frame_is_the_same_whatever_was_drawn_before():
    def letter(ch, x):
        return layer("text", {"text": ch, "size": 0.62, "color": "#ff5a1f", "font": '"Bebas Neue", sans-serif'}, chain=[
            entry("transform", {"x": x}),
            entry("animate", {"property": "scale", "value": keyframes((0, 1.9), (0.12, 1.0))})])
    comp = composition([letter("M", 0.2), letter("V", 0.61)], width=1920, height=1080, fps=24, duration=3)
    a, b = _sessions(comp, [[0, 1, 48], [48, 1, 0]])
    for f in (0, 1, 48):
        assert np.array_equal(a[f], b[f]), (f, int(np.abs(a[f].astype(int) - b[f].astype(int)).max()))


def test_picture_that_decodes_late_leaves_no_trace(resolver, page_script):
    make_video(resolver.roots["input"] / "clip.mp4")
    page_script("""(() => { const d = HTMLImageElement.prototype.decode;
  HTMLImageElement.prototype.decode = async function () { await d.call(this); await new Promise(r => setTimeout(r, 120)); }; })()""")
    comp = composition([
        layer("background", {"fill": "#ffffff"}),
        layer("video", {"src": "input:clip.mp4", "width": 0.33, "height": 0.33, "fit": "cover", "loop": True},
              chain=[entry("transform", {"x": 0.8, "y": 0.26})]),
        layer("shape", {"fill": "#e52421", "width": 0.33, "height": 0.011}, chain=[entry("transform", {"x": 0.8, "y": 0.4305})])],
        width=1920, height=1080, fps=30, duration=3)
    a, b = _sessions(comp, [[10, 30, 50, 80], [80, 50, 30, 10]], resolver)
    for f in (10, 30, 50, 80):
        assert np.array_equal(a[f], b[f]), (f, int(np.abs(a[f].astype(int) - b[f].astype(int)).max()))


@functools.cache
def chrome_compositing() -> str:
    async def go():
        async with Page() as p:
            return (await p.cdp.send("SystemInfo.getInfo"))["gpu"]["featureStatus"]["gpu_compositing"]
    return asyncio.run(go())


@pytest.mark.parametrize("name", ["blends_css", "e_callout", "e_spotlight", "h_anchors", "h_echo", "h_repeater", "i1_dof",
                                  "shapes", "transform"])
def test_chrome_draws_its_reference(name, tmp_path):
    if Hn.refs_cross():
        pytest.skip("the references were drawn on another machine")
    if chrome_compositing() != "enabled":
        pytest.skip("the references were drawn with Chrome compositing on the GPU")
    media_dir(tmp_path)
    times, refs = Hn.ref_frames(name)
    imgs = render_frames(SCENES[name].build(tmp_path), times, backend="chrome", resolver=resolver_for(tmp_path)).images
    diff = [int(np.abs(Hn.resize(i, Hn.REF_SIZE).astype(int) - r.astype(int)).max()) for i, r in zip(imgs, refs)]
    assert max(diff) <= 2, diff
