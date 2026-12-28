from __future__ import annotations

from ..schema.timing import Clock, Span, spans
from .native import install_help, missing


def _shown(clock: Clock, a: float, b: float, frame: float) -> list[tuple[float, float]]:
    if clock.shown is None:
        return [(clock.zero + a * clock.rate, clock.zero + b * clock.rate)]
    out: list[tuple[float, float]] = []
    for t, c in clock.shown:
        if a <= c < b:
            out[-1:] = [(out[-1][0], t + frame)] if out and t - out[-1][1] < frame / 2 else [*out[-1:], (t, t + frame)]
    return out


def _of_layer(s: Span, canvas: dict, frame: float) -> list[tuple[float, float, str]]:
    from .native.kinds.captions import paginate
    from .native.values import kind_defaults, resolve_params
    p = resolve_params(s.layer.get("params"), kind_defaults("layer", "captions"), 0.0, {}, ("words",))
    out = []
    for page in paginate(p["words"], p, float(canvas["width"]), float(canvas["height"])):
        text = "\n".join("".join((" " if w.sep else "") + w.text for w in line["words"]) for line in page.lines)
        out += [(max(a, s.start), min(b, s.end), text) for a, b in _shown(s.inside, page.start, page.end, frame)]
    return [c for c in out if c[1] > c[0]]


def _clock(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def vtt(comp: dict, warnings: list[str]) -> str:
    canvases, cues = {"": comp["canvas"]}, []
    for s in spans(comp):
        canvas = canvases[s.path.rpartition("/")[0]]
        canvases[s.path] = s.layer["params"]["composition"]["canvas"] if s.layer["kind"] == "precomp" else canvas
        if s.layer["kind"] != "captions" or s.end <= s.start:
            continue
        if gone := missing():
            warnings.append(f"the captions are not written as a .vtt file: {install_help(gone)}")
            return ""
        cues += _of_layer(s, canvas, 1 / float(comp["canvas"]["fps"]))
    if not cues:
        return ""
    body = [f"{_clock(a)} --> {_clock(b)}\n" + text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") for a, b, text in sorted(cues)]
    return "\n\n".join(["WEBVTT", *body]) + "\n"
