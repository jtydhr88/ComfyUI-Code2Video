from __future__ import annotations

import re

from ..schema.registry import Param as P, register
from ..schema.report import _suggest
from ..schema.validate import register_check, register_fields

TEXT_PRESETS = ("none", "rise", "drop", "fade", "scale", "blur", "rotate", "flip", "wave", "typewriter", "scramble")
TEXT_CHANNELS = ("opacity", "scale", "dx", "dy", "x", "y", "rotation", "rotation_x", "rotation_y", "blur", "z",
                 "fill_opacity")
ORDERS = ("forward", "reverse", "center", "edges", "random")
CAMERA_PRESETS = ("none", "pushIn", "pullOut", "panLeft", "panRight", "panUp", "panDown", "kenBurns", "dollyZoom")
MATH_OPS = ("add", "subtract", "multiply", "remap", "clamp", "delay", "loop")

register("anim", "math", [
    P("op", "enum", "add", "add / subtract / multiply use a and b; remap, clamp, delay and loop use a.",
      options=MATH_OPS, animatable=False),
    P("a", "json", None, "First value: an ANIM_VALUE or a number.", required=True),
    P("b", "json", 0.0, "Second value for add, subtract, multiply: an ANIM_VALUE or a number."),
    P("in_min", "number", 0.0, "remap: input value mapped to out_min."),
    P("in_max", "number", 1.0, "remap: input value mapped to out_max."),
    P("out_min", "number", 0.0, "remap: output for in_min."),
    P("out_max", "number", 1.0, "remap: output for in_max."),
    P("min", "number", 0.0, "clamp: lower bound."),
    P("max", "number", 1.0, "clamp: upper bound."),
    P("delay", "number", 0.0, "delay: seconds a is shifted later (negative: earlier).", unit="s"),
    P("period", "number", 1.0, "loop: seconds of a that repeat.", min=0.001, unit="s"),
    P("loop_start", "number", 0.0, "loop: layer seconds where the repeated part starts.", min=0, unit="s"),
], "Combines or reshapes ANIM_VALUEs: a + b, a - b, a * b (numbers or lists element-wise), remap a range, "
   "clamp, delay or loop a in time.", script="kinds/sources.js")

register("chain", "textAnimator", [
    P("split", "enum", "char", "What moves one after another: every character, every word or every line of the text.", options=("char", "word", "line"), animatable=False),
    P("preset", "enum", "rise", "How each character, word or line appears; none = only what properties sets.", options=TEXT_PRESETS,
      animatable=False),
    P("mode", "enum", "in", "in: they appear at the start of the layer; out: they leave at its end; loop: the "
      "movement repeats.", options=("in", "out", "loop"), animatable=False),
    P("duration", "number", 0.5, "Seconds each unit takes (loop: half a cycle).", min=0, animatable=False, unit="s"),
    P("stagger", "number", 0.05, "Seconds between the starts of neighbouring units.", min=0, animatable=False, unit="s"),
    P("order", "enum", "forward", "Who goes first: forward from the first, reverse from the last, center from the "
      "middle outwards, edges from both ends inwards, random.",
      options=ORDERS, animatable=False),
    P("seed", "int", 0, "random order and scramble: another number gives another order; the same number always "
      "gives the same one.", min=0, animatable=False),
    P("delay", "number", 0.0, "in / loop: seconds after the layer start; out: seconds before the layer end.",
      animatable=False, unit="s"),
    P("easing", "easing", "auto", "How each one speeds up and slows down; auto = as the preset does.", animatable=False),
    P("amount", "number", 1.0, "Strength of the preset's offsets, rotations and blur.", animatable=False, unit="times"),
    P("properties", "json", {}, "Explicit per-unit channels: {channel: number, [hidden, shown], or an ANIM_VALUE "
      "sampled in unit seconds (0 = the unit's start)}; an end of the pair may be [lo, hi], a random value per unit "
      "drawn with seed. Channels: " + ", ".join(TEXT_CHANNELS) + "; x / y are the same as dx / dy, the "
      "unit's offset; dx, dy, z and blur in em; fill_opacity fades the fill of a solid colour and keeps the outline.",
      animatable=False),
    P("characters", "string", "", "scramble: the characters shown before the real ones; empty = letters and digits.",
      animatable=False),
    P("perspective", "number", 4.0, "How strongly tilts look 3D (flip, rotation_x, rotation_y, z): a smaller number "
      "is stronger.",
      min=0.1, animatable=False, unit="em"),
    P("space", "enum", "unit", "Where 3D tilts are seen from: unit = straight in front of each character, word or "
      "line; layer = one viewpoint in front of the whole text.", options=("unit", "layer"), animatable=False),
], "Animates a text layer per character, word or line, with a stagger between units. The lines "
   "break as in the whole text.", script="kinds/textanim.js")

register("chain", "timeRemap", [
    P("speed", "number", 1.0, "How fast the content plays: 2 = twice as fast, 0.5 = half as fast.", min=0, animatable=False, unit="times"),
    P("reverse", "bool", False, "Play the content backwards, from its end.", animatable=False),
    P("offset", "number", 0.0, "Start this many seconds into the content.", animatable=False, unit="s"),
    P("curve", "number", None, "Content seconds as a function of layer time (an ANIM_VALUE, e.g. keyframes "
      "'0: 0; 2: 4', or '0: 1.5' to hold one frame); when set, speed, reverse and offset are ignored.", unit="s"),
    P("posterize", "number", 0.0, "Let the content move in steps, this many a second (12 looks like drawn "
      "animation); 0 = off.", min=0, animatable=False, unit="fps"),
], "Remaps the time of the layer's content: the frames of a video, the animation inside a group, sequence or "
   "precomp, and the layer's own params. Transform, enter and exit stay on the layer's clock.",
    script="kinds/motion.js")

register("chain", "motionPath", [
    P("path", "string", "", "The way the layer travels, as SVG path data: x is a fraction of the canvas width, y of "
      "its height, e.g. M 0.1 0.8 C 0.3 0.1, 0.7 0.1, 0.9 0.8. Used when points is empty.", animatable=False),
    P("points", "json", [], "Points [[x, y], ...] in canvas fractions.", animatable=False),
    P("smooth", "bool", True, "points: travel in a smooth curve through them instead of straight lines.",
      animatable=False),
    P("closed", "bool", False, "Points: join the last point to the first.", animatable=False),
    P("progress", "number", None, "Position along the path, 0-1 of its length; left out = 0 to 1 over the "
      "layer with the easing below.", unit="share"),
    P("easing", "easing", "linear", "Easing of the default progress.", animatable=False),
    P("loop", "bool", False, "Go round again when progress passes the end, instead of stopping there (for closed "
      "paths).",
      animatable=False),
    P("auto_orient", "bool", False, "Turn the layer the way it is travelling.", animatable=False),
    P("orient_offset", "number", 0.0, "Extra turn on top of auto_orient, degrees.", unit="deg"),
], "Moves the layer's anchor along a path; arc-length parametrised, so equal progress steps cover equal "
   "distances.", script="kinds/motion.js")

register("chain", "camera", [
    P("x", "number", 0.5, "What the camera looks at, from left to right: 0 = the left edge of the content, 0.5 = "
      "its middle, 1 = the right edge.", unit="w"),
    P("y", "number", 0.5, "What the camera looks at, from top to bottom: 0 = the top edge of the content, 0.5 = its "
      "middle, 1 = the bottom edge.", unit="h"),
    P("zoom", "number", 1.0, "Moves the camera closer: 2 shows half the width. With parallax, near layers grow more "
      "than far ones.", min=0.01, unit="times"),
    P("lens", "number", 1.0, "Zooms with the lens: near and far layers grow alike. Zooming in with one and out by "
      "as much with the other gives a dolly zoom.", min=0.01, unit="times"),
    P("rotation", "number", 0.0, "Tilts the camera clockwise, degrees; the picture turns the other way.", unit="deg"),
    P("preset", "enum", "none", "Ready-made camera move that lasts as long as the layer, added to the values above.",
      options=CAMERA_PRESETS, animatable=False),
    P("amount", "number", 0.2, "Strength of the preset: zoom change, or pan distance as a fraction of the canvas; "
      "dollyZoom: zoom change with the lens countering it (below 0 pulls back, so depths behind 0 grow).",
      animatable=False, unit="share"),
    P("preset_easing", "easing", "easeInOutSine", "How the ready-made move speeds up and slows down.", animatable=False),
    P("shake", "number", 0.0, "How far the camera shakes, fraction of the canvas height; 0.005 is a hand-held look.", unit="h"),
    P("shake_rotation", "number", 0.0, "How far the shaking camera tilts, degrees.", unit="deg"),
    P("shake_frequency", "number", 3.0, "How fast it shakes: new places a second.", min=0, unit="freq"),
    P("seed", "int", 0, "Another number gives another shake; the same number always gives the same one.", min=0, animatable=False),
    P("parallax", "bool", False, "Far layers move less than near ones: every layer in the Group moves by the depth "
      "of its Transform.", animatable=False),
], "A 2.5D camera over a group (or precomp): pan, zoom, roll, presets, seeded shake, parallax by child depth.",
    script="kinds/motion.js")


_M = 0xFFFFFFFF


def hash01(seed: int, i: int) -> float:
    h = (((seed ^ 0x9E3779B9) & _M) * 0x85EBCA6B & _M) ^ (((i + 0x7F4A7C15) & _M) * 0xC2B2AE35 & _M)
    h ^= h >> 15
    h = h * 0x2C1B3C6D & _M
    h ^= h >> 12
    h = h * 0x297A2D39 & _M
    h ^= h >> 15
    return h / 4294967296


def ranks(n: int, order: str, seed: int) -> list[float]:
    c = (n - 1) / 2
    if order == "reverse":
        return [float(n - 1 - i) for i in range(n)]
    if order == "center":
        return [abs(i - c) for i in range(n)]
    if order == "edges":
        return [c - abs(i - c) for i in range(n)]
    if order == "random":
        perm = list(range(n))
        for i in range(n - 1, 0, -1):
            j = int(hash01(seed, i) * (i + 1))
            perm[i], perm[j] = perm[j], perm[i]
        out = [0.0] * n
        for k, u in enumerate(perm):
            out[u] = float(k)
        return out
    return [float(i) for i in range(n)]


def _check_spring(v, obj, path, layer):
    tg = (obj.get("params") or {}).get("targets")
    if tg is None:
        return
    if not isinstance(tg, list):
        return v.err(f"{path}.params.targets", "targets must be [[seconds, value], ...]")
    last = None
    for i, x in enumerate(tg):
        ok = isinstance(x, list) and len(x) == 2 and all(isinstance(n, (int, float)) and not isinstance(n, bool)
                                                         for n in x)
        if not ok:
            v.err(f"{path}.params.targets[{i}]", "a target is [seconds, value]")
            continue
        if last is not None and x[0] < last:
            v.err(f"{path}.params.targets[{i}]", f"target times must not decrease ({last} then {x[0]}).")
        last = x[0]


def _check_text_animator(v, obj, path, layer):
    if layer and layer.get("kind") != "text":
        v.warn(path, f"textAnimator acts on text layers only, not on {layer.get('kind')!r}.")
    props = (obj.get("params") or {}).get("properties")
    if props is None:
        return
    if not isinstance(props, dict):
        return v.err(f"{path}.params.properties", "properties must be an object {channel: value}")
    for k, x in props.items():
        pp = f"{path}.params.properties.{k}"
        if k not in TEXT_CHANNELS:
            v.err(pp, f"unknown text animator channel {k!r}.", _suggest(k, TEXT_CHANNELS))
        elif isinstance(x, list):
            if len(x) != 2:
                v.err(pp, "a [hidden, shown] pair needs 2 values")
            for i, y in enumerate(x):
                if isinstance(y, list):
                    if len(y) != 2:
                        v.err(f"{pp}[{i}]", "a random range is [lo, hi]")
                    for j, z in enumerate(y):
                        v.value(z, P(k, "number", animatable=False), f"{pp}[{i}][{j}]")
                else:
                    v.value(y, P(k, "number"), f"{pp}[{i}]")
        else:
            v.value(x, P(k, "number"), pp)


_PATH_RE = re.compile(r"^[\sMmLlHhVvCcSsQqTtAaZz0-9eE.,+-]*$")


def _check_motion_path(v, obj, path, layer):
    p = obj.get("params") or {}
    pts, d = p.get("points") or [], p.get("path") or ""
    if not pts and not (isinstance(d, str) and d.strip()):
        v.err(f"{path}.params", "a motion path needs path (SVG path data) or points.")
    if isinstance(d, str) and not _PATH_RE.match(d):
        v.err(f"{path}.params.path", "path holds characters that are not SVG path data.")
    if not isinstance(pts, list) or any(not (isinstance(q, list) and len(q) == 2 and all(
            isinstance(n, (int, float)) and not isinstance(n, bool) for n in q)) for q in pts):
        v.err(f"{path}.params.points", "points must be [[x, y], ...] in canvas fractions")
    elif len(pts) == 1:
        v.err(f"{path}.params.points", "a path needs at least 2 points")


def _check_math(v, obj, path, layer):
    p = obj.get("params") or {}
    if p.get("op") in ("remap",) and p.get("in_min", 0.0) == p.get("in_max", 1.0):
        v.err(f"{path}.params.in_max", "remap needs in_min != in_max")


register_fields("textAnimator", "properties", TEXT_CHANNELS)
register_check("anim", "spring", _check_spring)
register_check("chain", "textAnimator", _check_text_animator)
register_check("chain", "motionPath", _check_motion_path)
register_check("anim", "math", _check_math)
