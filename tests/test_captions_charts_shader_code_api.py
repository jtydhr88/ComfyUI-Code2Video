from __future__ import annotations

import numpy as np
import pytest

from tests.comfy_server import ComfyServer
from tests.layer_fixtures import write_lottie
from tests.media_fixtures import make_image
from tests.test_api_workflows import EXAMPLES, decode, run_example

BOTH_BACKENDS = True


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    make_image(media / "c2v_test_image.png")
    write_lottie(media / "c2v_test_lottie.json")
    for f in media.iterdir():
        srv.upload(f)
    yield srv


def mask(img, rgb, tol=40):
    return (np.abs(img.astype(int) - np.array(rgb)).max(-1) < tol)


def ink(img, thr=200):
    return img.min(-1) > thr


def centroid_x(m):
    xs = np.nonzero(m)[1]
    return xs.mean() if len(xs) else None


def render(comfy, name, tmp_path, w, h, n):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (w, h) and len(frames) == n and info["codec"] == "h264"
    print(f"{name}: {wall:.1f}s wall")
    return hist, frames


def test_captions_example(comfy, tmp_path):
    _, f = render(comfy, "captions_karaoke", tmp_path, 960, 540, 90)
    bottom = slice(int(0.7 * 540), 540)
    assert ink(f[3][bottom]).sum() < 20, "nothing before the first word (0.2 s)"
    yellow = [int(mask(f[i][bottom], (255, 214, 10)).sum()) for i in (12, 39, 75)]
    assert ink(f[12][bottom]).sum() > 200 and yellow[0] > 30, yellow
    assert yellow[1] > 2 * yellow[0], f"karaoke fills as words are spoken: {yellow}"
    top = slice(0, int(0.35 * 540))
    cyan = [int(mask(f[i][top], (127, 233, 255)).sum()) for i in (5, 20, 75)]
    assert cyan[0] < 10 and cyan[1] > 50 and cyan[2] > 50, cyan


def test_chart_example(comfy, tmp_path):
    _, f = render(comfy, "chart_bars", tmp_path, 960, 540, 90)
    blue = [int(mask(x, (76, 201, 240)).sum()) for x in (f[0], f[15], f[60])]
    assert blue[0] < 300 < blue[1] < blue[2], blue
    region = (slice(int(0.25 * 540), int(0.75 * 540)), slice(int(0.6 * 960), 960))
    green = [int(mask(x[region], (6, 214, 160)).sum()) for x in (f[20], f[45], f[89])]
    assert green[0] == 0 and 0 < green[1] < green[2], green


def test_counter_example(comfy, tmp_path):
    _, f = render(comfy, "counter", tmp_path, 960, 540, 90)
    top, low = slice(int(0.3 * 540), int(0.5 * 540)), slice(int(0.6 * 540), int(0.85 * 540))
    d = lambda a, b, r: np.abs(f[a][r].astype(int) - f[b][r].astype(int)).mean()  # noqa: E731
    assert d(10, 20, top) > 0.5 and d(62, 89, top) < 0.3, "the top count runs for 2 s, then holds"
    assert d(62, 89, low) > 0.5, "the bottom count is linear over the whole layer"


def test_lottie_example(comfy, tmp_path):
    hist, f = render(comfy, "lottie", tmp_path, 960, 540, 90)
    red = lambda x: mask(x[:, :int(0.75 * 960)], (255, 26, 26), 60)  # noqa: E731
    xs = [centroid_x(red(f[i])) for i in (0, 30, 59, 60)]
    assert xs[0] < xs[1] < xs[2] and abs(xs[3] - xs[0]) < 6, xs
    corner = (slice(0, int(0.45 * 540)), slice(int(0.75 * 960), 960))
    assert mask(f[10][corner], (255, 26, 26), 60).sum() > 50 and mask(f[80][corner], (255, 26, 26), 60).sum() == 0


def test_shader_example(comfy, tmp_path):
    _, f = render(comfy, "shader", tmp_path, 960, 540, 90)
    assert np.abs(f[0].astype(int) - f[45].astype(int)).mean() > 1
    tex = (slice(int(0.15 * 540), int(0.55 * 540)), slice(int(0.15 * 960), int(0.45 * 960)))
    assert mask(f[30][tex], (230, 80, 120)).sum() > 500, "u_image0 from the LoadImage input"
    ring = (slice(int(0.15 * 540), int(0.65 * 540)), slice(int(0.6 * 960), int(0.9 * 960)))
    assert mask(f[30][ring], (255, 204, 51), 60).sum() > 100, "Shadertoy mainImage source"


@pytest.mark.chrome_only
def test_code_layer_example(comfy, tmp_path):
    _, f = render(comfy, "code_layer", tmp_path, 960, 540, 90)
    knot = (slice(100, 440), slice(120, 520))
    bg = np.array([13, 27, 42])
    lit = [np.abs(x[knot].astype(int) - bg).max(-1) > 40 for x in (f[0], f[89])]
    assert lit[0].sum() > 5000 and lit[1].sum() > 5000
    r0, r1 = f[0][knot][lit[0]][:, 0].mean(), f[89][knot][lit[1]][:, 0].mean()
    assert r1 > r0 + 30, f"params color keyframes cyan -> pink: red {r0:.0f} -> {r1:.0f}"
    right = (slice(30, 330), slice(int(0.62 * 960), 960))
    assert mask(f[30][right], (230, 80, 120)).sum() > 300, "the image asset drawn by the HTML code layer"


def test_data_explainer_example(comfy, tmp_path):
    hist, f = render(comfy, "data_explainer", tmp_path, 1280, 720, 180)
    report = hist["outputs"]["21"]["text"][0]
    assert report.startswith("OK"), report
    assert len(hist["outputs"]["22"]["images"]) == 1
    yellow = int(mask(f[90][int(0.8 * 720):], (255, 209, 102)).sum())
    assert yellow > 50, "the spoken caption word is highlighted"
    counter = (slice(int(0.38 * 720), int(0.54 * 720)), slice(int(0.68 * 1280), 1280))
    assert mask(f[179][counter], (255, 209, 102)).sum() > 500
    assert np.abs(f[150][counter].astype(int) - f[179][counter].astype(int)).mean() < 2
    blue = [int(mask(x, (76, 201, 240)).sum()) for x in (f[15], f[50], f[120])]
    assert blue[0] < blue[1] < blue[2], blue


@pytest.mark.neutral
def test_examples_are_listed():
    names = {p.stem for p in EXAMPLES.glob("*.json")}
    assert {"captions_karaoke", "chart_bars", "counter", "lottie", "shader", "code_layer", "data_explainer"} <= names
