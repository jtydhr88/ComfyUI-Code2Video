from __future__ import annotations

import math

import numpy as np

BLOCK = 1 << 17
CEILING = 10 ** (-1 / 20)
ATTACK, HOLD = 0.005, 0.06


def _min_window(x: np.ndarray, back: int, ahead: int) -> np.ndarray:
    from scipy.ndimage import minimum_filter1d
    if (back + ahead) % 2:
        back += 1
    y = minimum_filter1d(x, size=back + ahead + 1, mode="nearest")
    d = (back - ahead) // 2
    return np.concatenate([np.full(d, y[0]), y[:len(y) - d]]) if d > 0 else y


def _trailing_mean(x: np.ndarray, n: int) -> np.ndarray:
    c = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    idx = np.arange(1, len(x) + 1)
    lo = np.maximum(idx - n, 0)
    return (c[idx] - c[lo]) / (idx - lo)


def limit(buf: np.ndarray, rate: int, ceiling: float = CEILING) -> dict:
    n = buf.shape[1]
    peak = np.empty(n, np.float32)
    for s in range(0, n, BLOCK):
        peak[s:s + BLOCK] = np.abs(buf[:, s:s + BLOCK]).max(0)
    top = float(peak.max()) if n else 0.0
    if top <= ceiling:
        return {"peak": top, "reduction_db": 0.0}
    att, hold = max(int(ATTACK * rate), 1), int(HOLD * rate)
    margin, low = att + hold + 2, 1.0
    for s in range(0, n, 8 * BLOCK):
        e = min(s + 8 * BLOCK, n)
        a, b = max(s - margin, 0), min(e + margin, n)
        if peak[a:b].max() <= ceiling:
            continue
        req = np.minimum(1.0, ceiling / np.maximum(peak[a:b].astype(np.float64), 1e-12))
        try:
            g = np.minimum(_trailing_mean(_min_window(req, hold, att), att + 1), req)
        except ImportError:
            g = req
        g = g[s - a:e - a]
        low = min(low, float(g.min()))
        buf[:, s:e] *= g.astype(np.float32)
    np.clip(buf, -ceiling, ceiling, out=buf)
    return {"peak": top, "reduction_db": float(-20 * math.log10(max(low, 1e-9)))}


