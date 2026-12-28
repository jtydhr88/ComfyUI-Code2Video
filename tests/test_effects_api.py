from __future__ import annotations

import pytest
import json
import os
import shutil
from pathlib import Path

import numpy as np

from tests.test_api_workflows import comfy, decode, run_example  # noqa: F401

BOTH_BACKENDS = True


def keep(path: Path) -> None:
    if os.environ.get("C2V_KEEP"):
        d = Path(os.environ["C2V_KEEP"])
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, d / path.name)


def run(comfy, name, tmp_path, w, h, n):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    keep(path)
    info, frames = decode(path)
    assert info["codec"] == "h264" and (info["width"], info["height"]) == (w, h) and len(frames) == n
    assert min(f.mean() for f in frames) > 5, "black frame"
    print(f"{name}: {wall:.1f}s wall")
    return prompt, hist, frames


def ui_text(hist, node):
    return hist["outputs"][node]["text"][0]


def far_from(f, rgb, tol=40):
    return np.abs(f.astype(int) - np.array(rgb)).max(-1) > tol


def test_effects_stack(comfy, tmp_path):
    _, hist, frames = run(comfy, "effects_stack", tmp_path, 640, 360, 90)
    assert ui_text(hist, "21").startswith("OK"), ui_text(hist, "21")
    band = slice(int(0.25 * 360), int(0.55 * 360))
    f0, f45 = frames[0].astype(int), frames[45].astype(int)
    cyan = lambda f: int(((f[band, :, 1] > 150) & (f[band, :, 2] > 150) & (f[band, :, 0] < 130)).sum())  # noqa: E731
    assert cyan(f0) > 500, cyan(f0)
    red = lambda f: int(((f[band, :, 0] > 180) & (f[band, :, 1] < 120) & (f[band, :, 2] < 140)).sum())  # noqa: E731
    assert red(f45) > 3 * red(f0) + 30, (red(f0), red(f45))
    star0, star89 = frames[0][270, 192].astype(int), frames[89][270, 192].astype(int)
    assert star0[0] > star0[2] + 60 and star89[2] > star89[0], (star0, star89)


def test_custom_effect(comfy, tmp_path):
    _, hist, frames = run(comfy, "custom_effect", tmp_path, 640, 360, 60)
    comp = json.loads(ui_text(hist, "22"))
    fx = comp["layers"][1]["chain"][0]["params"]
    assert fx["name"] == "custom" and "u_waves" in fx["shader"]["glsl"] and fx["amount"] == 0.03
    reddish = [int(((f[..., 0] > 200) & (f[..., 1] < 140)).sum()) for f in frames[::10]]
    assert len(set(reddish)) > 3, reddish


def test_masks(comfy, tmp_path):
    _, _, frames = run(comfy, "masks", tmp_path, 640, 360, 60)
    bg = (20, 33, 61)
    f0, f59 = frames[0], frames[59]
    assert not far_from(f0[180:181, 60:61], bg).any(), f0[180, 60]
    assert far_from(f59[180:181, 60:61], bg).all(), f59[180, 60]
    assert far_from(f0[180:181, 141:142], bg).all(), f0[180, 141]
    band = f0[80:136, 200:560]
    letters = far_from(band, bg)
    assert 1500 < letters.sum() < 0.8 * letters.size, letters.sum()
    reds = int(((band[..., 0] > 150) & (band[..., 2] < 200)).sum())
    greens = int(((band[..., 1] > 150) & (band[..., 0] < 150)).sum())
    assert reds > 100 and greens > 100, (reds, greens)
    centre, corner = f0[270, 480].astype(int), f0[215, 400].astype(int)
    assert centre[0] > 200 and centre[1] > 160, centre
    assert not far_from(corner[None, None], bg, 30).any(), corner


def test_adjustment_grade(comfy, tmp_path):
    _, _, frames = run(comfy, "adjustment_grade", tmp_path, 640, 360, 90)
    a, b, c = (frames[i].astype(int) for i in (15, 45, 75))
    assert a[20, 20, 0] - a[20, 20, 2] > 80, a[20, 20]
    assert abs(b[20, 20, 0] - b[20, 20, 2]) < 12 and abs(b[180, 192, 0] - b[180, 192, 2]) < 12, (b[20, 20], b[180, 192])
    right = b[:, 320:]
    assert ((right[..., 1] > 180) & (right[..., 0] < 80)).sum() > 300, "text above the adjustment layer lost colour"
    assert c[5:25, 5:25].mean() < 0.8 * a[5:25, 5:25].mean(), (c[5:25, 5:25].mean(), a[5:25, 5:25].mean())
    assert c[160:200, 300:340].mean() > 2 * c[5:25, 5:25].mean()


def test_motion_blur(comfy, tmp_path):
    _, hist, frames = run(comfy, "motion_blur", tmp_path, 640, 360, 48)
    row = frames[12][180, :, :].mean(-1)
    soft = int(((row > 40) & (row < 215)).sum())
    assert soft >= 14, f"moving edges should be smeared, {soft} soft pixels"
    still = frames[24][180, :, :].mean(-1)
    assert len(hist["outputs"]["12"]["images"]) == 1 and still.max() > 240


def test_sequence_transitions(comfy, tmp_path):
    _, hist, frames = run(comfy, "sequence_transitions", tmp_path, 640, 360, 108)
    comp = json.loads(ui_text(hist, "22"))
    seq = comp["layers"][0]
    assert seq["kind"] == "sequence" and len(seq["children"]) == 3 and comp["canvas"]["duration"] == 3.6
    assert [t["preset"] for t in seq["params"]["transitions"]] == ["circleOpen", "circleOpen"]
    red, blue, green = (193, 18, 31), (0, 48, 73), (42, 157, 143)
    near = lambda f, c: int((~far_from(f, c, 25)).sum())  # noqa: E731
    assert near(frames[15], red) > 150000
    mid = frames[39]
    assert near(mid, red) > 5000 and near(mid, blue) > 5000, (near(mid, red), near(mid, blue))
    assert near(frames[60], blue) > 150000 and near(frames[105], green) > 150000


def test_three_scenes_grade(comfy, tmp_path):
    _, hist, frames = run(comfy, "three_scenes_grade", tmp_path, 640, 360, 138)
    assert ui_text(hist, "31").startswith("OK"), ui_text(hist, "31")
    assert len(hist["outputs"]["32"]["images"]) == 1
    f = frames[30].astype(int)
    assert f[5:20, 5:20].mean() < f[150:200, 280:360].mean(), "vignette should darken the corners"
    a, b, c = frames[75].astype(int), frames[90].astype(int), frames[100].astype(int)
    diff = np.abs(b - a).mean(), np.abs(c - b).mean()
    assert diff[0] > 3 and diff[1] > 3, diff
    seam = frames[90]
    dark = int((seam.max(-1) < 40).sum())
    assert 2000 < dark < seam.shape[0] * seam.shape[1] - 2000, dark
