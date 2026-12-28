from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.signal import butter, lfilter, oaconvolve, sosfilt

DECAY = (0.25, 4.0)
LINES = np.array([0.0297, 0.0371, 0.0411, 0.0437, 0.0533, 0.0617, 0.0683, 0.0797])
SPREAD = ((0.0051, 0.7), (0.0077, 0.7), (0.0100, 0.6), (0.0127, 0.6))
LEFT, RIGHT = np.array([1, 1, -1, -1, 1, 1, -1, -1.0]), np.array([1, -1, -1, 1, 1, -1, -1, 1.0])
DAMP = 0.3


def decay(size: float) -> float:
    return DECAY[0] * (DECAY[1] / DECAY[0]) ** min(max(size, 0.0), 1.0)


@lru_cache(maxsize=8)
def response(size: float, rate: int) -> np.ndarray:
    seconds = decay(size)
    delays = np.rint(LINES * (0.35 + 0.95 * min(max(size, 0.0), 1.0)) * rate).astype(int)
    gains = 10 ** (-3 * delays / (rate * seconds))
    n, step, most = int(1.2 * seconds * rate), int(delays.min()), int(delays.max())
    push = np.zeros(rate // 4)
    push[0] = 1.0
    for d, g in ((int(s * rate), g) for s, g in SPREAD):
        push = lfilter([-g, *[0.0] * (d - 1), 1.0], [1.0, *[0.0] * (d - 1), -g], push)
    lines = np.zeros((2, 8, most + n))
    lines[0, 0::2, most:most + len(push)] = lines[1, 1::2, most:most + len(push)] = push
    out, held = np.zeros((2, 2, n)), np.zeros((2, 8, 1))
    for a in range(0, n, step):
        b = min(a + step, n)
        back = np.stack([lines[:, i, most + a - d:most + b - d] for i, d in enumerate(delays)], 1)
        back, held = lfilter([1 - DAMP], [1.0, -DAMP], back * gains[:, None], axis=-1, zi=held)
        out[..., a:b] = np.einsum("oi,sin->son", np.stack([LEFT, RIGHT]), back)
        lines[..., most + a:most + b] += back - back.sum(1, keepdims=True) / 4
    return (out / np.sqrt((out ** 2).sum((1, 2), keepdims=True))).astype(np.float32)


def cut(sound: np.ndarray, low: float, high: float, rate: int) -> np.ndarray:
    for at, kind in ((low, "highpass"), (high, "lowpass")):
        if at > 0:
            sos = butter(2, min(at, 0.49 * rate), kind, fs=rate, output="sos")
            sound = sosfilt(sos, sound, axis=1).astype(np.float32)
    return sound


def reverberant(sound: np.ndarray, wet: float, size: float, rate: int, samples: int) -> np.ndarray:
    room = response(size, rate)
    out = np.zeros((2, min(samples, sound.shape[1] + room.shape[2] - 1)), np.float32)
    if not sound.shape[1]:
        return out
    out[:, :sound.shape[1]] = sound * (1 - wet)
    for side in (0, 1):
        for ear in (0, 1):
            out[ear] += wet * oaconvolve(sound[side], room[side, ear])[:out.shape[1]]
    return out
