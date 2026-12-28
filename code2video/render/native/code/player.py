from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import skia

from ..paths import _svg_path
from ..text import put
from .canvas import MAX_SVG, MODES, WHOLE, Canvas, arc, color, css_filters, gradient, limited, path_from
from .engine import SECONDS, CodeError, Worked

BM = skia.BlendMode
CAPS = {"butt": skia.Paint.kButt_Cap, "round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}
JOINS = {"miter": skia.Paint.kMiter_Join, "round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}
WINDING, EVENODD = skia.PathFillType.kWinding, skia.PathFillType.kEvenOdd
APPEND, EXTEND = skia.Path.AddPathMode.kAppend_AddPathMode, skia.Path.AddPathMode.kExtend_AddPathMode
CHUNK = 1024
MAX_TEXTS = 200
OPS = {1: "target", 2: "save", 3: "restore", 4: "transform", 5: "set_transform", 6: "begin", 11: "arc", 12: "arc_to",
       13: "ellipse", 14: "rect", 15: "round_rect", 17: "fill", 18: "stroke", 19: "clip", 20: "fill_rect",
       21: "stroke_rect", 22: "clear_rect", 23: "fill_style", 24: "stroke_style", 25: "fill_gradient",
       26: "stroke_gradient", 33: "dash", 36: "shadow_color", 39: "text", 43: "filter", 44: "image", 45: "size",
       46: "sub_path", 47: "reset", 48: "fill_pattern", 49: "stroke_pattern", 52: "segments", 53: "pattern",
       54: "svg_path", 55: "add_path"}
WORDS = {28: "comp", 30: "cap", 31: "join", 40: "font", 41: "align", 42: "base", 51: "spacing"}
NUMBERS = {27: "alpha", 29: "width", 32: "miter", 34: "dash_offset", 35: "blur", 37: "sx", 38: "sy", 50: "smooth"}


def _matrix(v) -> skia.Matrix:
    return skia.Matrix.MakeAll(v[0], v[2], v[4], v[1], v[3], v[5], 0, 0, 1)


class Player:
    def __init__(self, raster, images: list, text, budget):
        self.raster, self.images, self.text, self.budget, self.show_text = raster, images, text, budget, True
        self.color, self.filters, self.gradient = (lru_cache(n)(f) for n, f in ((1024, color), (64, css_filters), (64, gradient)))
        self.svg = lru_cache(64)(_svg_path.__wrapped__)
        self.canvases: dict[int, Canvas] = {}
        self.patterns: dict[int, skia.Shader] = {}
        self.held: dict[int, int] = {}
        self.texts: list[tuple] = []
        self.bounds: skia.Rect | None = None
        self.table = {k: getattr(self, "op_" + v) for k, v in OPS.items()}
        for group, words in ((WORDS, True), (NUMBERS, False)):
            for k, name in group.items():
                self.table[k] = self._setter(name, words)

    def _setter(self, name: str, word: bool):
        def f(L, i):
            st = self.cur.st
            setattr(st, name, self.S[int(L[i])] if word else L[i])
            st.fill_paint = st.stroke_paint = None
            return i + 1
        return f

    @property
    def stage(self) -> Canvas:
        return self.canvases[0]

    def play(self, words, verbs, points, strings, freed, logs, worked: Worked) -> list[str]:
        self.S, self.V, self.P, self.vi, self.pi = strings, verbs, points, 0, 0
        self.texts, self.bounds = [], None
        self.cur = self.canvases.get(0)
        L, table, i = words.tolist(), self.table, 0
        n, count = len(L), 0
        while i < n:
            i = table[int(L[i])](L, i + 1)
            count += 1
            if self.cur.draws >= CHUNK:
                self.cur.paint()
            if count % 16 == 0:
                if worked() > SECONDS:
                    raise CodeError(f"drawing one frame took longer than {SECONDS:g} s")
        for k in freed:
            self.canvases.pop(k, None)
            self.patterns.pop(k, None)
            self.held.pop(k, None)
        for c in self.canvases.values():
            c.paint()
        return logs

    def op_target(self, L, i):
        self.cur = self.canvases[int(L[i])]
        return i + 1

    def op_size(self, L, i):
        k, w, h = int(L[i]), int(L[i + 1]), int(L[i + 2])
        c = self.canvases.get(k)
        if c is not None and (c.w, c.h) == (w, h):
            c.reset()
            return i + 3
        self.budget(w, h, c)
        self.canvases[k] = Canvas(self.raster, w, h)
        if c is self.cur:
            self.cur = self.canvases[k]
        return i + 3

    def op_save(self, L, i):
        c = self.cur
        c.stack.append(c.st)
        c.st = c.st.copy()
        c.save()
        return i

    def op_restore(self, L, i):
        c = self.cur
        c.matrix_changes()
        c.st = c.stack.pop()
        c.restore()
        return i

    def op_reset(self, L, i):
        self.cur.reset()
        return i

    def op_transform(self, L, i):
        c = self.cur
        c.matrix_changes()
        c.cv.concat(_matrix(L[i:i + 6]))
        return i + 6

    def op_set_transform(self, L, i):
        c = self.cur
        c.matrix_changes()
        c.cv.setMatrix(_matrix(L[i:i + 6]))
        return i + 6

    def op_fill_style(self, L, i):
        st, v = self.cur.st, self.color(self.S[int(L[i])])
        if v is not None:
            st.fill, st.fill_shader, st.fill_paint = v, None, None
        return i + 1

    def op_stroke_style(self, L, i):
        st, v = self.cur.st, self.color(self.S[int(L[i])])
        if v is not None:
            st.stroke, st.stroke_shader, st.stroke_paint = v, None, None
        return i + 1

    def op_shadow_color(self, L, i):
        v = self.color(self.S[int(L[i])])
        if v is not None:
            self.cur.st.shadow = v
        return i + 1

    def op_filter(self, L, i):
        self.cur.st.filter = self.filters(self.S[int(L[i])])
        return i + 1

    def op_dash(self, L, i):
        n, st = int(L[i]), self.cur.st
        st.dash, st.stroke_paint = L[i + 1:i + 1 + n] or None, None
        return i + 1 + n

    def _gradient(self, L, i):
        kind, na, ns = int(L[i]), int(L[i + 1]), int(L[i + 2])
        s = L[i + 3 + na:i + 3 + na + 2 * ns]
        stops = sorted(((s[k], self.S[int(s[k + 1])]) for k in range(0, 2 * ns, 2)), key=lambda x: x[0])
        return self.gradient(kind, tuple(L[i + 3:i + 3 + na]), tuple(stops)), i + 3 + na + 2 * ns

    def op_fill_gradient(self, L, i):
        st = self.cur.st
        st.fill_shader, i = self._gradient(L, i)
        st.fill_paint = None
        return i

    def op_stroke_gradient(self, L, i):
        st = self.cur.st
        st.stroke_shader, i = self._gradient(L, i)
        st.stroke_paint = None
        return i

    def _image(self, k: int) -> skia.Image | None:
        if k < 0:
            return self.images[-1 - k]
        c = self.canvases.get(k)
        return c.image() if c is not None and c.w and c.h else None

    def op_pattern(self, L, i):
        img, rep, tile = self._image(int(L[i + 1])), self.S[int(L[i + 2])], skia.TileMode
        if img is not None:
            self.budget(img.width(), img.height(), None)
            self.held[int(L[i])] = img.width() * img.height()
            self.patterns[int(L[i])] = img.makeShader(tile.kRepeat if rep in ("repeat", "repeat-x") else tile.kDecal,
                                                      tile.kRepeat if rep in ("repeat", "repeat-y") else tile.kDecal,
                                                      skia.SamplingOptions(skia.FilterMode.kLinear))
        return i + 3

    def op_fill_pattern(self, L, i):
        st = self.cur.st
        st.fill_shader = self.patterns[int(L[i])].makeWithLocalMatrix(_matrix(L[i + 1:i + 7]))
        st.fill_paint = None
        return i + 7

    def op_stroke_pattern(self, L, i):
        st = self.cur.st
        st.stroke_shader = self.patterns[int(L[i])].makeWithLocalMatrix(_matrix(L[i + 1:i + 7]))
        st.stroke_paint = None
        return i + 7

    def op_begin(self, L, i):
        self.cur.path, self.cur.moved = skia.Path(), None
        return i

    def op_segments(self, L, i):
        nv, np_ = int(L[i]), int(L[i + 1])
        V, P = self.V[self.vi:self.vi + nv], self.P[self.pi:self.pi + 2 * np_]
        self.vi += nv
        self.pi += 2 * np_
        p = self.cur.local_path()
        if nv > 12 and V[0] == 0:
            q = path_from(V, P)
            if p.isEmpty():
                self.cur.path = q
            else:
                p.addPath(q)
            return i + 2
        k, P = 0, P.tolist()
        for v in V.tolist():
            if v == 1:
                p.lineTo(P[k], P[k + 1])
                k += 2
            elif v == 0:
                p.moveTo(P[k], P[k + 1])
                k += 2
            elif v == 2:
                p.quadTo(*P[k:k + 4])
                k += 4
            elif v == 4:
                p.cubicTo(*P[k:k + 6])
                k += 6
            else:
                p.close()
        return i + 2

    def op_arc(self, L, i):
        x, y, r, a0, a1, ccw = L[i:i + 6]
        arc(self.cur.local_path(), skia.Rect(x - r, y - r, x + r, y + r), a0, a1, ccw)
        return i + 6

    def op_arc_to(self, L, i):
        self.cur.local_path().arcTo(*L[i:i + 5])
        return i + 5

    def op_ellipse(self, L, i):
        x, y, rx, ry, rot, a0, a1, ccw = L[i:i + 8]
        p = self.cur.local_path()
        if rot == 0:
            arc(p, skia.Rect(x - rx, y - ry, x + rx, y + ry), a0, a1, ccw)
        else:
            q = skia.Path()
            arc(q, skia.Rect(-rx, -ry, rx, ry), a0, a1, ccw)
            q.transform(skia.Matrix.Concat(skia.Matrix.Translate(x, y), skia.Matrix.RotateDeg(math.degrees(rot))))
            p.addPath(q, APPEND if p.isEmpty() else EXTEND)
        return i + 8

    def op_rect(self, L, i):
        x, y, w, h = L[i:i + 4]
        p = self.cur.local_path()
        p.moveTo(x, y)
        p.lineTo(x + w, y)
        p.lineTo(x + w, y + h)
        p.lineTo(x, y + h)
        p.close()
        return i + 4

    def op_round_rect(self, L, i):
        x, y, w, h = L[i:i + 4]
        r = skia.RRect()
        r.setRectRadii(skia.Rect(x, y, x + w, y + h).makeSorted(), [skia.Point(v, v) for v in L[i + 4:i + 8]])
        self.cur.local_path().addRRect(r)
        return i + 8

    def op_svg_path(self, L, i):
        self.cur.local_path().addPath(self.svg(limited(self.S[int(L[i])], MAX_SVG, "Path2D string")))
        return i + 1

    def op_sub_path(self, L, i):
        c = self.cur
        if L[i]:
            c.outer.append((c.path, c.moved))
            c.path, c.moved = skia.Path(), None
        else:
            c.path, c.moved = c.outer.pop()
        return i + 1

    def op_add_path(self, L, i):
        c = self.cur
        inner = c.local_path()
        c.path, c.moved = c.outer.pop()
        c.local_path().addPath(inner, _matrix(L[i:i + 6]))
        return i + 6

    def _fill_paint(self, st):
        p = st.fill_paint
        if p is None:
            p = st.fill_paint = skia.Paint(AntiAlias=True)
            self._source(p, st, st.fill_shader, st.fill)
        return p

    def _stroke_paint(self, st):
        p = st.stroke_paint
        if p is None:
            p = st.stroke_paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=st.width,
                                             StrokeCap=CAPS.get(st.cap, CAPS["butt"]),
                                             StrokeJoin=JOINS.get(st.join, JOINS["miter"]), StrokeMiter=st.miter)
            if st.dash and sum(st.dash) > 0:
                p.setPathEffect(skia.DashPathEffect.Make(st.dash, st.dash_offset))
            self._source(p, st, st.stroke_shader, st.stroke)
        return p

    @staticmethod
    def _source(p, st, shader, c):
        if shader is not None:
            p.setShader(shader)
            p.setAlphaf(st.alpha)
        else:
            p.setColor4f(skia.Color4f(c[0], c[1], c[2], c[3] * st.alpha))
        if st.comp not in WHOLE:
            p.setBlendMode(MODES.get(st.comp, BM.kSrcOver))

    def _paint(self, draw, paint, bounds, picture=False):
        c = self.cur
        st, cv = c.st, c.cv
        c.draws += 1
        m = cv.getTotalMatrix()
        if c is self.canvases[0]:
            b = m.mapRect(bounds)
            if self.bounds is None:
                self.bounds = b
            else:
                self.bounds.join(b)
        whole, shadow = st.comp in WHOLE, st.casts_shadow()
        if not (whole or shadow or st.filter):
            return draw(cv, paint)
        n = cv.getSaveCount()
        if whole or st.filter:
            layer = skia.Paint()
            if whole:
                layer.setBlendMode(MODES[st.comp])
            if st.filter:
                layer.setImageFilter(st.filter)
            cv.save()
            cv.resetMatrix()
            cv.saveLayer(None, layer)
            cv.setMatrix(m)
        if shadow and picture:
            s = st.blur / 2
            only = skia.ImageFilters.DropShadowOnly(st.sx, st.sy, s, s, skia.Color4f(*st.shadow).toColor())
            cv.save()
            cv.resetMatrix()
            cv.saveLayer(None, skia.Paint(ImageFilter=only))
            cv.setMatrix(m)
            draw(cv, paint)
            cv.restore()
            cv.restore()
        elif shadow:
            sp = skia.Paint(paint)
            if paint.getShader() is None:
                sp.setColor4f(skia.Color4f(*st.shadow[:3], st.shadow[3] * paint.getAlphaf()))
            else:
                sp.setColorFilter(skia.ColorFilters.Blend(skia.Color4f(*st.shadow).toColor(), BM.kSrcIn))
            if st.blur:
                sp.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, st.blur / 2, False))
            cv.save()
            cv.setMatrix(skia.Matrix.Concat(skia.Matrix.Translate(st.sx, st.sy), m))
            draw(cv, sp)
            cv.restore()
        draw(cv, paint)
        cv.restoreToCount(n)

    def _draw_path(self, L, i, paint, outset):
        p = self.cur.local_path()
        if not p.isEmpty():
            p.setFillType(EVENODD if L[i] else WINDING)
            self._paint(lambda cv, q: cv.drawPath(p, q), paint, p.getBounds().makeOutset(outset, outset))
        return i + 1

    def op_fill(self, L, i):
        return self._draw_path(L, i, self._fill_paint(self.cur.st), 0)

    def op_stroke(self, L, i):
        st = self.cur.st
        return self._draw_path(L, i, self._stroke_paint(st), st.width / 2)

    def op_clip(self, L, i):
        p = self.cur.local_path()
        p.setFillType(EVENODD if L[i] else WINDING)
        self.cur.clip(p)
        return i + 1

    def op_fill_rect(self, L, i):
        x, y, w, h = L[i:i + 4]
        r = skia.Rect(x, y, x + w, y + h).makeSorted()
        self._paint(lambda cv, q: cv.drawRect(r, q), self._fill_paint(self.cur.st), r)
        return i + 4

    def op_stroke_rect(self, L, i):
        x, y, w, h = L[i:i + 4]
        r, k = skia.Rect(x, y, x + w, y + h).makeSorted(), self.cur.st.width / 2
        self._paint(lambda cv, q: cv.drawRect(r, q), self._stroke_paint(self.cur.st), r.makeOutset(k, k))
        return i + 4

    def op_clear_rect(self, L, i):
        x, y, w, h = L[i:i + 4]
        self.cur.draws += 1
        self.cur.cv.drawRect(skia.Rect(x, y, x + w, y + h).makeSorted(), skia.Paint(BlendMode=BM.kClear))
        return i + 4

    def op_text(self, L, i):
        stroke, s, x, y, limit = L[i], self.S[int(L[i + 1])], L[i + 2], L[i + 3], L[i + 4]
        st = self.cur.st
        font = self.text.font(st.font, st.spacing)
        w, asc, desc, blob, base, box, em = self.text.shaped(s, font)
        if blob is None or not self.show_text:
            return i + 5
        k = limit / w if 0 < limit < w else 1
        x -= {"center": w / 2, "right": w, "end": w}.get(st.align, 0) * k
        y += {"top": em, "hanging": asc * 0.8, "middle": em - font.size / 2, "bottom": em - font.size,
              "ideographic": -desc}.get(st.base, 0)

        def draw(cv, q):
            if k != 1:
                cv.save()
                cv.translate(x, 0)
                cv.scale(k, 1)
                put(cv, blob, q, font.size, 0, y - base)
                cv.restore()
            else:
                put(cv, blob, q, font.size, x, y - base)
        paint = self._stroke_paint(st) if stroke else self._fill_paint(st)
        r = skia.Rect(box.left() * k + x, box.top() + y, box.right() * k + x, box.bottom() + y)
        if self.cur is self.canvases[0] and len(self.texts) < MAX_TEXTS:
            m = self.cur.cv.getTotalMatrix()
            b = m.mapRect(r)
            self.texts.append((s[:MAX_TEXTS], (b.left(), b.top(), b.right(), b.bottom()), paint.getAlphaf(),
                               font.size * math.hypot(m.getScaleY(), m.getSkewX())))
        self._paint(draw, paint, r)
        return i + 5

    def op_image(self, L, i):
        img = self._image(int(L[i]))
        sx, sy, sw, sh, dx, dy, dw, dh = L[i + 1:i + 9]
        if img is not None and sw and sh:
            st = self.cur.st
            p = skia.Paint(AntiAlias=True, Alphaf=st.alpha)
            if st.comp not in WHOLE:
                p.setBlendMode(MODES.get(st.comp, BM.kSrcOver))
            sampling = skia.SamplingOptions(skia.FilterMode.kLinear if st.smooth else skia.FilterMode.kNearest)
            src = skia.Rect(sx, sy, sx + sw, sy + sh).makeSorted()
            dst = skia.Rect(dx, dy, dx + dw, dy + dh).makeSorted()
            self._paint(lambda cv, q: cv.drawImageRect(img, src, dst, sampling, q), p, dst, picture=True)
        return i + 9
