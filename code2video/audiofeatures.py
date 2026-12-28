from __future__ import annotations

import math

import numpy as np

from .media import kept

HOP_RATE = 200
HIT_RIPPLE, HIT_ATTACK = 0.012, 0.03
BANDS = {"full": (0.0, 0.0), "low": (20.0, 250.0), "mid": (250.0, 4000.0), "high": (4000.0, 16000.0)}


def mono(signal: np.ndarray) -> np.ndarray:
    x = np.asarray(signal, np.float64)
    return x.mean(0) if x.ndim == 2 else x


def from_comfy_audio(audio: dict) -> tuple[np.ndarray, int]:
    w = audio["waveform"]
    w = w[0] if w.ndim == 3 else w
    arr = w.detach().cpu().float().numpy() if hasattr(w, "detach") else np.asarray(w, np.float32)
    return np.ascontiguousarray(arr, np.float32), int(audio["sample_rate"])


def band_filter(x: np.ndarray, sr: int, lo: float, hi: float) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    nyq = sr / 2
    lo = max(lo, 0.0)
    hi = min(hi, nyq * 0.98) if hi > 0 else 0.0
    if lo <= 0 and hi <= 0:
        return x
    if lo <= 0:
        sos = butter(4, hi, btype="lowpass", fs=sr, output="sos")
    elif hi <= 0 or hi <= lo:
        sos = butter(4, min(lo, nyq * 0.98), btype="highpass", fs=sr, output="sos")
    else:
        sos = butter(4, [lo, hi], btype="bandpass", fs=sr, output="sos")
    return sosfiltfilt(sos, x)


def rms_envelope(x: np.ndarray, sr: int, rate: int = HOP_RATE, window: float = 0.01) -> np.ndarray:
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    n = int(math.ceil(len(x) / sr * rate))
    centres = np.arange(n) * (sr / rate)
    a = np.clip(np.round(centres - window * sr / 2).astype(np.int64), 0, len(x))
    b = np.clip(np.round(centres + window * sr / 2).astype(np.int64), 0, len(x))
    return np.sqrt(np.maximum(c[b] - c[a], 0) / np.maximum(b - a, 1))


def smooth(env: np.ndarray, attack: float, release: float, rate: int = HOP_RATE) -> np.ndarray:
    ca = math.exp(-1.0 / (rate * attack)) if attack > 0 else 0.0
    cr = math.exp(-1.0 / (rate * release)) if release > 0 else 0.0
    out = np.empty_like(env, dtype=np.float64)
    cur = np.zeros(env.shape[1:]) if env.ndim > 1 else 0.0
    for i in range(len(env)):
        x = env[i]
        c = np.where(x > cur, ca, cr) if env.ndim > 1 else (ca if x > cur else cr)
        cur = x + (cur - x) * c
        out[i] = cur
    return out


def shape(env: np.ndarray, *, normalize: str = "global", scale: str = "linear", db_range: float = 48.0,
          gate: float = 0.0) -> np.ndarray:
    e = np.asarray(env, np.float64)
    if normalize == "band" and e.ndim > 1:
        e = e / np.maximum(e.max(0, keepdims=True), 1e-12)
    elif normalize != "none":
        e = e / max(float(e.max()) if e.size else 0.0, 1e-12)
    if scale == "db":
        e = np.clip((20 * np.log10(np.maximum(e, 1e-12)) + db_range) / db_range, 0, 1)
    e = np.clip(e, 0, 1)
    if gate > 0:
        e = np.where(e < gate, 0.0, e)
    return e


def band_envelope(signal: np.ndarray, sr: int, band: str = "full", low: float = 0.0, high: float = 0.0,
                  rate: int = HOP_RATE) -> np.ndarray:
    lo, hi = (low, high) if band == "custom" else BANDS[band]
    return rms_envelope(band_filter(mono(signal), sr, lo, hi), sr, rate)


def band_edges(n: int, fmin: float, fmax: float) -> np.ndarray:
    return np.geomspace(fmin, fmax, n + 1)


def multiband(signal: np.ndarray, sr: int, n: int = 16, fmin: float = 40.0, fmax: float = 16000.0,
              rate: int = HOP_RATE, nfft: int = 2048) -> np.ndarray:
    x = mono(signal)
    fmax = min(fmax, sr / 2 * 0.98)
    edges = band_edges(n, fmin, fmax)
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    idx = np.clip(np.searchsorted(freqs, edges), 0, len(freqs) - 1)
    lo, hi = idx[:-1], np.maximum(idx[1:], idx[:-1] + 1)
    frames = int(math.ceil(len(x) / sr * rate))
    pad = np.concatenate([np.zeros(nfft // 2), x, np.zeros(nfft)])
    win = np.hanning(nfft)
    out = np.zeros((frames, n))
    for c0 in range(0, frames, 1024):
        c1 = min(c0 + 1024, frames)
        starts = np.round(np.arange(c0, c1) * (sr / rate)).astype(np.int64)
        seg = pad[starts[:, None] + np.arange(nfft)[None, :]] * win
        pw = np.abs(np.fft.rfft(seg, axis=1)) ** 2
        cs = np.concatenate([np.zeros((pw.shape[0], 1)), np.cumsum(pw, axis=1)], axis=1)
        out[c0:c1] = np.sqrt((cs[:, hi] - cs[:, lo]) / (hi - lo))
    return out


def waveform_peaks(signal: np.ndarray, n: int = 800) -> list[float]:
    x = np.abs(mono(signal))
    if not len(x):
        return [0.0] * n
    edges = np.linspace(0, len(x), n + 1).astype(np.int64)
    peaks = np.array([x[a:max(b, a + 1)].max() if a < len(x) else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    top = peaks.max() or 1.0
    return [round(float(v), 4) for v in peaks / top]


def _energy_ms(x: np.ndarray, sr: int) -> tuple[np.ndarray, float]:
    b = max(int(sr / 1000), 1)
    n = len(x) // b
    return np.sqrt((x[:n * b].reshape(n, b) ** 2).mean(1)), b / sr


def refine(times: list[float], x: np.ndarray, sr: int, window: float = 0.04) -> list[float]:
    env, step = _energy_ms(x, sr)
    rise = np.diff(env, prepend=env[:1])
    n, back = int(round(HIT_RIPPLE / step)), int(round(HIT_ATTACK / step))
    above = env - np.lib.stride_tricks.sliding_window_view(np.pad(env, (n, 0)), n).max(1)[:len(env)]
    out = []
    for t in times:
        a, b = max(int((t - window) / step), 0), min(int((t + window) / step) + 1, len(rise))
        if b <= a:
            out.append(t)
            continue
        k = a + int(np.argmax(rise[a:b]))
        if rise[k] <= 0:
            out.append(round(t, 4))
            continue
        first = max(k - back, 0)
        first += int(np.argmax(above[first:k + 1]))
        if above[k] < rise[k] / 2 <= above[first]:
            k = first
        p0, p1 = env[k - 1] ** 2 if k else 0.0, env[k] ** 2
        p2 = env[k + 1] ** 2 if k + 1 < len(env) else p1
        f = 1 - (p1 - p0) / (p2 - p0) if p2 > p1 > p0 else 0.0
        out.append(round((k + min(max(f, 0.0), 1.0)) * step, 5))
    return out


def _flux(x: np.ndarray, sr: int, hop_s: float = 0.01, nfft: int = 2048) -> tuple[np.ndarray, float]:
    hop = max(int(round(sr * hop_s)), 1)
    frames = int(len(x) // hop) + 1
    pad = np.concatenate([np.zeros(nfft // 2), x, np.zeros(nfft)])
    win = np.hanning(nfft)
    prev = None
    flux = np.zeros(frames)
    for c0 in range(0, frames, 512):
        c1 = min(c0 + 512, frames)
        seg = pad[np.arange(c0, c1)[:, None] * hop + np.arange(nfft)[None, :]] * win
        mag = np.log1p(10 * np.abs(np.fft.rfft(seg, axis=1)))
        if prev is None:
            prev = mag[:1]
        d = np.diff(np.concatenate([prev, mag]), axis=0)
        flux[c0:c1] = np.maximum(d, 0).sum(1)
        prev = mag[-1:]
    k = max(int(0.1 / hop_s), 1)
    local = np.convolve(flux, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
    return np.maximum(flux - local, 0), hop / sr


def _tempo(env: np.ndarray, step: float, lo_bpm: float = 60, hi_bpm: float = 200, prior: float = 120) -> float:
    e = env - env.mean()
    n = len(e)
    f = np.fft.rfft(e, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    lags = np.arange(n) * step
    bpm = np.where(lags > 0, 60 / np.maximum(lags, 1e-9), 0)
    ok = (bpm >= lo_bpm) & (bpm <= hi_bpm)
    w = np.exp(-0.5 * (np.log2(np.maximum(bpm, 1e-9) / prior) / 1.0) ** 2)
    score = np.where(ok, ac * w, -np.inf)
    k = int(np.argmax(score))
    if 0 < k < n - 1 and np.isfinite(score[k - 1]) and np.isfinite(score[k + 1]):
        a, b, c = ac[k - 1], ac[k], ac[k + 1]
        den = a - 2 * b + c
        if den != 0:
            return k + 0.5 * (a - c) / den
    return float(k)


def _track(env: np.ndarray, period: float, tightness: float = 100.0) -> list[int]:
    n = len(env)
    e = env / (env.std() or 1.0)
    score = e.copy()
    back = np.full(n, -1)
    lo, hi = int(round(period / 2)), int(round(2 * period))
    for t in range(lo, n):
        a, b = max(t - hi, 0), t - lo + 1
        if b <= a:
            continue
        prev = np.arange(a, b)
        cand = score[prev] - tightness * np.log((t - prev) / period) ** 2
        k = int(np.argmax(cand))
        if cand[k] > 0:
            score[t] = e[t] + cand[k]
            back[t] = prev[k]
    tail = np.arange(max(n - int(round(period)), 0), n)
    t = int(tail[np.argmax(score[tail])]) if len(tail) else n - 1
    beats = []
    while t >= 0:
        beats.append(t)
        t = int(back[t])
    beats = beats[::-1]
    if beats:
        floor = 0.25 * float(np.median(e[beats]))
        while beats and e[beats[-1]] < floor:
            beats.pop()
        while beats and e[beats[0]] < floor:
            beats.pop(0)
    return beats


def _peaks(env: np.ndarray, step: float, spacing: float = 0.05, delta: float = 0.1) -> list[int]:
    w = max(int(round(0.03 / step)), 1)
    thr = env.mean() + delta * env.max()
    out, last = [], -10 ** 9
    for i in range(len(env)):
        a, b = max(i - w, 0), min(i + w + 1, len(env))
        if env[i] >= thr and env[i] == env[a:b].max() and (i - last) * step >= spacing:
            out.append(i)
            last = i
    return out


def _on_the_beat(beats: list[float], x: np.ndarray, sr: int) -> list[float]:
    if len(beats) < 4:
        return beats
    env, step = _energy_ms(band_filter(x, sr, 0.0, 200.0), sr)
    rise = np.maximum(np.diff(env, prepend=env[:1]), 0)

    def strength(ts):
        out = 0.0
        for t in ts:
            a, b = max(int((t - 0.025) / step), 0), min(int((t + 0.025) / step) + 1, len(rise))
            out += float(rise[a:b].max()) if b > a else 0.0
        return out / max(len(ts), 1)
    mids = [(a + b) / 2 for a, b in zip(beats, beats[1:])]
    if strength(mids) <= 1.5 * strength(beats):
        return beats
    half = (beats[1] - beats[0]) / 2
    last = [beats[-1] + half] if beats[-1] + half < len(x) / sr else []
    return ([beats[0] - half] if beats[0] - half >= 0 else []) + mids + last


LIBROSA_CHILD = r"""
import json, sys
import numpy as np
import librosa
x = np.load(sys.argv[1]); sr = int(sys.argv[2]); hint = float(sys.argv[3])
y = librosa.resample(x, orig_sr=sr, target_sr=22050) if sr != 22050 else x
oenv = librosa.onset.onset_strength(y=y, sr=22050, hop_length=256, aggregate=np.median)
_, beats = librosa.beat.beat_track(onset_envelope=oenv, sr=22050, hop_length=256, units="time", start_bpm=hint,
                                   tightness=100)
onsets = librosa.onset.onset_detect(onset_envelope=oenv, sr=22050, hop_length=256, units="time")
print(json.dumps({"beats": [float(b) for b in beats], "onsets": [float(o) for o in onsets]}))
"""
_librosa_failed: str | None = None


def _librosa_beats(x: np.ndarray, sr: int, bpm_hint: float) -> tuple[list, list]:
    global _librosa_failed
    import json
    import os
    import subprocess
    import sys
    import tempfile
    if _librosa_failed:
        raise RuntimeError(_librosa_failed)
    fd, tmp = tempfile.mkstemp(prefix="c2v-beats-", suffix=".npy")
    os.close(fd)
    try:
        np.save(tmp, x.astype(np.float32))
        kw = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == "win32" else {}
        env = {**os.environ, "NUMBA_CACHE_DIR": str(kept("numba"))}
        r = subprocess.run([sys.executable, "-I", "-c", LIBROSA_CHILD, tmp, str(sr), str(bpm_hint)],
                           capture_output=True, text=True, timeout=600, env=env, **kw)
    finally:
        os.unlink(tmp)
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()[-1:] or [f"exit code {r.returncode}"]
        _librosa_failed = f"librosa failed ({tail[0][:160]})"
        raise RuntimeError(_librosa_failed)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    return out["beats"], out["onsets"]


def librosa_installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("librosa") is not None


def beat_grid(signal: np.ndarray, sr: int, *, method: str = "auto", beats_per_bar: int = 4,
              bpm_hint: float = 120.0) -> dict:
    x = mono(signal)
    used = "builtin"
    beats = onsets = None
    if method in ("auto", "librosa"):
        if not librosa_installed():
            if method == "librosa":
                raise RuntimeError("librosa is not installed")
            used = "builtin (librosa not installed)"
        else:
            try:
                beats, onsets = _librosa_beats(x, sr, bpm_hint)
                used = "librosa"
            except (RuntimeError, OSError, ValueError) as e:
                if method == "librosa":
                    raise
                used = f"builtin ({e})"
    if beats is None:
        env, step = _flux(x, sr)
        period = _tempo(env, step, prior=bpm_hint)
        beats = [i * step for i in _track(env, period)] if period > 0 else []
        onsets = [i * step for i in _peaks(env, step)]
    beats = _on_the_beat(beats, x, sr)
    beats = refine(beats, x, sr)
    onsets = refine(onsets, x, sr, window=0.02)
    ibi = np.diff(beats)
    bpm = round(60.0 / float(np.median(ibi)), 2) if len(ibi) else 0.0
    downbeats = []
    if beats and beats_per_bar > 0:
        low = band_filter(x, sr, 0.0, 200.0)
        strength = []
        for t in beats:
            a, b = int(t * sr), int((t + 0.06) * sr)
            strength.append(float(np.sqrt((x[a:b] ** 2).mean() + 1e-20)) + float(np.sqrt((low[a:b] ** 2).mean()
                                                                                           + 1e-20)))
        s = np.array(strength)
        means = np.array([s[p::beats_per_bar].mean() for p in range(min(beats_per_bar, len(beats)))])
        phase = int(np.argmax(means >= 0.99 * means.max()))
        downbeats = beats[phase::beats_per_bar]
    return {"beats": beats, "bpm": bpm, "downbeats": downbeats, "onsets": onsets, "method": used}
