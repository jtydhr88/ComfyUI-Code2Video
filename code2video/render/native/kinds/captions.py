from __future__ import annotations

import re
from dataclasses import dataclass, field

import skia

from .. import text as T
from ..paint import color4f, fill_paint
from ..registry import LayerKind, native_layer
from ..values import easing_fn

CJK = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af\uff00-\uffef\u3000-\u303f]")
NOT_WORD = re.compile(r"[\W_]+")
LONE = re.compile(r"[\u3400-\u9fff]?[\W_]*$")
POP_EASE = easing_fn("easeOutBack")
MARK_EASE = easing_fn("easeOutCubic")
MARK_TIME = 0.2
LEAVE, LEAVE_STEP = 0.3, 0.12


def _faded(c, a: float) -> skia.Color4f:
    c4 = color4f(c)
    return c4 if a >= 1 else skia.Color4f(c4.fR, c4.fG, c4.fB, c4.fA * a)


def _u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


@dataclass
class Item:
    text: str
    width: float
    start: float
    end: float
    sep: bool
    lay: object = None
    keep: bool = False
    key: bool = False


@dataclass
class Page:
    lines: list = field(default_factory=list)
    words: list = field(default_factory=list)
    start: float = 0.0
    end: float = 0.0


def _style(p: dict, H: float, scale: float = 1.0) -> T.Style:
    return T.Style(p.get("font") or '"Inter", sans-serif', p["size"] * H * scale, int(p["weight"]), False, float(p["letter_spacing"]),
                   float(p["line_height"]), 0.0, "left", 0.0)


def key_words(texts: list[str], keys: str) -> list[bool]:
    plain = [NOT_WORD.sub("", x).lower() for x in texts]
    ends, n = [], 0
    for x in plain:
        n += len(x)
        ends.append(n)
    starts, joined = [e - len(x) for e, x in zip(ends, plain)], "".join(plain)
    out = [False] * len(texts)
    for key in (NOT_WORD.sub("", k).lower() for k in re.split("[,，、;；\n]", str(keys or ""))):
        at = joined.find(key) if key else -1
        while at >= 0:
            end = at + len(key)
            if CJK.search(key) or at in starts and end in ends:
                out = [on or bool(x) and a < end and b > at for on, x, a, b in zip(out, plain, starts, ends)]
            at = joined.find(key, at + 1)
    return out


def paginate(words: list, p: dict, W: float, H: float) -> list[Page]:
    styles = _style(p, H), _style(p, H, p["key_scale"])
    max_w = p["max_width"] * W if p["max_width"] > 0 else float("inf")

    def width(s, key=False):
        lay = T.layout(s, styles[key])
        return lay.lines[0].width if lay.lines else 0.0
    space = width(" ")
    pages: list[Page] = []
    page = line = None

    def glue(a: str, b: str) -> bool:
        return not (a and b and CJK.match(a[-1]) and CJK.match(b[0]))
    texts = [str(w.get("text", "")).upper() if p.get("uppercase") else str(w.get("text", "")) for w in words]
    keys = key_words(texts, p["key_words"])
    widths = [width(text, key) for text, key in zip(texts, keys)]

    def together(i: int) -> tuple[int, float]:
        chars, wide = _u16(texts[i]), widths[i]
        for j in range(i + 1, len(words)):
            w = words[j]
            if not w.get("keep") or w.get("new_page") or w["start"] - words[j - 1]["end"] > p["page_gap"]:
                break
            sep = glue(texts[j - 1], texts[j])
            chars, wide = chars + (1 if sep else 0) + _u16(texts[j]), wide + (space if sep else 0) + widths[j]
        return (chars, wide) if (p["max_chars"] <= 0 or chars <= p["max_chars"]) and wide <= max_w else (_u16(texts[i]), widths[i])
    for i, w in enumerate(words):
        text, wd = texts[i], widths[i]
        chars, wide = together(i)
        prev = words[i - 1] if i else None
        break_page = page is None or bool(w.get("new_page")) or (prev is not None and
                                                               w["start"] - prev["end"] > p["page_gap"])
        sep = glue(line["words"][-1].text, text) if line and line["words"] else False
        fits = bool(line and line["words"]) and \
            (p["max_chars"] <= 0 or line["chars"] + (1 if sep else 0) + chars <= p["max_chars"]) and \
            line["width"] + (space if sep else 0) + wide <= max_w
        if break_page or not fits:
            if break_page or len(page.lines) >= p["max_lines"]:
                page = Page()
                pages.append(page)
            line = {"words": [], "chars": 0, "width": 0.0}
            page.lines.append(line)
        item = Item(text, wd, float(w["start"]), float(w["end"]),
                    glue(line["words"][-1].text, text) if line["words"] else False, T.layout(text, styles[keys[i]]), bool(w.get("keep")), keys[i])
        line["chars"] += (1 if item.sep else 0) + _u16(text)
        line["width"] += (space if item.sep else 0) + wd
        line["words"].append(item)
        page.words.append(item)
    for pg in pages:
        a, b = (*[None] * 2, *pg.lines)[-2:]
        if a and len(b["words"]) == 1 and LONE.match(b["words"][0].text):
            k = max((i for i, w in enumerate(a["words"]) if not w.keep), default=0)
            if k:
                b["words"][0].sep, a["words"][k].sep = glue(a["words"][-1].text, b["words"][0].text), False
                b["words"], a["words"] = a["words"][k:] + b["words"], a["words"][:k]
    for pg in pages:
        pg.start = pg.words[0].start
    for k, pg in enumerate(pages):
        last = max(x.end for x in pg.words)
        pg.end = min(last + p["linger"], pages[k + 1].start) if k + 1 < len(pages) else last + p["linger"]
        if pg.end <= pg.start:
            pg.end = pg.start + 1e-3
    return pages


@native_layer("captions", raw=("words",), ends=False)
class Captions(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        W, H = node.scope.W, node.scope.H
        key = repr([p.get("words"), p.get("font"), p["size"], p["weight"], p["letter_spacing"], p.get("uppercase"),
                    p["max_chars"], p["max_width"], p["max_lines"], p["page_gap"], p["linger"], p["key_words"], p["key_scale"], W, H])
        cached = node.cache.get("pages")
        if cached is None or cached[0] != key:
            words = p.get("words") if isinstance(p.get("words"), list) else []
            cached = node.cache["pages"] = (key, paginate(words, p, W, H), _style(p, H))
        t = ctx.t
        st.data["page"] = next((pg for pg in cached[1] if pg.start <= t < pg.end), None)
        st.data["style"] = cached[2]
        return W, H

    def draw(self, canvas, node, st, ctx):
        page = st.data["page"]
        if page is None:
            return
        p, W, H, sty = st.params, node.scope.W, node.scope.H, st.data["style"]
        t = ctx.t
        fs = sty.size
        lh = int(p["line_height"] * fs * 64) / 64
        space = T.layout(" ", sty).lines[0].width
        cur = -1
        for i, w in enumerate(page.words):
            if t >= w.start:
                cur = i
        rows, k = [], 0
        for line in page.lines:
            row, x = [], 0.0
            for w in line["words"]:
                grow = 0.0
                if p["highlight"] == "pop" and k == cur:
                    ease = POP_EASE(min(1.0, max(0.0, (t - w.start) / 0.12)))
                    grow = p["pop_from"] + (p["pop_scale"] - p["pop_from"]) * ease - 1
                m = max(0.0, grow * w.width / 2)
                if w.sep:
                    x += space
                row.append((w, k, x + m, grow))
                x += w.width + 2 * m
                k += 1
            rows.append((row, x, lh * max(p["key_scale"] if w.key else 1.0 for w in line["words"])))
        inner_w = max((x for _, x, _ in rows), default=0.0)
        bg = p.get("background")
        padv = p["padding"] * H if bg else 0.0
        padh = padv * 1.6
        box_w, box_h = inner_w + 2 * padh, sum(h for _, _, h in rows) + 2 * padv
        bx = (W - box_w) / 2
        pos = p.get("position", "bottom")
        by = p["margin"] * H if pos == "top" else (H - box_h) / 2 if pos == "center" else H - p["margin"] * H - box_h
        if bg:
            r = p["radius"] * H
            paint = fill_paint(bg, box_w, box_h, css=True)
            canvas.save()
            canvas.translate(bx, by)
            canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeWH(box_w, box_h), r, r), paint)
            canvas.restore()
        stroke = None
        if p["stroke_width"] > 0:
            stroke = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=p["stroke_width"] * H)
            stroke.setStrokeJoin(skia.Paint.kRound_Join)
        shadow = None
        if p.get("shadow_color"):
            shadow = skia.Paint(AntiAlias=True)
            if p["shadow_blur"] > 0:
                shadow.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, p["shadow_blur"] * H / 2))
        sy = p["shadow_blur"] * H * 0.3
        ly = by + padv
        for row, width, row_h in rows:
            align = p.get("align", "center")
            off = (inner_w - width) / 2 if align == "center" else inner_w - width if align == "right" else 0.0
            lx = bx + padh + off
            baseline = max(w.lay.lines[0].baseline for w, *_ in row)
            for w, k, x, grow in row:
                if p["highlight"] == "marker" and t < w.start:
                    continue
                ta = ba = 1.0
                if p.get("leave") == "words":
                    e = page.end - (len(page.words) - 1 - k) * LEAVE_STEP
                    s0 = min(max(e - LEAVE, w.end), e)
                    f = 1.0 if t >= e else min(1.0, max(0.0, (t - s0) / (e - s0)))
                    if p["highlight"] == "marker":
                        ta, ba = 1 - min(1.0, 2 * f), 1 - min(1.0, max(0.0, 2 * f - 1))
                    else:
                        ta = ba = 1 - f
                if stroke is not None:
                    stroke.setColor4f(_faded(p["stroke_color"], ta))
                if shadow is not None:
                    shadow.setColor4f(_faded(p["shadow_color"], ta))
                lay = w.lay
                ln = lay.lines[0]
                wh = lh * p["key_scale"] if w.key else lh
                canvas.save()
                canvas.translate(lx + x, ly + baseline - ln.baseline)
                if p["highlight"] == "marker":
                    f = MARK_EASE(min(1.0, (t - w.start) / MARK_TIME))
                    canvas.clipRect(skia.Rect.MakeLTRB(-0.05 * w.width, -0.2 * wh, f * w.width, 1.2 * wh),
                                    doAntiAlias=True)
                    cols = p.get("marker_colors") or [p["highlight_color"]]
                    bar = skia.Paint(AntiAlias=True)
                    bar.setColor4f(_faded(cols[k % len(cols)], ba))
                    canvas.drawRect(skia.Rect.MakeLTRB(0, 0.304 * wh, f * w.width, 0.924 * wh), bar)
                if grow:
                    ox, oy = w.width / 2, 0.7 * wh
                    canvas.translate(ox, oy)
                    canvas.scale(1 + grow, 1 + grow)
                    canvas.translate(-ox, -oy)
                hi = (p["highlight"] in ("color", "pop") and k == cur)
                accent = p["key_color"] if w.key else p["highlight_color"]
                fills = p["highlight"] == "karaoke"
                col = accent if hi or w.key and not fills else p["color"]
                if shadow is not None:
                    canvas.save()
                    canvas.translate(0, sy)
                    T.draw(canvas, lay, shadow)
                    canvas.restore()
                if stroke is not None:
                    T.draw(canvas, lay, stroke)
                fp = skia.Paint(AntiAlias=True)
                fp.setColor4f(_faded(col, ta))
                T.draw(canvas, lay, fp)
                if fills and t >= w.start:
                    f = min(1.0, max(0.0, (t - w.start) / (w.end - w.start))) if w.end > w.start else 1.0
                    canvas.save()
                    if f < 1:
                        canvas.clipRect(skia.Rect.MakeLTRB(-0.05 * w.width, -0.2 * wh, f * w.width, 1.2 * wh),
                                        doAntiAlias=True)
                    if stroke is not None:
                        T.draw(canvas, lay, stroke)
                    hp = skia.Paint(AntiAlias=True)
                    hp.setColor4f(_faded(accent, ta))
                    T.draw(canvas, lay, hp)
                    canvas.restore()
                canvas.restore()
            ly += row_h
