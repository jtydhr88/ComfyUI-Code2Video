from __future__ import annotations

import pytest
import os
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from tests.test_api_workflows import EXAMPLES, comfy, decode, run_example  # noqa: F401

BOTH_BACKENDS = True

FAMILY = sorted(p.stem for p in EXAMPLES.glob("shapes_*.json"))


def keep(path: Path, frames: list[np.ndarray], picks=None) -> None:
    if not os.environ.get("C2V_KEEP"):
        return
    d = Path(os.environ["C2V_KEEP"])
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(path, d / path.name)
    picks = picks or np.linspace(0, len(frames) - 1, 12).round().astype(int)
    h, w = frames[0].shape[:2]
    sheet = Image.new("RGB", (w * 4, h * ((len(picks) + 3) // 4)))
    for k, i in enumerate(picks):
        sheet.paste(Image.fromarray(frames[i]), ((k % 4) * w, (k // 4) * h))
    sheet.save(d / (path.stem + ".jpg"), quality=88)


def run(comfy, name, tmp_path, w=640, h=360, n=90):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    keep(path, frames)
    assert info["codec"] == "h264" and (info["width"], info["height"]) == (w, h) and len(frames) == n
    check = next((k for k, v in prompt.items() if v["class_type"] == "C2V_CheckComposition"), None)
    if check:
        assert hist["outputs"][check]["text"][0].startswith("OK"), hist["outputs"][check]["text"][0]
    print(f"{name}: {wall:.1f}s wall")
    return frames


def near(f, rgb, tol=40):
    return np.abs(f[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def box(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


@pytest.mark.neutral
def test_every_family_example_is_checked():
    assert set(FAMILY) == {f"shapes_{n}" for n in ("trim_draw", "morph_gooey", "text_style", "text_path_3d",
                                                    "layout", "anchor", "repeater_echo")}


def test_trim_draw(comfy, tmp_path):
    f = run(comfy, "shapes_trim_draw", tmp_path)
    top = slice(0, 180)
    warm = [int((f[i][top, :320, 0] > 150).sum() - (f[i][top, :320, 2] > 150).sum()) for i in range(0, 90, 6)]
    assert warm[0] < 20 and warm[-1] > 1000 and abs(warm[9] - warm[-1]) < 20, warm
    assert all(b >= a - 15 for a, b in zip(warm, warm[1:])), f"the curve grows: {warm}"
    cyan = [int(near(f[i][top, 330:], (127, 233, 255), 60).sum()) for i in (0, 18, 45)]
    assert cyan[0] < 10 < cyan[1] < cyan[2], cyan
    a, b = near(f[50][top, 330:], (127, 233, 255), 60), near(f[80][top, 330:], (127, 233, 255), 60)
    assert (a ^ b).sum() > 100, "dashes march"
    gold = [int(near(f[i][200:], (255, 209, 102), 60).sum()) for i in (0, 30, 60, 89)]
    assert gold[0] < 10 < gold[1] < gold[2] < gold[3], gold


def test_morph_gooey(comfy, tmp_path):
    f = run(comfy, "shapes_morph_gooey", tmp_path)
    red = [near(f[i][:, :320], (230, 57, 70), 50) for i in (0, 39, 89)]
    areas = [int(m.sum()) for m in red]
    assert areas[0] > areas[1] > areas[2] > 2000, areas
    b0, b1 = box(red[0]), box(red[1])
    assert abs((b0[2] - b0[0]) - (b1[2] - b1[0])) < 12, (b0, b1)
    navy = lambda i, x: near(f[i][170:190, x - 3:x + 3], (29, 53, 87), 60).mean()  # noqa: E731
    mid = int((0.58 + 0.9) / 2 * 640)
    assert navy(0, mid) < 0.1, "apart at the start"
    assert navy(45, int(0.74 * 640)) > 0.9, "joined when close"


def test_text_style(comfy, tmp_path):
    f = run(comfy, "shapes_text_style", tmp_path)
    row = f[89][40:105].astype(int)
    ink = row.max(-1) > 120
    xs = np.nonzero(ink.any(0))[0]
    left, right = row[:, xs[0]:xs[0] + 25][ink[:, xs[0]:xs[0] + 25]], row[:, xs[-1] - 25:xs[-1]][ink[:, xs[-1] - 25:xs[-1]]]
    assert left[:, 0].mean() > left[:, 2].mean() + 60, "left end is pink"
    assert right[:, 2].mean() > right[:, 0].mean() + 60, "right end is blue"
    thin, bold = [int((f[i][140:185] > 150).all(-1).sum()) for i in (0, 45)]
    assert bold > thin * 2, (thin, bold)
    caret = [int(near(f[i][225:260], (127, 233, 255), 60).any(0).sum()) for i in range(50, 90)]
    assert len(set(caret)) > 1, "the caret blinks after typing"
    num = box((f[89][300:340] > 150).all(-1))
    assert abs((num[2] - num[0] + 1) - 320) < 8, num


def test_text_path_3d(comfy, tmp_path):
    f = run(comfy, "shapes_text_path_3d", tmp_path)
    from scipy.ndimage import binary_closing, binary_erosion
    band = slice(40, 200)
    orange = [near(f[i][band], (255, 123, 0), 60) for i in (10, 40)]
    assert orange[0].sum() > 5000
    stroke = binary_erosion(binary_closing(orange[0] | orange[1], iterations=3), iterations=1)
    ink = [stroke & (f[i][band][..., 0] < 150) for i in (10, 40)]
    area = int(stroke.sum())
    cover = [int(i.sum()) for i in ink]
    assert all(0.03 * area < c < 0.5 * area for c in cover), (cover, area)
    assert (ink[0] ^ ink[1]).sum() > 0.5 * min(cover), "the text flows along the band"
    cjk = [box((f[i][230:] > 200).all(-1)) for i in (0, 89)]
    assert cjk[0] is None and cjk[1] is not None and cjk[1][2] - cjk[1][0] > 150, cjk
    widths = [box((f[i][230:] > 200).all(-1)) for i in range(10, 60, 5)]
    assert len({b[2] - b[0] if b else 0 for b in widths}) > 3, "the characters turn into place"


def test_layout(comfy, tmp_path):
    f = run(comfy, "shapes_layout", tmp_path)
    last = f[89]
    W, H = 640, 360
    x0, y0, aw, ah, gap = 0.05 * W, 0.08 * H, 0.42 * W, 0.84 * H, 0.025 * H
    cw, ch = (aw - gap) / 2, (ah - gap) / 2
    for k, rgb in enumerate([(193, 18, 31), (120, 0, 0), (0, 48, 73), (102, 155, 188)]):
        cx, cy = x0 + (k % 2) * (cw + gap) + cw / 2, y0 + (k // 2) * (ch + gap) + ch / 2
        m = near(last, rgb, 30)
        b = box(m[int(cy - ch / 2 - 4):int(cy + ch / 2 + 4), int(cx - cw / 2 - 4):int(cx + cw / 2 + 4)])
        assert b is not None and abs((b[2] - b[0]) - cw) < 4 and abs((b[3] - b[1]) - ch) < 4, (k, b, cw, ch)
    ink = near(last[:, 330:], (0, 48, 73), 60) | near(last[:, 330:], (193, 18, 31), 60)
    cols = np.nonzero(ink.any(0))[0]
    assert abs(cols[0] + 330 - 0.55 * W) < 4, cols[:3]
    rows = np.nonzero(ink.any(1))[0]
    mid = (rows[0] + rows[-1]) / 2
    assert abs(mid - (0.1 + 0.4) * H) < 12, (rows[0], rows[-1])


def test_anchor(comfy, tmp_path):
    f = run(comfy, "shapes_anchor", tmp_path)
    last = f[89]
    title = box((last[:170] > 230).all(-1))
    rule = box(near(last[:170], (91, 192, 190), 40))
    assert title and rule
    assert abs(rule[0] - title[0]) < 4 and abs(rule[2] - title[2]) < 4, (title, rule)
    assert 0 < rule[1] - title[3] < 25, (title, rule)
    dot = box(near(last[:170], (242, 95, 92), 40))
    assert dot and 0 < dot[0] - title[2] < 20 and abs(dot[3] - title[3]) < 8, (title, dot)
    label = box(near(last, (255, 209, 102), 40))
    blue = (last[180:, :, 2] > 180) & (last[180:, :, 0] < 140)
    ys, xs = np.nonzero(blue)
    px, py = xs[ys <= ys.min() + 2].mean(), 180 + ys.min()
    assert label is not None and abs((label[0] + label[2]) / 2 - px) < 6 and label[3] < py, (label, px, py)
    early = box(near(f[5][:170], (91, 192, 190), 40))
    assert early and abs((early[2] - early[0]) - (rule[2] - rule[0])) < 3, "the rule measures the laid-out text"


def test_repeater_echo(comfy, tmp_path):
    f = run(comfy, "shapes_repeater_echo", tmp_path)
    last = f[89]
    from scipy import ndimage  # noqa: PLC0415
    petals = near(last[:, :300], (244, 162, 97), 70) | near(last[:, :300], (231, 111, 81), 70)
    pl, pn = ndimage.label(petals)
    assert sum((pl == k + 1).sum() > 30 for k in range(pn)) == 10
    teal = last[:, 300:440].astype(int)
    tm = (teal[..., 1] > teal[..., 0] + 15) & (teal[..., 2] > teal[..., 0] + 10)
    lab, n = ndimage.label(tm)
    big = [k + 1 for k in range(n) if (lab == k + 1).sum() > 50]
    assert len(big) == 9, n
    shade = sorted((ndimage.center_of_mass(tm, lab, k), teal[lab == k, 1].mean()) for k in big)
    assert shade[0][1] > shade[-1][1] + 30, "opacity falls from the first copy to the last"
    el, en = ndimage.label((f[1][:, 300:440, 1].astype(int) > f[1][:, 300:440, 0].astype(int) + 15))
    assert sum((el == k + 1).sum() > 50 for k in range(en)) == 1, "copies start one delay apart"
    ball = near(f[45], (233, 196, 106), 15)
    trail = near(f[45], (233, 196, 106), 140) & ~ball & (f[45][..., 0] > 40)
    assert ball.sum() > 50 and trail.sum() > 150, "echoes behind the ball"
