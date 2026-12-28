from __future__ import annotations

import copy
import itertools
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np

from ..schema.timing import Clock, intrinsic, sequence_starts
from ..schema.values import looks_like_anim

RATE = 48000
CONTROL = 200
BLOCK = 1 << 17
CEILING = 10 ** (-1 / 20)
LIMIT_ATTACK, LIMIT_HOLD = 0.005, 0.06


def _num(v, d=0.0) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d


@dataclass
class Placement:
    path: Path
    lo: float
    hi: float
    src_a: float
    src_b: float
    tau_a: float
    tau_b: float
    loop: tuple | None = None
    length: float | None = None
    volume: float = 1.0
    gain: Any = 0.0
    pan: Any = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    ducks: list = field(default_factory=list)
    track_start: float = 0.0
    label: str = ""


def _interval(a: float, b: float, x0: float, x1: float, lo: float, hi: float) -> tuple[float, float] | None:
    if b == 0:
        return (lo, hi) if x0 <= a < x1 and hi > lo else None
    t0, t1 = (x0 - a) / b, (x1 - a) / b
    if b < 0:
        t0, t1 = t1, t0
    s, e = max(lo, t0), min(hi, t1)
    return (s, e) if e - s > 1e-9 else None


def _has_audio(comp: dict) -> bool:
    return bool(comp.get("audio")) or _has_audio_layers(comp.get("layers") or [])


def _has_audio_layers(layers: list) -> bool:
    for lyr in layers:
        if not isinstance(lyr, dict):
            continue
        p = lyr.get("params") or {}
        if lyr.get("kind") == "video" and p.get("audio"):
            return True
        if lyr.get("kind") == "precomp" and isinstance(p.get("composition"), dict) and _has_audio(p["composition"]):
            return True
        if _has_audio_layers(lyr.get("children") or []):
            return True
    return False


class Planner:
    def __init__(self, resolver, warnings: list[str] | None = None):
        self.resolver = resolver
        self.warnings = warnings if warnings is not None else []
        self.out: list[Placement] = []

    def composition(self, comp: dict) -> list[Placement]:
        dur = _num((comp.get("canvas") or {}).get("duration"))
        self.tracks(comp.get("audio") or [], 0.0, 1.0, 0.0, dur, dur, "audio")
        self.layers(comp.get("layers") or [], 0.0, 1.0, 0.0, dur, dur, None, "")
        return self.out

    def track(self, t: dict, a: float, b: float, lo: float, hi: float, cend: float, label: str) -> list[Placement]:
        p = t.get("params") or {}
        start, trim, trim_end = _num(p.get("start")), _num(p.get("trim_start")), _num(p.get("trim_end"))
        dur, loop = _num(p.get("duration")), bool(p.get("loop"))
        length = dur if dur > 0 else None
        if not loop and trim_end > trim and (length is None or length > trim_end - trim):
            length = trim_end - trim
        r = _interval(a, b, 0.0, cend, lo, hi)
        r = r and _interval(a - start, b, 0.0, length if length is not None else math.inf, *r)
        if not r:
            return []
        pl = Placement(self.resolver.resolve(p["src"]), r[0], r[1], trim + a - start, b, a - start, b,
                       loop=(trim, trim_end if trim_end > trim else None) if loop else None, length=length,
                       volume=_num(p.get("volume"), 1.0), gain=p.get("gain", 0.0), pan=p.get("pan", 0.0),
                       fade_in=_num(p.get("fade_in")), fade_out=_num(p.get("fade_out")),
                       track_start=(start - a) / b if b else start, label=label)
        for k, d in enumerate(p.get("duck") or []):
            pl.ducks.append((d, self.track(d["track"], a, b, lo, hi, cend, f"{label}.duck[{k}]")))
        return [pl]

    def tracks(self, tracks: list, a, b, lo, hi, cend, prefix) -> None:
        for i, t in enumerate(tracks):
            self.out.extend(self.track(t, a, b, lo, hi, cend, f"{prefix}[{i}]"))

    def layers(self, layers: list, a, b, lo, hi, cend, seq, prefix) -> None:
        starts = sequence_starts(seq) if seq else None
        for i, lyr in enumerate(layers):
            if not isinstance(lyr, dict):
                continue
            path = f"{prefix}{i}"
            rel = starts[i] if starts else _num(lyr.get("start"))
            d = intrinsic(lyr)
            lend = min(rel + d, cend) if d is not None else cend
            r = _interval(a, b, rel, lend, lo, hi)
            if not r:
                continue
            kind, p = lyr.get("kind"), lyr.get("params") or {}
            la, lb, own = a - rel, b, lend - rel
            silent = False
            for e in lyr.get("chain") or []:
                if e.get("kind") != "timeRemap":
                    continue
                q = e.get("params") or {}
                if q.get("curve") is not None:
                    silent = True
                    break
                v, o = _num(q.get("speed"), 1.0), _num(q.get("offset"))
                la, lb = ((lend - rel) * v + o - v * la, -v * lb) if q.get("reverse") else (v * la + o, v * lb)
                inner = intrinsic({**lyr, "duration": None})
                own = inner if inner is not None else (lend - rel if q.get("reverse") else own) * v + o
            if silent:
                if (kind == "video" and p.get("audio")) or _has_audio_layers([{**lyr, "chain": []}]):
                    self.warnings.append(f"layers[{path}]: sound under a time remap curve is not mixed")
                continue
            r = _interval(la, lb, 0.0, own, *r)
            if not r:
                continue
            if kind == "video" and p.get("audio"):
                trim = _num(p.get("trim_start"))
                self.out.append(Placement(self.resolver.resolve(p["src"]), r[0], r[1], trim + la, lb, la, lb,
                                          loop=(trim, None) if p.get("loop") else None,
                                          volume=_num(p.get("volume"), 1.0), label=f"layers[{path}]"))
            for x in lyr.get("screens") or []:
                self.layers([x], la, lb, r[0], r[1], own, None, path + "/")
            kids = lyr.get("children") or []
            if kids:
                self.layers(kids, la, lb, r[0], r[1], own, lyr if kind == "sequence" else None, path + "/")
            if kind == "precomp" and isinstance(p.get("composition"), dict):
                inner = p["composition"]
                idur = _num((inner.get("canvas") or {}).get("duration"))
                cend_in = min(own, idur) if idur else own
                self.tracks(inner.get("audio") or [], la, lb, r[0], r[1], cend_in, f"layers[{path}].audio")
                self.layers(inner.get("layers") or [], la, lb, r[0], r[1], cend_in, None, path + "/")


def plan(comp: dict, resolver, warnings: list[str] | None = None) -> list[Placement]:
    return Planner(resolver, warnings).composition(comp)


def _probe_seconds(container, stream) -> float:
    if stream.duration is not None and stream.time_base is not None:
        return float(stream.duration * stream.time_base)
    if container.duration is not None:
        return container.duration / 1_000_000
    return 0.0


def decoded(path: str | Path, rate: int = RATE) -> Iterator[np.ndarray]:
    import av
    with av.open(str(path)) as c:
        if not c.streams.audio:
            return
        s = c.streams.audio[0]
        is_mono = s.codec_context.channels == 1
        rs = av.AudioResampler(format="fltp", layout="mono" if is_mono else "stereo", rate=rate)
        for fr in itertools.chain(c.decode(s), [None]):
            for o in rs.resample(fr):
                arr = o.to_ndarray()
                yield np.broadcast_to(arr[:1], (2, arr.shape[1])) if is_mono else arr


def decode_range(path: str | Path, s0: int = 0, s1: int | None = None, rate: int = RATE
                 ) -> tuple[np.ndarray, int | None]:
    import av
    s0 = max(int(s0), 0)
    with av.open(str(path)) as c:
        if not c.streams.audio:
            return np.zeros((2, 0), np.float32), 0
        est = int(math.ceil(_probe_seconds(c, c.streams.audio[0]) * rate)) + rate
    buf = np.zeros((2, max((min(s1, est) if s1 is not None else est) - s0, 0)), np.float32)
    pos = filled = 0
    for arr in decoded(path, rate):
        n = arr.shape[1]
        a, b = max(s0, pos), pos + n if s1 is None else min(pos + n, s1)
        if b > a:
            if b - s0 > buf.shape[1]:
                grown = np.zeros((2, max(b - s0, int(buf.shape[1] * 1.25) + rate)), np.float32)
                grown[:, :filled] = buf[:, :filled]
                buf = grown
            buf[:, a - s0:b - s0] = arr[:, a - pos:b - pos]
            filled = max(filled, b - s0)
        pos += n
        if s1 is not None and pos >= s1:
            return buf[:, :filled], None
    return buf[:, :filled], pos


def resampled(signal: np.ndarray, rate: int) -> np.ndarray:
    x = np.broadcast_to(signal[:1], (2, signal.shape[1])) if len(signal) == 1 else signal[:2]
    if rate == RATE:
        return x
    from scipy.signal import resample_poly
    g = math.gcd(rate, RATE)
    return resample_poly(x, RATE // g, rate // g, axis=1).astype(np.float32)


def decode(path: str | Path, rate: int = RATE) -> np.ndarray:
    return decode_range(path, 0, None, rate)[0]


@dataclass
class Source:
    data: np.ndarray
    s0: int
    length: int | None
    filtered: dict = field(default_factory=dict)


def _src_range(p: Placement, rate: int) -> tuple[int, int | None]:
    if p.loop:
        return int(round(p.loop[0] * rate)), (int(round(p.loop[1] * rate)) + 2 if p.loop[1] else None)
    x = sorted((p.src_a + p.src_b * p.lo, p.src_a + p.src_b * p.hi))
    return max(int(math.floor(x[0] * rate)) - 2, 0), int(math.ceil(x[1] * rate)) + 2


def _all(placements: list[Placement]):
    for p in placements:
        yield p
        for _, mains in p.ducks:
            yield from _all(mains)


def load_sources(placements: list[Placement], rate: int = RATE) -> dict[Path, Source]:
    ranges: dict[Path, list] = {}
    for p in _all(placements):
        a, b = _src_range(p, rate)
        r = ranges.setdefault(p.path, [a, b])
        r[0] = min(r[0], a)
        r[1] = None if r[1] is None or b is None else max(r[1], b)
    out = {}
    for path, (a, b) in ranges.items():
        data, length = decode_range(path, a, b, rate)
        out[path] = Source(data, a, length)
    return out


def _span(p: Placement, sources: dict, rate: int, total: int) -> tuple[int, int] | None:
    lo, hi = p.lo, p.hi
    src = sources[p.path]
    if not p.loop and src.length is not None and p.src_b != 0:
        r = _interval(p.src_a, p.src_b, 0.0, src.length / rate, lo, hi)
        if not r:
            return None
        lo, hi = r
    n0, n1 = max(int(round(lo * rate)), 0), min(int(round(hi * rate)), total)
    return (n0, n1) if n1 > n0 else None


def _has_anim(v: Any) -> bool:
    if looks_like_anim(v):
        return True
    if isinstance(v, (dict, list)):
        return any(_has_anim(x) for x in (v.values() if isinstance(v, dict) else v))
    return False


def _control(p: Placement, value: Any, lo: float, hi: float):
    if not _has_anim(value):
        return None
    from .. import animeval
    v = copy.deepcopy(value)

    def place(o):
        if isinstance(o, dict):
            if looks_like_anim(o) and o.get("kind") == "audio":
                o.setdefault("params", {})["layer_start"] = p.track_start
            for x in o.values():
                place(x)
        elif isinstance(o, list):
            for x in o:
                place(x)
    place(v)
    ts = np.arange(lo, hi + 1.0 / CONTROL, 1.0 / CONTROL)
    (Clock(-p.tau_a / p.tau_b, 1 / p.tau_b) if p.tau_b > 0 else Clock(lo, 1.0, [(t, p.tau_a + p.tau_b * t) for t in ts])).place(v)
    return ts, np.array(animeval.series(v, p.tau_a + p.tau_b * ts), np.float64)


def _lowpass(data: np.ndarray, cutoff: float) -> np.ndarray:
    try:
        from scipy.signal import butter, sosfiltfilt
    except ImportError:
        return data
    sos = butter(8, min(max(cutoff, 0.01), 0.99), output="sos")
    return sosfiltfilt(sos, data, axis=1).astype(np.float32)


def _render(p: Placement, rate: int, n0: int, n1: int, out: np.ndarray, base: int, sources: dict,
            ducks: bool = True) -> None:
    src = sources[p.path]
    data, s0 = src.data, src.s0
    m = data.shape[1]
    exact = abs(abs(p.src_b) - 1) < 1e-9
    if not exact and abs(p.src_b) > 1:
        key = round(abs(p.src_b), 6)
        if key not in src.filtered:
            src.filtered[key] = _lowpass(data, 0.9 / abs(p.src_b))
        data = src.filtered[key]
    ls = le = 0
    if p.loop:
        ls = int(round(p.loop[0] * rate))
        le = int(round(p.loop[1] * rate)) if p.loop[1] else (src.length if src.length is not None else s0 + m)
        if le <= ls:
            return

    def gather(i: np.ndarray) -> np.ndarray:
        j = (ls + np.mod(i - ls, le - ls) if p.loop else i) - s0
        ok = (j >= 0) & (j < m)
        return data[:, np.where(ok, j, 0)] * ok

    lo_t, hi_t = n0 / rate, n1 / rate
    gain_c, pan_c = _control(p, p.gain, lo_t, hi_t), _control(p, p.pan, lo_t, hi_t)
    gain0, pan0 = _num(p.gain), _num(p.pan)
    duck_c = [_duck_curve(d, mains, sources, rate, lo_t, hi_t) for d, mains in p.ducks] if ducks else []
    tau_end = p.tau_a + p.tau_b * (hi_t if p.tau_b >= 0 else lo_t)
    if p.length is not None:
        tau_end = min(tau_end, p.length)
    off = int(round(p.src_a * rate))
    for k0 in range(n0, n1, BLOCK):
        k1 = min(k0 + BLOCK, n1)
        n = np.arange(k0, k1, dtype=np.int64)
        if exact:
            seg = gather(off + n if p.src_b > 0 else off - n)
        else:
            pos = p.src_a * rate + p.src_b * n.astype(np.float64)
            i0 = np.floor(pos).astype(np.int64)
            frac = (pos - i0).astype(np.float32)
            seg = gather(i0) * (1 - frac) + gather(i0 + 1) * frac
        t = n / rate
        tau = p.tau_a + p.tau_b * t
        g = np.full(k1 - k0, p.volume, np.float64)
        g *= 10 ** ((np.interp(t, *gain_c) if gain_c else gain0) / 20)
        if p.fade_in > 0:
            g *= np.clip(tau / p.fade_in, 0, 1)
        if p.fade_out > 0:
            g *= np.clip((tau_end - tau) / p.fade_out, 0, 1)
        for dc in duck_c:
            if dc is not None:
                g *= 10 ** (np.interp(t, *dc) / 20)
        pan = np.clip(np.interp(t, *pan_c), -1, 1) if pan_c else min(max(pan0, -1.0), 1.0)
        out[0, k0 - base:k1 - base] += (seg[0] * (g * (1 - np.clip(pan, 0, 1)))).astype(np.float32)
        out[1, k0 - base:k1 - base] += (seg[1] * (g * (1 + np.clip(pan, -1, 0)))).astype(np.float32)


def _duck_curve(spec: dict, mains: list[Placement], sources: dict, rate: int, lo: float, hi: float):
    depth, attack = _num(spec.get("depth"), 12.0), _num(spec.get("attack"), 0.05)
    release, thr = _num(spec.get("release"), 0.4), _num(spec.get("threshold"), -30.0)
    look = _num(spec.get("lookahead"))
    a = max(int(round((lo - 5 * max(release, attack) - 0.1) * rate)), 0)
    b = int(round((hi + look) * rate)) + 1
    buf = np.zeros((2, b - a), np.float32)
    for mp in mains:
        sp = _span(mp, sources, rate, b)
        if sp and sp[1] > a:
            _render(mp, rate, max(sp[0], a), sp[1], buf, a, sources, ducks=False)
    hop = rate // CONTROL
    nh = buf.shape[1] // hop
    if nh == 0:
        return None
    blocks = np.empty(nh)
    for c in range(0, nh, 4096):
        seg = buf[:, c * hop:min(c + 4096, nh) * hop].astype(np.float64)
        blocks[c:c + seg.shape[1] // hop] = (seg ** 2).mean(0).reshape(-1, hop).mean(1)
    del buf
    db = 10 * np.log10(np.convolve(blocks, [0.5, 0.5])[:nh] + 1e-12)
    target = np.where(db > thr, -depth, 0.0)
    k = int(round(look * CONTROL))
    if k > 0:
        from numpy.lib.stride_tricks import sliding_window_view
        target = sliding_window_view(np.concatenate([target, np.zeros(k)]), k + 1).min(1)[:nh]
    ca = math.exp(-1.0 / (CONTROL * attack)) if attack > 0 else 0.0
    cr = math.exp(-1.0 / (CONTROL * release)) if release > 0 else 0.0
    g = np.empty(nh)
    cur = 0.0
    for i, x in enumerate(target.tolist()):
        cur = x + (cur - x) * (ca if x < cur else cr)
        g[i] = cur
    return (a + (np.arange(nh) + 1.0) * hop) / rate, g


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


def limit(buf: np.ndarray, rate: int = RATE, ceiling: float = CEILING) -> dict:
    n = buf.shape[1]
    peak = np.empty(n, np.float32)
    for s in range(0, n, BLOCK):
        peak[s:s + BLOCK] = np.abs(buf[:, s:s + BLOCK]).max(0)
    top = float(peak.max()) if n else 0.0
    if top <= ceiling:
        return {"peak": top, "reduction_db": 0.0}
    att, hold = max(int(LIMIT_ATTACK * rate), 1), int(LIMIT_HOLD * rate)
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


def mix(placements: list[Placement], total: float, rate: int = RATE, *, limiter: bool = True,
        heard: Callable[[Placement, np.ndarray], None] | None = None) -> tuple[np.ndarray, dict]:
    n = max(int(round(total * rate)), 0)
    out = np.zeros((2, n), np.float32)
    sources = load_sources(placements, rate)
    for p in placements:
        sp = _span(p, sources, rate, n)
        if heard:
            a, b = sp or (0, 0)
            alone = np.zeros((2, b - a), np.float32)
            if sp:
                _render(p, rate, a, b, alone, a, sources)
            heard(p, alone)
            out[:, a:b] += alone
        elif sp:
            _render(p, rate, sp[0], sp[1], out, 0, sources)
    info = limit(out, rate) if limiter else {"peak": float(np.abs(out).max()) if out.size else 0.0}
    return out, info


def track_signal(track: dict, resolver, total: float | None = None, rate: int = RATE) -> tuple[np.ndarray, float]:
    p = track.get("params") or {}
    start, dur = _num(p.get("start")), _num(p.get("duration"))
    if total:
        end = total
    elif p.get("loop") and dur <= 0:
        raise ValueError("a looping track without a duration has no end; set its duration")
    else:
        end = start + dur if dur > 0 else start + 24 * 3600
    pls = Planner(resolver).track(track, 0.0, 1.0, 0.0, end, end, "track")
    a = int(round(start * rate))
    if not pls:
        return np.zeros((2, 0), np.float32), start
    sources = load_sources(pls, rate)
    sp = _span(pls[0], sources, rate, int(round(end * rate)))
    if not sp:
        return np.zeros((2, 0), np.float32), start
    out = np.zeros((2, sp[1] - a), np.float32)
    _render(pls[0], rate, sp[0], sp[1], out, a, sources)
    return out, start


def write_wav_float(path: str | Path, data: np.ndarray, rate: int) -> None:
    import struct
    d = np.asarray(data, np.float32)
    d = np.ascontiguousarray((d[None] if d.ndim == 1 else d).T)
    ch = d.shape[1]
    body = d.astype("<f4").tobytes()
    fmt = b"fmt " + struct.pack("<IHHIIHHH", 18, 3, ch, rate, rate * ch * 4, ch * 4, 32, 0)
    fact = b"fact" + struct.pack("<II", 4, d.shape[0])
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 4 + len(fmt) + len(fact) + 8 + len(body)) + b"WAVE" + fmt + fact
                + b"data" + struct.pack("<I", len(body)) + body)
