from __future__ import annotations

from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from ..schema.values import is_param_ref, looks_like_anim

SANS = '"Inter", sans-serif'
CURSOR_STYLES = ("arrow", "hand", "ibeam", "touch")
CALLOUT_STYLES = ("line", "bubble", "bracket", "lens", "box", "spotlight", "ring")

register("layer", "cursor", [
    P("style", "enum", "arrow", "Look of the pointer: arrow, hand, ibeam (the text cursor) or touch (a round dot "
      "for a finger).",
      options=CURSOR_STYLES, animatable=False),
    P("path", "json", None, "Waypoints [[t, x, y], ...] or [{t, x, y, easing?}]: seconds from the layer start and "
      "canvas fractions of the pointer tip; [t, ref] or {t, at: ref} with a ref of measure point goes to an anchor "
      "(where it is on the current frame). The pointer holds before the first and after the last.",
      required=True, animatable=False),
    P("easing", "easing", "easeInOutCubic", "Easing of each move between waypoints (a waypoint's own easing wins).",
      animatable=False),
    P("overshoot", "number", 0.0, "Moves run past the waypoint and settle back: 0 none, 1 about 10 % of the move.",
      min=0, max=3, animatable=False, unit="times"),
    P("clicks", "json", [], "Clicks: [t, ...] or [{t, x?, y?}] seconds from the layer start; x / y default to the "
      "pointer position at t.", animatable=False),
    P("size", "number", 0.045, "Pointer height, fraction of the canvas height.", min=0, unit="font"),
    P("color", "color", "#ffffff", "Pointer fill (touch: the dot)."),
    P("outline", "color", "#111111", "Pointer outline; empty for none."),
    P("shadow_color", "color", "rgba(0,0,0,0.35)", "Drop shadow colour; empty for none."),
    P("press_scale", "number", 0.82, "Size of the pointer while it clicks, times its usual size.", min=0.1, max=2, unit="times"),
    P("press_duration", "number", 0.25, "Seconds a click press takes (down and up).", min=0.02, animatable=False, unit="s"),
    P("ripple", "bool", True, "A ring spreads from each click."),
    P("ripple_color", "color", "rgba(255,255,255,0.9)", "Ripple colour."),
    P("ripple_size", "number", 0.06, "Final ripple radius, fraction of the canvas height.", min=0, unit="h"),
    P("ripple_width", "number", 0.004, "Ripple ring width, fraction of the canvas height; 0 = a filled disc.", min=0, unit="line"),
    P("ripple_duration", "number", 0.6, "Seconds a ripple lasts.", min=0.02, animatable=False, unit="s"),
    P("trail", "number", 0.0, "Seconds of path drawn behind the pointer as a fading line; 0 = none.", min=0, max=5,
      animatable=False, unit="s"),
    P("trail_color", "color", "rgba(255,255,255,0.5)", "Trail colour."),
    P("trail_width", "number", 0.004, "Trail width, fraction of the canvas height.", min=0, unit="line"),
], "A mouse pointer or touch dot that moves along timed waypoints, presses on clicks and leaves ripples. The layer "
   "covers the canvas.", script="kinds/annotate.js")

register("layer", "callout", [
    P("style", "enum", "line", "line: dot, leader line, shoulder and text; bubble: a box with a tail to the target; "
      "bracket: a bracket beside the region with text; lens: a magnifier showing the children enlarged round the "
      "target; box: a frame round the region; spotlight: the rest of the canvas dimmed; ring: a thin ring round the "
      "target (radius lens_size), a thin leader and shoulder, text without a plate.",
      options=CALLOUT_STYLES, animatable=False),
    P("target", "vec2", [0.5, 0.5], "The point the callout refers to, canvas fractions."),
    P("elbow", "vec2", [0.68, 0.32], "Where the leader bends and the label sits (bubble: the box centre, lens: the "
      "lens centre), canvas fractions."),
    P("elbow_offset", "bool", False, "On: elbow counts from the target, so the label moves along with it. Off: "
      "elbow is a place on the canvas.", animatable=False),
    P("text", "text", "Label", "The text."),
    P("subtext", "text", "", "Second line under the text."),
    P("font", "string", SANS, "CSS font-family list."),
    P("size", "number", 0.04, "Text size, fraction of the canvas height.", min=0, unit="font"),
    P("weight", "int", 700, "Text weight.", min=100, max=900),
    P("color", "color", "#ffffff", "Text colour."),
    P("sub_size", "number", 0.026, "Subtext size, fraction of the canvas height.", min=0, unit="font"),
    P("sub_color", "color", "rgba(255,255,255,0.75)", "Subtext colour."),
    P("side", "enum", "auto", "Side of the elbow the shoulder and text go to; auto = away from the target.",
      options=("auto", "left", "right"), animatable=False),
    P("shoulder", "number", 0.0, "Shoulder (horizontal line) length, fraction of the canvas width; 0 = as wide as "
      "the text.", min=0, unit="w"),
    P("line_color", "color", "#ffffff", "Leader, shoulder, frame and dot colour."),
    P("line_width", "number", 0.003, "Line width, fraction of the canvas height.", min=0, unit="line"),
    P("dot_size", "number", 0.01, "Target dot radius, fraction of the canvas height; 0 = none.", min=0, unit="line"),
    P("dash", "number", 0.0, "Dash length of the lines, fraction of the canvas height; 0 = solid.", min=0, unit="line"),
    P("arrow", "bool", False, "line style: an arrow from the label to the target (shoulder first, then the leader "
      "grows into an arrowhead on the target) instead of a dot with a leader out to the label.", animatable=False),
    P("ring", "bool", True, "A ring pops round the target dot as it appears; lens: a ring marks the area it "
      "enlarges."),
    P("region", "vec2", [0.2, 0.2], "Size of the marked area round the target for box, spotlight, bracket and lens: "
      "width, height, as parts of the canvas width and height, e.g. 0.3, 0.2."),
    P("radius", "number", 0.01, "Corner radius of boxes, fraction of the canvas height.", min=0, unit="line"),
    P("fill", "fill", "rgba(10,12,20,0.78)", "Bubble background; box: label background; empty for none."),
    P("padding", "number", 0.014, "Bubble and label padding, fraction of the canvas height.", min=0, unit="line"),
    P("zoom", "number", 2.0, "How many times larger the lens shows what is under it.", min=0.1, unit="times"),
    P("lens_size", "number", 0.13, "Lens and ring radius, fraction of the canvas height.", min=0, unit="h"),
    P("dim", "number", 0.6, "Spotlight: opacity of the dimming outside the region.", min=0, max=1, unit="share"),
    P("dim_color", "color", "#000000", "Spotlight dimming colour."),
    P("shape", "enum", "rect", "Spotlight and box region shape.", options=("rect", "ellipse"), animatable=False),
    P("text_reveal", "enum", "words", "How the text appears: fade; wipe (left to right); words (one after another, "
      "grey to the colour); none.", options=("fade", "wipe", "words", "none"), animatable=False),
    P("enter_duration", "number", 0.9, "Seconds of the enter: dot, then the line draws, then the text; a bubble or filled box label grows "
      "with its text, never empty.", min=0,
      animatable=False, unit="s"),
    P("exit_duration", "number", 0.4, "Seconds of the exit at the layer end (the enter backwards).", min=0,
      animatable=False, unit="s"),
    P("easing", "easing", "easeOutCubic", "Easing of each part of the enter / exit.", animatable=False),
    P("progress", "number", None, "Enter progress 0-1 instead of the timed enter / exit; animate it for any curve.",
      min=0, max=1, unit="share"),
], "A label pointing at a spot: leader line, bubble, bracket, highlight box, spotlight or magnifier lens. The layer "
   "covers the canvas; lens shows its children (a copy of what is below) enlarged.", script="kinds/annotate.js",
    children=True)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _point_ref(v) -> bool:
    return looks_like_anim(v) and v.get("kind") == "ref" and (v.get("params") or {}).get("measure") == "point"


def _waypoint(w):
    if isinstance(w, list) and len(w) == 3:
        return w[0], w[1:]
    if isinstance(w, list) and len(w) == 2 and _point_ref(w[1]):
        return w[0], w[1]
    if isinstance(w, dict):
        return w.get("t"), w["at"] if "at" in w else [w.get("x"), w.get("y")]
    return None, None


def _cursor_check(v, obj, path, layer) -> None:
    p = obj.get("params") or {}
    pts = p.get("path")
    if pts is not None and not is_param_ref(pts):
        if not isinstance(pts, list) or not pts:
            v.err(f"{path}.params.path", "path must be a non-empty list of [t, x, y] or {t, x, y}")
        else:
            last = None
            for i, w in enumerate(pts):
                q = f"{path}.params.path[{i}]"
                t, xy = _waypoint(w)
                if not _num(t) or not (_point_ref(xy) or (isinstance(xy, list) and all(_num(c) for c in xy))):
                    v.err(q, "a waypoint is [t, x, y], {t, x, y, easing?} or [t, ref] / {t, at: ref} with a ref of "
                             "measure point")
                    continue
                if _point_ref(xy):
                    v.value(xy, P("path", "vec2"), f"{q}.at")
                if last is not None and t < last:
                    v.err(q, f"waypoint times must not decrease ({last} then {t})")
                last = t
                if isinstance(w, dict):
                    extra = set(w) - {"t", "x", "y", "at", "easing"}
                    if extra:
                        v.err(q, f"unknown waypoint field {sorted(extra)[0]!r}", "fields: t, x, y, at, easing")
                    if "easing" in w:
                        v.easing(w["easing"], f"{q}.easing")
    clicks = p.get("clicks")
    if clicks is not None and not is_param_ref(clicks):
        if not isinstance(clicks, list):
            v.err(f"{path}.params.clicks", "clicks must be a list of seconds or {t, x?, y?}")
        else:
            for i, c in enumerate(clicks):
                ok = _num(c) or (isinstance(c, dict) and _num(c.get("t")) and set(c) <= {"t", "x", "y"}
                                 and all(_num(c[k]) for k in ("x", "y") if k in c))
                if not ok:
                    v.err(f"{path}.params.clicks[{i}]", "a click is seconds, or {t, x?, y?} with numbers")


def _callout_check(v, obj, path, layer) -> None:
    p = obj.get("params") or {}
    for k in ("target", "elbow"):
        if looks_like_anim(p.get(k)) and p[k].get("kind") == "ref" and not _point_ref(p[k]):
            v.err(f"{path}.params.{k}", f"{k} is a point: use a ref with measure point")
    kids = obj.get("children") or []
    if p.get("style", "line") != "lens" and kids:
        v.warn(f"{path}.children", "only the lens style shows the callout's children.")
    if p.get("style") == "lens" and not kids:
        v.warn(f"{path}.children", "a lens without children shows nothing inside; give it the layer to magnify.")


register_check("layer", "cursor", _cursor_check)
register_check("layer", "callout", _callout_check)
