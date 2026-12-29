from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

STUDIO = "studio"
SIZE = (1024, 512)
EYE = np.array([0.0, 3.5, 0.0])
ROOM = ((-0.757, 13.219, 0.717), (31.713, 28.305, 28.591))
LAMP, CANDELA, REACH = np.array([0.418, 16.199, 0.300]), 900.0, 28.0
BOXES = (((-10.906, 2.009, 1.846), -0.195, (2.328, 7.905, 4.651)), ((-5.607, -0.754, -0.758), 0.994, (1.970, 1.534, 3.955)),
         ((6.167, 0.857, 7.803), 0.561, (3.927, 6.285, 3.687)), ((-2.017, 0.018, 6.124), 0.333, (2.002, 4.566, 2.064)),
         ((2.291, -0.756, -2.621), -0.286, (1.546, 1.552, 1.496)), ((-2.193, -0.369, -5.547), 0.516, (3.875, 3.487, 2.986)))
PANELS = (((-16.116, 14.37, 8.208), (0.1, 2.428, 2.739), 50.0), ((-16.109, 18.021, -8.207), (0.1, 2.425, 2.751), 50.0),
          ((14.904, 12.198, -1.832), (0.15, 4.265, 6.331), 17.0), ((-0.462, 8.89, 14.520), (4.38, 5.441, 0.088), 43.0),
          ((3.235, 11.486, -12.541), (2.5, 2.0, 0.1), 20.0), ((0.0, 20.0, 0.0), (1.0, 0.1, 1.0), 100.0))


def _hit(d: np.ndarray, at, turn: float, size, inside: bool = False) -> tuple[np.ndarray, np.ndarray]:
    c, s = math.cos(turn), math.sin(turn)
    back = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    eye, ray = back @ (EYE - np.array(at)), d @ back.T
    ray = np.where(np.abs(ray) < 1e-9, 1e-9, ray)
    a, b = (-np.array(size) / 2 - eye) / ray, (np.array(size) / 2 - eye) / ray
    near, far = np.minimum(a, b), np.maximum(a, b)
    t0, t1 = near.max(-1), far.min(-1)
    side = (far.argmin(-1) if inside else near.argmax(-1))[:, None]
    n = np.zeros_like(ray)
    np.put_along_axis(n, side, -np.sign(np.take_along_axis(ray, side, -1)), -1)
    return t1 if inside else np.where((t0 <= t1) & (t0 > 0), t0, np.inf), n @ back


def radiance(d: np.ndarray) -> np.ndarray:
    t, n = _hit(d, ROOM[0], 0.0, ROOM[1], inside=True)
    for at, turn, size in BOXES:
        tb, nb = _hit(d, at, turn, size)
        t, n = np.minimum(t, tb), np.where((tb < t)[:, None], nb, n)
    to = LAMP - (EYE + d * t[:, None])
    far = np.linalg.norm(to, axis=-1)
    facing = np.clip((n * to).sum(-1) / far, 0, None)
    out = CANDELA * facing / np.maximum(far * far, 0.01) * np.clip(1 - (far / REACH) ** 4, 0, 1) ** 2 / math.pi
    for at, size, light in PANELS:
        tb, _ = _hit(d, at, 0.0, size)
        t, out = np.minimum(t, tb), np.where(tb < t, light, out)
    return out


@lru_cache(maxsize=1)
def light() -> np.ndarray:
    w, h = SIZE
    u, v = np.meshgrid((np.arange(w) + 0.5) / w, 1 - (np.arange(h) + 0.5) / h)
    a, y = (u - 0.5) * 2 * math.pi, np.sin((v - 0.5) * math.pi)
    r = np.sqrt(1 - y * y)
    return radiance(np.stack([r * np.cos(a), y, r * np.sin(a)], -1).reshape(-1, 3)).reshape(h, w)


def encoded(lin: np.ndarray) -> np.ndarray:
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.maximum(lin, 0.0031308) ** (1 / 2.4) - 0.055)


def pictured(lin: np.ndarray) -> np.ndarray:
    rgb = encoded(lin) * 255
    return np.dstack([rgb, np.full(rgb.shape[:2], 255)]).astype(np.float32)


@lru_cache(maxsize=1)
def picture() -> np.ndarray:
    return pictured(np.repeat(light()[..., None], 3, 2))
