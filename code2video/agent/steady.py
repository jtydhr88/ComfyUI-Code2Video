from __future__ import annotations

import math
from typing import Any

import av
import numpy as np
from scipy.ndimage import uniform_filter

from ..render.backend import PER_SCENE, drawn_with
from ..schema.effects import effect
from ..schema.timing import Clock, Span, spans
from ..schema.values import looks_like_anim, resolve_composition

COLUMNS = 160
SECONDS, LEAST, MOST = 0.5, 13, 61
DRIFT, REACH = 1.5, 16.0
NEAR, NOISE, WHITE, SHARE = 15, 0.4, 0.8, 0.25
FLASH, BACK, ALONE = 1.0, 0.35, 3.0


def coarse(frame: av.VideoFrame) -> np.ndarray:
    plane, bits = frame.planes[0], frame.format.components[0].bits
    luma = np.frombuffer(plane, np.uint8 if bits == 8 else np.uint16).reshape(plane.height, -1)[:, :plane.width]
    b = max(1, round(plane.width / COLUMNS))
    h, w = max(plane.height // b, 1), max(plane.width // b, 1)
    return luma[:h * b, :w * b].reshape(h, -1, w, b).mean((1, 3), dtype=np.float32) / 2 ** (bits - 8)


def noise(window: np.ndarray) -> tuple[float, float]:
    third = len(window) // 3
    still = (np.abs(window[:third].mean(0) - window[-third:].mean(0)) < DRIFT) & (np.ptp(window, 0) < REACH)
    own = (window[1:-1] - (window[:-2] + window[2:]) / 2) * still
    around = uniform_filter(still.astype(np.float32), NEAR, mode="constant") + 1e-6
    own -= uniform_filter(own, (1, NEAR, NEAR), mode="constant") / around
    white = np.sqrt((own ** 2).mean(0)) > WHITE * window.std(0)
    size = np.median(np.abs(own), 0)
    noisy = still & white & (size > NOISE)
    return float(noisy.mean()), float(size[noisy].mean()) if noisy.any() else 0.0


class Steady:
    def __init__(self, expected: Expected | None = None) -> None:
        self.expected = expected
        self.last: list[np.ndarray] = []
        self.window: list[np.ndarray] = []
        self.times: list[float] = []
        self.moved: list[float] = []
        self.back: list[float] = []
        self.noisy: list[tuple[float, float, float]] = []

    def add(self, t: float, frame: av.VideoFrame) -> None:
        x = coarse(frame)
        self.times.append(t)
        if self.last:
            self.moved.append(float(np.abs(x - self.last[-1]).mean()))
        if len(self.last) > 1:
            self.back.append(float(np.abs(x - self.last[-2]).mean()))
        self.last = [*self.last[-1:], x]
        self.window = [*self.window, x] if self.expected and self.expected.path_traced(t) else []
        if len(self.window) > MOST or len(self.window) > LEAST and t - self.times[-len(self.window)] >= SECONDS:
            share, level = noise(np.stack(self.window))
            if share > SHARE:
                self.noisy.append((self.times[-len(self.window) + 1], t, level))
            self.window = self.window[-2:]

    def flashes(self) -> list[int]:
        d, out = self.moved, []
        for i in range(len(d) - 1):
            both = min(d[i], d[i + 1])
            if both > FLASH and self.back[i] < BACK * both and both > ALONE * max([*d[max(i - 3, 0):i], *d[i + 2:i + 5]], default=0.0):
                out.append(i + 1)
        return out

    def found(self, fps: float) -> dict:
        jumps = [t for t in (self.times[i] for i in self.flashes()) if not self.expected or not self.expected.covers(t, 1 / fps)]
        joined: list[list[float]] = []
        for a, b, level in self.noisy:
            if joined and a - joined[-1][1] < 2 / fps:
                joined[-1][1:] = round(b, 2), max(joined[-1][2], round(level, 1))
            else:
                joined.append([round(a, 2), round(b, 2), round(level, 1)])
        return {**({"flicker_s": joined} if self.expected else {}), "jumps_s": [round(t, 2) for t in jumps]}


class Expected:
    def __init__(self) -> None:
        self.ranges: list[tuple[float, float]] = []
        self.traced: list[tuple[float, float]] = []
        self.keyed: set[int] = set()
        self.end = 0.0

    @classmethod
    def of(cls, comps) -> Expected:
        out = cls()
        for comp in comps:
            out.add(*comp)
        return out

    def add(self, comp: dict, values: dict | None = None, engine_3d: str | None = None) -> None:
        comp, _ = resolve_composition(drawn_with(comp, engine_3d or PER_SCENE), values)
        fps, shown = float(comp["canvas"]["fps"]), {s.path: s for s in spans(comp, mattes=True)}
        self._open(0.0, 0.0)
        for s in shown.values():
            chain = s.layer.get("chain") or []
            self._keys({k: v for k, v in (s.layer.get("params") or {}).items() if k != "composition"}, s, s.inside, fps)
            self._keys([{k: v for k, v in (e.get("params") or {}).items() if k != "source"} for e in chain], s, s.own, fps)
            names = [e["params"].get("name") for e in chain if e.get("kind") == "effect"]
            frames = math.ceil(s.end * fps - 1e-6) - math.ceil(s.start * fps - 1e-6)
            if s.layer["kind"] == "video" or frames == 1 or any((effect(n) or {}).get("group") == "glitch" for n in names):
                self._open(s.start, s.end)
            if s.layer["kind"] == "sequence":
                for i in range(1, len(s.layer.get("children") or [])):
                    self._open(shown[f"{s.path}/{i}"].start, shown[f"{s.path}/{i - 1}"].end)
            if s.layer["kind"] == "scene3d" and s.layer["params"].get("engine") == "blender":
                self.traced.append((self.end + s.start, self.end + s.end))
        self.end += round(comp["canvas"]["duration"] * fps) / fps

    def _open(self, a: float, b: float) -> None:
        self.ranges.append((self.end + a, self.end + b))

    def _keys(self, v: Any, s: Span, clock: Clock, fps: float) -> None:
        for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
            self._keys(x, s, clock, fps)
        if not looks_like_anim(v) or v["kind"] != "keyframes":
            return
        for k in v["params"]["keys"]:
            if v["params"].get("clock") == "film":
                at = [k["t"]]
            elif clock.shown is None:
                at = [clock.zero + k["t"] * clock.rate]
            else:
                at = [t for (_, a), (t, b) in zip(clock.shown, clock.shown[1:]) if min(a, b) < k["t"] <= max(a, b)]
            self.keyed |= {math.ceil((self.end + t) * fps - 1e-6) for t in at if s.start <= t <= s.end}

    def covers(self, t: float, frame: float) -> bool:
        n = round(t / frame)
        return not self.keyed.isdisjoint((n, n + 1)) or any(a - 1.5 * frame <= t <= b + 1.5 * frame for a, b in self.ranges)

    def path_traced(self, t: float) -> bool:
        return any(a - 1e-3 <= t < b - 1e-3 for a, b in self.traced)
