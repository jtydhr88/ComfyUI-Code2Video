from __future__ import annotations

import json
import math
import re
from functools import lru_cache

import numpy as np
import skia

from ....animeval import noise
from ..paths import svg_path
from ..registry import ChainKind, native_chain
from ..values import easing_fn

SAMPLES = 1024


def clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def frac(x: float) -> float:
    return x - math.floor(x)


def fractal(seed: int, x: float, octaves: int) -> float:
    s = norm = 0.0
    amp = fr = 1.0
    for o in range(octaves):
        s += amp * noise(seed + o * 1013, x * fr)
        norm += amp
        amp *= 0.5
        fr *= 2
    return s / norm


@native_chain("timeRemap")
class TimeRemap(ChainKind):
    remaps = True

    def remap(self, p, t, ctx):
        c = self._time(p, t, ctx)
        return math.floor(c * p["posterize"] + 1e-6) / p["posterize"] if p["posterize"] > 0 else c

    def _time(self, p, t, ctx):
        c = p.get("curve")
        if isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c):
            return float(c)
        if p["reverse"]:
            return ctx.duration * p["speed"] - 1 / ctx.fps - t * p["speed"] + p["offset"]
        return t * p["speed"] + p["offset"]


_ARGS = {"m": "xy", "l": "xy", "t": "xy", "h": "x", "v": "y", "c": "xyxyxy", "s": "xyxy", "q": "xyxy",
         "a": "xy..-xy", "z": ""}
_CMD = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)")
_NUM = re.compile(r"[+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?")


def scale_path(d: str, W: float, H: float) -> str:
    out = []
    for cmd, args in _CMD.findall(d):
        pat = _ARGS[cmd.lower()]
        nums = [float(n) for n in _NUM.findall(args)]
        sc = []
        for i, n in enumerate(nums):
            r = pat[i % len(pat)] if pat else "."
            sc.append(n * W if r == "x" else n * H if r == "y" else n)
        out.append(cmd + " ".join(repr(x) for x in sc))
    return " ".join(out)


def points_path(pts: list, W: float, H: float, smooth: bool, closed: bool) -> str:
    P = [(x * W, y * H) for x, y in pts]
    n = len(P)
    if not smooth or n < 3:
        return "M" + " L".join(f"{x!r} {y!r}" for x, y in P) + (" Z" if closed else "")

    def at(i):
        return P[(i + n) % n] if closed else P[min(max(i, 0), n - 1)]
    d = f"M{P[0][0]!r} {P[0][1]!r}"
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        d += (f" C{p1[0] + (p2[0] - p0[0]) / 6!r} {p1[1] + (p2[1] - p0[1]) / 6!r} "
              f"{p2[0] - (p3[0] - p1[0]) / 6!r} {p2[1] - (p3[1] - p1[1]) / 6!r} {p2[0]!r} {p2[1]!r}")
    return d + (" Z" if closed else "")


@lru_cache(maxsize=256)
def path_table(key: str) -> tuple[float, np.ndarray, np.ndarray]:
    path, points, smooth, closed, W, H = json.loads(key)
    d = points_path(points, W, H, smooth, closed) if points and len(points) >= 2 else scale_path(path or "", W, H)
    path = svg_path(d)
    xs, ys = np.zeros(SAMPLES + 1), np.zeros(SAMPLES + 1)
    lengths = []
    m = skia.PathMeasure(path, False)
    while True:
        lengths.append(m.getLength())
        if not m.nextContour():
            break
    total = sum(lengths)
    if total <= 0:
        p = path.getPoint(0) if path.countPoints() else skia.Point(0, 0)
        xs[:], ys[:] = p.x(), p.y()
        return 0.0, xs, ys
    m = skia.PathMeasure(path, False)
    seg, start = 0, 0.0
    while lengths[seg] <= 0:
        m.nextContour()
        seg += 1
    for i in range(SAMPLES + 1):
        s = total * i / SAMPLES
        while s > start + lengths[seg] + 1e-9 and any(x > 0 for x in lengths[seg + 1:]):
            start += lengths[seg]
            m.nextContour()
            seg += 1
        pos = m.getPosTan(min(max(s - start, 0.0), lengths[seg]))[0]
        xs[i], ys[i] = pos.x(), pos.y()
    return total, xs, ys


def along(tab, q: float) -> tuple[float, float, float]:
    _, xs, ys = tab
    f = q * SAMPLES
    i = min(math.floor(f), SAMPLES - 1)
    k = f - i
    x = xs[i] + (xs[i + 1] - xs[i]) * k
    y = ys[i] + (ys[i + 1] - ys[i]) * k
    a, b = max(i - 1, 0), min(i + 2, SAMPLES)
    return x, y, math.degrees(math.atan2(ys[b] - ys[a], xs[b] - xs[a]))


@native_chain("motionPath")
class MotionPath(ChainKind):
    def apply(self, st, p, ctx, r):
        W, H = ctx.W, ctx.H
        tab = path_table(json.dumps([p.get("path"), p.get("points"), bool(p.get("smooth")), bool(p.get("closed")),
                                     W, H]))
        if p.get("progress") is not None:
            q = float(p["progress"])
        else:
            q = easing_fn(p.get("easing"))(clamp01(ctx.t / ctx.duration) if ctx.duration > 0 else 1)
        q = frac(q) if p.get("loop") else clamp01(q)
        x, y, angle = along(tab, q)
        st.tr["x"], st.tr["y"] = x / W, y / H
        if p.get("auto_orient"):
            st.tr["rotation"] += angle + (p.get("orient_offset") or 0)


def view(p: dict, ctx) -> dict:
    x, y, zoom, lens = p["x"], p["y"], p["zoom"], p.get("lens", 1.0)
    k = easing_fn(p.get("preset_easing"))(clamp01(ctx.t / ctx.duration) if ctx.duration > 0 else 0)
    a = p["amount"]
    cover = 1 / (1 - min(abs(a), 0.9))
    pr = p.get("preset")
    if pr == "dollyZoom":
        d = max(1 + a * k, 0.01)
        zoom *= d
        lens /= d
    elif pr == "pushIn":
        zoom *= 1 + a * k
    elif pr == "pullOut":
        zoom *= 1 + a * (1 - k)
    elif pr == "panLeft":
        zoom *= cover
        x += a * (0.5 - k)
    elif pr == "panRight":
        zoom *= cover
        x += a * (k - 0.5)
    elif pr == "panUp":
        zoom *= cover
        y += a * (0.5 - k)
    elif pr == "panDown":
        zoom *= cover
        y += a * (k - 0.5)
    elif pr == "kenBurns":
        zoom *= 1 + a * k
        x += a * 0.25 * (k - 0.5)
        y += a * 0.15 * (k - 0.5)
    sx = sy = sr = 0.0
    if p["shake"] or p["shake_rotation"]:
        u, seed = ctx.t * p["shake_frequency"], int(p["seed"])
        sx = p["shake"] * ctx.H * fractal(seed, u, 2)
        sy = p["shake"] * ctx.H * fractal(seed + 7919, u, 2)
        sr = p["shake_rotation"] * fractal(seed + 104729, u, 2)
    return {"panX": (x - 0.5) * ctx.W + sx, "panY": (y - 0.5) * ctx.H + sy, "zoom": zoom, "lens": lens,
            "rotation": p["rotation"] + sr}


def project(tr: dict, cam: dict, depth: float, W: float, H: float) -> None:
    f = 1 / (1 + max(depth, -0.9))
    z = (1 + (cam["zoom"] - 1) * f) * cam["lens"]
    a = -math.radians(cam["rotation"])
    cs, sn = math.cos(a), math.sin(a)
    ax, ay = tr["x"] * W - W / 2 - cam["panX"] * f, tr["y"] * H - H / 2 - cam["panY"] * f
    tr["x"] = (W / 2 + z * (ax * cs - ay * sn)) / W
    tr["y"] = (H / 2 + z * (ax * sn + ay * cs)) / H
    tr["rotation"] -= cam["rotation"]
    tr["scale"] = [s * z for s in tr["scale"]] if isinstance(tr["scale"], list) else tr["scale"] * z


@native_chain("camera")
class Camera(ChainKind):
    def apply(self, st, p, ctx, r):
        cam = view(p, ctx)
        st.data["camera"] = {"cam": cam, "parallax": bool(p.get("parallax"))}
        if not p.get("parallax"):
            project(st.tr, cam, 0, ctx.W, ctx.H)
        else:
            st.child_hooks.append(lambda cst, cctx, n: project(cst.tr, cam, cst.tr.get("depth") or 0, cctx.W, cctx.H))
