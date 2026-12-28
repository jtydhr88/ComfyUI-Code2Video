from __future__ import annotations

import json
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..fonts import font_faces, known_font
from ..maths import typeset
from ..schema import markup
from ..schema.constants import BLEND_MODES
from ..schema.registry import REGISTRY, Param as P, register
from ..schema.validate import register_check
from ..schema.values import looks_like_anim

MEASURES = ("left", "right", "top", "bottom", "centerX", "centerY", "width", "height", "x", "y", "point", "visible", "distance")
ECHO_BLENDS = ("normal", "screen", "linear-dodge", "lighten", "multiply", "difference")

register("chain", "repeater", [
    P("copies", "int", 3, "How many there are, the original included.", min=1, max=20000, animatable=False),
    P("mode", "enum", "linear", "linear: each copy moves by x / y more; radial: copies turn round center by angle; "
      "grid: columns of x by rows of y.", options=("linear", "radial", "grid"), animatable=False),
    P("x", "number", 0.1, "linear / grid: step right per copy (grid: per column), fraction of the canvas width.", unit="w"),
    P("y", "number", 0.0, "linear / grid: step down per copy (grid: per row), fraction of the canvas height.", unit="h"),
    P("rotation", "number", 0.0, "Degrees added per copy (round the copy's own anchor).", unit="deg"),
    P("scale", "number", 1.0, "Size of each copy against the one before: 0.9 = 10 % smaller every time.", min=0, unit="times"),
    P("start_opacity", "number", 1.0, "Opacity of the original; the copies go linearly to end_opacity.", min=0,
      max=1, unit="share"),
    P("end_opacity", "number", 1.0, "Opacity of the last copy.", min=0, max=1, unit="share"),
    P("delay", "number", 0.0, "Seconds each copy runs behind the previous one (its whole animation).",
      animatable=False, unit="s"),
    P("center", "vec2", [0.5, 0.5], "radial: centre of the turn, fractions of the canvas."),
    P("angle", "number", 0.0, "radial: degrees between copies; 0 = an even circle (360 / copies).", unit="deg"),
    P("orient", "bool", True, "radial: turn each copy with its position.", animatable=False),
    P("columns", "int", 3, "grid: copies per row.", min=1, max=20000, animatable=False),
    P("vary", "json", [], "Per-copy values: [{property, from, to, mode, seed}], property as in Animate (a transform "
      "field or params.<name>), mode linear (first to last copy), pingpong (to and back) or random (seeded)."),
    P("stack", "enum", "above", "Each copy is drawn above or below the one before it.", options=("above", "below"),
      animatable=False),
], "Copies of the layer (any kind, groups included) with a transform step, a time offset and per-copy values, in "
   "a line, a circle or a grid. Each copy is the layer itself evaluated at its own time.", script="kinds/repeat.js")

register("chain", "echo", [
    P("count", "int", 4, "Number of echoes.", min=1, max=32, animatable=False),
    P("time", "number", -0.05, "Seconds between echoes; negative shows earlier times (a trail), positive later "
      "ones.", animatable=False, unit="s"),
    P("intensity", "number", 0.6, "Opacity of the first echo.", min=0, max=1, unit="share"),
    P("decay", "number", 0.7, "Opacity factor from one echo to the next.", min=0, max=1, unit="share"),
    P("blend", "enum", "normal", "How the echoes mix with the picture below them.", options=ECHO_BLENDS,
      animatable=False),
    P("stack", "enum", "below", "Echoes below the layer (a trail behind it) or above it.",
      options=("below", "above"), animatable=False),
], "Draws the layer again at earlier (or later) times with fading opacity: trails and echoes. Exact under any "
   "seek order; echoes end with the layer.", script="kinds/repeat.js")

register("anim", "ref", [
    P("layer", "string", None, "Id of the layer to measure (same composition; groups included).", required=True,
      animatable=False),
    P("measure", "enum", "x", "What to read from the layer: an edge (left, right, top, bottom), its middle (x, y), "
      "its width or height, all as fractions of the canvas; point = x and y together, for a Callout target or a "
      "Cursor waypoint; visible = 1 while the point can be seen, else 0; distance = from the camera of a 3D Scene to "
      "the object named in anchor, in the units of the scene.", options=MEASURES, animatable=False),
    P("anchor", "string", "", "A point of the layer instead of its box: head or tail (ends of a drawn line), char3, "
      "line0 or last (text), bar0_2, point0_2 or tip0_2 (item 2 of series 0 of a chart), the name of an object in a "
      "3D Scene; empty = the box.", animatable=False),
    P("scale", "number", 1.0, "Multiplies the value read.", unit="times"),
    P("offset", "number", 0.0, "Added to the value after scale."),
    P("default", "number", 0.0, "Value while the layer is not on screen."),
], "A value measured on another layer after the frame is laid out: a label that follows a point, a rule as wide as "
   "a text, a callout on a chart point. Measured in the canvas of the composition the layers are in.",
    script="kinds/geometry.js")


def _check_ref(v, obj, path, _layer):
    anchor = (obj.get("params") or {}).get("anchor")
    base, at, point = anchor.partition("@") if isinstance(anchor, str) else ("", "", "")
    if at and not _POINT_RE.fullmatch(point):
        v.err(f"{path}.params.anchor", f"the anchor {anchor!r} takes a point x,y,z after @, and {point!r} is none (a name after @ is a "
              "marker, which only scene questions read)",
              f"name a part of the model, {base.partition('/')[0]}/<part>, or write the point in the object's own units, {base}@0,1.5,0.1")


register_check("anim", "ref", _check_ref)
_NUMBER = r"\s*[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?\s*"
_POINT_RE = re.compile(rf"{_NUMBER}(?:[,;]{_NUMBER}){{2}}", re.I)
_PATH_RE = re.compile(r"^[\sMmLlHhVvCcSsQqTtAaZz0-9eE.,+-]*$")
_TAG_RE = re.compile(r"^[A-Za-z0-9 ]{4}$")


def _strings(v: Any):
    if isinstance(v, str):
        yield v
    elif looks_like_anim(v):
        for k in (v.get("params") or {}).get("keys") or [] if v.get("kind") == "keyframes" else []:
            if isinstance(k, dict):
                yield from _strings(k.get("value"))
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_path_string(v, value, path, what="path"):
    for s in _strings(value):
        if not _PATH_RE.match(s):
            v.err(path, f"{what} holds characters that are not SVG path data: {s[:40]!r}")
        elif s.strip() and not s.strip()[0] in "Mm":
            v.err(path, f"{what} must start with M (moveto), got {s.strip()[:12]!r}")


def _check_shape(v, obj, path, layer):
    p = obj.get("params") or {}
    if "path" in p:
        _check_path_string(v, p["path"], f"{path}.params.path")
    dash = p.get("dash")
    if dash is not None and not looks_like_anim(dash):
        if not isinstance(dash, list):
            v.err(f"{path}.params.dash", "dash must be a list [dash, gap, ...] of fractions of the canvas height")
        else:
            for i, x in enumerate(dash):
                v.value(x, P("dash", "number", min=0), f"{path}.params.dash[{i}]")
    if p.get("shape") == "text":
        if not any(s.strip() for s in _strings(p.get("text", ""))):
            v.err(f"{path}.params.text", "shape text needs a text.")
        if not known_font(p.get("font", "Inter"), v.media_exists):
            v.err(f"{path}.params.font", f"{p['font']!r} is not a bundled font, a font installed on this machine or a font file in the input folder.",
                  "the bundled fonts are " + ", ".join(_families()))
    if p.get("shape") == "math":
        texts = [t for t in _strings(p.get("text", "")) if t.strip()]
        if not texts:
            v.err(f"{path}.params.text", "shape math needs a formula in text.")
        for t in texts:
            try:
                typeset(t)
            except Exception as e:
                v.err(f"{path}.params.text", f"the formula does not typeset: {e}")
    if p.get("glyphs") not in (None, {}) and not isinstance(p.get("glyphs"), dict):
        v.err(f"{path}.params.glyphs", "glyphs is written by the render; leave it out")


def _check_text(v, obj, path, layer):
    p = obj.get("params") or {}
    var = p.get("variation")
    if var is not None and not looks_like_anim(var):
        if not isinstance(var, dict):
            v.err(f"{path}.params.variation", "variation must be an object {axis tag: number}, e.g. {\"wght\": 700}")
        else:
            for k, x in var.items():
                if not _TAG_RE.match(k):
                    v.err(f"{path}.params.variation.{k}", f"axis tags have 4 characters, got {k!r}")
                v.value(x, P(k, "number"), f"{path}.params.variation.{k}")
    for item in str(p.get("font_features", "")).split(","):
        bits = item.replace('"', "").replace("'", "").split()
        if not bits:
            continue
        if not re.fullmatch(r"[A-Za-z0-9]{4}", bits[0]) or len(bits) > 2 \
                or (len(bits) == 2 and not (bits[1].isdigit() or bits[1] in ("on", "off"))):
            v.err(f"{path}.params.font_features", f"a feature is a 4-character tag with an optional value "
                  f"(\"tnum\", \"liga 0\"), got {item.strip()!r}")
    if "path" in p:
        _check_path_string(v, p["path"], f"{path}.params.path")
    if p.get("markup") is True and isinstance(p.get("text"), str):
        try:
            markup.parse(p["text"])
        except markup.MarkupError as e:
            v.err(f"{path}.params.text", f"markup: {e}")
        if p.get("path"):
            v.warn(f"{path}.params.markup", "markup styles are not drawn on a path; the text shows plain.")
    if p.get("auto_fit", "none") != "none":
        if p.get("max_width", 0):
            v.warn(f"{path}.params.auto_fit", "auto_fit is off for wrapped text (max_width > 0).")
        if not p.get("fit_width"):
            v.warn(f"{path}.params.fit_width", "auto_fit needs fit_width > 0.")


def _check_group(v, obj, path, layer):
    a = (obj.get("params") or {}).get("area")
    if a is not None and not looks_like_anim(a):
        if not (isinstance(a, list) and len(a) == 4):
            return v.err(f"{path}.params.area", "area is [left, top, width, height], fractions of the canvas")
        for i, x in enumerate(a):
            v.value(x, P("area", "number"), f"{path}.params.area[{i}]")


def _check_copying(v, obj, path, layer):
    if layer and layer.get("kind") == "adjustment":
        v.err(path, f"{obj.get('kind')} cannot be used on an adjustment layer.")
    if layer and obj.get("id"):
        fixed = {f"@{obj['id']}.{q.name}": q.name for q in REGISTRY.get("chain", obj["kind"]).params if not q.animatable}
        for e in layer.get("chain") or []:
            name = fixed.get((e.get("params") or {}).get("property")) if e.get("kind") == "animate" else None
            if name:
                v.err(path, f"{name!r} cannot be animated.")


def _check_repeater(v, obj, path, layer):
    _check_copying(v, obj, path, layer)
    vary = (obj.get("params") or {}).get("vary")
    if vary is None:
        return
    if not isinstance(vary, list):
        return v.err(f"{path}.params.vary", "vary is a list of {property, from, to, mode, seed}")
    keys = {"property", "from", "to", "mode", "seed"}
    for i, x in enumerate(vary):
        ip = f"{path}.params.vary[{i}]"
        if not isinstance(x, dict):
            v.err(ip, "an entry is {property, from, to, mode?, seed?}")
            continue
        for k in x:
            if k not in keys:
                v.err(f"{ip}.{k}", f"unknown field {k!r}.", "use " + ", ".join(sorted(keys)))
        if "from" not in x or "to" not in x:
            v.err(ip, "needs from and to")
        if x.get("mode", "linear") not in ("linear", "pingpong", "random"):
            v.err(f"{ip}.mode", "mode is linear, pingpong or random")
        prop = x.get("property")
        if not isinstance(prop, str) or not prop:
            v.err(f"{ip}.property", "property is a transform field or params.<name>")
            continue
        v.animate({"property": prop}, ip, layer or {})


def _check_ref(v, obj, path, layer):
    lid = (obj.get("params") or {}).get("layer")
    if isinstance(lid, str) and not lid.strip():
        v.err(f"{path}.params.layer", "ref needs the id of a layer")


def _ref_ids(v: Any, out: set) -> set:
    if isinstance(v, list):
        for x in v:
            _ref_ids(x, out)
    elif isinstance(v, dict):
        if v.get("kind") == "ref" and "v" in v and isinstance((v.get("params") or {}).get("layer"), str):
            out.add(v["params"]["layer"])
        for k, x in v.items():
            if k not in ("composition", "source"):
                _ref_ids(x, out)
    return out


def _check_refs(v, comp, path, _):
    nodes = []

    def walk(layers, prefix, parent):
        for i, lyr in enumerate(layers or []):
            if not isinstance(lyr, dict):
                continue
            p = f"{prefix}[{i}]"
            nodes.append((p, lyr, parent))
            me = len(nodes) - 1
            walk(lyr.get("children"), f"{p}.children", me)
            for j, e in enumerate(lyr.get("chain") or []):
                src = (e.get("params") or {}).get("source") if isinstance(e, dict) else None
                if isinstance(src, dict):
                    walk([src], f"{p}.chain[{j}].params.source", me)

    walk(comp.get("layers"), f"{path}.layers".lstrip("."), None)
    ids: dict[str, list[int]] = {}
    for k, (_, lyr, _) in enumerate(nodes):
        if isinstance(lyr.get("id"), str):
            ids.setdefault(lyr["id"], []).append(k)
    refs = [_ref_ids([lyr.get("params"), [e.get("params") for e in lyr.get("chain") or [] if isinstance(e, dict)]],
                     set()) for _, lyr, _ in nodes]
    for i, track in enumerate(comp.get("audio") or []):
        for lid in sorted(_ref_ids(track, set()) - set(ids)):
            v.err(f"{path}.audio[{i}]".lstrip("."), f"ref to unknown layer id {lid!r}.", "give the layer that id (Layer ID node), in the "
                  "same composition" + (f"; ids here: {', '.join(sorted(ids))}" if ids else ""))
    if not any(refs):
        return

    def owner(k):
        while k is not None:
            if refs[k]:
                return k
            k = nodes[k][2]
        return None

    state: dict[int, int] = {}

    def visit(k, trail):
        if state.get(k) == 2:
            return
        if state.get(k) == 1:
            cyc = " -> ".join(nodes[x][0] for x in trail[trail.index(k):] + [k])
            v.err(nodes[k][0], f"layer refs form a cycle: {cyc}")
            return
        state[k] = 1
        for lid in sorted(refs[k]):
            hits = ids.get(lid, [])
            if not hits:
                v.err(nodes[k][0], f"ref to unknown layer id {lid!r}.",
                      "give the layer that id (Layer ID node), in the same composition" +
                      (f"; ids here: {', '.join(sorted(ids))}" if ids else ""))
                continue
            if len(hits) > 1:
                v.err(nodes[k][0], f"layer id {lid!r} is used by {len(hits)} layers; a ref needs it unique.")
            o = owner(hits[0])
            if o == k:
                v.err(nodes[k][0], f"a layer cannot ref itself or a layer inside it ({lid!r}).")
            elif o is not None:
                visit(o, trail + [k])
        state[k] = 2

    for k in range(len(nodes)):
        if refs[k]:
            visit(k, [])


register_check("layer", "shape", _check_shape)
register_check("layer", "text", _check_text)
register_check("layer", "group", _check_group)
register_check("chain", "repeater", _check_repeater)
register_check("chain", "echo", _check_copying)
register_check("anim", "ref", _check_ref)
register_check("composition", "composition", _check_refs)


FONTS_DIR = Path(__file__).resolve().parents[2] / "web" / "runtime" / "fonts"
FONT_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _fonts_json() -> dict:
    return json.loads((FONTS_DIR / "fonts.json").read_text(encoding="utf-8"))


def _families() -> list[str]:
    return [f["family"] for f in _fonts_json()["fonts"]]


def _files(family: str) -> list[str]:
    return [x["file"] for f in _fonts_json()["fonts"] if f["family"] == family for x in f["files"]]


@lru_cache(maxsize=8)
def _font(file: str):
    from fontTools.ttLib import TTFont
    return TTFont(str(FONTS_DIR / file))


def _first(v: Any, default: Any) -> Any:
    if looks_like_anim(v):
        keys = (v.get("params") or {}).get("keys") or []
        return keys[0].get("value", default) if keys else default
    return default if v is None else v


def glyph_outlines(text_values: list[str], family: str, weight: float, resolver=None) -> dict:
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    chars = sorted({c for t in text_values for c in t if not c.isspace()})
    out: dict[str, str] = {}
    with FONT_LOCK:
        for font in font_faces(family, weight, resolver) or [_font(f) for f in _files(family)]:
            cmap = font.getBestCmap()
            upm = font["head"].unitsPerEm
            loc = None
            if "fvar" in font:
                ax = next((a for a in font["fvar"].axes if a.axisTag == "wght"), None)
                loc = {"wght": min(max(float(weight), ax.minValue), ax.maxValue)} if ax else None
            gs = font.getGlyphSet(location=loc) if loc else font.getGlyphSet()
            for c in chars:
                if c in out or ord(c) not in cmap:
                    continue
                pen = SVGPathPen(gs, ntos=lambda v: ("%.5f" % v).rstrip("0").rstrip(".") or "0")
                gs[cmap[ord(c)]].draw(TransformPen(pen, (1 / upm, 0, 0, -1 / upm, 0, 0)))
                out[c] = pen.getCommands()
    return out


def _prepare_shape(lyr: dict, ctx) -> None:
    p = lyr.get("params") or {}
    if p.get("shape") == "math":
        m = typeset(str(_first(p.get("text"), "")))
        if m["skipped"]:
            ctx.warnings.append(f"shape math: {', '.join(m['skipped'])} elements of the formula are not drawn")
        p["glyphs"] = {"math": {k: m[k] for k in ("w", "h", "parts")}}
        return
    if p.get("shape") != "text":
        return
    family = p.get("font", "Inter")
    texts = list(_strings(p.get("text", "")))
    try:
        chars = glyph_outlines(texts, family, _first(p.get("weight"), 400), ctx.resolver)
    except ImportError as e:
        ctx.warnings.append(f"shape text: outlines need fontTools with WOFF2 support (pip install fonttools[woff]): {e}")
        return
    missing = sorted({c for t in texts for c in t if not c.isspace()} - set(chars))
    if missing:
        ctx.warnings.append(f"shape text: {family} has no glyph for {''.join(missing)!r}")
    p["glyphs"] = {"chars": chars}


def _register_preparer() -> None:
    from ..render.prepare import register_preparer
    register_preparer("layer", "shape", _prepare_shape)


_register_preparer()
