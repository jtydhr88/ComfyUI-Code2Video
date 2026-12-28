from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def make_city_video(path: Path, seconds: float = 10.0, fps: int = 30, w: int = 1280, h: int = 720) -> None:
    rng = np.random.default_rng(7)
    yy = np.linspace(0, 1, h)[:, None, None]
    sky = (np.array([18, 24, 58]) * (1 - yy) + np.array([196, 112, 92]) * yy).astype(np.float32)
    sky = np.broadcast_to(sky, (h, w, 3))

    def skyline(n, hmin, hmax, colour, seed):
        r = np.random.default_rng(seed)
        width = w * 3
        img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        x = 0
        while x < width:
            bw = int(r.integers(60, 180))
            bh = int(r.integers(int(hmin * h), int(hmax * h)))
            d.rectangle((x, h - bh, x + bw, h), fill=colour)
            for wy in range(h - bh + 14, h - 10, 22):
                for wx in range(x + 10, x + bw - 12, 20):
                    if r.random() < 0.35:
                        d.rectangle((wx, wy, wx + 8, wy + 10), fill=(255, 196, 110, 255))
            x += bw + int(r.integers(4, 30))
        return np.asarray(img).astype(np.float32) / 255.0

    far = skyline(0, 0.25, 0.55, (34, 30, 52, 255), 1)
    near = skyline(0, 0.15, 0.4, (14, 12, 22, 255), 2)
    bokeh = rng.random((24, 4)) * [w, h, 40, 1] + [0, 0, 12, 0]
    n = int(seconds * fps)
    with av.open(str(path), "w") as c:
        s = c.add_stream("libx264", rate=Fraction(fps))
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "18", "preset": "veryfast"}
        for i in range(n):
            t = i / fps
            img = sky.copy()
            for layer, speed in ((far, 25), (near, 60)):
                off = int(t * speed) % (layer.shape[1] - w)
                part = layer[:, off:off + w]
                a = part[..., 3:]
                img = img * (1 - a) + part[..., :3] * 255 * a
            for bx, by, br, ph in bokeh:
                cx = (bx + t * 18) % w
                cy = by + 10 * np.sin(t + ph * 6)
                x0, x1 = int(max(cx - br, 0)), int(min(cx + br + 1, w))
                y0, y1 = int(max(cy - br, 0)), int(min(cy + br + 1, h))
                if x1 <= x0 or y1 <= y0:
                    continue
                yg, xg = np.ogrid[y0:y1, x0:x1]
                m = np.clip(1 - np.sqrt((xg - cx) ** 2 + (yg - cy) ** 2) / br, 0, 1) ** 1.5 * 0.35
                img[y0:y1, x0:x1] += m[..., None] * np.array([255, 200, 140])
            f = av.VideoFrame.from_ndarray(np.clip(img, 0, 255).astype(np.uint8), format="rgb24")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


def make_landscape(path: Path, w: int = 1920, h: int = 1080) -> None:
    yy = np.linspace(0, 1, h)[:, None]
    img = (np.array([40, 70, 140]) * (1 - yy[..., None]) + np.array([250, 170, 120]) * yy[..., None])
    img = np.broadcast_to(img, (h, w, 3)).copy()
    im = Image.fromarray(img.astype(np.uint8))
    d = ImageDraw.Draw(im)
    d.ellipse((w * 0.62, h * 0.18, w * 0.74, h * 0.39), fill=(255, 232, 170))
    for k, col in enumerate([(98, 80, 120), (70, 60, 100), (44, 40, 70), (24, 22, 40)]):
        xs = np.linspace(0, w, 60)
        ys = h * (0.5 + 0.11 * k) + 40 * np.sin(xs / w * (3 + k) * np.pi + k) + 20 * np.sin(xs / w * 11 + k * 2)
        d.polygon([(0, h)] + list(zip(xs.tolist(), ys.tolist())) + [(w, h)], fill=col)
    im.filter(ImageFilter.GaussianBlur(1)).save(path)


def make_map(path: Path, w: int = 1920, h: int = 1080) -> None:
    im = Image.new("RGB", (w, h), (196, 214, 222))
    d = ImageDraw.Draw(im)
    for box in [(-200, 380, 760, 1300), (240, -260, 1500, 900), (1150, 180, 2150, 1200), (600, 620, 1300, 1250)]:
        d.ellipse(box, fill=(236, 230, 214))
    for x in range(0, w, 160):
        d.line([(x, 0), (x, h)], fill=(214, 222, 226), width=2)
    for y in range(0, h, 160):
        d.line([(0, y), (w, y)], fill=(214, 222, 226), width=2)
    im.filter(ImageFilter.GaussianBlur(2)).save(path)


def check_lottie(fps: int = 30, frames: int = 45, size: int = 200) -> dict:
    lin = {"i": {"x": [0.2], "y": [1]}, "o": {"x": [0.6], "y": [0]}}
    tr = {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
          "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}, "sk": {"a": 0, "k": 0}, "sa": {"a": 0, "k": 0}}
    ks = lambda s: {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0}, "p": {"a": 0, "k": [size / 2, size / 2, 0]},  # noqa: E731
                    "a": {"a": 0, "k": [0, 0, 0]}, "s": s}
    circle = {"ddd": 0, "ind": 2, "ty": 4, "nm": "circle", "sr": 1, "ao": 0, "ip": 0, "op": frames, "st": 0, "bm": 0,
              "ks": ks({"a": 1, "k": [{"t": 0, "s": [0, 0, 100], **lin}, {"t": 12, "s": [110, 110, 100], **lin},
                                      {"t": 16, "s": [100, 100, 100]}]}),
              "shapes": [{"ty": "gr", "nm": "g", "it": [
                  {"ty": "el", "nm": "e", "d": 1, "s": {"a": 0, "k": [160, 160]}, "p": {"a": 0, "k": [0, 0]}},
                  {"ty": "fl", "nm": "f", "c": {"a": 0, "k": [0.02, 0.84, 0.63, 1]}, "o": {"a": 0, "k": 100}, "r": 1},
                  tr]}]}
    check = {"ddd": 0, "ind": 1, "ty": 4, "nm": "check", "sr": 1, "ao": 0, "ip": 0, "op": frames, "st": 0, "bm": 0,
             "ks": ks({"a": 0, "k": [100, 100, 100]}),
             "shapes": [{"ty": "gr", "nm": "g", "it": [
                 {"ty": "sh", "nm": "p", "ks": {"a": 0, "k": {"c": False, "v": [[-40, 2], [-12, 30], [42, -28]],
                                                              "i": [[0, 0], [0, 0], [0, 0]], "o": [[0, 0], [0, 0], [0, 0]]}}},
                 {"ty": "st", "nm": "s", "c": {"a": 0, "k": [1, 1, 1, 1]}, "o": {"a": 0, "k": 100},
                  "w": {"a": 0, "k": 14}, "lc": 2, "lj": 2},
                 {"ty": "tm", "nm": "t", "s": {"a": 0, "k": 0}, "o": {"a": 0, "k": 0}, "m": 1,
                  "e": {"a": 1, "k": [{"t": 14, "s": [0], **lin}, {"t": 30, "s": [100]}]}},
                 tr]}]}
    return {"v": "5.7.0", "fr": fps, "ip": 0, "op": frames, "w": size, "h": size, "nm": "check", "ddd": 0,
            "assets": [], "layers": [check, circle]}


def write_bench_media(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / "c2v_city.mp4", folder / "c2v_landscape.png", folder / "c2v_check_lottie.json",
           folder / "c2v_drawn_map.png"]
    if not out[0].exists():
        make_city_video(out[0])
    if not out[1].exists():
        make_landscape(out[1])
    if not out[3].exists():
        make_map(out[3])
    out[2].write_text(json.dumps(check_lottie()), encoding="utf-8")
    return out
