from __future__ import annotations

from fractions import Fraction

import av
import numpy as np
import pytest
from PIL import Image

from code2video.agent import longform

W, H, FPS = 320, 180, 24


def picture(seed: int, light: float = 130.0, span: float = 55.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = sum(np.stack([np.asarray(Image.fromarray(rng.normal(size=(H // c + 1, W * 2 // c + 1)).astype(np.float32)).resize((W * 2, H), Image.BICUBIC))
                        for _ in range(3)], -1) * c ** 0.3 for c in (45, 15, 6))
    return light + out / out.std() * span


def shot(p: np.ndarray, n: int = 24, x: int = 0) -> list[np.ndarray]:
    return [p[:, x + k:x + k + W] for k in range(n)]


def dissolve(a: list, b: list, n: int) -> list:
    return a[:-n] + [x + (y - x) * (k + 1) / (n + 1) for k, (x, y) in enumerate(zip(a[-n:], b[:n]))] + b[n:]


def flash(frames: list, *levels: float) -> list:
    return [f + (255 - f) * levels[i - 12] if 0 <= i - 12 < len(levels) else f for i, f in enumerate(frames)]


def card(ground: tuple, *boxes: tuple) -> np.ndarray:
    p = np.full((H, W, 3), ground, float)
    for x, y, w, h, c in boxes:
        p[y:y + h, x:x + w] = c
    return p


def ball(p: np.ndarray, x: float, r: int) -> np.ndarray:
    yy, xx = np.mgrid[:H, :W]
    return np.where(((xx - x) ** 2 + (yy - 90) ** 2 < r * r)[..., None], (230.0, 60.0, 40.0), p)


def bars(frames: list) -> list:
    return [np.where(((np.arange(H) >= 23) & (np.arange(H) < H - 23))[:, None, None], f, 0) for f in frames]


def cuts(path, frames: list, fps: int) -> dict:
    with av.open(str(path), "w") as c:
        s = c.add_stream("libx264", rate=Fraction(fps))
        s.width, s.height, s.pix_fmt, s.options = W, H, "yuv420p", {"crf": "18", "threads": "2"}
        for k in range(round(len(frames) * fps / FPS)):
            c.mux(s.encode(av.VideoFrame.from_ndarray(np.clip(frames[int(k * FPS / fps + 1e-6)], 0, 255).astype(np.uint8), format="rgb24")))
        c.mux(s.encode())
    return longform.measure(path)


A, B, C = (picture(k) for k in (1, 2, 3))
D, E, F = (picture(k, 14, 8) for k in (4, 5, 6))
GROUND = (16, 18, 28)
CUT = {
    "like pictures": (shot(A) + shot(B) + shot(C), 2),
    "one place from two sides": (shot(A) + shot(A, x=200), 1),
    "in the dark": (shot(D) + shot(E) + shot(F), 2),
    "in the dark between black bars": (bars(shot(D) + shot(E) + shot(F)), 2),
    "short shots": (sum((shot(p, 12) for p in (A, B, C, A, B)), []), 4),
    "even grounds": ([card(c) for c in ((16, 16, 16), (240, 240, 240), (208, 32, 32), (32, 64, 208)) for _ in range(18)], 3),
    "two texts on one ground": ([card(GROUND, (30, 60, 190, 30, 240), (30, 105, 100, 12, 150))] * 24 + [card(GROUND, (130, 40, 150, 45, 240), (150, 110, 120, 15, 150))] * 24, 1),
}
NO_CUT = {
    "dissolve": dissolve(shot(A, 36), shot(B, 36), 12),
    "dissolve in the dark": dissolve(shot(D, 36), shot(E, 36), 12),
    "flash of one frame": flash(shot(A, 36), 0.9),
    "flash that fades": flash(shot(A, 36), 1, 0.8, 0.6, 0.4, 0.2),
    "flash in the dark": flash(shot(D, 36), 0.6, 0.3),
    "fast pan": [A[:, x:x + W] for x in [0] * 18 + [int(v) for v in np.linspace(0, 300, 8)] + [300] * 18],
    "ball thrown through the picture": [ball(A[:, :W], -40 + 35 * max(0, k - 12), 30) for k in range(36)],
    "figure moved every second frame": [ball(A[:, :W], 160 + 80 * np.sin(k // 2), 55) for k in range(36)],
    "element that joins the others": [card(GROUND, (30, 60, 190, 30, 240), *([(30, 105, 100, 12, 150)] if k >= 18 else [])) for k in range(36)],
}


@pytest.mark.parametrize("fps", [24, 60])
@pytest.mark.parametrize("name", CUT)
def test_cuts_are_counted(tmp_path, name, fps):
    frames, n = CUT[name]
    m = cuts(tmp_path / "f.mp4", frames, fps)
    assert m["cuts"] == n and m["cuts_per_min"] == pytest.approx(n / m["duration"] * 60, rel=0.01)


@pytest.mark.parametrize("fps", [24, 60])
@pytest.mark.parametrize("name", NO_CUT)
def test_what_goes_on_inside_a_shot_is_no_cut(tmp_path, name, fps):
    assert cuts(tmp_path / "f.mp4", NO_CUT[name], fps)["cuts"] == 0
