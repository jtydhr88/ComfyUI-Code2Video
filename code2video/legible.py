from __future__ import annotations

from typing import Any

from .findings import Finding
from .schema import markup
from .schema.registry import REGISTRY
from .schema.timing import spans

SMALLEST = 0.0084
PIECES = 59
SIZES = {"text": ("size",), "counter": ("size",), "captions": ("size",), "chart": ("font_size",), "route": ("font_size",),
         "shape": ("font_size",), "callout": ("size", "sub_size"), "device": ("url_size",)}
WORDS = {("text", "size"): "text", ("shape", "font_size"): "text", ("callout", "size"): "text", ("callout", "sub_size"): "subtext",
         ("route", "font_size"): "stops"}
PROBLEM = "text too small to read: "


def too_small(px: float, width: float, height: float, t: float | None, where: str) -> list[Finding]:
    side = min(width, height)
    if not 0 < px < SMALLEST * side:
        return []
    return [Finding("warning", t, where, f"{PROBLEM}{px:.1f} px at {width:g}x{height:g}, {px / side * 100:.2g} % of the "
                    f"{'height' if side == height else 'width'}; the smallest text in {PIECES} human pieces is "
                    f"{SMALLEST * 100:.2g} %, {SMALLEST * side:.1f} px here", "a larger size, or take the text away")]


def _peak(v: Any) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return abs(v)
    if isinstance(v, dict) and v.get("kind") == "keyframes":
        v = [k["value"] for k in v["params"]["keys"]]
    if not isinstance(v, list) or not v:
        return None
    peaks = [_peak(x) for x in v]
    return None if None in peaks else max(peaks)


def _growth(layer: dict) -> float | None:
    out, scales = 1.0, 0
    for e in layer.get("chain") or []:
        p, k = e.get("params") or {}, 1.0
        if e["kind"] == "transform" and "scale" in p:
            k, scales = _peak(p["scale"]), scales + 1
        elif e["kind"] == "animate" and str(p.get("property")).startswith(("scale", "zoom", "lens")):
            return None
        elif e["kind"] == "camera":
            plain = p.get("preset", "none") == "none" and p.get("lens", 1) == 1
            k = _peak(p.get("zoom", 1)) if plain else None
        if k is None or scales > 1:
            return None
        out *= k
    return out


def _size(layer: dict) -> float | None:
    kind, p = layer["kind"], layer.get("params") or {}
    found = []
    for name in SIZES.get(kind, ()):
        if not p.get(WORDS.get((kind, name)), kind not in ("text", "shape", "callout", "route")):
            continue
        if any(e["kind"] == "animate" and str((e.get("params") or {}).get("property")).endswith(name) for e in layer.get("chain") or []):
            continue
        size = _peak(p.get(name, REGISTRY.get("layer", kind).param(name).default))
        runs = markup.parse(p["text"]) if kind == "text" and p.get("markup") else [("x", {})]
        found += [run.get("size", size) for words, run in runs if words.strip()]
    return min((s for s in found if s), default=None)


def small_text(comp: dict) -> list[Finding]:
    canvas = comp["canvas"]
    W, H = canvas["width"], canvas["height"]
    inside: dict[str, tuple[float, float, float] | None] = {"": (1.0, W, H)}
    out = []
    for s in spans(comp):
        outer, own = inside[s.path.rpartition("/")[0]], _growth(s.layer)
        if outer is None or own is None or s.layer["kind"] == "device":
            inside[s.path] = None
        else:
            k, w, h = outer[0] * own, *outer[1:]
            inside[s.path] = (k, w, h)
            if s.layer["kind"] == "precomp":
                c = s.layer["params"]["composition"]["canvas"]
                fit = s.layer["params"].get("fit", "contain")
                grow = 1.0 if fit == "none" else (min if fit == "contain" else max)(w / c["width"], h / c["height"])
                inside[s.path] = (k * grow, c["width"], c["height"])
        size = None if outer is None or own is None else _size(s.layer)
        if size:
            out += too_small(size * outer[0] * own * outer[2], W, H, s.start, f"layers[{s.path}]")
    return out
