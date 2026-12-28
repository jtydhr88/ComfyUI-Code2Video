from __future__ import annotations

import colorsys
import math
import re
from functools import lru_cache
from typing import Any

from PIL import ImageColor

from ... import animeval
from ...animeval import easing_fn
from ...schema import registry as _registry
from .registry import ANIMS, native_anim

__all__ = ["easing_fn", "parse_color", "css_color", "lerp", "is_anim", "is_param_ref", "resolve", "resolve_params",
           "has_anim", "set_path", "kind_defaults"]

ONE_PARAM = re.compile(r"^\s*\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}\s*$")
TEMPLATE = re.compile(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}")
_FUNC = re.compile(r"^(rgba?|hsla?)\((.*)\)$", re.I)


def pixel_size(p: dict, scope) -> tuple[int, int]:
    return (max(1, js_round(p["width"] * scope.W / scope.px)), max(1, js_round(p["height"] * scope.H / scope.px)))


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


@lru_cache(maxsize=4096)
def parse_color(s: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(s, str) or not s:
        return None
    s = s.strip()
    m = re.match(r"^#([0-9a-f]{3,8})$", s, re.I)
    if m and len(m.group(1)) in (3, 4, 6, 8):
        h = m.group(1)
        if len(h) <= 4:
            h = "".join(c + c for c in h)
        n = [int(h[i:i + 2], 16) if i < len(h) else 255 for i in (0, 2, 4, 6)]
        return (n[0], n[1], n[2], n[3] / 255)
    m = _FUNC.match(s)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(2).strip()) if p]

        def num(p, scale):
            return float(p[:-1]) / 100 * scale if p.endswith("%") else float(p.rstrip("deg"))
        a = num(parts[3], 1) if len(parts) > 3 else 1.0
        if m.group(1).lower().startswith("rgb"):
            r, g, b = (min(max(num(p, 255), 0), 255) for p in parts[:3])
            return (js_round(r), js_round(g), js_round(b), min(max(a, 0), 1))
        hh, ss, ll = num(parts[0], 1) / 360 % 1, num(parts[1], 1), num(parts[2], 1)
        r, g, b = colorsys.hls_to_rgb(hh, ll, ss)
        return (js_round(r * 255), js_round(g * 255), js_round(b * 255), min(max(a, 0), 1))
    if s.lower() in ("none", "transparent"):
        return (0, 0, 0, 0.0)
    try:
        c = ImageColor.getrgb(s)
    except ValueError:
        return None
    return (c[0], c[1], c[2], (c[3] / 255) if len(c) > 3 else 1.0)


def is_none(c: Any) -> bool:
    return isinstance(c, str) and c.strip().lower() == "none"


def css_color(c) -> str:
    a = round(c[3], 4)
    return f"rgba({js_round(c[0])},{js_round(c[1])},{js_round(c[2])},{a:g})"


LERPERS: list = []


def lerp(a: Any, b: Any, k: float) -> Any:
    if _num(a) and _num(b):
        return a + (b - a) * k
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [lerp(x, y, k) for x, y in zip(a, b)]
    if isinstance(a, str) and isinstance(b, str):
        ca, cb = parse_color(a), parse_color(b)
        if ca and cb:
            return css_color([x + (y - x) * k for x, y in zip(ca, cb)])
        for f in LERPERS:
            v = f(a, b, k)
            if v is not None:
                return v
    if isinstance(a, dict) and isinstance(b, dict):
        return {key: lerp(a[key], b[key], k) if key in a and key in b else (a.get(key) if k < 1 else b.get(key))
                for key in {**a, **b}}
    return a if k < 1 else b


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_param_ref(v: Any) -> bool:
    return isinstance(v, dict) and len(v) == 1 and isinstance(v.get("$param"), str)


@lru_cache(maxsize=1)
def _anim_names() -> frozenset:
    return frozenset(_registry().names("anim"))


def is_anim(v: Any) -> bool:
    return isinstance(v, dict) and "v" in v and isinstance(v.get("kind"), str) and v["kind"] in _anim_names()


def resolve(v: Any, t: float, values: dict) -> Any:
    if isinstance(v, str):
        if "{{" not in v:
            return v
        m = ONE_PARAM.match(v)
        if m and m.group(1) in values:
            return values[m.group(1)]
        return TEMPLATE.sub(lambda mm: str(values[mm.group(1)]) if mm.group(1) in values else mm.group(0), v)
    if v is None or not isinstance(v, (dict, list)):
        return v
    if isinstance(v, list):
        return [resolve(x, t, values) for x in v]
    if is_param_ref(v):
        return values[v["$param"]]
    if is_anim(v):
        return ANIMS[v["kind"]](v.get("params") or {}, t, values)
    return {k: resolve(x, t, values) for k, x in v.items()}


def has_anim(v: Any) -> bool:
    if is_anim(v):
        return True
    if isinstance(v, dict):
        return any(has_anim(x) for x in v.values())
    if isinstance(v, list):
        return any(has_anim(x) for x in v)
    return False


def resolve_params(params: dict | None, defaults: dict, t: float, values: dict, raw=()) -> dict:
    out = dict(defaults)
    for k, v in (params or {}).items():
        out[k] = v if k in raw else resolve(v, t, values)
    return out


@lru_cache(maxsize=256)
def _defaults(family: str, name: str) -> tuple:
    k = _registry().get(family, name)
    return tuple((p.name, p.default) for p in (k.params if k else ()) if p.default is not None)


@lru_cache(maxsize=None)
def _marked_defaults(family: str, name: str) -> tuple:
    return tuple((k, v, isinstance(v, (list, dict))) for k, v in _defaults(family, name))


def _copy(v):
    if isinstance(v, list):
        return [_copy(x) for x in v]
    if isinstance(v, dict):
        return {k: _copy(x) for k, x in v.items()}
    return v


def kind_defaults(family: str, name: str) -> dict:
    return {k: _copy(v) if mutable else v for k, v, mutable in _marked_defaults(family, name)}


@native_anim("keyframes")
def _keyframes(p: dict, t: float, values: dict) -> Any:
    keys = p.get("keys") or []
    if not keys:
        return None
    if t <= keys[0]["t"]:
        return resolve(keys[0]["value"], t, values)
    for a, b in zip(keys, keys[1:]):
        if t < b["t"]:
            span = b["t"] - a["t"]
            k = easing_fn(a.get("easing"))((t - a["t"]) / span if span > 0 else 1.0)
            return lerp(resolve(a["value"], t, values), resolve(b["value"], t, values), k)
    return resolve(keys[-1]["value"], t, values)


def _wrap(kind: str, nested: bool) -> None:
    fn = animeval.SAMPLERS[kind]
    if nested:
        native_anim(kind)(lambda p, t, values: fn({k: resolve(v, t, values) for k, v in p.items()}, t))
    else:
        native_anim(kind)(lambda p, t, values: fn(p, t))


_wrap("oscillator", True)
_wrap("spring", True)
_wrap("audio", False)


@native_anim("math")
def _math(p0: dict, t: float, values: dict) -> Any:
    p = {**kind_defaults("anim", "math"),
         **{k: v if k in ("a", "b") else resolve(v, t, values) for k, v in p0.items()}}
    a = lambda tt: resolve(p["a"], tt, values)  # noqa: E731
    zip_, map_, frac = animeval._zip, animeval._map, animeval._frac
    op = p["op"]
    if op in ("add", "subtract", "multiply"):
        f = {"add": lambda x, y: x + y, "subtract": lambda x, y: x - y, "multiply": lambda x, y: x * y}[op]
        return zip_(a(t), resolve(p["b"], t, values), f)
    if op == "remap":
        return map_(a(t), lambda x: p["out_min"] + (x - p["in_min"]) / (p["in_max"] - p["in_min"])
                    * (p["out_max"] - p["out_min"]))
    if op == "clamp":
        return map_(a(t), lambda x: min(p["max"], max(p["min"], x)))
    if op == "delay":
        return a(t - p["delay"])
    if op == "loop":
        return a(t if t < p["loop_start"] else p["loop_start"] + frac((t - p["loop_start"]) / p["period"]) * p["period"])
    raise ValueError(f"math: unknown op {op}")


TR_AXES = {"scale_x": ("scale", 0), "scale_y": ("scale", 1), "anchor_x": ("anchor", 0), "anchor_y": ("anchor", 1)}


def set_tr(tr: dict, field: str, value: Any) -> None:
    f = field.removeprefix("transform.")
    ax = TR_AXES.get(f)
    if ax is None:
        tr[f] = value
        return
    v = tr[ax[0]]
    a = list(v) if isinstance(v, list) else [v, v]
    a[ax[1]] = value
    tr[ax[0]] = a


def set_path(obj: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    o = obj
    for i, k in enumerate(parts[:-1]):
        key = int(k) if isinstance(o, list) else k
        cur = o[key] if (isinstance(o, list) and key < len(o)) or (isinstance(o, dict) and key in o) else None
        if not isinstance(cur, (dict, list)):
            cur = [] if parts[i + 1].isdigit() else {}
        else:
            cur = list(cur) if isinstance(cur, list) else dict(cur)
        if isinstance(o, list):
            while len(o) <= key:
                o.append(None)
        o[key] = cur
        o = cur
    last = parts[-1]
    if isinstance(o, list):
        idx = int(last)
        while len(o) <= idx:
            o.append(None)
        o[idx] = value
    else:
        o[last] = value
