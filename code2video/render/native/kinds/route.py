from __future__ import annotations

import math

import skia

from ....kinds.route import project
from ..cache import draw_picture, image_file
from ..registry import LayerKind, native_layer
from ..values import easing_fn
from .datadraw import (clamp01, draw_text, flat, layout, normal_line_height, num, paint_of, polyline, snap,
                       stroke_paint, style)
from .annotate import circle

PLANE = ("M0.5,0 L0.1,-0.07 L-0.05,-0.45 L-0.17,-0.45 L-0.07,-0.07 L-0.32,-0.06 L-0.42,-0.2 L-0.5,-0.2 L-0.45,0 "
         "L-0.5,0.2 L-0.42,0.2 L-0.32,0.06 L-0.07,0.07 L-0.17,0.45 L-0.05,0.45 L0.1,0.07 Z")
ARROW = "M0.5,0 L-0.4,-0.38 L-0.2,0 L-0.4,0.38 Z"


def lonlat(q):
    if isinstance(q, list):
        return q[0], q[1], q[2] if len(q) > 2 else None
    return q["lon"], q["lat"], q.get("label")


def sampled(pts, smooth: bool):
    if not smooth or len(pts) < 3:
        return [tuple(q) for q in pts]
    out, n = [], 20
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(tuple(pts[-1]))
    return out


def map_rect(fit, bw, bh, iw, ih):
    if not iw or not ih or fit == "fill":
        return 0.0, 0.0, bw, bh
    k = max(bw / iw, bh / ih) if fit == "cover" else min(bw / iw, bh / ih) if fit == "contain" else 1
    w, h = iw * k, ih * k
    return (bw - w) / 2, (bh - h) / 2, w, h


_SHAPES: dict = {}


def shape(d: str) -> skia.Path:
    if d not in _SHAPES:
        from ..paths import svg_path
        _SHAPES[d] = svg_path(d)
    return _SHAPES[d]


@native_layer("route")
class Route(LayerKind):
    def layout(self, node, st, ctx):
        p, W, H = st.params, node.scope.W, node.scope.H
        bw, bh = p["width"] * W, p["height"] * H
        img = image_file(ctx.session.media_path(p["map"])) if p.get("map") else None
        k = node.scope.px
        iw, ih = (img.width() * k, img.height() * k) if img is not None else (0, 0)
        rx, ry, rw, rh = map_rect(p["fit"], bw, bh, iw, ih)

        def px(lon, lat):
            x, y = project(lon, lat, p["bounds"], p["projection"])
            return rx + x * rw, ry + y * rh
        pts = [px(*lonlat(q)[:2]) for q in p.get("points") or []]
        line = sampled(pts, p["smooth"])
        cum = [0.0]
        for a, b in zip(line, line[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        total = cum[-1] or 1
        if num(p.get("progress")):
            P = clamp01(p["progress"])
        elif p["draw_duration"] > 0:
            P = easing_fn(p["easing"])(clamp01((ctx.t - p["draw_start"]) / p["draw_duration"]))
        else:
            P = 1.0 if ctx.t >= p["draw_start"] else 0.0
        L = P * total
        drawn, head, ang = [line[0]] if line else [], line[0] if line else (0, 0), 0.0
        for i in range(1, len(line)):
            a, b = line[i - 1], line[i]
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            if cum[i] <= L:
                drawn.append(b)
                head = b
                continue
            f = (L - cum[i - 1]) / max(cum[i] - cum[i - 1], 1e-9)
            head = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            drawn.append(head)
            break
        stops = []
        for s in p.get("stops") or []:
            lon, lat, label = lonlat(s)
            q = px(lon, lat)
            best = min(range(len(line)), key=lambda i: math.hypot(line[i][0] - q[0], line[i][1] - q[1])) if line else 0
            k = easing_fn("easeOutBack")(clamp01((L - cum[best]) / (0.04 * total) + (1 if L >= total - 1e-6 else 0)))
            stops.append((q, label, k))
        st.data.update(img=img, line=line, drawn=drawn, head=head, ang=ang, L=L, stops=stops,
                       overflow=0.1 * H + max([0.0] + [len(str(s[1] or "")) * p["font_size"] * H for s in stops]))
        st.anchors["head"] = {"x": head[0], "y": head[1], "w": 0.0, "h": 0.0, "angle": math.degrees(ang)}
        return bw, bh

    def draw(self, canvas, node, st, ctx):
        flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))

    def _draw(self, canvas, node, st, ctx):
        p, H, d = st.params, node.scope.H, st.data
        snap(canvas, st)
        if d["img"] is not None:
            canvas.save()
            canvas.clipRect(skia.Rect.MakeWH(st.w, st.h))
            k = node.scope.px
            rx, ry, rw, rh = map_rect(p["fit"], st.w, st.h, d["img"].width() * k, d["img"].height() * k)
            draw_picture(canvas, d["img"], skia.Rect.MakeXYWH(rx, ry, rw, rh))
            canvas.restore()
        lw = p["line_width"] * H
        dash = skia.DashPathEffect.Make([p["dash"] * H, p["dash"] * H * 0.8], 0) if p["dash"] > 0 else None
        if p.get("ghost_color") and d["line"]:
            sp = stroke_paint(p["ghost_color"], lw, 1, "round", "round")
            if dash:
                sp.setPathEffect(dash)
            canvas.drawPath(polyline(d["line"]), sp)
        if d["L"] > 0:
            path = polyline(d["drawn"])
            if p["glow"] > 0:
                gp = stroke_paint(p["line_color"], lw * 2, 0.8, "round", "round")
                gp.setImageFilter(skia.ImageFilters.Blur(p["glow"] * H, p["glow"] * H))
                canvas.drawPath(path, gp)
            sp = stroke_paint(p["line_color"], lw, 1, "round", "round")
            if dash:
                sp.setPathEffect(dash)
            canvas.drawPath(path, sp)
        labels = []
        for q, label, k in d["stops"]:
            if k <= 0:
                continue
            r = p["stop_size"] * H * k
            pin = skia.Path()
            pin.moveTo(0, 0)
            pin.cubicTo(-r * 0.4, -r * 1.1, -r, -r * 1.5, -r, -r * 2)
            pin.arcTo(r, r, 0, skia.Path.ArcSize.kLarge_ArcSize, skia.PathDirection.kCW, r, -r * 2)
            pin.cubicTo(r, -r * 1.5, r * 0.4, -r * 1.1, 0, 0)
            pin.close()
            canvas.save()
            canvas.translate(*q)
            canvas.drawPath(pin, paint_of(p["stop_color"]))
            canvas.drawPath(circle(0, -r * 2, r * 0.4), paint_of("#ffffff"))
            canvas.restore()
            if label:
                labels.append((q, str(label), clamp01(k)))
        if p["marker"] != "none" and d["L"] > 0:
            m = p["marker_size"] * H
            canvas.save()
            canvas.translate(*d["head"])
            if p["orient"]:
                canvas.rotate(math.degrees(d["ang"]))
            canvas.scale(m, m)
            if p["marker"] == "dot":
                dot = circle(0, 0, 0.32)
                canvas.drawPath(dot, paint_of(p["marker_color"]))
                canvas.drawPath(dot, stroke_paint("rgba(0,0,0,0.35)", 0.06))
            else:
                mk = shape(PLANE if p["marker"] == "plane" else ARROW)
                canvas.drawPath(mk, paint_of(p["marker_color"]))
                canvas.drawPath(mk, stroke_paint("rgba(0,0,0,0.35)", 0.04))
            canvas.restore()
        fs = p["font_size"] * H
        st_ = style(p["font"], fs, 600, line_height=normal_line_height(p["font"], fs, 600)) if labels else None
        for q, label, a in labels:
            lay = layout(label, st_)
            x, y = q[0] + p["stop_size"] * H * 1.3, q[1] - p["stop_size"] * H * 2.6
            sh = paint_of("rgba(0,0,0,0.6)", a)
            sh.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 1.5))
            canvas.save()
            canvas.translate(x, y + 1)
            draw_text(canvas, lay, sh)
            canvas.translate(0, -1)
            draw_text(canvas, lay, paint_of(p["label_color"], a))
            canvas.restore()
