from __future__ import annotations

from pathlib import Path
from typing import Callable

import av
import numpy as np
from PIL import Image, ImageDraw

from ..loudness import Meter, quiet
from ..media import decoded, probe_video
from ..render.audio import decoded as decoded_sound
from .steady import Expected, Steady

SEEK = 5.0
SQUARE = 24


def _checkerboard(width: int, height: int) -> Image.Image:
    yy, xx = np.mgrid[:height, :width] // SQUARE
    return Image.fromarray(np.where((yy + xx) % 2, 118, 150).astype(np.uint8)).convert("RGB")


def _shown(f: av.VideoFrame, below: Image.Image) -> Image.Image:
    rgba = Image.fromarray(f.reformat(format="rgba", src_colorspace="ITU709", src_color_range="MPEG").to_ndarray())
    return Image.composite(rgba.convert("RGB"), below, rgba.getchannel("A"))


class frames:
    def __init__(self, path: str | Path, times: list[float] | None = None, step: float | None = None,
                 max_width: int | None = None, whole: int = 0, every: Callable[[float, av.VideoFrame], None] | None = None):
        self.every = every
        self.path, self.times, self.step, self.max_width, self.whole = path, times, step, max_width, whole
        self.kept: list[tuple[float, np.ndarray]] = []
        self.info: dict = {}

    def __iter__(self):
        times, step, max_width = self.times, self.step, self.max_width
        alpha = probe_video(self.path)["alpha"]
        with av.open(str(self.path)) as c:
            vs = c.streams.video[0]
            fps = float(vs.average_rate or vs.guessed_rate or 30)
            dur = float(vs.duration * vs.time_base) if vs.duration else float(c.duration or 0) / 1e6
            info = self.info
            info.update({"width": vs.codec_context.width, "height": vs.codec_context.height, "fps": round(fps, 3),
                         "duration": round(dur, 3), "audio": bool(c.streams.audio), "codec": vs.codec_context.name,
                         **({"transparent": True} if alpha else {})})
            below = _checkerboard(info["width"], info["height"]) if alpha else None
            whole = even_times(info["duration"], self.whole)
            want = sorted(times) if times is not None else None
            next_t, n = 0.0, 0
            pos = 0.0
            while True:
                jump = None
                for f in decoded(c, vs):
                    t = float(f.pts * f.time_base) if f.pts is not None else n / fps
                    n += 1
                    if self.every and not alpha:
                        self.every(t, f)
                    take = False
                    if want is not None:
                        if t + 0.5 / fps < pos:
                            continue
                        while want and want[0] <= t + 0.5 / fps:
                            want.pop(0)
                            take = True
                    elif step is not None:
                        if t + 0.5 / fps >= next_t:
                            take, next_t = True, next_t + step
                    else:
                        take = True
                    keep = bool(whole) and whole[0] <= t + 0.5 / fps
                    if take or keep:
                        img = _shown(f, below) if alpha else Image.fromarray(f.to_ndarray(format="rgb24"))
                    if keep:
                        whole = [w for w in whole if w > t + 0.5 / fps]
                        self.kept.append((t, np.asarray(img)))
                    if take:
                        if max_width and img.width > max_width:
                            img = img.resize((max_width, round(img.height * max_width / img.width)), Image.BILINEAR)
                        yield t, np.asarray(img)
                    if want is not None and want and want[0] - t > SEEK:
                        jump = want[0]
                        break
                    if want is not None and not want:
                        break
                if jump is None:
                    break
                pos = jump - 0.5 / fps
                c.seek(int(max(0.0, jump - 1.0) / vs.time_base), stream=vs, backward=True)
            info["frames"] = n if times is None else info.get("frames")
            if times is None and n:
                info["duration"] = round(max(info["duration"], n / fps), 3)


def decode(path: str | Path, times: list[float] | None = None, step: float | None = None,
           max_width: int | None = None) -> tuple[list[tuple[float, np.ndarray]], dict]:
    it = frames(path, times, step, max_width)
    out = list(it)
    return out, it.info


def sheet(frames: list[tuple[float, np.ndarray]], cols: int = 4, thumb: int = 480) -> Image.Image:
    if not frames:
        return Image.new("RGB", (thumb, 40), (24, 24, 24))
    h, w = frames[0][1].shape[:2]
    th = round(thumb * h / w)
    rows = (len(frames) + cols - 1) // cols
    pad = 4
    im = Image.new("RGB", (cols * (thumb + pad) + pad, rows * (th + pad) + pad), (24, 24, 24))
    d = ImageDraw.Draw(im)
    for i, (t, f) in enumerate(frames):
        x, y = pad + (i % cols) * (thumb + pad), pad + (i // cols) * (th + pad)
        im.paste(Image.fromarray(f[..., :3]).resize((thumb, th), Image.BILINEAR), (x, y))
        lab = f"{t:.2f}s"
        d.rectangle((x, y, x + 7 * len(lab) + 6, y + 14), fill=(0, 0, 0))
        d.text((x + 3, y + 1), lab, fill=(255, 255, 255))
    return im


def even_times(duration: float, n: int) -> list[float]:
    return [round(duration * (i + 0.5) / n, 3) for i in range(n)]


def strip_times(center: float, span: float = 0.5, n: int = 8) -> list[float]:
    return [round(max(0.0, center - span / 2 + span * i / (n - 1)), 3) for i in range(n)]


def contact_sheet(video: str | Path, out: str | Path, n: int = 16, times: list[float] | None = None,
                  cols: int = 4, thumb: int = 480) -> Path:
    _, info = decode(video, times=[0.0])
    ts = times if times is not None else even_times(info["duration"], n)
    frames, _ = decode(video, times=ts)
    sheet(frames, cols=cols, thumb=thumb).save(out, quality=90)
    return Path(out)


MOVED = 40
FLAT = 2.0


def spread(img: np.ndarray) -> float:
    return float(img[..., :3].std(axis=(0, 1)).max())


def _sound(video: str | Path) -> dict:
    meter = Meter()
    for block in decoded_sound(video):
        meter.add(block)
    facts = meter.result()
    low = quiet(facts["lufs"])
    return {**facts, **({"quiet": low[1]} if low else {})}


def inspect(video: str | Path, still: float | None = None, out: Path | None = None, n: int = 16, expected: Expected | None = None) -> dict:
    steady = Steady()
    it = frames(video, step=0.1, max_width=320, whole=n if out else 0, every=steady.add)
    info = it.info
    std, empty, black, frozen = [], [], [], []
    run0 = prev = t_prev = None
    for t, f in it:
        m, s = float(f.mean()), spread(f)
        std.append(s)
        if s < FLAT:
            empty.append(round(t, 2))
        if m < 8 and s < 4:
            black.append(round(t, 2))
        if prev is not None:
            d = np.abs(f.astype(np.int16) - prev.astype(np.int16))
            if d.mean() < 0.3 and (d.max(axis=-1) > MOVED).sum() < 3:
                run0 = t_prev if run0 is None else run0
            else:
                if run0 is not None and t_prev - run0 >= 3.0:
                    frozen.append([round(run0, 2), round(t_prev, 2)])
                run0 = None
        prev, t_prev = f, t
    if run0 is not None and t_prev - run0 >= 3.0:
        frozen.append([round(run0, 2), round(t_prev, 2)])
    if out:
        sheet(it.kept).save(out, quality=90)
    rep = {**info, "empty_frames_s": _ranges(empty), "black_frames_s": _ranges(black), "frozen_s": frozen,
           "first_frame_empty": bool(std and std[0] < FLAT)}
    problems = []
    if info["audio"]:
        rep["sound"] = _sound(video)
    if info.get("transparent"):
        rep["problems"] = problems
        return rep
    rep |= steady.found(info["fps"], expected)
    if expected and rep["flicker_s"]:
        problems.append(f"noise that changes from frame to frame in still parts of the picture at {rep['flicker_s']}: more samples on the 3D "
                        "Scene drawn there")
    if expected and rep["jumps_s"]:
        problems.append(f"the picture jumps for one frame at {rep['jumps_s']}, where no layer, key or cut of the film changes it")
    held = [r for r in frozen if still is not None and r[1] - r[0] >= still]
    if held:
        problems.append(f"no change for {still:g} s or more at {held}")
    if black:
        problems.append(f"black frames at {rep['black_frames_s']}")
    rep["problems"] = problems
    return rep


def _ranges(ts: list[float], gap: float = 0.15) -> list[list[float]]:
    out: list[list[float]] = []
    for t in ts:
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    return out
