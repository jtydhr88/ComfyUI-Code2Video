from __future__ import annotations

import math

import numpy as np

RATE = 48000
HOP = RATE // 10
BLOCK = 1 << 20
SHELF = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
HIGHPASS = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])
SILENCE, RELATIVE = -70.0, -10.0
LOW, APART = -26.0, 20.0
PRACTICE = "ATSC A/85 asks for -24 LKFS with 2 dB to either side, EBU R 128 for -23 LUFS, music services play at about -14"


def _db(power):
    return -0.691 + 10 * np.log10(np.maximum(power, 1e-20))


class Meter:
    def __init__(self) -> None:
        self.sos = np.array([[*b, *a] for b, a in (SHELF, HIGHPASS)])
        self.state = np.zeros((2, 2, 2))
        self.rest = np.zeros(0)
        self.power: list[np.ndarray] = []
        self.peak, self.samples = 0.0, 0

    def add(self, stereo: np.ndarray) -> None:
        for k in range(0, stereo.shape[1], BLOCK):
            self._add(stereo[:, k:k + BLOCK])

    def _add(self, stereo: np.ndarray) -> None:
        from scipy.signal import sosfilt
        self.peak = max(self.peak, float(np.abs(stereo).max()))
        self.samples += stereo.shape[1]
        y, self.state = sosfilt(self.sos, np.asarray(stereo, np.float64), axis=1, zi=self.state)
        flat = np.concatenate([self.rest, (y * y).sum(0)])
        n = len(flat) // HOP
        self.power.append(flat[:n * HOP].reshape(n, HOP).mean(1))
        self.rest = flat[n * HOP:]

    def hops(self) -> np.ndarray:
        last = [np.array([self.rest.mean()])] if len(self.rest) else []
        return np.concatenate([*self.power, *last]) if self.samples else np.zeros(0)

    def result(self) -> dict:
        hops, seconds = self.hops(), self.samples / RATE
        n = min(4, len(hops))
        blocks = np.convolve(hops, np.ones(n) / n, "valid") if n else hops
        loud, lufs = blocks[_db(blocks) > SILENCE], None
        if len(loud):
            lufs = round(float(_db(loud[_db(loud) > _db(loud.mean()) + RELATIVE].mean())), 1)
        silent: list[list[float]] = []
        for i in np.flatnonzero(_db(blocks) <= SILENCE):
            a, b = int(i) * HOP / RATE, min((int(i) + n) * HOP / RATE, seconds)
            if silent and a <= silent[-1][1]:
                silent[-1][1] = b
            else:
                silent.append([a, b])
        return {"lufs": lufs, "peak_db": round(20 * math.log10(self.peak), 1) if self.peak > 0 else None,
                "silent": [[round(a, 2), round(b, 2)] for a, b in silent]}

    def level(self) -> list[float | None]:
        hops = self.hops()
        db = [float(_db(hops[i:i + 10].mean())) for i in range(0, len(hops), 10)]
        return [round(x, 1) if x > SILENCE else None for x in db]


def quiet(lufs: float | None) -> tuple[str, str] | None:
    if lufs is None:
        return "warning", f"it is silent: nothing in it reaches {SILENCE:g} LUFS, the level below which ITU-R BS.1770 counts nothing"
    if lufs < LOW:
        return "info", f"it measures {lufs:g} LUFS; {PRACTICE}"
    return None
