from __future__ import annotations

import math

import skia

from ..paint import color4f
from ..registry import LayerKind, native_layer
from ..values import js_round, parse_color


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def to_list(v) -> list[float]:
    items = v if isinstance(v, list) else [] if v is None else [v]
    out = []
    for x in items:
        try:
            f = float(x)
        except (TypeError, ValueError):
            f = 0.0
        out.append(clamp01(f if f == f else 0.0))
    return out


def resample(a: list[float], n: int) -> list[float]:
    if not n or n == len(a) or not a:
        return list(a)
    L, out = len(a), []
    for k in range(n):
        x0, x1 = k * L / n, (k + 1) * L / n
        if x1 - x0 >= 1:
            vals = a[math.floor(x0):min(math.ceil(x1), L)]
            out.append(sum(vals) / len(vals) if vals else 0.0)
        else:
            x = min(max((x0 + x1) / 2 - 0.5, 0), L - 1)
            i = min(math.floor(x), L - 2)
            out.append(a[0] if L < 2 else a[i] + (a[i + 1] - a[i]) * (x - i))
    return out


def smooth(a: list[float], s: float) -> list[float]:
    if not (s > 0 and len(a) > 2):
        return a
    n = len(a)
    return [(1 - s) * v + s * ((a[i - 1] if i > 0 else v) + (a[i + 1] if i + 1 < n else v)) / 2
            for i, v in enumerate(a)]


def paint_of(f, w: float, h: float) -> skia.Paint:
    p = skia.Paint(AntiAlias=True)
    if not f or isinstance(f, str):
        p.setColor4f(color4f(f or "transparent"))
        return p
    stops = f.get("stops") or []
    cols = [color4f(c) for _, c in stops]
    pos = [clamp01(float(s)) for s, _ in stops]
    if f.get("type") == "radial":
        cx, cy = f.get("cx", 0.5) * w, f.get("cy", 0.5) * h
        r = max(math.hypot(x - cx, y - cy) for x, y in ((0, 0), (w, 0), (0, h), (w, h)))
        sh = skia.GradientShader.MakeRadial(skia.Point(cx, cy), max(r, 1e-6), cols, pos)
    else:
        a = math.radians(f.get("angle", 180))
        dx, dy = math.sin(a), -math.cos(a)
        L = (abs(w * dx) + abs(h * dy)) / 2
        sh = skia.GradientShader.MakeLinear([skia.Point(w / 2 - dx * L, h / 2 - dy * L),
                                             skia.Point(w / 2 + dx * L, h / 2 + dy * L)], cols, pos)
    p.setShader(sh)
    return p


def _rect(path: skia.Path, x, y, bw, bh, round_: bool, m: skia.Matrix | None = None) -> None:
    if bw <= 0 or bh <= 0:
        return
    sub = skia.Path()
    r = skia.Rect.MakeXYWH(x, y, bw, bh)
    if round_:
        rad = min(bw, bh) / 2
        sub.addRRect(skia.RRect.MakeRectXY(r, rad, rad))
    else:
        sub.addRect(r)
    if m is not None:
        sub.transform(m)
    path.addPath(sub)


def draw(canvas: skia.Canvas, v, p: dict, w: float, h: float, H: float, style: str, marks, paint: skia.Paint) -> None:
    n = len(v)
    if not n:
        return
    lo = p["min_height"]

    def lvl(x):
        return lo + (1 - lo) * x
    if style == "line":
        lw = max(p["line_width"] * H, 1)
        path = skia.Path()
        for k, x in enumerate(v):
            px, py = (k / (n - 1)) * w if n > 1 else w / 2, h - lvl(x) * (h - lw) - lw / 2
            (path.lineTo if k else path.moveTo)(px, py)
        sp = skia.Paint(paint)
        sp.setStyle(skia.Paint.kStroke_Style)
        sp.setStrokeWidth(lw)
        sp.setStrokeJoin(skia.Paint.kRound_Join)
        sp.setStrokeCap(skia.Paint.kRound_Cap if p["rounded"] else skia.Paint.kButt_Cap)
        canvas.drawPath(path, sp)
        return
    if style == "loop":
        R = min(w, h) / 2
        r0 = p["inner_radius"] * R
        ln, cx, cy, lw = R - r0, w / 2, h / 2, max(p["line_width"] * H, 1)
        u = list(v) + list(v)[::-1]
        pts = [(cx + math.cos(-math.pi / 2 + (k + 0.5) * math.pi / n) * (r0 + lvl(x) * (ln - lw / 2)),
                cy + math.sin(-math.pi / 2 + (k + 0.5) * math.pi / n) * (r0 + lvl(x) * (ln - lw / 2)))
               for k, x in enumerate(u)]
        mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(pts, pts[1:] + pts[:1])]
        path = skia.Path()
        path.moveTo(*mids[-1])
        for pt, m in zip(pts, mids):
            path.quadTo(pt[0], pt[1], m[0], m[1])
        path.close()
        sp = skia.Paint(paint)
        sp.setStyle(skia.Paint.kStroke_Style)
        sp.setStrokeWidth(lw)
        sp.setStrokeJoin(skia.Paint.kRound_Join)
        canvas.drawPath(path, sp)
        return
    peak = None
    if marks is not None:
        peak = skia.Paint(AntiAlias=True)
        peak.setColor4f(color4f(p["peak_color"]))
    if style == "circle":
        R = min(w, h) / 2
        r0 = p["inner_radius"] * R
        ln, cx, cy = R - r0, w / 2, h / 2
        bw = max((2 * math.pi * max(r0, 1)) / n * (1 - p["gap"]), 1)
        path = skia.Path()
        for k, x in enumerate(v):
            a = -math.pi / 2 + k * 2 * math.pi / n
            m = skia.Matrix.Translate(cx, cy)
            m.preRotate(math.degrees(a))
            _rect(path, r0, -bw / 2, max(lvl(x) * ln, bw), bw, p["rounded"], m)
        canvas.drawPath(path, paint)
        if marks is not None:
            mp = skia.Path()
            for k, x in enumerate(marks):
                a = -math.pi / 2 + k * 2 * math.pi / n
                rr = r0 + lvl(x) * ln + bw
                mp.addCircle(cx + math.cos(a) * rr, cy + math.sin(a) * rr, bw / 2)
            canvas.drawPath(mp, peak)
        return
    slot = w / n
    bw = slot * (1 - p["gap"])
    mid, mk = h / 2, max(2, h * 0.015)
    path = skia.Path()
    for k, x in enumerate(v):
        bx = k * slot + (slot - bw) / 2
        if style == "mirror":
            bh = lvl(x) * h
            _rect(path, bx, mid - bh / 2, bw, bh, p["rounded"])
        else:
            bh = lvl(x) * (h - (2 * mk if marks is not None else 0))
            _rect(path, bx, h - bh, bw, bh, p["rounded"])
    canvas.drawPath(path, paint)
    if marks is not None:
        mp = skia.Path()
        for k, x in enumerate(marks):
            bx = k * slot + (slot - bw) / 2
            if style == "mirror":
                bh = lvl(x) * h
                mp.addRect(skia.Rect.MakeXYWH(bx, mid - bh / 2 - mk, bw, mk))
                mp.addRect(skia.Rect.MakeXYWH(bx, mid + bh / 2, bw, mk))
            else:
                mp.addRect(skia.Rect.MakeXYWH(bx, h - lvl(x) * (h - 2 * mk) - 2 * mk, bw, mk))
        canvas.drawPath(mp, peak)


@native_layer("spectrum")
class Spectrum(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        return max(js_round(p["width"] * node.scope.W), 1), max(js_round(p["height"] * node.scope.H), 1)

    def draw(self, canvas, node, st, ctx):
        p, H = st.params, node.scope.H
        w, h = st.w, st.h
        canvas.save()
        m = canvas.getTotalMatrix()
        if m.isTranslate():
            canvas.translate(js_round(m.getTranslateX()) - m.getTranslateX(),
                             js_round(m.getTranslateY()) - m.getTranslateY())
        canvas.clipRect(skia.Rect.MakeWH(w, h))
        fill =paint_of(p.get("fill"), w, h)
        if p["mode"] == "waveform":
            cols = to_list(p.get("waveform"))
            v = smooth(resample(cols, p["bands"] or len(cols)), p["smoothing"])
            prog = clamp01((ctx.t + p["layer_start"] - p["wave_start"]) / p["wave_duration"]) \
                if p["wave_duration"] > 0 else 0.0
            draw(canvas, v, p, w, h, H, p["style"], None, paint_of(p["dim_color"], w, h))
            canvas.save()
            clip = skia.Path()
            if p["style"] == "circle":
                r = math.hypot(w, h)
                clip.moveTo(w / 2, h / 2)
                clip.arcTo(skia.Rect.MakeLTRB(w / 2 - r, h / 2 - r, w / 2 + r, h / 2 + r), -90, prog * 360, False)
                clip.close()
            else:
                clip.addRect(skia.Rect.MakeWH(prog * w, h))
            canvas.clipPath(clip, doAntiAlias=True)
            draw(canvas, v, p, w, h, H, p["style"], None, fill)
            canvas.restore()
            ph = p.get("playhead_color")
            if ph and parse_color(ph) is not None and p["style"] != "circle":
                pp = skia.Paint()
                pp.setColor4f(color4f(ph))
                canvas.drawRect(skia.Rect.MakeXYWH(min(js_round(prog * w), w - 2), 0, 2, h), pp)
        else:
            v = smooth(resample(to_list(p.get("levels")), p["bands"]), p["smoothing"])
            marks = None
            if p.get("peaks") is not None and p["style"] != "line":
                pk = smooth(resample(to_list(p["peaks"]), p["bands"]), p["smoothing"])
                marks = [max(m, v[k] if k < len(v) else 0) for k, m in enumerate(pk)]
            draw(canvas, v, p, w, h, H, p["style"], marks, fill)
        canvas.restore()
