import pytest

import asyncio

import numpy as np

from code2video.kinds.route import project
from code2video.render import Session, check_determinism
from code2video.schema import validate
from code2video.schema.build import entry, keyframes, layer
from tests.annotate_fixtures import H, W, comp_of, frames_of, near

BOTH_BACKENDS = True


def bbox(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


async def _dom(comp, frames, expr, prep=None):
    out = []
    async with Session(prep or comp) as s:
        for f in frames:
            await s.page.seek(f)
            out.append(await s.page.evaluate(expr))
    return out


def dom(comp, frames, expr, prep=None):
    return asyncio.run(_dom(comp, frames, expr, prep))


@pytest.mark.neutral
def test_validation_messages():
    bad = comp_of(layer("cursor", {"path": [[0, 0.1], {"t": 1, "x": 0.2, "y": 0.2, "speed": 3}], "clicks": ["x"]}),
                  layer("particles", {"emitter": "image", "sprite": "glow", "bursts": [[1]], "colors": []}),
                  layer("route", {"points": [[200, 0], [1, 1]], "bounds": [0, 0, 1, 90], "projection": "mercator"}),
                  layer("device", {"device": "watch"}, children=[]),
                  layer("chart", {"data": {"labels": ["a"], "series": [{"values": [1]}]}, "chart": "pyramid"}),
                  layer("counter", {"style": "odometer"}),
                  layer("text", {"text": "x"}, chain=[entry("videoMatte", {"src": "input:m.mp4"})]))
    text = validate(bad).text()
    for want in ("layers[1].params.path[0]", "unknown waypoint field 'speed'", "clicks[0]", "needs emitter_image",
                 "bursts must be", "colors must be", "lon must be -180..180", "Web Mercator covers",
                 "'device' must be one of", "'chart' must be one of", "'style' must be one of",
                 "videoMatte works on video layers only"):
        assert want in text, (want, text)
    ok = comp_of(layer("cursor", {"path": [[0, 0.1, 0.1], {"t": 1, "x": 0.5, "y": 0.5, "easing": "easeOutBack"}],
                                  "clicks": [0.5, {"t": 1}]}),
                 layer("particles", {"preset": "snow"}), layer("callout", {"style": "spotlight"}, children=[]),
                 layer("route", {"points": [[2, 48], [5, 43]], "bounds": [-5, 41, 10, 52]}),
                 layer("device", {"device": "laptop"}, children=[layer("text", {"text": "hi"})]))
    assert validate(ok).ok, validate(ok).text()


def test_cursor_tip_follows_waypoints_and_clicks():
    path = [[0, 0.8, 0.8], [1, 0.25, 0.3], [2, 0.25, 0.3]]
    cur = layer("cursor", {"path": path, "clicks": [1.2], "shadow_color": "", "outline": "", "size": 0.08,
                           "ripple_color": "#ff0000", "easing": "linear"})
    f = frames_of(comp_of(cur), [0, 0.5, 1.0, 1.28, 1.9])
    tips = [bbox(near(x, (255, 255, 255)))[:2] for x in f]
    want = [(0.8 * W, 0.8 * H), (0.525 * W, 0.55 * H), (0.25 * W, 0.3 * H)]
    for (x, y), (wx, wy) in zip(tips[:3], want):
        assert abs(x - wx) <= 2 and abs(y - wy) <= 2, (tips, want)
    sizes = [bbox(near(x, (255, 255, 255)))[3] - bbox(near(x, (255, 255, 255)))[1] for x in f]
    assert sizes[3] < 0.95 * sizes[2], f"the pointer sinks on the click: {sizes}"
    red = [int(near(x, (255, 0, 0), 90).sum()) for x in f]
    assert red[2] == 0 and red[3] > 20 and red[4] == 0, f"ripple only after the click: {red}"


CALLOUT_EXPR = """(() => { const el = document.querySelector('[data-kind=callout]');
  const svg = el.querySelector('g'), paths = [...svg.querySelectorAll('path')];
  const t = el._title.getBoundingClientRect();
  const shoulder = paths[1] ? paths[1].getAttribute('d') : '';
  return {n: svg.children.length, paths: paths.map(p => [+p.getAttribute('stroke-dasharray').split(' ')[0], +p.getAttribute('stroke-dashoffset')]),
          title: [t.left, t.right, +getComputedStyle(el._title).opacity, el._title._words.map(w => +w.style.opacity)], shoulder}; })()"""


def test_cursor_casts_its_shadow_down_right():
    for style in ("arrow", "touch"):
        img, = frames_of(comp_of(layer("cursor", {"style": style, "path": [[0, 0.5, 0.4]], "size": 0.4, "color": "#ffffff",
                                                  "outline": "", "shadow_color": "#ff0000"})), [0])
        rgb = img[..., :3].astype(int)
        red, white = (rgb[..., 0] > 150) & (rgb[..., 1] < 60), rgb.min(-1) > 200
        assert red.sum() > 0.03 * white.sum(), style
        assert red.sum(0).nonzero()[0].mean() > white.sum(0).nonzero()[0].mean()
        assert bbox(red)[3] > bbox(white)[3]


def test_cursor_trail_fades_evenly():
    for color, top in (("#ffffff", 255), ("rgba(255,255,255,0.5)", 128)):
        img, = frames_of(comp_of(layer("cursor", {"path": [[0, 0.1, 0.5], [1, 0.9, 0.5]], "easing": "linear", "size": 0.01, "trail": 1.0,
                                                  "trail_width": 0.05, "trail_color": color, "shadow_color": ""})), [1.0])
        row = img[H // 2, int(0.12 * W):int(0.87 * W), 0].astype(int)
        assert np.diff(row).min() >= -2 and row[0] < 0.12 * top and 0.9 * top < row[-1] <= top + 2, (color, row[::10])


def test_callout_enters_in_order_and_shoulder_matches_title():
    c = layer("callout", {"target": [0.3, 0.7], "elbow": [0.5, 0.35], "text": "Three word title", "subtext": "sub",
                          "enter_duration": 1.0, "exit_duration": 0.5}, duration=3, children=[])
    fps = 30
    st = dom(comp_of(c), [1, 9, 18, 24, 30, 75, 89], CALLOUT_EXPR)
    drawn = [[1 - off / max(ln, 1e-9) for ln, off in s["paths"]] for s in st]
    lead = [d[0] if d else 0 for d in drawn]
    sh = [d[1] if len(d) > 1 else 0 for d in drawn]
    words = [s["title"][3] for s in st]
    assert lead[0] == 0 and 0 < lead[1] < 1 and lead[2] == 1, lead
    assert sh[1] == 0 and 0 < sh[2] < 1 and sh[4] == 1, sh
    first_word = [w[0] for w in words]
    assert first_word[1] == 0 and first_word[4] > 0, "text after the line"
    assert words[5] == [1, 1, 1], words[5]
    left, right = st[5]["title"][:2]
    x_end = float(st[5]["shoulder"].split("L")[-1].split(",")[0])
    assert abs(x_end - right) <= 2 and abs(left - 0.5 * W) <= 1, (x_end, left, right)
    assert lead[6] < 1 and sh[6] < 1, "exit runs the enter backwards"
    assert fps == 30


def test_callout_styles_render_and_lens_magnifies_children():
    dotty = layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.05, "fill": "#00ff00"},
                  chain=[entry("transform", {"x": 0.3, "y": 0.6})])
    imgs = {}
    for st in ("line", "bubble", "bracket", "box", "spotlight", "lens"):
        c = layer("callout", {"style": st, "target": [0.3, 0.6], "elbow": [0.7, 0.35], "zoom": 3, "lens_size": 0.15},
                  duration=3, children=[layer("group", {}, children=[dotty])] if st == "lens" else [])
        imgs[st] = frames_of(comp_of(dotty, c, bg="#203040"), [2.0])[0]
    base = frames_of(comp_of(dotty, bg="#203040"), [2.0])[0]
    for st, im in imgs.items():
        assert np.abs(im.astype(int) - base.astype(int)).mean() > 0.1, st
    assert near(imgs["spotlight"], (0x20, 0x30, 0x40), 6).mean() < 0.3, "spotlight dims the canvas"
    g = bbox(near(imgs["lens"][:, int(0.5 * W):], (0, 255, 0)))
    small = bbox(near(base, (0, 255, 0)))
    assert g and (g[2] - g[0]) > 2.5 * (small[2] - small[0]), (g, small)


def test_particles_are_seeded_and_frame_independent():
    p = {"preset": "confettiBurst", "x": 0.5, "y": 0.5, "seed": 3}
    comp = comp_of(layer("particles", p), duration=3)
    a = frames_of(comp, [0.5, 1.0, 1.5])
    b = frames_of(comp, [1.5, 1.0, 0.5])[::-1]
    assert all(np.array_equal(x, y) for x, y in zip(a, b)), "a frame does not depend on the frames before"
    c = frames_of(comp_of(layer("particles", {**p, "seed": 4}), duration=3), [1.0])[0]
    assert np.abs(c.astype(int) - a[1].astype(int)).mean() > 0.2, "another seed, other particles"
    cnt = dom(comp, [0, 15, 30, 89], "c2v.util.particlesAt(Object.assign(c2v.util.kindDefaults('layer','particles'),"
              "{preset:'confettiBurst',x:0.5,y:0.5,seed:3}),{W:640,H:360,t:c2v.state.frame/30,duration:3,node:{layer:{params:{x:0.5,y:0.5,seed:3,preset:'confettiBurst'}}}}).length/11")
    assert cnt[0] == 80 and cnt[1] == 80 and cnt[3] < 20, cnt
    rep = check_determinism(comp)
    assert rep["mismatches"] == [], rep


def test_particles_counts_emitters_and_presets():
    expr = ("(() => { const n = document.querySelector('[data-kind=particles]'); return null; })()")
    assert dom(comp_of(layer("particles", {"rate": 100})), [0], expr) == [None]
    for pr in ("confetti", "snow", "dust", "sparks", "bokeh", "embers", "starfield"):
        f = frames_of(comp_of(layer("particles", {"preset": pr, "y": 0.8 if pr == "sparks" else 0.5}), duration=4), [2.5])[0]
        assert (f.max(-1) > 40).sum() > 50, pr
    steady = {"rate": 50, "lifetime": 2, "lifetime_var": 0, "prewarm": 3, "spread": 360, "emitter": "box",
              "emitter_width": 0.5, "emitter_height": 0.5, "speed": 0.0, "fade_in": 0}
    js = ("c2v.util.particlesAt(Object.assign(c2v.util.kindDefaults('layer','particles'), %s), {W:640,H:360,t:1,"
          "duration:3,node:{layer:{params:{}}}}).length/11")
    import json
    assert dom(comp_of(), [0], js % json.dumps(steady))[0] == 100
    pts = dom(comp_of(), [0], "c2v.util.particlesAt(Object.assign(c2v.util.kindDefaults('layer','particles'), %s),"
              "{W:640,H:360,t:1,duration:3,node:{layer:{params:{}}}})" % json.dumps({**steady, "emitter": "ring",
                                                                                      "emitter_width": 0.5,
                                                                                      "emitter_height": 0.5}))[0]
    xy = np.array(pts).reshape(-1, 11)[:, :2]
    r = np.hypot((xy[:, 0] - 320) / (0.25 * W), (xy[:, 1] - 180) / (0.25 * H))
    assert np.allclose(r, 1, atol=1e-3), "ring emitter births on the outline"


def test_particles_additive_glow_is_brighter():
    base = {"rate": 400, "lifetime": 3, "prewarm": 3, "speed": 0, "emitter": "box", "emitter_width": 0.1,
            "emitter_height": 0.1, "sprite": "glow", "size": 0.06, "opacity": 0.3, "colors": ["#3060ff"]}
    n = frames_of(comp_of(layer("particles", base)), [1])[0]
    a = frames_of(comp_of(layer("particles", {**base, "blend": "add"})), [1])[0]
    assert a[170:190, 310:330].mean() > n[170:190, 310:330].mean() + 10


@pytest.mark.parametrize("preset", ["none", "dust"])
def test_an_animated_size_moves_every_living_particle(preset):
    grow = keyframes((0, 0.01), (1, 0.05), (2, 0.01))
    p = {"preset": preset, "emitter": "box", "emitter_width": 0.8, "emitter_height": 0.7, "rate": 8.0, "prewarm": 6.0, "lifetime": 6.0,
         "lifetime_var": 0.0, "speed": 0.0, "turbulence": 0.0, "fade_in": 0.0, "fade_out": 0.0, "colors": ["#ffffff"]}
    lyr = layer("particles", p, chain=[entry("animate", {"property": "params.size", "value": grow})])
    lit = [f[..., :3].astype(float).sum() for f in frames_of(comp_of(lyr), [0, 0.5, 1, 1.5, 1.9])]
    assert lit[2] > 1.5 * lit[1] > 3 * lit[0] and lit[2] > 1.5 * lit[3] > 3 * lit[4]


def test_particle_picture_keeps_its_transparency():
    import torch

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.particles import ParticlesLayer
    picture, mask = torch.zeros(1, 40, 40, 3), torch.ones(1, 40, 40)
    picture[:, 10:30, 10:30] = torch.tensor([1.0, 0.0, 0.0])
    mask[:, 10:30, 10:30] = 0
    lyr = ParticlesLayer.execute("none", 1, sprite_image=picture, sprite_mask=mask, rate=0.0, bursts="0: 1", speed=0.0, lifetime=3.0,
                                 lifetime_var=0.0, size=0.5, size_var=0.0, fade_in=0.0).result[0]
    img = frames_of(comp_of(lyr, bg="#ffffff"), [0.5])[0]
    red = near(img, (255, 0, 0), 30)
    assert red[H // 2, W // 2] and 0.4 * (H / 4) ** 2 < red.sum() < 1.6 * (H / 4) ** 2
    assert (red | near(img, (255, 255, 255), 30)).mean() > 0.99, "no black round the picture"


def test_device_screen_is_the_childrens_canvas_and_clips():
    fill = layer("shape", {"shape": "rect", "width": 1.0, "height": 1.0, "fill": "#ff0000"})
    over = layer("shape", {"shape": "rect", "width": 3.0, "height": 3.0, "fill": "#00ff00"},
                 chain=[entry("transform", {"x": 0.5, "y": 0.5})])
    for dev in ("phone", "tablet", "laptop", "browser", "monitor", "window"):
        d = layer("device", {"device": dev, "shadow": 0}, children=[fill])
        comp = comp_of(d, bg="#ffffff")
        g = dom(comp, [0], "(() => { const el = document.querySelector('[data-kind=device]'); const r = el._screen.getBoundingClientRect();"
                           " return [r.left, r.top, r.width, r.height]; })()")[0]
        img = frames_of(comp, [0])[0]
        red = bbox(near(img, (255, 0, 0), 30))
        assert abs(red[0] - g[0]) <= 1.5 and abs(red[2] + 1 - (g[0] + g[2])) <= 1.5, (dev, red, g)
        assert abs(red[1] - g[1]) <= 1.5 and abs(red[3] + 1 - (g[1] + g[3])) <= 1.5, (dev, red, g)
        big = frames_of(comp_of(layer("device", {"device": dev, "shadow": 0}, children=[over]), bg="#ffffff"), [0])[0]
        green = bbox(near(big, (0, 255, 0), 30))
        assert max(abs(a - b) for a, b in zip(green, red)) <= 1, (dev, green, red)
    phone = frames_of(comp_of(layer("device", {"device": "phone", "shadow": 0}, children=[fill]), bg="#ffffff"), [0])[0]
    x0, y0, x1, y1 = bbox(near(phone, (255, 0, 0), 30))
    assert not near(phone[y0:y0 + 2, x0:x0 + 2], (255, 0, 0), 30).any(), "rounded screen corners clip the content"


def test_device_accent_colours_the_details():
    for device in ("phone", "tablet", "laptop", "browser", "monitor", "window"):
        def shot(**p):
            return frames_of(comp_of(layer("device", {"device": device, "shadow": 0.0, **p}, children=[]), w=960, h=540), [0])[0]
        plain, pink = shot(), shot(accent="#ff00ff")
        m = near(pink, (255, 0, 255), 60)
        assert m.sum() > 10 and not near(plain, (255, 0, 255), 60).any(), device
        rest = np.abs(plain[..., :3].astype(int) - pink[..., :3]).max(-1) > 8
        assert rest.sum() < 2.5 * m.sum(), device


def test_device_tilts_with_transform_perspective():
    d = layer("device", {"device": "browser", "width": 0.6}, children=[layer("background", {"fill": "#ff0000"})],
              chain=[entry("transform", {"perspective": 2, "rotation_y": 25})])
    img = frames_of(comp_of(d, bg="#ffffff"), [0])[0]
    m = near(img, (255, 0, 0), 30)
    cols = np.nonzero(m.any(0))[0]
    left, right = m[:, cols[2]].sum(), m[:, cols[-3]].sum()
    assert abs(left - right) > 10, (left, right)


def test_route_draws_along_the_projected_points():
    b = [-10, 35, 30, 60]
    pts = [[-3.7, 40.4], [2.35, 48.86], [13.4, 52.5], [21.0, 52.2]]
    py = [project(lo, la, b, "mercator") for lo, la in pts]
    r = layer("route", {"points": pts, "bounds": b, "projection": "mercator", "smooth": False, "marker": "none",
                        "draw_duration": 2, "easing": "linear", "line_color": "#ffff00", "line_width": 0.01})
    f = frames_of(comp_of(r), [0.5, 1.0, 2.5])
    lit = [int(near(x, (255, 255, 0)).sum()) for x in f]
    assert 0 < lit[0] < lit[1] < lit[2], lit
    for (x, y) in py:
        assert near(f[2][int(y * H) - 2:int(y * H) + 3, int(x * W) - 2:int(x * W) + 3], (255, 255, 0)).any(), (x, y)
    st = dom(comp_of(layer("route", {"points": pts, "bounds": b, "smooth": False, "progress": 1})), [0],
             "document.querySelector('[data-kind=route]')._state")[0]
    end = project(*pts[-1], b)
    assert abs(st["head"][0] - end[0] * W) < 0.01 and abs(st["head"][1] - end[1] * H) < 0.01


def test_regions_are_cut_at_their_box():
    land = layer("regions", {"shapes": [{"id": "a", "d": "M-2,-2L3,-2L3,3L-2,3Z"}], "width": 0.5, "height": 0.25,
                             "fill": "#ff0000", "stroke_color": ""}, chain=[entry("transform", {"x": 0.4, "y": 0.5})])
    img, = frames_of(comp_of(land), [0])
    want = (0.15 * W, 0.375 * H, 0.65 * W - 1, 0.625 * H - 1)
    assert np.abs(np.subtract(bbox(near(img, (255, 0, 0))), want)).max() <= 1


def test_counter_roll_stays_in_cells_and_settles():
    c = layer("counter", {"from": 1, "to": 9, "digits": 2, "style": "roll", "count_duration": 0.8, "easing": "linear",
                          "size": 0.2, "color": "#ffffff"})
    comp = comp_of(c)
    cells = dom(comp, [0], "[...document.querySelectorAll('.c2v-digit')].map(c => { const r = c.getBoundingClientRect(); return [r.top, r.bottom]; })")[0]
    top, bot = min(c[0] for c in cells), max(c[1] for c in cells)
    f = frames_of(comp, [0, 0.4, 0.45, 0.9, 1.5])
    for x in f:
        ys = np.nonzero((x.max(-1) > 60).any(1))[0]
        assert ys.min() >= top - 1 and ys.max() <= bot + 1, (ys.min(), ys.max(), top, bot)
    assert np.array_equal(f[3], f[4]), "still after the count"
    txt = dom(comp, [0, 27], "[...document.querySelectorAll('.c2v-strip')].map(s => s.style.transform)")
    ys = [[float(s[11:-3]) for s in row] for row in txt]
    ch = -ys[0][1]
    assert ys[0][0] == 0 and ys[1][0] == 0 and abs(ys[1][1] + 9 * ch) < 0.01, ys


def test_counter_flap_and_padding_are_deterministic():
    comp = comp_of(layer("counter", {"from": 1200, "to": 24000, "style": "flap", "count_duration": 2, "size": 0.12},
                         chain=[entry("transform", {"y": 0.3})]),
                   layer("counter", {"from": 0, "to": 7, "digits": 3, "count_duration": 0.1, "size": 0.1},
                         chain=[entry("transform", {"y": 0.75})]))
    rep = check_determinism(comp)
    assert rep["mismatches"] == [], rep
    t = dom(comp, [60], "[...document.querySelectorAll('[data-kind=counter]')].map(e => e.querySelector('.c2v-flap-bottom') ? [...e.querySelectorAll('.c2v-flap-bottom .c2v-glyph')].map(g => g.textContent).join('') : e.textContent)")[0]
    assert t[0] == "24000", t
    assert t[1] == "007", t


def test_chart_highlight_tooltip_points_at_the_bar_top():
    d = {"labels": [f"M{i}" for i in range(1, 13)], "series": [{"name": "s", "values": [3, 5, 4, 6, 8, 7, 9, 12, 10, 8, 6, 7]}]}
    c = layer("chart", {"data": d, "highlight": 7, "highlight_at": 1.0, "entrance_duration": 0.5, "width": 0.8,
                        "height": 0.7, "values": False})
    comp = comp_of(c)
    tip = dom(comp, [20, 60], "(() => { const n = document.querySelector('[data-kind=chart]'); const t = document.querySelector('.c2v-tooltip path');"
                              " const bars = [...n.querySelectorAll('svg > g > path')]; const b = bars[7].getBBox(); const r = n.getBoundingClientRect();"
                              " return [!!t, b.x + b.width / 2, b.y, t && t.getBoundingClientRect().bottom - r.top, t && (t.getBoundingClientRect().left + t.getBoundingClientRect().right) / 2 - r.left,"
                              " bars.map(p => +p.getAttribute('opacity'))]; })()")
    assert tip[0][0] is False and tip[1][0] is True
    _, bx, by, ty, tx, ops = tip[1]
    assert abs(tx - bx) < 3 and abs(ty - by) < 3, tip[1]
    assert ops[7] == 1 and max(o for i, o in enumerate(ops) if i != 7) < 0.5


def test_chart_segments_light_round_value_cells_and_new_kinds_render():
    d = {"labels": ["a", "b", "c", "d"], "series": [{"name": "s", "values": [40, 25, 20, 15]}]}
    c = layer("chart", {"data": d, "chart": "segments", "max": 100, "cells": 20, "entrance": "count",
                        "entrance_duration": 2, "easing": "linear"})
    comp = comp_of(c)
    rows = dom(comp, [15, 45, 70], "(() => { const cs = [...document.querySelectorAll('.c2v-cell')]; const out = [];"
                                   " for (let i = 0; i < cs.length; i += 20) out.push(cs.slice(i, i + 20).filter(c => c.classList.contains('lit')).length);"
                                   " const txt = [...document.querySelectorAll('[data-kind=chart] text')].map(t => t.textContent).filter(t => /^\\d/.test(t));"
                                   " return [out, txt]; })()")
    for lit, txt in rows:
        assert lit == [round(float(v) * 20 / 100) for v in txt], (lit, txt)
    assert rows[-1][1] == ["40", "25", "20", "15"]
    for kind in ("stacked", "gauge", "radar"):
        dd = {"labels": ["a", "b", "c", "d"], "series": [{"name": "x", "values": [4, 3, 5, 2]}, {"name": "y", "values": [1, 2, 1, 3]}]}
        f = frames_of(comp_of(layer("chart", {"data": dd, "chart": kind, "max": 10 if kind != "stacked" else None} if kind != "stacked" else {"data": dd, "chart": kind})), [2.0])[0]
        assert (f.max(-1) > 60).sum() > 500, kind


def test_all_new_kinds_are_deterministic():
    app = layer("group", {}, children=[layer("background", {"fill": "#3a86ff"}),
                                       layer("text", {"text": "App", "size": 0.2})])
    comp = comp_of(
        layer("particles", {"preset": "snow"}), layer("particles", {"preset": "sparks", "x": 0.2, "y": 0.9}),
        layer("device", {"device": "browser", "width": 0.4, "reflection": 0.3}, children=[app],
              chain=[entry("transform", {"x": 0.3, "y": 0.4, "perspective": 2, "rotation_y": 12})]),
        layer("cursor", {"path": [[0, 0.9, 0.9], [1.5, 0.3, 0.4]], "clicks": [1.6], "trail": 0.3}),
        layer("callout", {"style": "line", "target": [0.3, 0.4], "elbow": [0.6, 0.2], "subtext": "x"}, children=[]),
        layer("route", {"points": [[0, 0], [10, 10], [20, 0]], "bounds": [-5, -5, 25, 15], "stops": [[10, 10, "B"]]}),
        layer("counter", {"to": 999, "style": "roll", "size": 0.08}, chain=[entry("transform", {"x": 0.8, "y": 0.8})]),
        layer("chart", {"data": {"labels": ["a", "b"], "series": [{"name": "s", "values": [3, 4]}]}, "chart": "gauge",
                        "width": 0.2, "height": 0.3}, chain=[entry("transform", {"x": 0.85, "y": 0.3})]))
    rep = check_determinism(comp)
    assert rep["mismatches"] == [], rep


def test_custom_effect_reads_an_image_param(resolver):
    from PIL import Image
    im = np.zeros((90, 160, 3), np.uint8)
    im[:, :80] = (255, 0, 0)
    im[:, 80:] = (0, 0, 255)
    Image.fromarray(im).save(resolver.roots["input"] / "pic.png")
    shader = {"glsl": "vec4 effect(sampler2D tex, vec2 uv, vec2 res) { return texture2D(u_pic, uv) * texture2D(tex, uv).a; }",
              "params": {"pic": {"type": "image"}}}
    box = layer("shape", {"shape": "rect", "width": 0.5, "height": 0.5, "fill": "#ffffff"},
                chain=[entry("effect", {"name": "custom", "shader": shader, "pic": "input:pic.png"})])
    comp = comp_of(box)
    assert validate(comp, media_exists=resolver.exists).ok, validate(comp).text()
    bad = comp_of(layer("shape", {}, chain=[entry("effect", {"name": "custom", "shader": shader, "pic": "pic.png"})]))
    assert "must be a media reference" in validate(bad).text()
    img = frames_of(comp, [0], resolver=resolver)[0]
    left, right = img[180, W // 2 - 60], img[180, W // 2 + 60]
    assert left[0] > 200 and left[2] < 40 and right[2] > 200 and right[0] < 40, (left, right)
