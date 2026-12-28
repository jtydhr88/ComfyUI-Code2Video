from __future__ import annotations

from pathlib import Path

import numpy as np

from code2video.render.audio import write_wav_float

SR = 48000


def write(path: Path, x: np.ndarray, sr: int = SR) -> Path:
    write_wav_float(path, x, sr)
    return path


def impulses(times: list[float], dur: float, sr: int = SR, amp: float = 0.5) -> np.ndarray:
    x = np.zeros(int(round(dur * sr)), np.float32)
    for t in times:
        x[int(round(t * sr))] = amp
    return x


def tone(freq: float, dur: float, sr: int = SR, amp: float = 0.25) -> np.ndarray:
    return (amp * np.sin(2 * np.pi * freq * np.arange(int(round(dur * sr))) / sr)).astype(np.float32)


def click(sr: int, freq: float = 1600, amp: float = 0.5, length: float = 0.03) -> np.ndarray:
    n = int(length * sr)
    k = np.arange(n)
    return (amp * np.sin(2 * np.pi * freq * k / sr) * np.exp(-k / (0.008 * sr))).astype(np.float32)


def click_track(bpm: float, dur: float, offset: float = 0.3713, sr: int = SR, per_bar: int = 4
                ) -> tuple[np.ndarray, list[float]]:
    period = 60.0 / bpm
    times = [offset + i * period for i in range(int((dur - offset - 0.05) / period) + 1)]
    return clicks_at(times, dur, sr, per_bar), times


def drifting_times(bpm0: float, bpm1: float, dur: float, offset: float = 0.3713) -> list[float]:
    times = [offset]
    while times[-1] + 60.0 / bpm0 < dur - 0.05:
        times.append(times[-1] + 60.0 / (bpm0 + (bpm1 - bpm0) * times[-1] / dur))
    return times


def clicks_at(times: list[float], dur: float, sr: int = SR, per_bar: int = 4) -> np.ndarray:
    x = np.zeros(int(round(dur * sr)), np.float32)
    for i, t in enumerate(times):
        c = click(sr, 800, 0.9) if i % per_bar == 0 else click(sr, 1600, 0.5)
        a = int(round(t * sr))
        x[a:a + len(c)] += c[:len(x) - a]
    return x


def kick(sr: int, amp: float = 0.9) -> np.ndarray:
    n = int(0.25 * sr)
    k = np.arange(n) / sr
    f = 50 + 90 * np.exp(-k / 0.03)
    return (amp * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-k / 0.12)).astype(np.float32)


def hat(sr: int, amp: float = 0.25, seed: int = 0) -> np.ndarray:
    from scipy.signal import butter, sosfilt
    n = int(0.05 * sr)
    noise = np.random.RandomState(seed).randn(n)
    hp = sosfilt(butter(4, 7000, "highpass", fs=sr, output="sos"), noise)
    return (amp * hp / np.abs(hp).max() * np.exp(-np.arange(n) / (0.012 * sr))).astype(np.float32)


def drum_loop(bpm: float, dur: float, sr: int = SR, offset: float = 0.25, pad: bool = True
              ) -> tuple[np.ndarray, list[float]]:
    period = 60.0 / bpm
    beats = [offset + i * period for i in range(int((dur - offset - 0.3) / period) + 1)]
    x = np.zeros(int(round(dur * sr)), np.float32)
    k, h = kick(sr), hat(sr)

    def put(sig, t):
        a = int(round(t * sr))
        x[a:a + len(sig)] += sig[:max(len(x) - a, 0)]
    for b in beats:
        put(k, b)
        put(h, b + period / 2)
    if pad:
        t = np.arange(len(x)) / sr
        x += (0.04 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 277.2 * t) + np.sin(2 * np.pi * 329.6 * t))
              ).astype(np.float32)
    return x, beats


def sweep(f0: float, f1: float, dur: float, sr: int = SR, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(round(dur * sr))) / sr
    k = np.log(f1 / f0) / dur
    return (amp * np.sin(2 * np.pi * f0 * (np.exp(k * t) - 1) / k)).astype(np.float32)


def speech(words: list[tuple[str, float, float]], dur: float, sr: int = SR, amp: float = 0.35, seed: int = 1
           ) -> np.ndarray:
    rng = np.random.RandomState(seed)
    x = np.zeros(int(round(dur * sr)), np.float32)
    for i, (_, s, e) in enumerate(words):
        a, b = int(round(s * sr)), int(round(e * sr))
        n = b - a
        t = np.arange(n) / sr
        f0 = 120 + 30 * rng.rand() + 20 * np.sin(2 * np.pi * 3 * t)
        ph = 2 * np.pi * np.cumsum(f0) / sr
        sig = sum(w * np.sin(k * ph) for k, w in ((1, 1.0), (2, 0.6), (3, 0.5), (5, 0.3), (8, 0.2)))
        env = np.sin(np.pi * np.arange(n) / n) ** 0.5
        x[a:b] += (amp * sig / 2.6 * env).astype(np.float32)
    return x


WORDS = [("Revenue", 0.30, 0.80), ("grew", 0.90, 1.20), ("every", 1.30, 1.65), ("quarter.", 1.75, 2.30),
         ("The", 2.80, 2.95), ("chart", 3.05, 3.40), ("shows", 3.50, 3.85), ("why,", 3.95, 4.30),
         ("and", 4.80, 4.95), ("where", 5.05, 5.40), ("next.", 5.50, 6.00)]


def words_json(words=WORDS) -> list[dict]:
    return [{"text": w, "start": s, "end": e} for w, s, e in words]

