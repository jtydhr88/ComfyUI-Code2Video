from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache

import skia

from . import bidi
from .breaker import breaks
from .fontbook import Face, book
from .shape import GRAPHEME, shape

FIELD_SIZE = 162
PLAIN = skia.TableMaskFilter.Create(list(range(256)))
RENDER = {"edging": skia.Font.Edging.kSubpixelAntiAlias, "subpixel": True, "hinting": skia.FontHinting.kSlight}


@dataclass(frozen=True)
class Style:
    font: str
    size: float
    weight: int = 400
    italic: bool = False
    letter_spacing: float = 0.0
    line_height: float = 1.2
    max_width: float = 0.0
    align: str = "center"
    padding: float = 0.0
    variation: tuple = ()
    features: str = ""
    spans: tuple = ()


@dataclass
class Run:
    face: Face
    font: skia.Font
    glyphs: list[int]
    xs: list[float]
    graphemes: list[int]
    y: float = 0.0
    ys: list[float] = field(default_factory=list)
    level: int = 0


@dataclass
class Line:
    runs: list[Run] = field(default_factory=list)
    width: float = 0.0
    x: float = 0.0
    baseline: float = 0.0
    first: int = 0
    end: int = 0
    top: float = 0.0
    height: float = 0.0


@dataclass(eq=False)
class Layout:
    width: float
    height: float
    lines: list[Line]
    graphemes: list[str]
    content_w: float
    pad: float
    line_height: float = 0.0
    ascent: float = 0.0
    descent: float = 0.0
    style: Style | None = None
    gx0: list[float] = field(default_factory=list)
    gx1: list[float] = field(default_factory=list)
    gline: list[int] = field(default_factory=list)
    gstyle: list = field(default_factory=list)
    cache: dict = field(default_factory=dict, repr=False)

    @cached_property
    def size(self) -> float:
        return max((r.font.getSize() for ln in self.lines for r in ln.runs), default=0.0)

    def grapheme_box(self, i: int) -> tuple[float, float, float, float]:
        ln = self.lines[self.gline[i]]
        return self.gx0[i], self.pad + ln.top, self.gx1[i], self.pad + ln.top + ln.height


def skfont(face: Face, size: float, weight: int, italic: bool, cfg: dict = RENDER, variation: tuple = ()) -> skia.Font:
    f = skia.Font(face.typeface(weight, variation), size)
    f.setEdging(cfg.get("edging", skia.Font.Edging.kAntiAlias))
    f.setSubpixel(cfg.get("subpixel", True))
    f.setHinting(cfg.get("hinting", skia.FontHinting.kNone))
    f.setLinearMetrics(True)
    if weight >= 600 and not face.wght and face.weight < 600:
        f.setEmbolden(True)
    if italic and not face.tf.isItalic():
        f.setSkewX(-0.25)
    return f


def _layout_unit_ceil(v: float) -> float:
    return -(-int(round(v * 64 * 1024)) // 1024) / 64


def _floor_px(v: float) -> int:
    return int(v * 64) // 64 if v >= 0 else -((-int(v * 64) + 63) // 64)


@lru_cache(maxsize=4096)
def _font(face: Face, st: Style) -> skia.Font:
    return skfont(face, st.size, st.weight, st.italic, RENDER, st.variation)


@lru_cache(maxsize=1024)
def _ascent_descent(face: Face, st: Style) -> tuple[int, int]:
    m = _font(face, st).getMetrics()
    return round(-m.fAscent), round(m.fDescent)


def content_box(st: Style) -> tuple[int, int]:
    f = book().faces(st.font, st.weight, st.italic)[0]
    return _ascent_descent(f, st)


def _styles(base: Style, spans: tuple, n: int) -> list:
    out = [base] * n
    made = {}
    for a, b, font, size, weight, italic in spans:
        key = (font, size, weight, italic)
        if key not in made:
            made[key] = replace(base, font=font, size=size, weight=weight, italic=italic)
        out[a:b] = [made[key]] * (min(b, n) - a)
    return out


def _is_space(g: str) -> bool:
    return g in (" ", "\t", "\u3000") or (len(g) == 1 and unicodedata.category(g) == "Zs")


@lru_cache(maxsize=2000)
def layout(text: str, st: Style) -> Layout:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    graphemes = GRAPHEME.findall(text)
    n = len(graphemes)
    base = replace(st, spans=()) if st.spans else st
    styles = _styles(base, st.spans, n) if st.spans else None
    runs = shape(graphemes, base, styles)
    ls = st.letter_spacing * st.size
    gw = [0.0] * n
    face_of: list = [None] * n
    style_of: list = [base] * n
    for r in runs:
        for gi in range(r.start, r.end):
            face_of[gi] = r.face
            style_of[gi] = r.style
        for g in r.glyphs:
            gw[g.g] += g.adv
    for i, g in enumerate(graphemes):
        if g != "\n":
            gw[i] += ls
    wrap = st.max_width > 0
    avail = st.max_width - 2 * st.padding if wrap else float("inf")
    br = breaks(graphemes) if wrap else set()
    lines_g: list[tuple[int, int]] = []
    start, x, last_break = 0, 0.0, None
    i = 0
    while i < n:
        g = graphemes[i]
        if g == "\n":
            lines_g.append((start, i + 1))
            start, x, last_break = i + 1, 0.0, None
            i += 1
            continue
        if i in br:
            last_break = i
        if wrap and not _is_space(g) and x + gw[i] > avail + 1e-6 and i > start:
            cut = last_break if last_break is not None and last_break > start else (i if i in br else None)
            if cut is not None:
                lines_g.append((start, cut))
                start, last_break = cut, None
                x = sum(gw[start:i])
                continue
        x += gw[i]
        i += 1
    if start < n or not lines_g:
        lines_g.append((start, n))

    faces = book().faces(st.font, st.weight, st.italic)
    primary = faces[0]
    asc, desc = _ascent_descent(primary, base)
    lh = int(st.line_height * st.size * 64) / 64

    def box(face, s=base):
        h = lh if s is base else int(st.line_height * s.size * 64) / 64
        a, d = _ascent_descent(face, s)
        top = -(_floor_px((h - (a + d)) / 2) + a)
        return top, top + h

    rtl = any(r.level for r in runs)
    gx0, gx1, gline = [0.0] * n, [0.0] * n, [0] * n
    lines: list[Line] = []
    y = 0.0
    for ln_i, (a, b) in enumerate(lines_g):
        end = b
        while end > a and (graphemes[end - 1] == "\n" or (wrap and _is_space(graphemes[end - 1]))):
            end -= 1
        boxes = {box(primary)}
        for gi in range(a, end):
            s = style_of[gi]
            if s is not base:
                boxes.add(box(book().faces(s.font, s.weight, s.italic)[0], s))
            if face_of[gi] is not None and face_of[gi] is not primary and not _is_space(graphemes[gi]):
                boxes.add(box(face_of[gi], s))
        top = min(b[0] for b in boxes)
        height = max(b[1] for b in boxes) - top
        line = Line(width=sum(gw[a:end]), baseline=y - top, first=a, end=b, top=y, height=height)
        y += height
        pieces = []
        lv = None
        if rtl:
            lv = bidi.line_levels(graphemes[a:b], _levels_of(runs, a, b))
        for r in runs:
            s, e = max(r.start, a), min(r.end, b)
            if s >= e:
                continue
            if lv is None:
                pieces.append((r, s, e, r.level))
                continue
            k = s
            while k < e:
                m = k
                while m < e and lv[m - a] == lv[k - a]:
                    m += 1
                pieces.append((r, k, m, lv[k - a]))
                k = m
        order = bidi.visual_order([p[3] for p in pieces]) if lv is not None else range(len(pieces))
        cursor = 0.0
        for pi in order:
            r, s, e, level = pieces[pi]
            seq = range(e - 1, s - 1, -1) if r.level % 2 else range(s, e)
            for gi in seq:
                gx0[gi] = cursor
                cursor += gw[gi]
                gx1[gi] = cursor
                gline[gi] = ln_i
            intra: dict[int, float] = {}
            run = Run(r.face, _font(r.face, r.style), [], [], [], 0.0, [], level)
            for g in r.glyphs:
                if not s <= g.g < e or graphemes[g.g] == "\n":
                    continue
                off = intra.get(g.g, 0.0)
                run.glyphs.append(g.gid)
                run.xs.append(gx0[g.g] + off + g.dx)
                run.ys.append(g.dy)
                run.graphemes.append(g.g)
                intra[g.g] = off + g.adv
            if run.glyphs:
                line.runs.append(run)
        lines.append(line)
    content_w = st.max_width - 2 * st.padding if wrap else max((ln.width for ln in lines), default=0.0)
    if not wrap:
        content_w = _layout_unit_ceil(content_w)
    for ln_i, ln in enumerate(lines):
        if st.align == "center":
            ln.x = (content_w - ln.width) / 2
        elif st.align == "right":
            ln.x = content_w - ln.width
        for gi in range(ln.first, ln.end):
            gx0[gi] += st.padding + ln.x
            gx1[gi] += st.padding + ln.x
    return Layout(content_w + 2 * st.padding, y + 2 * st.padding, lines, graphemes, content_w, st.padding, lh, asc,
                  desc, base, gx0, gx1, gline, styles or [])


def _levels_of(runs, a: int, b: int) -> list[int]:
    out = [0] * (b - a)
    for r in runs:
        for gi in range(max(r.start, a), min(r.end, b)):
            out[gi - a] = r.level
    return out


def blob(lay: Layout, key, pick=None) -> skia.TextBlob | None:
    c = lay.cache.get(("blob", key), False)
    if c is not False:
        return c
    b = skia.TextBlobBuilder()
    any_ = False
    for ln in lay.lines:
        ox, oy = lay.pad + ln.x, lay.pad + ln.baseline
        for r in ln.runs:
            idx = range(len(r.glyphs)) if pick is None else [k for k, g in enumerate(r.graphemes) if pick(g)]
            if not idx:
                continue
            b.allocRunPos(r.font, [r.glyphs[k] for k in idx], [skia.Point(ox + r.xs[k], oy + r.ys[k]) for k in idx])
            any_ = True
    out = b.make() if any_ else None
    lay.cache[("blob", key)] = out
    return out


def put(canvas: skia.Canvas, tb: skia.TextBlob, paint: skia.Paint, size: float, x: float = 0, y: float = 0) -> None:
    m, surface = canvas.getTotalMatrix(), canvas.getSurface()
    shown = size * max(math.hypot(m.getScaleX(), m.getSkewY()), math.hypot(m.getSkewX(), m.getScaleY()))
    if (m.hasPerspective() or shown >= FIELD_SIZE) and paint.getMaskFilter() is None and \
            (surface is None or surface.recordingContext()):
        paint = skia.Paint(paint)
        paint.setMaskFilter(PLAIN)
    canvas.drawTextBlob(tb, x, y, paint)


def draw(canvas: skia.Canvas, lay: Layout, paint: skia.Paint, reveal_n: int | None = None, per_glyph=None) -> None:
    if per_glyph is not None:
        for ln in lay.lines:
            ox, oy = lay.pad + ln.x, lay.pad + ln.baseline
            for r in ln.runs:
                idx = [k for k, g in enumerate(r.graphemes) if reveal_n is None or g < reveal_n]
                if idx:
                    per_glyph(canvas, r, idx, ox, oy, paint)
        return
    if reveal_n is not None and reveal_n >= len(lay.graphemes):
        reveal_n = None
    tb = blob(lay, ("reveal", reveal_n), None if reveal_n is None else (lambda g: g < reveal_n))
    if tb is not None:
        put(canvas, tb, paint, lay.size)
