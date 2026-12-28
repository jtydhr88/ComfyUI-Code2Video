from __future__ import annotations

import math
from functools import lru_cache

import skia
from babel import Locale, UnknownLocaleError

from .. import text as T
from ..paint import color4f
from ..values import js_round


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


_MIN_GROUP2 = {"be", "bg", "es", "et", "hu", "hy", "it", "ka", "lv", "pl", "sl", "sq"}


_DIGITS = {"arab": "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669",
           "arabext": "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9",
           "beng": "\u09e6\u09e7\u09e8\u09e9\u09ea\u09eb\u09ec\u09ed\u09ee\u09ef",
           "deva": "\u0966\u0967\u0968\u0969\u096a\u096b\u096c\u096d\u096e\u096f",
           "mymr": "\u1040\u1041\u1042\u1043\u1044\u1045\u1046\u1047\u1048\u1049"}


@lru_cache(maxsize=64)
def _locale(tag: str):
    try:
        loc = Locale.parse(tag.replace("_", "-"), sep="-")
    except (UnknownLocaleError, ValueError):
        return None
    ns = loc._data.get("default_numbering_system") or "latn"
    sym = loc.number_symbols.get(ns) or loc.number_symbols.get("latn") or {}
    pat = loc.decimal_formats.get(None)
    g1, g2 = (pat.grouping if pat is not None else (3, 3))
    digits = _DIGITS.get(ns)
    lang, region = loc.language, loc.territory
    min2 = (lang in _MIN_GROUP2 and not (lang == "es" and region not in (None, "ES"))) or \
        (lang == "pt" and region == "PT")
    return {"group": sym.get("group", ","), "decimal": sym.get("decimal", "."), "minus": sym.get("minusSign", "-"),
            "g1": g1 if g1 and g1 < 100 else 3, "g2": g2 if g2 and g2 < 100 else 3, "min2": min2, "digits": digits}


def _group(i: str, sep: str, g1: int, g2: int) -> str:
    if not sep or len(i) <= g1:
        return i
    head, tail = i[:-g1], i[-g1:]
    parts = []
    while len(head) > g2:
        parts.insert(0, head[-g2:])
        head = head[:-g2]
    if head:
        parts.insert(0, head)
    return sep.join(parts + [tail])


def _fixed(v: float, d: int, shortest: bool) -> str:
    from decimal import ROUND_HALF_UP, Decimal
    return str(Decimal(repr(v) if shortest else v).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def format_number(v, p: dict) -> str:
    if not num(v):
        return ""
    d = max(0, min(10, int(p.get("decimals") or 0)))
    loc = _locale(p["locale"]) if p.get("locale") else None
    fixed = _fixed(abs(v), d, loc is not None)
    i, _, f = fixed.partition(".")
    neg = v < 0 and float(fixed) != 0
    if loc is not None:
        sep = loc["group"] if not (loc["min2"] and len(i) <= 4) else ""
        s = _group(i, sep, loc["g1"], loc["g2"]) + (loc["decimal"] + f if f else "")
        if loc["digits"]:
            s = s.translate(str.maketrans("0123456789", loc["digits"]))
        s = (loc["minus"] if neg else "") + s
    else:
        sep = p.get("separator") or ""
        s = ("-" if neg else "") + _group(i, sep, 3, 3) + ((p.get("decimal_mark") if p.get("decimal_mark") is not None
                                                             else ".") + f if f else "")
    return (p.get("prefix") or "") + s + (p.get("suffix") or "")


def marks(p: dict) -> tuple[str, str]:
    if not p.get("locale"):
        return p.get("separator") or "", p["decimal_mark"] if p.get("decimal_mark") is not None else "."
    loc = _locale(p["locale"])
    return (loc["group"], loc["decimal"]) if loc else (",", ".")


def snap(canvas: skia.Canvas, st) -> None:
    m = canvas.getTotalMatrix()
    if not m.isTranslate():
        return
    tx, ty = m.getTranslateX(), m.getTranslateY()
    ax, ay = st.tr["anchor"]
    x = js_round(round((tx + ax * st.w - ax * js_round(st.w)) * 64) / 64)
    y = js_round(round((ty + ay * st.h - ay * js_round(st.h)) * 64) / 64)
    canvas.translate(x - tx, y - ty)


def flat(canvas: skia.Canvas, st, session, fn) -> None:
    m = canvas.getTotalMatrix()
    if not m.hasPerspective():
        fn(canvas)
        return
    w, h, mg = max(st.w, 1.0), max(st.h, 1.0), float(st.data.get("overflow", 0))
    q = m.mapRect(skia.Rect.MakeWH(w, h))
    k = min(4.0, max(1.0, q.width() / w, q.height() / h))
    surf = session.raster.surface(max(1, math.ceil((w + 2 * mg) * k)), max(1, math.ceil((h + 2 * mg) * k)))
    c = surf.getCanvas()
    c.clear(skia.ColorTRANSPARENT)
    c.scale(k, k)
    c.translate(mg, mg)
    fn(c)
    canvas.drawImageRect(surf.makeImageSnapshot(), skia.Rect.MakeLTRB(-mg, -mg, w + mg, h + mg),
                         skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear))


def style(font: str, size: float, weight=400, tnum: bool = False, letter_spacing: float = 0.0,
          line_height: float = 1.2, align: str = "left") -> T.Style:
    return T.Style(font or '"Inter", sans-serif', float(size), int(weight), False, float(letter_spacing), float(line_height),
                   0.0, align, 0.0, features="tnum" if tnum else "")


@lru_cache(maxsize=256)
def normal_line_height(font: str, size: float, weight=400) -> float:
    if size <= 0:
        return 1.2
    face = T.book().faces(font or '"Inter", sans-serif', int(weight), False)[0]
    m = T.skfont(face, size, int(weight), False).getMetrics()
    return (round(-m.fAscent) + round(m.fDescent) + round(m.fLeading)) / size


def layout(txt: str, st: T.Style) -> T.Layout:
    return T.layout(str(txt), st)


def measure(txt: str, st: T.Style) -> float:
    if not txt:
        return 0.0
    lay = layout(txt, st)
    return max((ln.width for ln in lay.lines), default=0.0)


def paint_of(color, alpha: float = 1.0) -> skia.Paint:
    p = skia.Paint(AntiAlias=True)
    c = color4f(color)
    p.setColor4f(skia.Color4f(c.fR, c.fG, c.fB, c.fA * clamp01(alpha)))
    return p


def draw_text(canvas: skia.Canvas, lay: T.Layout, paint: skia.Paint) -> None:
    if not canvas.getTotalMatrix().hasPerspective():
        T.draw(canvas, lay, paint)
        return
    draw_glyphs(canvas, lay, lambda g: paint)


def svg_text(canvas: skia.Canvas, txt: str, x: float, y: float, st: T.Style, paint: skia.Paint,
             anchor: str = "start") -> None:
    if txt is None or txt == "" or paint.getAlphaf() <= 0:
        return
    lay = layout(txt, st)
    if not lay.lines:
        return
    ln = lay.lines[0]
    w = ln.width
    dx = x - (w / 2 if anchor == "middle" else w if anchor == "end" else 0.0) - ln.x - lay.pad
    canvas.save()
    canvas.translate(dx, y - ln.baseline - lay.pad)
    draw_text(canvas, lay, paint)
    canvas.restore()


def draw_block(canvas: skia.Canvas, lay: T.Layout, x: float, y: float, paint: skia.Paint) -> None:
    canvas.save()
    canvas.translate(x, y)
    draw_text(canvas, lay, paint)
    canvas.restore()


def word_index(graphemes: list[str]) -> list[int]:
    out, w, inword = [], -1, False
    for g in graphemes:
        if g.isspace():
            inword = False
            out.append(-1)
            continue
        if not inword:
            w += 1
            inword = True
        out.append(w)
    return out


def draw_glyphs(canvas: skia.Canvas, lay: T.Layout, paint_for) -> None:
    persp = canvas.getTotalMatrix().hasPerspective()
    for ln in lay.lines:
        ox, oy = lay.pad + ln.x, lay.pad + ln.baseline
        for r in ln.runs:
            ys = getattr(r, "ys", None) or [0.0] * len(r.glyphs)
            groups: dict[int, list[int]] = {}
            paints = {}
            for k, g in enumerate(r.graphemes):
                pt = paint_for(g)
                if pt is None:
                    continue
                key = id(pt)
                paints[key] = pt
                groups.setdefault(key, []).append(k)
            for key, idx in groups.items():
                if persp:
                    path = skia.Path()
                    for k in idx:
                        gp = r.font.getPath(r.glyphs[k])
                        if gp is not None:
                            path.addPath(gp, ox + r.xs[k], oy + ys[k])
                    canvas.drawPath(path, paints[key])
                    continue
                b = skia.TextBlobBuilder()
                b.allocRunPos(r.font, [r.glyphs[k] for k in idx], [skia.Point(ox + r.xs[k], oy + ys[k]) for k in idx])
                blob = b.make()
                if blob is not None:
                    T.put(canvas, blob, paints[key], r.font.getSize())


def round_top(x, y, w, h, r) -> skia.Path:
    p = skia.Path()
    if h <= 0 or w <= 0:
        return p
    r = min(r, w / 2, h)
    p.moveTo(x, y + h)
    p.lineTo(x, y + r)
    p.quadTo(x, y, x + r, y)
    p.lineTo(x + w - r, y)
    p.quadTo(x + w, y, x + w, y + r)
    p.lineTo(x + w, y + h)
    p.close()
    return p


def round_right(x, y, w, h, r) -> skia.Path:
    p = skia.Path()
    if h <= 0 or w <= 0:
        return p
    r = min(r, h / 2, w)
    p.moveTo(x, y)
    p.lineTo(x + w - r, y)
    p.quadTo(x + w, y, x + w, y + r)
    p.lineTo(x + w, y + h - r)
    p.quadTo(x + w, y + h, x + w - r, y + h)
    p.lineTo(x, y + h)
    p.close()
    return p


def _arc_to(p: skia.Path, cx, cy, r, a0, a1) -> None:
    p.arcTo(skia.Rect.MakeLTRB(cx - r, cy - r, cx + r, cy + r), math.degrees(a0), math.degrees(a1 - a0), False)


def sector(cx, cy, r0, r1, a0, a1) -> skia.Path:
    p = skia.Path()
    if a1 - a0 <= 1e-6:
        return p
    if a1 - a0 >= math.pi * 2 - 1e-6:
        a1 = a0 + math.pi * 2 - 1e-4
    if r0 <= 0:
        p.moveTo(cx, cy)
        p.lineTo(cx + r1 * math.cos(a0), cy + r1 * math.sin(a0))
        _arc_to(p, cx, cy, r1, a0, a1)
        p.close()
        return p
    p.moveTo(cx + r1 * math.cos(a0), cy + r1 * math.sin(a0))
    _arc_to(p, cx, cy, r1, a0, a1)
    p.lineTo(cx + r0 * math.cos(a1), cy + r0 * math.sin(a1))
    p.arcTo(skia.Rect.MakeLTRB(cx - r0, cy - r0, cx + r0, cy + r0), math.degrees(a1), -math.degrees(a1 - a0), False)
    p.close()
    return p


def polyline(pts, close: bool = False) -> skia.Path:
    p = skia.Path()
    for i, (x, y) in enumerate(pts):
        if i:
            p.lineTo(x, y)
        else:
            p.moveTo(x, y)
    if close and pts:
        p.close()
    return p


def stroke_paint(color, width: float, alpha: float = 1.0, cap: str = "butt", join: str = "miter") -> skia.Paint:
    p = paint_of(color, alpha)
    p.setStyle(skia.Paint.kStroke_Style)
    p.setStrokeWidth(width)
    p.setStrokeCap({"round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}.get(cap, skia.Paint.kButt_Cap))
    p.setStrokeJoin({"round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}.get(join,
                                                                                          skia.Paint.kMiter_Join))
    p.setStrokeMiter(4)
    return p
