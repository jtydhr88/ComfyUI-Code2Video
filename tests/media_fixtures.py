from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw

BITS, BLOCK = 10, 40


def code_blocks(img: np.ndarray, n: int) -> None:
    for b in range(BITS):
        x = 8 + b * (BLOCK + 8)
        img[8:8 + BLOCK, x:x + BLOCK] = 255 if (n >> b) & 1 else 0


def read_code(img: np.ndarray) -> int:
    g = img[..., :3].mean(-1)
    return sum(1 << b for b in range(BITS) if g[8 + BLOCK // 2, 8 + b * (BLOCK + 8) + BLOCK // 2] > 128)


def make_video(path: Path, fps: int = 30, seconds: float = 3.0, w: int = 640, h: int = 360, tone: float = 440.0) -> None:
    n = int(fps * seconds)
    rate = 48000
    with av.open(str(path), "w") as c:
        v = c.add_stream("libx264", rate=Fraction(fps))
        v.width, v.height, v.pix_fmt = w, h, "yuv420p"
        v.codec_context.options = {"crf": "14", "g": str(fps)}
        a = c.add_stream("aac", rate=rate)
        a.layout = "stereo"
        for i in range(n):
            img = np.zeros((h, w, 3), np.uint8)
            img[:] = (30, 60 + (i * 3) % 120, 110)
            img[h // 2 - 20:h // 2 + 20, (i * 7) % w:(i * 7) % w + 60] = (250, 200, 40)
            code_blocks(img, i)
            f = av.VideoFrame.from_ndarray(img, format="rgb24")
            f.pts = i
            for p in v.encode(f):
                c.mux(p)
        for p in v.encode(None):
            c.mux(p)
        t = np.arange(int(seconds * rate)) / rate
        sig = (0.3 * np.sin(2 * np.pi * tone * t)).astype(np.float32)
        for k in range(0, len(sig), 1024):
            chunk = np.stack([sig[k:k + 1024]] * 2)
            fr = av.AudioFrame.from_ndarray(np.ascontiguousarray(chunk), format="fltp", layout="stereo")
            fr.sample_rate = rate
            fr.pts = k
            fr.time_base = Fraction(1, rate)
            for p in a.encode(fr):
                c.mux(p)
        for p in a.encode(None):
            c.mux(p)


def lut_colors(n: int, fn) -> np.ndarray:
    v = np.arange(n) / (n - 1)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    return fn(np.stack([r, g, b], -1))


def make_lut(path: Path, n: int, fn, layout: str = "strip") -> None:
    c = lut_colors(n, fn)
    if layout == "grid":
        k = round(n ** 0.5)
        img = c.reshape(k, k, n, n, 3).transpose(0, 2, 1, 3, 4).reshape(k * n, k * n, 3)
    elif layout == "column":
        img = c.reshape(n * n, n, 3)
    else:
        img = c.transpose(1, 0, 2, 3).reshape(n, n * n, 3)
    Image.fromarray(np.rint(np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)


def tint_lut(c: np.ndarray) -> np.ndarray:
    return np.stack([c[..., 0] * 0.5, c[..., 1] ** 2, 1 - c[..., 2] * 0.5], -1)


def make_image(path: Path, w: int = 400, h: int = 300) -> None:
    im = Image.new("RGBA", (w, h), (230, 80, 120, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((w * 0.2, h * 0.2, w * 0.8, h * 0.8), fill=(255, 240, 200, 255))
    d.rectangle((0, 0, w // 4, h // 4), fill=(0, 0, 0, 0))
    im.save(path)
