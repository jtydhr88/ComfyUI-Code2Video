from __future__ import annotations

import math

import numpy as np

from . import radiance
from .scene import linear
from .studio import STUDIO, encoded, picture, pictured


def load_env(src: str) -> np.ndarray:
    if src == STUDIO:
        return picture()
    return pictured(radiance.load(src)) if src.lower().endswith(".hdr") else load_rgba(src)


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


def cube_size(img: np.ndarray) -> int:
    return int(min(512, max(16, 2 ** round(math.log2(max(img.shape[1] // 4, 16))))))


def between(a: np.ndarray, b: np.ndarray, blend: float) -> np.ndarray:
    light = sum(linear(c[..., :3] / np.float32(255 if c.dtype == np.uint8 else 1)) * np.float32(k) for c, k in ((a, 1 - blend), (b, blend)))
    out = np.ones((*light.shape[:3], 4), np.float16)
    out[..., :3] = encoded(light)
    return out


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


def whole_irradiance(img: np.ndarray, rotation_deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    a, y = (np.arange(w) + 0.5) / w * 2 * math.pi - math.pi - math.radians(rotation_deg), np.sin((0.5 - (np.arange(h) + 0.5) / h) * math.pi)
    r = np.sqrt(1 - y * y)
    light = linear(img[..., :3] / 255) * (r * 2 * math.pi ** 2 / (w * h))[:, None, None]
    across, up = light.sum(1), light.sum((0, 1))
    side = np.stack([(light * (r[:, None] * np.cos(a))[..., None]).sum((0, 1)), (across * y[:, None]).sum(0),
                     (light * (r[:, None] * np.sin(a))[..., None]).sum((0, 1))])
    mean, slope = up / 4, side / 2
    slope *= np.minimum(1, mean / np.maximum(np.linalg.norm(slope, axis=0), 1e-12))
    return np.concatenate([mean[None], slope]).T


def env_irradiance(img: np.ndarray, rotation_deg: float, n: int = 4096) -> np.ndarray:
    if img.dtype != np.uint8 and img is not picture():
        return whole_irradiance(img, rotation_deg)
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
