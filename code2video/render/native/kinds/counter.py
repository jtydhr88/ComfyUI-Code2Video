from __future__ import annotations

import math

import skia

from ..paint import color4f, fill_paint
from ..registry import LayerKind, native_layer
from ..values import easing_fn, kind_defaults
from .datadraw import clamp01, draw_text, flat, format_number, layout, marks, measure, num, snap, style


def digit_pos(V: float, k: int, w: float) -> float:
    unit = 10 ** k
    below = V - math.floor(V / unit) * unit
    frac = V - math.floor(V) if k == 0 else max(0.0, below - (unit - 1))
    return math.floor(V / unit) % 10 + clamp01((frac - (1 - w)) / w)


def value_of(p: dict, ctx) -> float:
    v = p.get("value")
    if num(v):
        return float(v)
    dur = p["count_duration"] if p["count_duration"] > 0 else max(ctx.duration - p["delay"], 1e-6)
    k = easing_fn(p["easing"])(clamp01((ctx.t - p["delay"]) / dur))
    return p["from"] + (p["to"] - p["from"]) * k


def plain_text(v: float, p: dict) -> str:
    if p.get("rounding") == "reached":
        k = 10 ** int(p.get("decimals") or 0)
        v = (math.floor(v * k + 1e-9) if p["to"] >= p["from"] else math.ceil(v * k - 1e-9)) / k
    text = format_number(v, p)
    if p.get("digits", 0) > 0:
        pad = format_number(abs(v), {**p, "prefix": "", "suffix": ""})
        i = 0
        while i < len(pad) and pad[i].isdigit():
            i += 1
        if 0 < i < p["digits"]:
            k = text.index(pad[:i], len(p.get("prefix") or ""))
            text = text[:k] + pad[:i].rjust(p["digits"], "0") + text[k + i:]
    return text


def _paints(p: dict, H: float):
    fill = skia.Paint(AntiAlias=True)
    fill.setColor4f(color4f(p["color"]))
    shadow = None
    if p.get("shadow_color"):
        shadow = skia.Paint(AntiAlias=True)
        shadow.setColor4f(color4f(p["shadow_color"]))
        if p["shadow_blur"] > 0:
            shadow.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, p["shadow_blur"] * H / 2))
    return fill, shadow


def _text(canvas, lay, x, y, fill, shadow):
    canvas.save()
    canvas.translate(x, y)
    if shadow is not None:
        draw_text(canvas, lay, shadow)
    draw_text(canvas, lay, fill)
    canvas.restore()


@native_layer("counter")
class Counter(LayerKind):
    def reads_end(self, layer):
        length = {**kind_defaults("layer", "counter"), **(layer.get("params") or {})}["count_duration"]
        return not (num(length) and length > 0) or any(
            (e.get("params") or {}).get("property") == "params.count_duration" for e in layer.get("chain") or [])

    def layout(self, node, st, ctx):
        p, H = st.params, node.scope.H
        v = value_of(p, ctx)
        fs = p["size"] * H
        tnum = bool(p.get("tabular", True))
        if p["style"] not in ("roll", "flap"):
            lay = layout(plain_text(v, p), style(p["font"], fs, p["weight"], tnum, p["letter_spacing"], 1.1))
            st.data["plain"] = lay
            st.data["overflow"] = fs * 0.5 + (p["shadow_blur"] * H * 3 if p.get("shadow_color") else 0)
            return lay.width, lay.height
        st.data["cells"] = self._board(p, ctx.t, fs, tnum) if p.get("text") else self._cells(p, v, fs, tnum)
        st.data["overflow"] = fs * 0.5 + (p["shadow_blur"] * H * 3 if p.get("shadow_color") else 0)
        return st.data["cells"]["w"], st.data["cells"]["h"]

    def _board(self, p: dict, t: float, fs: float, tnum: bool) -> dict:
        chars, text = p["characters"] or " ", p["text"]
        n = len(chars)
        src = (p.get("from_text") or "").ljust(len(text), chars[0])
        flap = p["style"] == "flap"
        ch = fs * 1.15
        fix_st = style(p["font"], fs, p["weight"], tnum, p["letter_spacing"], 1.1)
        glyph_st = style(p["font"], fs, p["weight"], tnum, p["letter_spacing"], 1.15)
        cw = max(measure(c, style(p["font"], fs, p["weight"])) for c in set(chars + text)) + (fs * 0.16 if flap else 0)
        items, x = [], 0.0
        for i, (a, b) in enumerate(zip(src, text)):
            i0 = chars.find(a) % n if a in chars else 0
            dist = (chars.find(b) - i0) % n if b in chars else 0
            steps = min(dist, max(0.0, (t - p["delay"] - i * p["stagger"]) / p["step_time"]))
            k = math.floor(steps)
            pos = i0 + k + (clamp01((steps - k - (1 - p["roll_time"])) / p["roll_time"]) if k < dist else 0.0)
            items.append(("cell", x, i, pos, False))
            x += cw + (fs * p["card_gap"] if flap else 0)
        strut = layout("0", fix_st)
        s_asc = strut.lines[0].baseline
        top, bottom = min(-s_asc, -ch), max(strut.height - s_asc, 0.0)
        return {"items": items, "w": x, "h": bottom - top, "row_y": -ch - top, "row_h": ch, "cw": cw, "ch": ch,
                "fs": fs, "glyph": glyph_st, "flap": flap, "chars": chars}

    def _cells(self, p: dict, v: float, fs: float, tnum: bool) -> dict:
        d = max(0, min(10, int(p.get("decimals") or 0)))
        top = max(abs(p["from"]), abs(p["to"]), abs(p["value"]) if num(p.get("value")) else 0)
        int_digits = max(1, len(str(math.floor(round(top * 10 ** d) / 10 ** d))), int(p.get("digits") or 0))
        n = int_digits + d
        V = round(abs(v) * 10 ** d * 1e6) / 1e6
        sign = p["from"] < 0 or p["to"] < 0
        sep, dec = marks(p)
        flap = p["style"] == "flap"
        ch = fs * 1.15
        fix_st = style(p["font"], fs, p["weight"], tnum, p["letter_spacing"], 1.1)
        glyph_st = style(p["font"], fs, p["weight"], tnum, p["letter_spacing"], 1.15)
        cw = max(measure(c, style(p["font"], fs, p["weight"])) for c in "0123456789") + (fs * 0.16 if flap else 0)
        need = max(int(p.get("digits") or 0), 1) + d
        items, x = [], 0.0

        def fix(t, hidden=False):
            nonlocal x
            lay = layout(t, fix_st)
            items.append(("fix", x, lay, hidden))
            x += lay.width
        if p.get("prefix"):
            fix(p["prefix"])
        if sign:
            fix("-")
        for k in range(n - 1, -1, -1):
            items.append(("cell", x, k, digit_pos(V, k, p["roll_time"]), k >= need and math.floor(V / 10 ** k) == 0))
            x += cw + (fs * p["card_gap"] if flap else 0)
            if k == d and d > 0:
                fix(dec)
            elif k > d and (k - d) % 3 == 0 and sep:
                fix(sep, math.floor(V / 10 ** k) == 0 and k >= need)
        if p.get("suffix"):
            fix(p["suffix"])
        row_h = max([ch] + [it[2].height for it in items if it[0] == "fix"])
        strut = layout("0", fix_st)
        s_asc = strut.lines[0].baseline
        s_desc = strut.height - s_asc
        first = items[0]
        fb = (row_h - first[2].height) / 2 + first[2].lines[0].baseline if first[0] == "fix" else \
            (row_h - ch) / 2 + ch
        top, bottom = min(-s_asc, -fb), max(s_desc, row_h - fb)
        return {"items": items, "w": x, "h": bottom - top, "row_y": -fb - top, "row_h": row_h, "cw": cw, "ch": ch,
                "fs": fs, "glyph": glyph_st, "flap": flap}

    def draw(self, canvas, node, st, ctx):
        flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))

    def _draw(self, canvas, node, st, ctx):
        p, H = st.params, node.scope.H
        fill, shadow = _paints(p, H)
        snap(canvas, st)
        if "plain" in st.data:
            _text(canvas, st.data["plain"], 0, 0, fill, shadow)
            return
        c = st.data["cells"]
        for it in c["items"]:
            if it[0] == "fix":
                _, x, lay, hidden = it
                if not hidden:
                    _text(canvas, lay, x, c["row_y"] + (c["row_h"] - lay.height) / 2, fill, shadow)
                continue
            _, x, k, pos, lead = it
            y = c["row_y"] + (c["row_h"] - c["ch"]) / 2
            chars = c.get("chars")
            if chars:
                n = len(chars)

                def sym(g, chars=chars, n=n):
                    return chars[g % n].strip()
            else:
                n = 10

                def sym(g, lead=lead):
                    return "" if lead and g % 10 == 0 else str(g % 10)
            if c["flap"]:
                self._flap(canvas, p, c, x, y, pos, sym, lead and math.floor(pos) % 10 == 0 and pos == math.floor(pos),
                           fill, shadow, ctx.session.raster)
            else:
                self._roll(canvas, c, x, y, pos, sym, n, fill, shadow)

    def _glyph(self, canvas, c, t, x, y, fill, shadow):
        if not t:
            return
        lay = layout(t, c["glyph"])
        ln = lay.lines[0]
        _text(canvas, lay, x + (c["cw"] - ln.width) / 2 - ln.x, y, fill, shadow)

    def _roll(self, canvas, c, x, y, pos, sym, n, fill, shadow):
        cw, ch = c["cw"], c["ch"]
        canvas.save()
        canvas.clipRect(skia.Rect.MakeXYWH(x, y, cw, ch))
        lo = max(0, math.floor(pos) - 1)
        for i in range(lo, math.floor(pos) + 2):
            self._glyph(canvas, c, sym(i), x, y + (i - pos) * ch, fill, shadow)
        canvas.restore()

    def _flap(self, canvas, p, c, x, y, pos, glyph, hide, fill, shadow, raster):
        cw, ch, fs = c["cw"], c["ch"], c["fs"]
        cur = math.floor(pos)
        nxt, f = cur + 1, pos - cur
        if hide:
            return
        r = p["card_radius"] * fs
        outer = canvas
        card = fill_paint(p["card_color"], cw, ch)
        if card.getShader() is not None:
            card.setShader(card.getShader().makeWithLocalMatrix(skia.Matrix.Translate(x, y)))

        def half(top: bool, t: str, border: bool = False, cv=None):
            canvas = cv or outer
            hy = y if top else y + ch / 2
            rect = skia.Rect.MakeXYWH(x, hy, cw, ch / 2)
            rr = skia.RRect()
            rad = [skia.Point(r, r)] * 2 + [skia.Point(0, 0)] * 2 if top else [skia.Point(0, 0)] * 2 + \
                [skia.Point(r, r)] * 2
            rr.setRectRadii(rect, rad)
            canvas.drawRRect(rr, card)
            canvas.save()
            canvas.clipRRect(rr, doAntiAlias=True)
            self._glyph(canvas, c, t, x, y, fill, shadow)
            if border:
                bw = max(1.0, fs * 0.012)
                bp = skia.Paint(AntiAlias=True)
                bp.setColor4f(color4f("rgba(0,0,0,0.35)"))
                canvas.drawRect(skia.Rect.MakeXYWH(x, hy + ch / 2 - bw, cw, bw), bp)
            canvas.restore()

        def leaf(top: bool, deg: float, t: str):
            a = math.radians(deg)
            cx, cy = x + cw / 2, y + ch / 2
            m = skia.Matrix.MakeAll(1, 0, 0, 0, math.cos(a), 0, 0, -math.sin(a) / (6 * fs), 1)
            hy, mg = y if top else y + ch / 2, 2.0
            q = canvas.getTotalMatrix().mapRect(skia.Rect.MakeWH(cw, ch))
            k = min(4.0, max(1.0, q.width() / cw, q.height() / ch))
            surf = raster.surface(math.ceil((cw + 2 * mg) * k), math.ceil((ch / 2 + 2 * mg) * k))
            sc = surf.getCanvas()
            sc.clear(skia.ColorTRANSPARENT)
            sc.scale(k, k)
            sc.translate(mg - x, mg - hy)
            half(top, t, cv=sc)
            canvas.save()
            canvas.translate(cx, cy)
            canvas.concat(m)
            canvas.translate(-cx, -cy)
            dst = skia.Rect.MakeXYWH(x - mg, hy - mg, cw + 2 * mg, ch / 2 + 2 * mg)
            canvas.drawImageRect(surf.makeImageSnapshot(), dst,
                                 skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear))
            canvas.restore()
        half(True, glyph(nxt if f > 0 else cur), border=True)
        half(False, glyph(cur))
        if 0 < f < 0.5:
            leaf(True, -180 * f, glyph(cur))
        if f >= 0.5:
            leaf(False, 180 * (1 - f), glyph(nxt))
