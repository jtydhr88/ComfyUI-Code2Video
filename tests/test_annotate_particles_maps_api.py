from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.bench_media import write_bench_media
from tests.comfy_server import ComfyServer
from tests.media_fixtures import make_image, make_video
from tests.test_api_workflows import decode, run_example

BOTH_BACKENDS = True


def make_map(path, w=960, h=540):
    im = Image.new("RGB", (w, h), (24, 52, 82))
    d = ImageDraw.Draw(im)
    for box in [(60, 260, 420, 520), (300, 40, 760, 380), (600, 200, 940, 520)]:
        d.ellipse(box, fill=(52, 84, 70))
    for x in range(0, w, 80):
        d.line([(x, 0), (x, h)], fill=(40, 70, 100), width=1)
    for y in range(0, h, 80):
        d.line([(0, y), (w, y)], fill=(40, 70, 100), width=1)
    im.save(path)


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    make_video(media / "c2v_test_video.mp4")
    make_image(media / "c2v_test_image.png")
    make_map(media / "c2v_test_map.png")
    write_bench_media(media)
    for f in media.iterdir():
        srv.upload(f)
    yield srv


def near(img, rgb, tol=40):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def render(comfy, name, tmp_path, n, w=960, h=540):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (w, h) and len(frames) == n and info["codec"] == "h264"
    print(f"{name}: {wall:.1f}s wall")
    return hist, frames


def changes(frames, a, b, region=np.s_[:, :]):
    return np.abs(frames[a][region].astype(int) - frames[b][region].astype(int)).mean()


def test_cursor_callout_example(comfy, tmp_path):
    hist, f = render(comfy, "cursor_callout", tmp_path, 120)
    assert hist["outputs"]["11"]["text"][0].startswith("OK")
    white = [np.argwhere(near(x, (255, 255, 255), 30)) for x in (f[0], f[30], f[45])]
    assert white[0][:, 0].min() > 0.8 * 540, "the pointer starts bottom right"
    blue = (slice(int(0.55 * 540), int(0.69 * 540)), slice(int(0.23 * 960), int(0.37 * 960)))
    assert near(f[33][blue], (255, 255, 255), 30).sum() > 20, "on the button at the click"
    title = (slice(int(0.18 * 540), int(0.3 * 540)), slice(int(0.55 * 960), int(0.85 * 960)))
    ink = [int((x[title].min(-1) > 180).sum()) for x in (f[40], f[75], f[119])]
    assert ink[0] < 30 and ink[1] > 200, ink
    assert f[60][:, :].mean() < f[100][:, :].mean() - 1, "the spotlight dims the canvas while on"


def test_particles_example(comfy, tmp_path):
    _, f = render(comfy, "particles", tmp_path, 90)
    assert changes(f, 10, 11) > 0.1, "particles move every frame"
    mid = (slice(150, 400), slice(330, 630))
    colour = [int((f[i][mid].max(-1) - f[i][mid].min(-1) > 80).sum()) for i in (25, 35, 60)]
    assert colour[0] < colour[1], f"the confetti burst at 1 s: {colour}"


def test_device_mockup_example(comfy, tmp_path):
    _, f = render(comfy, "device_mockup", tmp_path, 60)
    last = f[-1]
    purple = near(last, (100, 95, 240), 70)
    ys, xs = np.nonzero(purple[:, :700])
    assert len(xs) > 10000
    assert changes(f, 5, 20, np.s_[:, :700]) > 1 and changes(f, 50, 59, np.s_[:, :700]) < 0.3, "turns, then rests"
    phone = (slice(100, 440), slice(720, 860))
    assert near(last[phone], (230, 80, 120), 40).sum() > 1000, "the IMAGE fills the phone screen"


def test_route_map_example(comfy, tmp_path):
    from code2video.kinds.route import project
    _, f = render(comfy, "route_map", tmp_path, 90)
    gold = [int(near(x, (255, 209, 102), 50).sum()) for x in (f[5], f[30], f[80])]
    assert gold[0] < gold[1] < gold[2], gold
    for lon, lat in ((-9.14, 38.72), (2.35, 48.86)):
        x, y = project(lon, lat, [-12, 35, 20, 56], "mercator")
        win = f[85][int(y * 540) - 6:int(y * 540) + 7, int(x * 960) - 6:int(x * 960) + 7]
        assert near(win, (255, 209, 102), 60).any(), (lon, lat)


def test_counter_chart_extras_example(comfy, tmp_path):
    _, f = render(comfy, "counter_chart_extras", tmp_path, 90)
    roll = (slice(int(0.1 * 540), int(0.3 * 540)), slice(0, int(0.3 * 960)))
    assert changes(f, 5, 15, roll) > 0.5 and changes(f, 30, 89, roll) < 0.05
    bars = (slice(0, int(0.5 * 540)), slice(int(0.48 * 960), 960))
    gold = [int(near(x[bars], (255, 209, 102), 40).sum()) for x in (f[20], f[60])]
    assert gold[0] < 20 and gold[1] > 1000, f"the highlight comes in at 1.2 s: {gold}"
    box = (slice(0, int(0.12 * 540)), slice(int(0.75 * 960), 960))
    assert (f[60][box].min(-1) > 235).sum() > 3 * (f[20][box].min(-1) > 235).sum() + 100, "the tooltip"


def test_handoff_example(comfy, tmp_path):
    hist, f = render(comfy, "handoff", tmp_path, 90)
    vid = (slice(int(0.06 * 540), int(0.54 * 540)), slice(int(0.03 * 960), int(0.51 * 960)))
    mag = [near(x[vid], (255, 0, 255), 60).mean() for x in (f[0], f[45])]
    assert all(m > 0.4 for m in mag), f"the matte (red channel) hides the dark video background: {mag}"
    bar = [near(x[vid], (250, 200, 40), 60).sum() for x in (f[0], f[45])]
    assert all(b > 300 for b in bar), "the bright bar stays"
    slide = (slice(int(0.12 * 540), int(0.48 * 540)), slice(int(0.57 * 960), int(0.93 * 960)))
    pink = [near(x[slide], (230, 80, 120), 50).mean() for x in (f[10], f[80])]
    assert pink[0] > 0.3 and pink[1] < 0.05, f"slideshow: image, then its inverted copy: {pink}"
    assert len(hist["outputs"]["24"]["images"]) == 3 and len(hist["outputs"]["23"]["images"]) == 3
    comp_txt = json.dumps(hist["outputs"])
    assert "c2v" in comp_txt


def test_render_layer_alpha_conventions(comfy, tmp_path):
    def run(alpha):
        prompt = {
            "1": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", "fill": "#ffffff", "width": 1.0, "height": 1.0}},
            "2": {"class_type": "C2V_Transform", "inputs": {"target": ["1", 0], "opacity": 0.5}},
            "3": {"class_type": "C2V_RenderLayer", "inputs": {"source": ["2", 0], "width": 64, "height": 64, "fps": 10,
                                                              "start": 0, "end": 0.1, "alpha": alpha}},
            "4": {"class_type": "PreviewImage", "inputs": {"images": ["3", 0]}},
            "5": {"class_type": "MaskToImage", "inputs": {"mask": ["3", 1]}},
            "6": {"class_type": "PreviewImage", "inputs": {"images": ["5", 0]}}}
        h = comfy.run(prompt)
        assert h["status"]["status_str"] == "success", h["status"]["messages"]
        img = np.asarray(Image.open(comfy.download(h["outputs"]["4"]["images"][0], tmp_path / f"{alpha}.png")))
        m = np.asarray(Image.open(comfy.download(h["outputs"]["6"]["images"][0], tmp_path / f"{alpha}-m.png")))
        return img[32, 32, 0], m[32, 32, 0]
    straight, premul = run("straight"), run("premultiplied")
    assert abs(int(straight[0]) - 255) <= 1 and abs(int(straight[1]) - 128) <= 2, straight
    assert abs(int(premul[0]) - 128) <= 2 and premul[1] == straight[1], premul
