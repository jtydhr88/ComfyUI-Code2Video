from __future__ import annotations

import copy
from dataclasses import dataclass

DEFAULT_DURATION = 5.0


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def transitions_of(layer: dict) -> list[float]:
    trs = (layer.get("params") or {}).get("transitions") or []
    n = max(len(layer.get("children") or []) - 1, 0)
    out = []
    for i in range(n):
        t = trs[i] if i < len(trs) and isinstance(trs[i], dict) else {}
        out.append(max(_num(t.get("duration")) or 0.0, 0.0) if t.get("preset", "cut") != "cut" else 0.0)
    return out


def sequence_starts(layer: dict) -> list[float]:
    kids = layer.get("children") or []
    overlaps = transitions_of(layer)
    starts, t = [], 0.0
    for i, c in enumerate(kids):
        starts.append(t)
        t += (intrinsic(c) or 0.0) - (overlaps[i] if i < len(overlaps) else 0.0)
    return starts


def intrinsic(layer: dict) -> float | None:
    d = _num(layer.get("duration"))
    if d is not None:
        return max(d, 0.0)
    kind = layer.get("kind")
    params = layer.get("params") or {}
    kids = layer.get("children") or []
    if kind == "precomp" and isinstance(params.get("composition"), dict):
        return _num((params["composition"].get("canvas") or {}).get("duration"))
    if kind == "sequence" and kids:
        starts = sequence_starts(layer)
        return starts[-1] + (intrinsic(kids[-1]) or 0.0)
    if kind == "group" and kids:
        ends = [(_num(c.get("start")) or 0.0) + d for c in kids if (d := intrinsic(c)) is not None]
        return max(ends) if len(ends) == len(kids) else None
    return None


def matte_sources(layer: dict) -> list[dict]:
    masks = [e.get("params") or {} for e in layer.get("chain") or [] if isinstance(e, dict) and e.get("kind") == "mask"]
    return [p["source"] for p in masks if p.get("mode") == "layer" and isinstance(p.get("source"), dict)]


def content_duration(layers: list[dict]) -> float | None:
    ends = [(_num(lyr.get("start")) or 0.0) + d for lyr in layers if (d := intrinsic(lyr)) is not None]
    return max(ends) if ends else None


@dataclass
class Span:
    path: str
    layer: dict
    start: float
    end: float
    depth: int
    zero: float = 0.0
    rate: float = 1.0
    content: float = 0.0
    around: "Clock | None" = None
    own: "Clock | None" = None
    inside: "Clock | None" = None


def _remap(p: dict, t: float, length: float, fps: float) -> float:
    from ..animeval import resolve
    curve = resolve(p.get("curve"), t)
    if (c := _num(curve)) is None:
        speed, offset = _num(p.get("speed")), _num(p.get("offset")) or 0.0
        speed = 1.0 if speed is None else speed
        c = (length * speed - 1 / fps - t * speed if p.get("reverse") else t * speed) + offset
    return max(c, 0.0)


class Clock:
    def __init__(self, zero: float, rate: float, shown: list[tuple[float, float]] | None = None):
        self.zero, self.rate, self.shown = zero, rate, shown

    def child(self, start: float) -> "Clock":
        return Clock(self.zero + start * self.rate, self.rate, self.shown and [(t, c - start) for t, c in self.shown])

    def keys(self, keys: list[dict]) -> list[dict]:
        if self.shown is None:
            return [{**k, "t": round((k["t"] - self.zero) / self.rate, 6)} for k in keys]
        from ..render.native.values import ANIMS
        at = {round(c, 6): ANIMS["keyframes"]({"keys": keys}, t, {}) for t, c in self.shown}
        return [{"t": c, "value": at[c]} for c in sorted(at)] or keys

    def place(self, v) -> None:
        for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
            self.place(x)
        p = v.get("params") if isinstance(v, dict) and v.get("kind") == "keyframes" else None
        if isinstance(p, dict) and p.get("clock") == "film":
            p["keys"] = self.keys(p["keys"])
            del p["clock"]

    def window(self, length: float | None, lo: float, hi: float, frame: float) -> tuple[float, float]:
        if self.shown is None:
            return max(self.zero, lo), hi if length is None else min(hi, self.zero + length * self.rate)
        on = [t for t, c in self.shown if c > -1e-6 and (length is None or c < length - 1e-6)]
        return (on[0], on[-1] + frame) if on else (hi, hi)

    def last(self, e: float, frame: float) -> float:
        return (e - self.zero) / self.rate if self.shown is None else max((c for t, c in self.shown if t < e), default=0.0) + frame

    def content(self, layer: dict, lo: float, hi: float, fps: float) -> "Clock":
        entries = [copy.deepcopy(e.get("params") or {}) for e in layer.get("chain") or [] if e.get("kind") == "timeRemap"]
        if not entries:
            return self
        self.place(entries)
        speeds = [1.0 if (v := _num(p.get("speed"))) is None else v for p in entries]
        if self.shown is None and all(p.get("curve") is None and not p.get("reverse") and v > 0 for p, v in zip(entries, speeds)):
            zero, rate = self.zero, self.rate
            for p, v in zip(entries, speeds):
                rate /= v
                zero -= (_num(p.get("offset")) or 0.0) * rate
            return Clock(zero, rate)
        length = (hi - lo) / self.rate
        shown = [(k / fps, (k / fps - self.zero) / self.rate) for k in range(round(lo * fps), round(hi * fps))] \
            if self.shown is None else [(t, c) for t, c in self.shown if lo <= t < hi]
        for p in entries:
            shown = [(t, _remap(p, c, length, fps)) for t, c in shown]
        moved = max((c for _, c in shown), default=0.0) - min((c for _, c in shown), default=0.0)
        return Clock(shown[0][0] if shown else lo, (hi - lo) / moved if moved > 0 else self.rate, shown)


def spans(comp: dict, on_screen: bool = True, clock: Clock | None = None, mattes: bool = False) -> list[Span]:
    out: list[Span] = []
    canvas = comp.get("canvas") or {}
    dur, fps = _num(canvas.get("duration")) or 0.0, _num(canvas.get("fps")) or 30.0

    def walk(layers, clock, lo, hi, prefix, depth, seq_starts=None):
        for i, lyr in enumerate(layers):
            if not isinstance(lyr, dict):
                continue
            start = seq_starts[i] if seq_starts is not None else (_num(lyr.get("start")) or 0.0)
            own = clock.child(start)
            s, e = own.window(intrinsic(lyr), lo, hi, 1 / fps)
            path, e = f"{prefix}{i}", max(e, s)
            inside = own.content(lyr, s, e, fps) if on_screen else own
            out.append(Span(path, lyr, s, e, depth, own.zero, own.rate, inside.last(e, 1 / fps), clock, own, inside))
            kids = lyr.get("children") or []
            if kids:
                walk(kids, inside, s, e, path + "/", depth + 1, sequence_starts(lyr) if lyr.get("kind") == "sequence" else None)
            inner = (lyr.get("params") or {}).get("composition") if lyr.get("kind") == "precomp" else None
            if isinstance(inner, dict):
                walk(inner.get("layers") or [], inside, s, e, path + "/", depth + 1)
            if mattes:
                walk(matte_sources(lyr), inside.child(-start), s, e, path + "/m", depth + 1)

    walk(comp.get("layers") or [], clock or Clock(0.0, 1.0), 0.0, dur, "", 0)
    return out
