import pytest
import asyncio
import sys

import numpy as np

from code2video import chartdata
from code2video.render import Session, prepare
from code2video.schema.build import composition, entry, keyframes, layer
from tests import layer_fixtures as F
from tests.media_fixtures import make_video, read_code
from tests.integration_fixtures import H, W, click_value, comp_of, lit, run

BOTH_BACKENDS = True

MAGENTA = (255, 0, 255)


def ref(lid, measure="point", anchor="", **kw):
    p = {"layer": lid, "measure": measure, **kw}
    if anchor:
        p["anchor"] = anchor
    return entry("ref", p)


def centroid(img, rgb, tol=60):
    ys, xs = np.nonzero(np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol)
    assert len(xs) > 3, f"no {rgb} pixels"
    return float(xs.mean()), float(ys.mean())


def anchor_rect(comp, frame, name, lid_path):
    async def go():
        async with Session(prepare(comp)) as s:
            await s.frame(frame)
            return await s.page.evaluate(
                f"(() => {{ const e = document.querySelector('[data-path=\"{lid_path}\"] [data-c2v-anchor=\"{name}\"]');"
                "const r = e.getBoundingClientRect(), R = document.getElementById('stage').getBoundingClientRect();"
                "return [r.left + r.width / 2 - R.left, r.top + r.height / 2 - R.top]; })()")
    return asyncio.run(go())


def chart(**p):
    return {**layer("chart", {"data": chartdata.parse(F.SALES_CSV), "chart": "bar", "width": 0.6, "height": 0.6,
                              "entrance_duration": 0.5, "legend": False, **p},
                    chain=[entry("transform", {"x": 0.4, "y": 0.55})]), "id": "sales"}


def test_chart_tip_anchors_drive_tooltip_callout_and_cursor():
    callout = layer("callout", {"style": "line", "target": ref("sales", anchor="tip1_2"), "elbow": [0.1, -0.25],
                                "elbow_offset": True, "text": "Q3", "line_color": "#ff00ff", "dot_size": 0.02,
                                "ring": False, "enter_duration": 0.3}, children=[])
    cursor = layer("cursor", {"style": "touch", "color": "#00ff00", "size": 0.05, "ripple": False,
                              "path": [[0, 0.95, 0.95], [0.6, ref("sales", anchor="tip0_3")]], "clicks": []})
    comp = comp_of(chart(highlight=2, highlight_series=1, highlight_at=0.6, tooltip="{value}"), callout, cursor)
    f = run("chart_tip_anchors", comp, [0, 20, 45, 59])
    tip = anchor_rect(comp, 45, "tip1_2", "1")
    dot = centroid(f[45], MAGENTA)
    assert abs(dot[0] - tip[0]) < 3 and abs(dot[1] - tip[1]) < 3, (dot, tip)
    tip3 = anchor_rect(comp, 45, "tip0_3", "1")
    green = centroid(f[45], (0, 255, 0))
    assert abs(green[0] - tip3[0]) < 3 and abs(green[1] - tip3[1]) < 3, (green, tip3)
    box = anchor_rect(comp, 45, "tooltip", "1")
    assert abs(box[0] - tip[0]) < 2 and tip[1] - 20 < box[1] < tip[1], (box, tip)
    assert lit(f[45][int(tip[1]) - 14:int(tip[1]) - 2, int(tip[0]) - 6:int(tip[0]) + 6], 230) > 20


def test_anchor_measured_into_moved_and_scaled_group():
    target = {**layer("shape", {"shape": "ellipse", "width": 0.06, "height": 0.1, "fill": "#ff00ff"},
                      chain=[entry("transform", {"x": 0.7, "y": 0.3})]), "id": "t"}
    dot = layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.05, "fill": "#00ff00"}, chain=[
        entry("animate", {"property": "x", "value": ref("t", "centerX")}),
        entry("animate", {"property": "y", "value": ref("t", "centerY")})])
    grp = layer("group", {}, children=[dot], chain=[entry("transform", {
        "x": 0.4, "y": 0.6, "scale": 0.5, "rotation": 30})])
    f = run("anchor_in_group", comp_of(target, grp), [0, 30])
    for n in (0, 30):
        a, b = centroid(f[n], MAGENTA), centroid(f[n], (0, 255, 0))
        assert abs(a[0] - b[0]) < 2 and abs(a[1] - b[1]) < 2, (n, a, b)


@pytest.mark.xfail(sys.platform == "linux", reason="Chromium's CPU raster on Linux draws one turned glyph of the "
                   "animated text 36 levels off on 20 px against the plain text on the path", strict=False)
def test_text_animator_on_text_on_a_path():
    txt = layer("text", {"text": "ON A CURVED PATH", "size": 0.09, "weight": 800, "color": "#ffffff",
                         "path": "M0.05 0.7 C0.3 0.1 0.7 0.1 0.95 0.7", "path_offset": 0.5, "align": "center"},
                chain=[entry("textAnimator", {"split": "char", "preset": "rise", "mode": "in", "duration": 0.4,
                                              "stagger": 0.05})])
    f = run("textanim_on_path", comp_of(txt), [0, 10, 20, 40, 59])
    counts = [lit(f[n]) for n in (0, 10, 20, 59)]
    assert counts[0] < 20 and counts[0] < counts[1] < counts[2] < counts[3], counts
    plain = run("text_on_path", comp_of({**txt, "chain": []}), [59])[59]
    assert np.abs(plain.astype(int) - f[59].astype(int)).max() <= 2


def test_group_layout_with_parallax_camera():
    def item(depth, color):
        return layer("shape", {"width": 0.1, "height": 0.15, "fill": color}, chain=[entry("transform", {"depth": depth})])
    grp = layer("group", {"layout": "row", "gap": 0.05, "justify": "center"},
                children=[item(0, "#ff00ff"), item(1, "#00ff00")],
                chain=[entry("camera", {"preset": "panRight", "amount": 0.2, "parallax": True})])
    f = run("layout_parallax", comp_of(grp), [0, 30, 59])
    m0, m1 = centroid(f[0], MAGENTA), centroid(f[59], MAGENTA)
    g0, g1 = centroid(f[0], (0, 255, 0)), centroid(f[59], (0, 255, 0))
    dm, dg = m1[0] - m0[0], g1[0] - g0[0]
    assert dm < -10 and abs(dg - dm / 2) < 3, (dm, dg)
    assert g0[0] > m0[0], (m0, g0)


@pytest.mark.chrome_only
def test_device_screen_with_3d_shader_and_code():
    cube = entry("primitive", {"shape": "box", "size": [1.2, 1.2, 1.2], "color": "#ff0000", "material": "basic"})
    cam = entry("camera", {"position": [0, 0, 5], "target": [0, 0, 0], "fov": 40})
    kids = [layer("scene3d", {"objects": [cube, cam], "tone_mapping": "none", "width": 0.5, "height": 0.5},
                  chain=[entry("transform", {"x": 0.25, "y": 0.25})]),
            layer("shader", {"preset": "grid", "width": 0.5, "height": 0.5}, chain=[entry("transform", {"x": 0.75, "y": 0.25})]),
            layer("code", {"code": F.CODE_BALL, "params": {"color": "#00ff00", "x0": 0.2, "x1": 0.8},
                           "width": 1.0, "height": 0.5}, chain=[entry("transform", {"y": 0.75})])]
    dev = layer("device", {"device": "tablet", "width": 0.5}, children=kids)
    f = run("device_canvas_layers", comp_of(dev), [0, 30, 59])
    for n in (0, 59):
        assert int(((f[n][..., 0] > 200) & (f[n][..., 1] < 60)).sum()) > 100, "the 3D cube shows"
        assert int(((f[n][..., 1] > 200) & (f[n][..., 0] < 80)).sum()) > 30, "the code layer's ball shows"
    assert int(np.abs(f[0].astype(int) - f[59].astype(int)).max(-1).astype(bool).sum()) > 200, "they animate"


def test_particles_from_a_text_outline():
    word = {**layer("shape", {"shape": "text", "text": "AB", "font": "Inter", "font_size": 0.4, "weight": 800,
                              "fill": "#203060", "stroke_width": 0},
                    chain=[entry("transform", {"x": 0.5, "y": 0.5})]), "id": "word"}
    sparks = layer("particles", {"emitter": "layer", "emitter_layer": "word", "rate": 400, "lifetime": 0.4,
                                 "speed": 0.0, "size": 0.012, "colors": ["#ffffff"], "fade_in": 0, "fade_out": 0})
    comp = comp_of(word, sparks)
    f = run("particles_text_outline", comp, [6, 30, 59])
    box = anchor_rect_box(comp)
    ys, xs = np.nonzero(f[30][..., :3].min(-1) > 200)
    assert len(xs) > 60
    inside = (xs >= box[0] - 4) & (xs <= box[2] + 4) & (ys >= box[1] - 4) & (ys <= box[3] + 4)
    assert inside.mean() > 0.97, (inside.mean(), box)


def anchor_rect_box(comp):
    async def go():
        async with Session(prepare(comp)) as s:
            await s.frame(30)
            return await s.page.evaluate(
                "(() => { const r = document.querySelector('[data-path=\"1\"]').getBoundingClientRect(),"
                "R = document.getElementById('stage').getBoundingClientRect();"
                "return [r.left - R.left, r.top - R.top, r.right - R.left, r.bottom - R.top]; })()")
    return asyncio.run(go())


def test_repeater_and_echo_on_3d_particles_and_video(resolver):
    cube = entry("primitive", {"shape": "box", "size": [1.5, 1.5, 1.5], "color": "#ff0000", "material": "basic"})
    cam = entry("camera", {"position": [0, 0, 5], "target": [0, 0, 0], "fov": 40})
    s3 = layer("scene3d", {"objects": [cube, cam], "tone_mapping": "none", "width": 0.25, "height": 0.4},
               chain=[entry("transform", {"x": 0.15, "y": 0.3}), entry("repeater", {"copies": 3, "x": 0.25, "delay": 0.3})])
    parts = layer("particles", {"emitter": "point", "x": 0.15, "y": 0.8, "rate": 60, "lifetime": 1.0, "speed": 0.2,
                                "direction": 0, "spread": 20, "size": 0.02, "colors": ["#00ff00"]},
                  chain=[entry("echo", {"count": 2, "time": -0.2, "intensity": 0.8})])
    f = run("copies_3d_particles", comp_of(s3, parts), [0, 30, 59])
    for k in range(3):
        cols = slice(int((0.03 + 0.25 * k) * W), int((0.27 + 0.25 * k) * W))
        assert int(((f[59][:, cols][..., 0] > 200) & (f[59][:, cols][..., 1] < 60)).sum()) > 50, k
    make_video(resolver.roots["input"] / "clip.mp4", fps=30, seconds=2.0)
    vid = layer("video", {"src": "input:clip.mp4", "width": 0.5, "height": 1.0, "fit": "fill"}, chain=[
        entry("transform", {"x": 0.25}), entry("repeater", {"copies": 2, "x": 0.5, "delay": 0.2})])
    comp = composition([vid], width=1280, height=360, fps=30, duration=1.5)
    v = run("copies_video", comp, [10, 20, 40], resolver=resolver)
    for n in (10, 20, 40):
        assert read_code(v[n][:, :640]) == n and read_code(v[n][:, 640:]) == n - 6, (n, read_code(v[n][:, 640:]))


def _sampler(value):
    p = value["params"]

    def at(t):
        i = int(np.floor((t - p["start"]) * p["rate"] + 0.5))
        return p["values"][i] if 0 <= i < len(p["values"]) else p["rest"]
    return at


def test_audio_feature_drives_trim_particle_rate_and_repeater():
    level = click_value(0.0, 1.0)
    lv, life = _sampler(level), 0.15
    cand = list(range(3, 56))
    by_level = sorted(cand, key=lambda n: lv(n / 30))
    alive = {n: sum(lv(n / 30 - k * life / 60) for k in range(60)) for n in cand}
    by_alive = sorted(cand, key=lambda n: alive[n])
    lv_on, lv_off, al_on, al_off = by_level[-2:], by_level[:2], by_alive[-2:], by_alive[:2]
    line = layer("shape", {"shape": "line", "width": 0.8, "height": 0.02, "stroke_width": 0.02,
                           "stroke_color": "#ff00ff", "trim_end": level}, chain=[entry("transform", {"y": 0.2})])
    parts = layer("particles", {"emitter": "box", "x": 0.5, "y": 0.5, "emitter_width": 0.6, "emitter_height": 0.1,
                                "lifetime": 0.15, "speed": 0, "size": 0.012, "colors": ["#00ff00"], "fade_out": 0},
                  chain=[entry("animate", {"property": "params.rate", "value": click_value(0.0, 600.0)})])
    dots = layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.05, "fill": "#ffffff"}, chain=[
        entry("transform", {"x": 0.1, "y": 0.8}),
        entry("repeater", {"copies": 4, "x": click_value(0.05, 0.2)})])
    frames = sorted({*lv_on, *lv_off, *al_on, *al_off})
    f = run("audio_trim_rate_repeater", comp_of(line, parts, dots), frames)
    mag = {n: int(((f[n][..., 0] > 200) & (f[n][..., 1] < 80) & (f[n][..., 2] > 200)).sum()) for n in frames}
    grn = {n: int(((f[n][..., 1] > 200) & (f[n][..., 0] < 80)).sum()) for n in frames}
    span = {}
    for n in frames:
        ys, xs = np.nonzero(f[n][int(0.7 * H):, :, :3].min(-1) > 230)
        span[n] = int(xs.max() - xs.min())
    for on in lv_on:
        for off in lv_off:
            assert mag[on] > 2 * mag[off] + 20, ("trim follows the level", mag)
            assert span[on] > span[off] + 30, ("repeater offset follows the level", span)
    for on in al_on:
        for off in al_off:
            assert grn[on] > 2 * grn[off] + 20, ("particle births follow the rate", grn, alive[on], alive[off])

@pytest.mark.chrome_only
def test_width_ref_between_siblings_in_a_turned_group():
    plate = {**layer("text", {"text": "Mara Lindqvist", "size": 0.08, "background": "#000000", "padding": 0.02},
                     chain=[entry("transform", {"x": 0.2, "y": 0.4, "anchor": [0, 0.5]})]), "id": "plate"}
    bar = layer("shape", {"width": ref("plate", "width"), "height": 0.02, "fill": "#ff00ff"},
                chain=[entry("transform", {"x": 0.2, "y": 0.55, "anchor": [0, 0.5]})])
    grp = layer("group", {}, children=[plate, bar], chain=[entry("transform", {"rotation": keyframes((0, 0), (2, -20)),
                                                                              "scale": 0.8})])
    comp = comp_of(grp)
    run("width_ref_turned_group", comp, [0, 30, 59])

    async def go():
        async with Session(prepare(comp)) as s:
            out = []
            for n in (0, 30, 59):
                await s.frame(n)
                out.append(await s.page.evaluate(
                    "[document.querySelector('[data-path=\"1/0\"]').offsetWidth, "
                    "document.querySelector('[data-path=\"1/1\"]').offsetWidth]"))
            return out
    for pw, bw in asyncio.run(go()):
        assert abs(pw - bw) <= 1, (pw, bw)
