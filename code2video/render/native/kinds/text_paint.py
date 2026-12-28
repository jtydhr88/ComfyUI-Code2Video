from __future__ import annotations

import math
from dataclasses import replace

import skia

from ....schema.markup import MarkupError, parse
from .. import text as T
from ..paint import color4f
from ..text.layout import content_box
from ..text.shape import GRAPHEME
from .text_place import snapped

CARETS = {"bar": (0.07, 1.1, -0.22), "underscore": (0.55, 0.08, -0.15), "block": (0.55, 1.1, -0.22)}
UNDERLINE = (0.06, 0.1)


def marked(txt: str, stl: T.Style, H: float, label: str) -> tuple[str, T.Style, list | None]:
    try:
        runs = parse(txt)
    except MarkupError as e:
        raise ValueError(f"{label}: markup: {e}") from None
    plain = "".join(s for s, _ in runs)
    marks, spans, pos, k = [], [], 0, 0
    ends = []
    for s, a in runs:
        pos += len(s)
        ends.append((pos, a))
    pos = 0
    for gi, g in enumerate(GRAPHEME.findall(plain)):
        while ends[k][0] <= pos:
            k += 1
        a = ends[k][1]
        marks.append(a)
        pos += len(g)
        key = (a.get("font", stl.font), a["size"] * H if "size" in a else stl.size, int(a.get("weight", stl.weight)),
               bool(a.get("italic", stl.italic)))
        if key != (stl.font, stl.size, stl.weight, stl.italic):
            if spans and spans[-1][1] == gi and spans[-1][2:] == key:
                spans[-1] = (spans[-1][0], gi + 1, *key)
            else:
                spans.append((gi, gi + 1, *key))
    return plain, replace(stl, spans=tuple(spans)), marks if any(marks) else None


def solid(c) -> skia.Paint:
    paint = skia.Paint(AntiAlias=True)
    paint.setColor4f(color4f(c))
    return paint


def draw_marked(canvas, lay, marks, fill, pick, scale=lambda q: q) -> None:
    groups: dict = {}
    for g in range(len(lay.graphemes)):
        if pick(g):
            groups.setdefault(marks[g].get("color"), []).append(g)
    for c, gs in groups.items():
        paint = fill if c is None else scale(solid(c))
        s = frozenset(gs)
        tb = T.blob(lay, ("mark", s), lambda g: g in s) if paint is not None else None
        if tb is not None:
            T.put(canvas, tb, paint, lay.size)


def decorate(canvas, lay, marks, p, H, pick, scale=lambda q: q) -> None:
    for name in ("background", "underline"):
        done = set()
        for g in range(len(lay.graphemes)):
            a = marks[g]
            if g in done or not a.get(name) or not pick(g):
                continue
            k = g
            while k + 1 < len(lay.graphemes) and marks[k + 1] is a and lay.gline[k + 1] == lay.gline[g] and \
                    pick(k + 1):
                k += 1
            done.update(range(g, k + 1))
            base = lay.pad + lay.lines[lay.gline[g]].baseline
            x0, x1 = min(lay.gx0[g], lay.gx0[k]), max(lay.gx1[g], lay.gx1[k])
            if name == "background":
                asc, desc = content_box(lay.gstyle[g] if lay.gstyle else lay.style)
                r, c = skia.Rect.MakeLTRB(x0, base - asc, x1, base + desc), a["background"]
            else:
                size = a.get("size", p["size"]) * H
                y = base + UNDERLINE[1] * size
                r = skia.Rect.MakeLTRB(x0, y, x1, y + UNDERLINE[0] * size)
                c = a.get("underlineColor") or solid_of(p.get("color"))
            canvas.drawRect(r, scale(solid(c)))


def solid_of(c) -> str:
    if isinstance(c, dict):
        stops = c.get("stops") or []
        return stops[0][1] if stops else "#ffffff"
    return c


def yield_paints(canvas, tb, size, p, H, shadow, stroke, fill, opacity: float = 1.0, under=None, marked=None):
    group = opacity < 1 and (stroke is not None or shadow is not None)
    if opacity <= 0:
        return
    if group:
        canvas.saveLayerAlpha(None, round(opacity * 255))

    def scale(paint):
        if opacity < 1 and not group:
            paint = skia.Paint(paint)
            paint.setAlphaf(paint.getAlphaf() * opacity)
        return paint
    if under is not None:
        under(scale)
    for paint, off, last in ((shadow, True, False), (stroke, False, False), (fill, False, True)):
        if last and marked is not None:
            marked(None if fill is None else scale(fill), scale)
            continue
        if paint is None:
            continue
        paint = scale(paint)
        if off:
            canvas.save()
            canvas.translate(p["shadow_x"] * H, p["shadow_y"] * H)
        T.put(canvas, tb, paint, size)
        if off:
            canvas.restore()
    if group:
        canvas.restore()


def caret_on(p: dict, t: float, typing: bool) -> bool:
    b = p.get("caret_blink") or 0
    return typing or not b > 0 or math.floor(t / (b / 2) + 1e-6) % 2 == 0


def caret_spot(lay, n: int) -> tuple[float, float]:
    gs = lay.graphemes
    if not gs or not lay.lines:
        ln = lay.lines[0] if lay.lines else None
        return lay.pad + (ln.x if ln else 0.0), lay.pad + (ln.baseline if ln else 0.0)
    if n <= 0:
        i, right = 0, False
    elif gs[n - 1] == "\n" and n < len(gs):
        i, right = n, False
    else:
        i, right = n - 1, True
    ln = lay.lines[lay.gline[i]]
    x = lay.gx1[i] if right else lay.gx0[i]
    if gs[i] == "\n" and not right:
        x = lay.pad + ln.x
    return x, lay.pad + ln.baseline


def draw_caret(canvas, p: dict, lay, n: int, matrix: skia.Matrix | None) -> None:
    shape = CARETS.get(p.get("caret"))
    if shape is None:
        return
    em = lay.style.size
    x, base = caret_spot(lay, n)
    w, h, bottom = shape[0] * em, shape[1] * em, shape[2] * em
    paint = skia.Paint(AntiAlias=False)
    c = p.get("caret_color") or solid_of(p.get("color"))
    paint.setColor4f(color4f(c))
    if p.get("caret") == "block":
        paint.setAlphaf(paint.getAlphaf() * 0.75)
    canvas.save()
    if matrix is not None:
        canvas.concat(matrix)
    canvas.drawRect(snapped(canvas, skia.Rect.MakeLTRB(x, base - bottom - h, x + w, base - bottom)), paint)
    canvas.restore()
