from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Any, Callable

from .kinds.motion import hash01
from .schema.registry import REGISTRY


def _bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    cx = 3 * x1
    bx = 3 * (x2 - x1) - cx
    ax = 1 - cx - bx
    cy = 3 * y1
    by = 3 * (y2 - y1) - cy
    ay = 1 - cy - by

    def fx(t):
        return ((ax * t + bx) * t + cx) * t

    def f(x):
        t = x
        for _ in range(8):
            e, d = fx(t) - x, (3 * ax * t + 2 * bx) * t + cx
            if abs(e) < 1e-7 or abs(d) < 1e-7:
                break
            t -= e / d
        if abs(fx(t) - x) > 1e-5:
            lo, hi = 0.0, 1.0
            for _ in range(40):
                t = (lo + hi) / 2
                lo, hi = (t, hi) if fx(t) < x else (lo, t)
        t = min(1.0, max(0.0, t))
        return ((ay * t + by) * t + cy) * t
    return f


def _bounce_out(t: float) -> float:
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


EASE: dict[str, Callable[[float], float]] = {
    "linear": lambda t: t, "hold": lambda t: 0.0, "step": lambda t: 0.0,
    "ease": _bezier(0.25, 0.1, 0.25, 1), "easeIn": _bezier(0.42, 0, 1, 1), "easeOut": _bezier(0, 0, 0.58, 1),
    "easeInOut": _bezier(0.42, 0, 0.58, 1),
}
_PENNER = {
    "Sine": lambda t: 1 - math.cos(t * math.pi / 2), "Quad": lambda t: t * t, "Cubic": lambda t: t ** 3,
    "Quart": lambda t: t ** 4, "Quint": lambda t: t ** 5, "Expo": lambda t: 0.0 if t == 0 else 2 ** (10 * t - 10),
    "Circ": lambda t: 1 - math.sqrt(max(1 - t * t, 0.0)), "Back": lambda t: 2.70158 * t ** 3 - 1.70158 * t * t,
    "Elastic": lambda t: t if t in (0, 1) else -(2 ** (10 * t - 10)) * math.sin((t * 10 - 10.75) * (2 * math.pi / 3)),
    "Bounce": lambda t: 1 - _bounce_out(1 - t),
}
for _n, _f in _PENNER.items():
    EASE["easeIn" + _n] = _f
    EASE["easeOut" + _n] = (lambda f: lambda t: 1 - f(1 - t))(_f)
    EASE["easeInOut" + _n] = (lambda f: lambda t: f(2 * t) / 2 if t < 0.5 else 1 - f(2 - 2 * t) / 2)(_f)


def spring_step(x0: float, v0: float, target: float, k: float, c: float, m: float, dt: float) -> tuple[float, float]:
    y0 = x0 - target
    if dt <= 0:
        return x0, v0
    if k <= 0:
        if c <= 0:
            return x0 + v0 * dt, v0
        e = math.exp(-c / m * dt)
        return x0 + v0 * m / c * (1 - e), v0 * e
    w0, z = math.sqrt(k / m), c / (2 * math.sqrt(k * m))
    if abs(z - 1) < 1e-6:
        e, b = math.exp(-w0 * dt), v0 + w0 * y0
        return target + e * (y0 + b * dt), e * (v0 - w0 * b * dt)
    if z < 1:
        a, wd = z * w0, w0 * math.sqrt(1 - z * z)
        e, cs, sn = math.exp(-a * dt), math.cos(wd * dt), math.sin(wd * dt)
        return (target + e * (y0 * cs + (v0 + a * y0) / wd * sn),
                e * (v0 * cs - (a * v0 + w0 * w0 * y0) / wd * sn))
    r = w0 * math.sqrt(z * z - 1)
    r1, r2 = -w0 * z + r, -w0 * z - r
    c2 = (v0 - r1 * y0) / (r2 - r1)
    c1 = y0 - c2
    e1, e2 = math.exp(r1 * dt), math.exp(r2 * dt)
    return target + c1 * e1 + c2 * e2, r1 * c1 * e1 + r2 * c2 * e2


def _spring_settle(k: float, c: float, m: float) -> float:
    dt, last, t = 1 / 240, 0.0, 1 / 240
    while t < 30:
        x, v = spring_step(0, 0, 1, k, c, m, t)
        if abs(1 - x) > 1e-3 or abs(v) > 1e-2:
            last = t
        elif t - last > 0.5:
            break
        t += dt
    return max(last + dt, dt)


STEPS_RE = re.compile(r"^steps\(\s*(\d+)\s*(?:,\s*(start|end)\s*)?\)$")
SPRING_RE = re.compile(r"^spring\(([^)]*)\)$")


@lru_cache(maxsize=256)
def _parametric(e: str) -> Callable[[float], float] | None:
    m = STEPS_RE.match(e)
    if m:
        n, start = max(1, int(m.group(1))), m.group(2) == "start"
        return lambda x: 1.0 if x >= 1 else min(1.0, (math.ceil(x * n) if start else math.floor(x * n)) / n)
    m = SPRING_RE.match(e)
    if m:
        parts = [float(v) for v in m.group(1).split(",")]
        k, c, mass = parts[0], parts[1], parts[2] if len(parts) > 2 else 1.0
        T = _spring_settle(k, c, mass)
        return lambda x: 1.0 if x >= 1 else 0.0 if x <= 0 else spring_step(0, 0, 1, k, c, mass, x * T)[0]
    return None


def easing_fn(e: Any) -> Callable[[float], float]:
    if e is None:
        return EASE["linear"]
    if isinstance(e, str):
        return EASE.get(e) or _parametric(e) or EASE["linear"]
    if isinstance(e, (list, tuple)) and len(e) == 4:
        return _bezier(*map(float, e))
    if isinstance(e, dict) and isinstance(e.get("lut"), list):
        a = [float(v) for v in e["lut"]]
        n = len(a) - 1

        def lut(x):
            p = min(max(x, 0.0), 1.0) * n
            i = min(int(p), n - 1)
            return a[i] + (a[i + 1] - a[i]) * (p - i)
        return lut
    return EASE["linear"]


def _lerp(a: Any, b: Any, k: float) -> Any:
    if _num(a) and _num(b):
        return a + (b - a) * k
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [_lerp(x, y, k) for x, y in zip(a, b)]
    return a if k < 1 else b


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_anim(v: Any) -> bool:
    return (isinstance(v, dict) and "v" in v and isinstance(v.get("kind"), str)
            and REGISTRY.get("anim", v["kind"]) is not None)


def resolve(v: Any, t: float) -> Any:
    if is_anim(v):
        fn = SAMPLERS.get(v["kind"])
        if fn is None:
            raise ValueError(f"anim kind {v['kind']!r} cannot be evaluated in Python")
        return fn(v.get("params") or {}, t)
    if isinstance(v, list):
        return [resolve(x, t) for x in v]
    return v


def _params(kind: str, p: dict, t: float, raw: tuple = ()) -> dict:
    k = REGISTRY.get("anim", kind)
    out = k.defaults() if k else {}
    for name, val in p.items():
        out[name] = val if name in raw else resolve(val, t)
    return out


def _keyframes(p: dict, t: float) -> Any:
    keys = p.get("keys") or []
    if not keys:
        return None
    if t <= keys[0]["t"]:
        return resolve(keys[0]["value"], t)
    for a, b in zip(keys, keys[1:]):
        if t < b["t"]:
            span = b["t"] - a["t"]
            k = easing_fn(a.get("easing"))((t - a["t"]) / span if span > 0 else 1.0)
            return _lerp(resolve(a["value"], t), resolve(b["value"], t), k)
    return resolve(keys[-1]["value"], t)


def noise(seed: int, x: float) -> float:
    i = math.floor(x)
    f = x - i
    g0, g1 = hash01(seed, i) * 2 - 1, hash01(seed, i + 1) * 2 - 1
    u = f * f * f * (f * (f * 6 - 15) + 10)
    return 2 * (g0 * f + (g1 * (f - 1) - g0 * f) * u)


def _frac(x: float) -> float:
    return x - math.floor(x)


WAVES = {
    "sine": lambda x: math.sin(2 * math.pi * x),
    "triangle": lambda x: 4 * abs(_frac(x + 0.75) - 0.5) - 1,
    "square": lambda x: 1.0 if _frac(x) < 0.5 else -1.0,
    "saw": lambda x: 2 * _frac(x + 0.5) - 1,
}


def _oscillator(p0: dict, t: float) -> float:
    p = _params("oscillator", p0, t)
    x = t * p["frequency"] + p["phase"]
    seed = int(p["seed"])
    if p["wave"] == "noise":
        w = noise(seed, x)
    elif p["wave"] == "wiggle":
        octaves = max(1, round(p["octaves"]))
        s, norm, amp, fr = 0.0, 0.0, 1.0, 1.0
        for o in range(octaves):
            s += amp * noise(seed + o * 1013, x * fr)
            norm += amp
            amp *= 0.5
            fr *= 2
        w = s / norm
    else:
        w = WAVES.get(p["wave"], WAVES["sine"])(x)
    return p["offset"] + p["amplitude"] * w


def _spring(p0: dict, t: float) -> float:
    p = _params("spring", p0, t, ("targets",))
    if t < p["start"]:
        return p["from"]
    k, c = p["stiffness"], p["damping"]
    x, v, target, t0 = p["from"], p["velocity"], p["to"], p["start"]
    for tt, val in p.get("targets") or []:
        if tt > t:
            break
        at = max(tt, p["start"])
        x, v = spring_step(x, v, target, k, c, 1, at - t0)
        t0, target = at, val
    return spring_step(x, v, target, k, c, 1, t - t0)[0]


def _zip(a, b, f):
    if isinstance(a, list) or isinstance(b, list):
        n = max(len(a) if isinstance(a, list) else 0, len(b) if isinstance(b, list) else 0)
        return [_zip(a[i] if isinstance(a, list) else a, b[i] if isinstance(b, list) else b, f) for i in range(n)]
    return f(float(a), float(b))


def _map(a, f):
    return [_map(x, f) for x in a] if isinstance(a, list) else f(float(a))


def _math(p0: dict, t: float) -> Any:
    p = _params("math", p0, t, ("a", "b"))
    a = lambda tt: resolve(p["a"], tt)  # noqa: E731
    b = lambda: resolve(p["b"], t)  # noqa: E731
    op = p["op"]
    if op == "add":
        return _zip(a(t), b(), lambda x, y: x + y)
    if op == "subtract":
        return _zip(a(t), b(), lambda x, y: x - y)
    if op == "multiply":
        return _zip(a(t), b(), lambda x, y: x * y)
    if op == "remap":
        return _map(a(t), lambda x: p["out_min"] + (x - p["in_min"]) / (p["in_max"] - p["in_min"])
                    * (p["out_max"] - p["out_min"]))
    if op == "clamp":
        return _map(a(t), lambda x: min(p["max"], max(p["min"], x)))
    if op == "delay":
        return a(t - p["delay"])
    if op == "loop":
        return a(t if t < p["loop_start"] else p["loop_start"] + _frac((t - p["loop_start"]) / p["period"]) * p["period"])
    raise ValueError(f"math: unknown op {op}")


def _audio(p: dict, t: float) -> Any:
    vals = p.get("values") or []
    if not vals:
        return 0.0
    rate = float(p.get("rate", 100.0))
    i = math.floor((t + float(p.get("layer_start", 0.0)) - float(p.get("start", 0.0))) * rate + 0.5)
    if not 0 <= i < len(vals) and p.get("rest") is not None:
        return p["rest"]
    return vals[min(max(i, 0), len(vals) - 1)]


SAMPLERS: dict[str, Callable[[dict, float], Any]] = {
    "keyframes": _keyframes, "oscillator": _oscillator, "spring": _spring, "math": _math, "audio": _audio,
}


def series(v: Any, times) -> list[float]:
    return [float(resolve(v, float(t))) for t in times]
