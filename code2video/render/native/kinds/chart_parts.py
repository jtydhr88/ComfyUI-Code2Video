from __future__ import annotations

import math

import skia

from ..values import easing_fn, lerp
from .datadraw import clamp01, format_number, measure, num, paint_of, polyline, stroke_paint, style, svg_text


def nice_step(rng: float) -> float:
    raw = rng / 5
    k = 10 ** math.floor(math.log10(raw or 1))
    r = raw / k
    return k * (1 if r <= 1 else 2 if r <= 2 else 2.5 if r <= 2.5 else 5 if r <= 5 else 10)


def scale_of(vals, p) -> tuple[float, float, list[float]]:
    finite = [v for v in vals if num(v)]
    dmin = min(finite) if finite else 0.0
    dmax = max(finite) if finite else 1.0
    lo = p["min"] if num(p.get("min")) else min(0.0, dmin)
    hi = p["max"] if num(p.get("max")) else max(dmax, lo + 1e-9)
    step = nice_step(hi - lo or 1)
    if not num(p.get("min")) and lo < 0:
        lo = math.floor(lo / step) * step
    if not num(p.get("max")):
        hi = math.ceil(hi / step - 1e-9) * step or step
    ticks, v = [], lo
    while v <= hi + step * 1e-6:
        ticks.append(round(v, 10))
        v += step
    return lo, hi, ticks


def stagger(P: float, i: int, n: int, mode: str) -> float:
    if mode != "draw" or n <= 1:
        return P
    span = max(0.35, 1 / n)
    return clamp01((P - (i / (n - 1)) * (1 - span)) / span)


class Out:
    def __init__(self, p: dict, fs: float):
        self.ops: list = []
        self.p, self.fs = p, fs
        self.tips: dict = {}
        self.anchors: dict = {}
        self._st: dict = {}

    def st(self, weight=400, size=None, measure_only=False):
        key = (weight, size, measure_only)
        if key not in self._st:
            self._st[key] = style(self.p.get("font"), size or self.fs, weight, tnum=not measure_only)
        return self._st[key]

    def width(self, txt: str) -> float:
        return measure(str(txt), self.st(measure_only=True))

    def path(self, path, color, alpha=1.0, stroke=None, anchor=None):
        if anchor:
            r = path.computeTightBounds()
            self.anchors[anchor] = {"x": r.centerX(), "y": r.centerY(), "w": r.width(), "h": r.height()}
        if path.isEmpty() or alpha <= 0:
            return
        fp = paint_of(color, alpha)
        self.ops.append(lambda c: c.drawPath(path, fp))

    def stroke(self, path, color, width, alpha=1.0, cap="butt", join="miter"):
        if path.isEmpty() or alpha <= 0 or width <= 0:
            return
        sp = stroke_paint(color, width, alpha, cap, join)
        self.ops.append(lambda c: c.drawPath(path, sp))

    def line(self, x1, y1, x2, y2, color, width):
        self.stroke(polyline([(x1, y1), (x2, y2)]), color, width)

    def text(self, txt, x, y, anchor="start", alpha=1.0, weight=400, size=None, color=None):
        if txt is None or txt == "" or alpha <= 0:
            return
        st, pt = self.st(weight, size), paint_of(color or self.p["text_color"], alpha)
        self.ops.append(lambda c: svg_text(c, str(txt), x, y, st, pt, anchor))

    def group(self, alpha, build):
        mark = len(self.ops)
        build()
        inner = self.ops[mark:]
        del self.ops[mark:]
        if alpha <= 0 or not inner:
            return

        def run(c):
            if alpha < 1:
                c.saveLayerAlpha(None, round(alpha * 255))
            for op in inner:
                op(c)
            if alpha < 1:
                c.restore()
        self.ops.append(run)

    def clip(self, rect, build):
        mark = len(self.ops)
        build()
        inner = self.ops[mark:]
        del self.ops[mark:]

        def run(c):
            c.save()
            c.clipRect(rect, doAntiAlias=True)
            for op in inner:
                op(c)
            c.restore()
        self.ops.append(run)


def color(p, s, i):
    if s and s.get("color"):
        return s["color"]
    cs = p.get("colors")
    return cs[i % len(cs)] if isinstance(cs, list) and cs else "#888"


def hl_style(p, i, j, c):
    H = p["_hl"]
    if not H or H["k"] <= 0:
        return c, 1.0
    if H["i"] == i and H["j"] == j:
        return (lerp(c, p["highlight_color"], H["k"]) if p.get("highlight_color") else c), 1.0
    return c, 1 - (1 - p["dim_others"]) * H["k"]


def tip(o: Out, i, j, x, y, v, label, series, d):
    o.tips[f"tip{j}_{i}"] = {"x": x, "y": y, "v": v, "label": label, "series": series, "dir": d}


def legend_row(o: Out, items, x, y):
    fs, cx = o.fs, x
    for name, c in items:
        rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(cx, y - fs * 0.75, fs * 0.8, fs * 0.8), fs * 0.15, fs * 0.15)
        pth = skia.Path()
        pth.addRRect(rr)
        o.path(pth, c)
        o.text(name, cx + fs * 1.1, y)
        cx += fs * 1.1 + o.width(name) + fs * 1.2


def tooltip(o: Out, p):
    T = p["_tip"]
    if not T or not p.get("tooltip"):
        return
    fs = o.fs
    label = "" if T["label"] is None else str(T["label"])
    series = "" if T["series"] is None else str(T["series"])
    txt = p["tooltip"].replace("{label}", label).replace("{value}", format_number(T["v"], p)).replace(
        "{series}", series)
    pad = fs * 0.45
    tw, th, ah = o.width(txt) + 2 * pad, fs * 1.5, fs * 0.45
    k = easing_fn("easeOutBack")(p["_hl"]["k"])
    x, y = T["x"], T["y"]
    tail = skia.Path()
    if T["dir"] == "right":
        box = (x + ah, y - th / 2)
        tail.moveTo(x, y)
        tail.lineTo(x + ah + 1, y - ah * 0.8)
        tail.lineTo(x + ah + 1, y + ah * 0.8)
    else:
        box = (x - tw / 2, y - ah - th)
        tail.moveTo(x, y)
        tail.lineTo(x - ah * 0.8, y - ah - 1)
        tail.lineTo(x + ah * 0.8, y - ah - 1)
    tail.close()
    fill = p["tooltip_fill"] if isinstance(p.get("tooltip_fill"), str) and p["tooltip_fill"] else "#ffffff"
    rect = skia.Path()
    rect.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box[0], box[1], tw, th), fs * 0.3, fs * 0.3))
    bounds = skia.Rect.MakeXYWH(box[0], box[1], tw, th)
    bounds.join(tail.computeTightBounds())
    cx, cy = x + (bounds.centerX() - x) * k, y + (bounds.centerY() - y) * k
    o.anchors["tooltip"] = {"x": cx, "y": cy, "w": bounds.width() * k, "h": bounds.height() * k}
    if k <= 0:
        return
    mark = len(o.ops)
    o.path(tail, fill)
    o.path(rect, fill)
    o.text(txt, box[0] + tw / 2, box[1] + th / 2 + fs * 0.35, "middle", weight=600, color=p["tooltip_color"])
    inner = o.ops[mark:]
    del o.ops[mark:]

    def run(c):
        c.save()
        c.translate(x, y)
        c.scale(k, k)
        c.translate(-x, -y)
        for op in inner:
            op(c)
        c.restore()
    o.ops.append(run)
