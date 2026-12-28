from __future__ import annotations

import wave
from pathlib import Path

import av
import numpy as np


def write_beeps(path: str | Path, duration: float, beeps: list[float], rate: int = 44100, channels: int = 1,
                tone: float = 1000.0, length: float = 0.05) -> None:
    n = int(round(duration * rate))
    sig = np.zeros(n, np.float32)
    for t in beeps:
        a = int(round(t * rate))
        b = min(n, a + int(length * rate))
        sig[a:b] = 0.8 * np.sin(2 * np.pi * tone * np.arange(b - a) / rate)
    pcm = (np.clip(sig, -1, 1) * 32767).astype(np.int16)
    pcm = np.repeat(pcm[:, None], channels, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def flash_comp(duration: float, flashes: list[float], fps: float = 30, w: int = 320, h: int = 180) -> dict:
    layers = [{"v": 1, "kind": "background", "params": {"fill": "#000000"}, "chain": []}]
    for t in flashes:
        layers.append({"v": 1, "kind": "background", "params": {"fill": "#ffffff"}, "start": t,
                       "duration": 1 / fps, "chain": []})
    layers.append({"v": 1, "kind": "text", "params": {"text": "{frame}", "size": 0.1, "color": "#808080"},
                   "chain": [{"v": 1, "kind": "transform", "params": {"x": 0.1, "y": 0.1}}]})
    return {"v": 1, "kind": "composition", "canvas": {"width": w, "height": h, "fps": fps, "duration": duration,
                                                      "background": "#000"}, "layers": layers}


def probe(path: str | Path) -> dict:
    out: dict = {}
    with av.open(str(path)) as c:
        out["format_duration"] = c.duration / 1e6 if c.duration else None
        v = c.streams.video[0]
        out["video"] = {"codec": v.codec_context.name, "width": v.width, "height": v.height,
                        "pix_fmt": v.codec_context.pix_fmt, "frames": v.frames,
                        "fps": float(v.average_rate), "duration": float(v.duration * v.time_base) if v.duration else None,
                        "start": float(v.start_time * v.time_base) if v.start_time is not None else None,
                        "colorspace": str(getattr(v.codec_context, "colorspace", ""))}
        if c.streams.audio:
            a = c.streams.audio[0]
            out["audio"] = {"codec": a.codec_context.name, "rate": a.rate, "channels": a.channels,
                            "duration": float(a.duration * a.time_base) if a.duration else None,
                            "start": float(a.start_time * a.time_base) if a.start_time is not None else None}
    with open(path, "rb") as f:
        head = f.read(1 << 16)
    moov, mdat = head.find(b"moov"), head.find(b"mdat")
    out["faststart"] = moov != -1 and (mdat == -1 or moov < mdat)
    return out


def flash_times(path: str | Path, threshold: float = 200) -> list[float]:
    times, prev = [], False
    with av.open(str(path)) as c:
        for f in c.decode(video=0):
            bright = f.to_ndarray(format="gray")[f.height // 2:, :].mean() > threshold
            if bright and not prev:
                times.append(float(f.pts * f.time_base))
            prev = bright
    return times


def beep_times(path: str | Path, threshold: float = 0.2) -> tuple[list[float], float]:
    chunks, rate, start = [], None, None
    with av.open(str(path)) as c:
        s = c.streams.audio[0]
        for f in c.decode(audio=0):
            rate = f.sample_rate
            if start is None:
                start = float(f.pts * f.time_base) if f.pts is not None else 0.0
            chunks.append(f.to_ndarray().reshape(f.layout.nb_channels if hasattr(f.layout, "nb_channels") else len(f.layout.channels), -1)[0])
    sig = np.abs(np.concatenate(chunks))
    on = sig > threshold
    edges = np.flatnonzero(on & ~np.concatenate([[False], on[:-1]]))
    times, last = [], -1e9
    for e in edges:
        t = start + e / rate
        if t - last > 0.2:
            times.append(t)
        last = t
    return times, len(sig) / rate
