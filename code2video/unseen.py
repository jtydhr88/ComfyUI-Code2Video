from __future__ import annotations

from .findings import Finding
from .media import clear_ref
from .schema import registry
from .schema.timing import spans

STYLED = {
    "text": (("stroke_color", ("stroke_width",)), ("shadow_color", ("shadow_blur", "shadow_x", "shadow_y"))),
    "captions": (("stroke_color", ("stroke_width",)),),
    "shape": (("stroke_style", ("stroke_width",)), ("stroke_color", ("stroke_width",)), ("dash", ("stroke_width",))),
    "spectrum": (("peak_color", ("peak_hold",)),),
    "cursor": (("trail_color", ("trail",)),),
}


def choices_not_a_list(comp: dict, path: str = "") -> list[Finding]:
    out = [Finding("warning", None, f"{path}params.{name}.options", f"options is no list of values to choose from, so the form shows no choices, got {d['options']!r}",
                   'write it as ["A", "B"]') for name, d in (comp.get("params") or {}).items() if "options" in d and not (isinstance(d["options"], list) and d["options"])]
    for s in spans(comp):
        if s.layer.get("kind") == "precomp" and not path:
            out += choices_not_a_list(s.layer["params"]["composition"], f"layers[{s.path}].params.composition.")
    return out


def _moved(layer: dict) -> set[str]:
    return {str((e.get("params") or {}).get("property")).removeprefix("params.").split(".")[0]
            for e in layer.get("chain") or [] if e.get("kind") == "animate"}


def _empty(kind: str, p: dict, moved: set[str]) -> tuple[str, str] | None:
    if kind == "image" and p.get("src") == clear_ref():
        return "has no picture or clip yet and draws nothing", "connect one, or choose a file in src; a place left for someone else to fill can stay empty"
    if kind == "text" and "text" not in moved and isinstance(p.get("text"), str) and not p["text"].strip():
        return "has no words yet and draws nothing", "write them into text"
    if kind == "shape" and p.get("shape") == "path" and "path" not in moved and not p.get("path"):
        return "has shape path but no path yet and draws nothing", "write the outline into path, or pick another shape"
    if kind == "shape" and p.get("fill") in ("", "none", "transparent") and p.get("stroke_width") == 0 and not {"fill", "stroke_width"} & moved:
        return "has neither a fill nor an outline and draws nothing", "give it a fill colour, or a stroke_width above 0"
    if kind == "particles" and p.get("rate") == 0 and not p.get("bursts") and p.get("preset", "none") == "none" and "rate" not in moved:
        return "gives birth to no particles and draws nothing", "set rate above 0, or add a burst"
    return None


def nothing_drawn(comp: dict) -> list[Finding]:
    out = []
    for s in spans(comp):
        found = _empty(s.layer.get("kind"), s.layer.get("params") or {}, _moved(s.layer))
        if found:
            out.append(Finding("info", s.start, f"layers[{s.path}]", *found))
    return out


def _chosen_without_amount(kind: str, p: dict, moved: set[str], style: str, amounts: tuple) -> bool:
    k = registry().get("layer", kind)
    usual = {n: k.param(n).default for n in (style, *amounts)}
    if p.get(style, usual[style]) == usual[style] or style == "stroke_style" and p.get("fill_style", "solid") != "solid":
        return False
    return not any(p.get(a, usual[a]) != 0 or a in moved for a in amounts)


def without_amount(comp: dict) -> list[Finding]:
    out = []
    for s in spans(comp):
        kind, p, moved = s.layer.get("kind"), s.layer.get("params") or {}, _moved(s.layer)
        hit = next(((style, a) for style, a in STYLED.get(kind, ()) if _chosen_without_amount(kind, p, moved, style, a)), None)
        if hit:
            style, amounts = hit
            zero = f"{', '.join(amounts[:-1])} and {amounts[-1]} are 0" if len(amounts) > 1 else f"{amounts[0]} is 0"
            out.append(Finding("warning", s.start, f"layers[{s.path}]", f"{style} is {p[style] if isinstance(p[style], str) else 'set'} but {zero}, "
                               "so it does not show", f"set {amounts[0]} above 0" + (", 0.004 is a thin line" if amounts[0] == "stroke_width" else "")))
    return out
