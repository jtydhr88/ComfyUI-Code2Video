from __future__ import annotations

import numpy as np
import pytest

from tests.comfy_server import ComfyServer
from tests.media_fixtures import make_image, make_video, read_code
from tests.test_api_workflows import EXAMPLES, decode, run_example

BOTH_BACKENDS = True

FAMILY = sorted(p.stem for p in EXAMPLES.glob("anim_*.json"))


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    make_video(media / "c2v_test_video.mp4")
    make_image(media / "c2v_test_image.png")
    for f in media.iterdir():
        srv.upload(f)
    yield srv


def run(comfy, name, tmp_path, w=640, h=360, n=90, moving=0.5):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    assert info["codec"] == "h264" and info["pix_fmt"] == "yuv420p"
    assert (info["width"], info["height"]) == (w, h) and len(frames) == n
    means = np.array([f.mean() for f in frames])
    assert (means > 8).mean() > 0.95, f"dark frames: {np.flatnonzero(means <= 8)[:10]}"
    diffs = np.array([np.abs(a.astype(np.int16) - b.astype(np.int16)).mean() for a, b in zip(frames, frames[1:])])
    assert (diffs > 0.05).mean() > moving, f"only {(diffs > 0.05).mean():.2f} of the frames change"
    print(f"{name}: {wall:.1f}s wall")
    return frames


def centroid(img, rgb, tol=40):
    m = (np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol)
    ys, xs = np.nonzero(m)
    return (xs.mean() / img.shape[1], ys.mean() / img.shape[0], int(m.sum())) if len(xs) else (None, None, 0)


def ink(img, rows, thr=170):
    return float((img[rows, :, :3].min(-1) > thr).mean())


@pytest.mark.neutral
def test_every_family_example_is_checked():
    assert set(FAMILY) == {f"anim_{n}" for n in ("oscillator", "spring", "value_math", "text_animator", "stagger",
                                                   "time_remap", "motion_path", "camera", "kinetic_typography",
                                                   "logo_path_spring")}


def test_oscillator(comfy, tmp_path):
    f = run(comfy, "anim_oscillator", tmp_path)
    ys = [centroid(f[i], (255, 107, 107))[1] for i in (0, 8, 22, 30)]
    assert abs(ys[0] - 0.5) < 0.03 and ys[1] > 0.75 and ys[2] < 0.25 and abs(ys[3] - 0.5) < 0.03, ys
    xs = [centroid(f[i], (255, 209, 102))[0] for i in range(0, 90, 10)]
    assert np.std(xs) > 0.01, xs


def test_spring(comfy, tmp_path):
    f = run(comfy, "anim_spring", tmp_path)
    size = [centroid(f[i], (255, 209, 102))[2] for i in (8, 14, 89)]
    assert size[0] == 0 and size[1] > size[2] * 1.1 and size[2] > 0, size
    xs = [centroid(f[i], (76, 201, 240))[0] for i in (6, 40, 89)]
    assert abs(xs[0] - 0.55) < 0.02 and abs(xs[1] - 0.85) < 0.04 and abs(xs[2] - 0.75) < 0.02, xs


def test_value_math(comfy, tmp_path):
    f = run(comfy, "anim_value_math", tmp_path)
    row = slice(int(0.72 * 360), int(0.78 * 360))
    widths = [float((np.abs(f[i][row, :, :3].astype(int) - (181, 23, 158)).max(-1) < 40).any(0).mean()) for i in (22, 32, 52)]
    assert abs(widths[0] - 0.6) < 0.03 and widths[1] < 0.1 and abs(widths[2] - 0.6) < 0.03, widths


def test_text_animator(comfy, tmp_path):
    f = run(comfy, "anim_text_animator", tmp_path, moving=0.35)
    top, mid, low = slice(int(0.18 * 360), int(0.32 * 360)), slice(int(0.45 * 360), int(0.55 * 360)), \
        slice(int(0.68 * 360), int(0.9 * 360))
    assert ink(f[0], top) < 0.002 and ink(f[45], top) > 0.01
    assert ink(f[89], top) < ink(f[45], top) * 0.5, "the fade-out runs at the end"
    m = [np.nonzero((f[i][mid, :, :3].astype(int) - (255, 209, 102)).__abs__().max(-1).min(0) < 50)[0] for i in (6, 45)]
    assert len(m[0]) and len(m[1]) and m[0].min() > m[1].min() + 40, "centre words come before the outer ones"
    assert ink(f[3], low, 120) < ink(f[60], low, 120)


def test_stagger(comfy, tmp_path):
    f = run(comfy, "anim_stagger", tmp_path, moving=0.25)
    col = lambda img, x: centroid(img[:, int((x - 0.04) * 640):int((x + 0.04) * 640)], (6, 214, 160))[2]  # noqa: E731
    assert col(f[9], 0.5) > 0 and centroid(f[9], (239, 71, 111))[2] == 0, "centre first, outer ones later"
    assert centroid(f[60], (239, 71, 111))[2] > 0 and centroid(f[60], (155, 93, 229))[2] > 0
    words = slice(int(0.8 * 360), int(0.9 * 360))
    assert ink(f[40], words) < 0.001 < ink(f[60], words)
    width = lambda img: np.ptp(np.nonzero((img[words, :, :3].min(-1) > 170).any(0))[0])  # noqa: E731
    assert width(f[50]) > width(f[58]) * 1.15 and width(f[65]) > width(f[73]) * 1.15


def test_time_remap(comfy, tmp_path):
    f = run(comfy, "anim_time_remap", tmp_path)
    codes = [read_code(x) for x in f]
    wrong = [(i, c) for i, c in enumerate(codes) if c != 89 - i]
    assert not wrong, f"reversed video shows the wrong source frame: {wrong[:8]}"
    xs = [centroid(f[i], (255, 0, 255), 40)[0] for i in (30, 45, 89)]
    want = 0.1 + 0.8 * 2.5 / 3
    assert abs(xs[0] - want) < 0.02 and abs(xs[1] - want) < 0.02 and abs(xs[2] - (0.1 + 0.8 * 2.5 / 30 / 3)) < 0.02, xs


def test_motion_path(comfy, tmp_path):
    f = run(comfy, "anim_motion_path", tmp_path)
    pts = [centroid(f[i], (255, 159, 28)) for i in (0, 45, 89)]
    assert abs(pts[0][0] - 0.1) < 0.03 and abs(pts[0][1] - 0.8) < 0.04, pts
    assert abs(pts[1][0] - 0.5) < 0.03 and pts[1][1] < 0.3, pts
    assert abs(pts[2][0] - 0.9) < 0.04 and abs(pts[2][1] - 0.8) < 0.05, pts
    loop = [centroid(f[i], (46, 196, 182)) for i in (0, 89)]
    assert abs(loop[0][0] - 0.15) < 0.03 and abs(loop[1][0] - 0.15) < 0.06, loop


def test_camera(comfy, tmp_path):
    f = run(comfy, "anim_camera", tmp_path)
    near = [centroid(f[i], (247, 37, 133))[0] for i in (0, 89)]
    far = [centroid(f[i], (67, 97, 238))[0] for i in (0, 89)]
    dn, df = near[0] - near[1], far[0] - far[1]
    assert dn > 0.15 and 0.35 < df / dn < 0.65, (near, far)


def test_kinetic_typography(comfy, tmp_path):
    f = run(comfy, "anim_kinetic_typography", tmp_path, 960, 540, 120)
    rows = slice(int(0.2 * 540), int(0.8 * 540))
    a, b, c = ink(f[2], rows), ink(f[40], rows), ink(f[100], rows, 120)
    assert a < b < c or (a < 0.002 and c > b * 0.8), (a, b, c)


def test_logo_path_spring(comfy, tmp_path):
    f = run(comfy, "anim_logo_path_spring", tmp_path, 960, 540, 120, moving=0.3)
    end = [centroid(f[i], (230, 80, 120), 30) for i in (100, 119)]
    assert abs(end[0][0] - 0.5) < 0.03 and abs(end[0][1] - 0.45) < 0.04, end
    assert abs(end[0][0] - end[1][0]) < 0.004 and abs(end[0][2] - end[1][2]) < end[1][2] * 0.03, "settled"
    early = centroid(f[8], (230, 80, 120), 30)
    assert early[2] == 0 or early[0] < end[0][0] - 0.05, early
