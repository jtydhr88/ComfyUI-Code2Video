from __future__ import annotations

import math

import numpy as np

from .studio import STUDIO, picture


def load_env(src: str) -> np.ndarray:
    return picture() if src == STUDIO else load_rgba(src)


def load_rgba(path: str) -> np.ndarray:
    from PIL import Image
    with Image.open(path) as im:
        return np.array(im.convert("RGBA"))


def env_sample(img: np.ndarray, d: np.ndarray, rotation_deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    a = math.radians(rotation_deg)
    dx = d[..., 0] * math.cos(a) - d[..., 2] * math.sin(a)
    dz = d[..., 0] * math.sin(a) + d[..., 2] * math.cos(a)
    u = np.arctan2(dz, dx) / (2 * math.pi) + 0.5
    v = np.arcsin(np.clip(d[..., 1], -1, 1)) / math.pi + 0.5
    px = np.mod(u * w - 0.5, w)
    py = np.clip((1 - v) * h - 0.5, 0, h - 1)
    x0, y0 = np.floor(px).astype(int) % w, np.floor(py).astype(int)
    x1, y1 = (x0 + 1) % w, np.minimum(y0 + 1, h - 1)
    fx, fy = (px - np.floor(px))[..., None], (py - y0)[..., None]
    at = lambda y, x: img[y, x].astype(np.float32)  # noqa: E731
    return (at(y0, x0) * (1 - fx) + at(y0, x1) * fx) * (1 - fy) + (at(y1, x0) * (1 - fx) + at(y1, x1) * fx) * fy


def equirect_to_cube(img: np.ndarray, size: int, rotation_deg: float) -> np.ndarray:
    s = (np.arange(size) + 0.5) / size * 2 - 1
    sc, tc = np.meshgrid(s, s)
    one = np.ones_like(sc)
    faces = [(one, -tc, -sc), (-one, -tc, sc), (sc, one, tc), (sc, -one, -tc), (sc, -tc, one), (-sc, -tc, -one)]
    ldr = img.dtype == np.uint8
    out = np.empty((6, size, size, 4), np.uint8 if ldr else np.float16)
    for i, (x, y, z) in enumerate(faces):
        d = np.stack([-x, y, z], -1)
        d /= np.linalg.norm(d, axis=-1, keepdims=True)
        c = env_sample(img, d, rotation_deg)
        out[i] = np.clip(c + 0.5, 0, 255) if ldr else c / 255
    return out


def env_irradiance(img: np.ndarray, rotation_deg: float, n: int = 4096) -> np.ndarray:
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    d = np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], -1)
    c = env_sample(img, d, rotation_deg)[:, :3] / 255
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    w = 4 * math.pi / n
    l00 = (lin * 0.282095).sum(0) * w
    l1 = np.einsum("nc,nk->ck", lin, d * 0.488603) * w
    return np.concatenate([[math.pi * 0.282095 * l00], 2 * math.pi / 3 * 0.488603 * l1.T]).T
