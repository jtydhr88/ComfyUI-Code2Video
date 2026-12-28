from __future__ import annotations

from typing import Any

import av
import numpy as np
from scipy.ndimage import uniform_filter

from ..schema.timing import Clock, spans
from ..schema.values import looks_like_anim, resolve_composition

COLUMNS = 160
SECONDS, LEAST, MOST = 0.5, 13, 61
DRIFT, REACH = 1.5, 16.0
NEAR, NOISE, WHITE, SHARE = 15, 0.4, 0.8, 0.25
FLASH, BACK, ALONE = 1.0, 0.35, 3.0
STEP, STANDS_OUT = 2.0, 4.0
SUDDEN, QUICK = ("hold", "step"), 0.1
RESTLESS_KINDS = {"code", "video", "shader", "lottie", "particles"}
GRAINY = {"filmGrain", "fractalNoise", "grain", "noise", "scatter", "vhsDistortion", "flicker", "turbulentDisplace", "digitalBlocks",
          "datamoshSmear", "sliceGlitch", "custom"}


def coarse(frame: av.VideoFrame) -> np.ndarray:
    plane, bits = frame.planes[0], frame.format.components[0].bits
    luma = np.frombuffer(plane, np.uint8 if bits == 8 else np.uint16).reshape(plane.height, -1)[:, :plane.width]
    b = max(1, round(plane.width / COLUMNS))
    h, w = max(plane.height // b, 1), max(plane.width // b, 1)
    return luma[:h * b, :w * b].reshape(h, -1, w, b).mean((1, 3), dtype=np.float32) / 2 ** (bits - 8)


def noise_share(window: np.ndarray) -> float:
    third = len(window) // 3
    still = (np.abs(window[:third].mean(0) - window[-third:].mean(0)) < DRIFT) & (np.ptp(window, 0) < REACH)
    own = (window[1:-1] - (window[:-2] + window[2:]) / 2) * still
    around = uniform_filter(still.astype(np.float32), NEAR, mode="constant") + 1e-6
    own -= uniform_filter(own, (1, NEAR, NEAR), mode="constant") / around
    white = np.sqrt((own ** 2).mean(0)) > WHITE * window.std(0)
    return float((still & white & (np.median(np.abs(own), 0) > NOISE)).mean())


class Steady:
    def __init__(self) -> None:
        self.window: list[np.ndarray] = []
        self.times: list[float] = []
        self.moved: list[float] = []
        self.back: list[float] = []
        self.noisy: list[tuple[float, float]] = []

    def add(self, t: float, frame: av.VideoFrame) -> None:
        x = coarse(frame)
        self.times.append(t)
        if self.window:
            self.moved.append(float(np.abs(x - self.window[-1]).mean()))
        if len(self.window) > 1:
            self.back.append(float(np.abs(x - self.window[-2]).mean()))
        self.window.append(x)
        if len(self.window) > MOST or len(self.window) > LEAST and t - self.times[-len(self.window)] >= SECONDS:
            if noise_share(np.stack(self.window)) > SHARE:
                self.noisy.append((self.times[-len(self.window) + 1], t))
            self.window = self.window[-2:]

    def flashes(self) -> list[int]:
        d, out = self.moved, []
        for i in range(len(d) - 1):
            both = min(d[i], d[i + 1])
            if both > FLASH and self.back[i] < BACK * both and both > ALONE * max([*d[max(i - 3, 0):i], *d[i + 2:i + 5]], default=0.0):
                out.append(i + 1)
        return out

    def steps(self) -> list[int]:
        d = self.moved
        return [i + 1 for i in range(3, len(d) - 3) if d[i] > STEP and d[i] > STANDS_OUT * max(*d[i - 3:i], *d[i + 1:i + 4])]

    def found(self, fps: float, expected: Expected | None) -> dict:
        at = self.times
        jumps = [at[i] for i in self.flashes()]
        if expected:
            jumps = [t for t in sorted({*jumps, *(at[i] for i in self.steps())}) if not expected.covers(t, 1 / fps)]
        joined: list[list[float]] = []
        for a, b in [] if expected and expected.grainy else self.noisy:
            if joined and a - joined[-1][1] < 2 / fps:
                joined[-1][1] = round(b, 2)
            else:
                joined.append([round(a, 2), round(b, 2)])
        return {"flicker_s": joined, "jumps_s": [round(t, 2) for t in jumps]}


class Expected:
    def __init__(self) -> None:
        self.ranges: list[tuple[float, float]] = []
        self.grainy = False
        self.end = 0.0

    @classmethod
    def of(cls, comps) -> Expected:
        out = cls()
        for comp, values in comps:
            out.add(comp, values)
        return out

    def add(self, comp: dict, values: dict | None = None) -> None:
        comp, _ = resolve_composition(comp, values)
        for s in spans(comp, mattes=True):
            if s.end <= s.start:
                continue
            chain = [e.get("params") or {} for e in s.layer.get("chain") or []]
            names = {p.get("name") for e, p in zip(s.layer.get("chain") or [], chain) if e.get("kind") == "effect"}
            grainy = bool(names & GRAINY)
            self.grainy |= grainy
            if grainy or s.layer["kind"] in RESTLESS_KINDS:
                self._open(s.start, s.end)
            self._open(s.start, s.start)
            self._open(s.end, s.end)
            for e, p in zip(s.layer.get("chain") or [], chain):
                if e.get("kind") in ("enter", "exit"):
                    long = (float(p.get("delay") or 0) + float(p.get("duration") or 0.6)) * s.rate
                    self._open(s.start, s.start + long) if e["kind"] == "enter" else self._open(s.end - long, s.end)
            params = s.layer.get("params") or {}
            for seam in params.get("transitions") or [] if s.layer["kind"] == "sequence" else ():
                self._open(s.start, s.end) if seam.get("preset", "cut") != "cut" else None
            self._keys({k: v for k, v in params.items() if k != "composition"}, s.inside)
            self._keys([{k: v for k, v in p.items() if k != "source"} for p in chain], s.own)
        self.end += float(comp["canvas"]["duration"])

    def _open(self, a: float, b: float) -> None:
        self.ranges.append((self.end + a, self.end + b))

    def _keys(self, v: Any, clock: Clock) -> None:
        for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
            self._keys(x, clock)
        if not looks_like_anim(v):
            return
        p = v.get("params") or {}
        keys = p.get("keys") or [] if v["kind"] == "keyframes" else []
        if v["kind"] == "audio" or p.get("wave") in ("square", "saw") or p.get("op") == "loop":
            self._open(0.0, float("inf"))
        for a, b in zip(keys, keys[1:]):
            easing = a.get("easing")
            if easing in SUDDEN or not isinstance(a["value"], (int, float, list)):
                self._open(*self._film(clock, b["t"], b["t"]))
            elif isinstance(easing, str) and easing.startswith("steps") or b["t"] - a["t"] < QUICK:
                self._open(*self._film(clock, a["t"], b["t"]))

    def _film(self, clock: Clock, a: float, b: float) -> tuple[float, float]:
        if clock.shown is None:
            return clock.zero + a * clock.rate, clock.zero + b * clock.rate
        on = [t for (_, was), (t, now) in zip(clock.shown, clock.shown[1:]) if min(was, now) <= b and max(was, now) >= a]
        return (on[0], on[-1]) if on else (0.0, 0.0)

    def covers(self, t: float, frame: float) -> bool:
        return any(a - 1.5 * frame <= t <= b + 1.5 * frame for a, b in self.ranges)
