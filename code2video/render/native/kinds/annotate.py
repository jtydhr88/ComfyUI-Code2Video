from __future__ import annotations

import math

import numpy as np
import skia

from .. import compositor
from ..paint import fill_paint
from ..registry import LayerKind, native_layer
from ..values import css_color, easing_fn, parse_color
from .datadraw import (clamp01, draw_glyphs, flat, layout, num, paint_of, polyline, stroke_paint, style, word_index)

ICONS = {
    "arrow": ("M0,0 L0,0.86 L0.21,0.66 L0.35,0.98 L0.48,0.93 L0.34,0.62 L0.61,0.62 Z", (0, 0), False),
    "hand": ("M0.25,0.09 Q0.25,0 0.325,0 Q0.4,0 0.4,0.09 L0.4,0.43 Q0.4,0.36 0.47,0.36 Q0.54,0.36 0.54,0.45 Q0.54,0.38 "
             "0.61,0.38 Q0.68,0.38 0.68,0.47 Q0.68,0.42 0.74,0.42 Q0.81,0.42 0.81,0.51 L0.81,0.72 Q0.81,0.88 0.69,0.98 "
             "L0.39,0.98 Q0.31,0.91 0.23,0.81 L0.07,0.61 Q0.02,0.54 0.08,0.5 Q0.15,0.46 0.21,0.54 L0.25,0.6 Z",
             (0.325, 0), False),
    "ibeam": ("M0.08,0.02 Q0.24,0.02 0.3,0.1 Q0.36,0.02 0.52,0.02 M0.3,0.1 L0.3,0.9 M0.08,0.98 Q0.24,0.98 0.3,0.9 "
              "Q0.36,0.98 0.52,0.98", (0.3, 0.5), True),
}
_ICON_PATHS: dict = {}


def icon_path(name: str) -> skia.Path:
    if name not in _ICON_PATHS:
        from ..paths import svg_path
        _ICON_PATHS[name] = svg_path(ICONS[name][0])
    return _ICON_PATHS[name]


def ease_back_out(s):
    return lambda x: 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def waypoints(path) -> list[dict]:
    out = []
    for w in path if isinstance(path, list) else []:
        if isinstance(w, list):
            out.append({"t": w[0], "x": w[1][0], "y": w[1][1]} if isinstance(w[1], list) else
                       {"t": w[0], "x": w[1], "y": w[2]})
        elif isinstance(w, dict):
            out.append({**w, "x": w["at"][0], "y": w["at"][1]} if isinstance(w.get("at"), list) else w)
    return out


def cursor_at(p: dict, t: float) -> tuple[float, float]:
    pts = waypoints(p.get("path"))
    if not pts:
        return 0.5, 0.5
    if t <= pts[0]["t"]:
        return pts[0]["x"], pts[0]["y"]
    for a, b in zip(pts, pts[1:]):
        if t < b["t"]:
            u = easing_fn(a.get("easing") or p["easing"])((t - a["t"]) / max(b["t"] - a["t"], 1e-9))
            if p["overshoot"] > 0:
                u = ease_back_out(1.70158 * p["overshoot"])(u * u * (2 - u))
            return a["x"] + (b["x"] - a["x"]) * u, a["y"] + (b["y"] - a["y"]) * u
    return pts[-1]["x"], pts[-1]["y"]


def clicks_of(p: dict) -> list[dict]:
    out = []
    for c in p.get("clicks") if isinstance(p.get("clicks"), list) else []:
        o = {"t": c} if num(c) else dict(c)
        if o.get("x") is None or o.get("y") is None:
            q = cursor_at(p, o["t"])
            o["x"] = q[0] if o.get("x") is None else o["x"]
            o["y"] = q[1] if o.get("y") is None else o["y"]
        out.append(o)
    return out


def outside(c, r, over, cover) -> skia.Path:
    d = math.hypot(over[0] - c[0], over[1] - c[1])
    if d >= r + cover or cover <= r - d:
        return circle(c[0], c[1], r)
    p = skia.Path()
    if d + r > cover:
        a = math.degrees(math.acos((d * d + r * r - cover * cover) / (2 * d * r)))
        p.addArc(skia.Rect.MakeLTRB(c[0] - r, c[1] - r, c[0] + r, c[1] + r),
                 math.degrees(math.atan2(over[1] - c[1], over[0] - c[0])) + a, 360 - 2 * a)
    return p


def circle(cx, cy, r) -> skia.Path:
    p = skia.Path()
    if r > 0:
        p.addCircle(cx, cy, r)
    return p


@native_layer("cursor")
class Cursor(LayerKind):
    def layout(self, node, st, ctx):
        st.data["overflow"] = node.scope.H * 0.1
        return node.scope.W, node.scope.H

    def draw(self, canvas, node, st, ctx):
        flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))

    def _draw(self, canvas, node, st, ctx):
        p, W, H, t = st.params, node.scope.W, node.scope.H, ctx.t
        x, y = cursor_at(p, t)
        press, rip = 1.0, []
        for c in clicks_of(p):
            dt = t - c["t"]
            if 0 <= dt < p["press_duration"]:
                d = p["press_duration"]
                k = dt / (0.4 * d) if dt < 0.4 * d else 1 - (dt - 0.4 * d) / (0.6 * d)
                press = min(press, 1 - (1 - p["press_scale"]) * easing_fn("easeOutQuad")(clamp01(k)))
            if p["ripple"] and 0 <= dt < p["ripple_duration"]:
                rip.append((c, dt / p["ripple_duration"]))
        if p["trail"] > 0:
            n = 24
            canvas.saveLayer(None, None)
            prev = cursor_at(p, t - p["trail"])
            for i in range(1, n + 1):
                q = cursor_at(p, t - p["trail"] * (1 - i / n))
                if math.hypot((q[0] - prev[0]) * W, (q[1] - prev[1]) * H) > 0.2:
                    sp = stroke_paint(p["trail_color"], p["trail_width"] * H * (0.3 + 0.7 * i / n), i / n, "round")
                    sp.setBlendMode(skia.BlendMode.kSrc)
                    canvas.drawLine(prev[0] * W, prev[1] * H, q[0] * W, q[1] * H, sp)
                prev = q
            canvas.restore()
        for c, k in rip:
            r, o = p["ripple_size"] * H * easing_fn("easeOutCubic")(k), 1 - k
            if p["ripple_width"] > 0:
                canvas.drawPath(circle(c["x"] * W, c["y"] * H, r),
                                stroke_paint(p["ripple_color"], p["ripple_width"] * H, o))
            else:
                canvas.drawPath(circle(c["x"] * W, c["y"] * H, r), paint_of(p["ripple_color"], o * 0.6))
        size = p["size"] * H * press
        if size <= 0:
            return
        sw = max(1.0, 0.06 * size / max(press, 1e-3)) / (p["size"] * H)
        canvas.save()
        if p.get("shadow_color"):
            sh = paint_of(p["shadow_color"])
            f = skia.ImageFilters.DropShadow(0.05 * size, 0.08 * size, 0.04 * size, 0.04 * size, sh.getColor())
            canvas.saveLayer(None, skia.Paint(ImageFilter=f))
        canvas.translate(x * W, y * H)
        canvas.scale(size, size)
        if p["style"] == "touch":
            dot = circle(0, 0, 0.5)
            canvas.drawPath(dot, paint_of(p["color"]))
            if p.get("outline"):
                canvas.drawPath(dot, stroke_paint(p["outline"], sw))
        else:
            name = p["style"] if p["style"] in ICONS else "arrow"
            _, hot, stroke = ICONS[name]
            canvas.translate(-hot[0], -hot[1])
            path = icon_path(name)
            if stroke:
                if p.get("outline"):
                    canvas.drawPath(path, stroke_paint(p["outline"], 0.16, 1, "round", "round"))
                canvas.drawPath(path, stroke_paint(p["color"], 0.07, 1, "round", "round"))
            else:
                canvas.drawPath(path, paint_of(p["color"]))
                if p.get("outline"):
                    canvas.drawPath(path, stroke_paint(p["outline"], round(sw * 1000) / 1000, 1, "round", "round"))
        if p.get("shadow_color"):
            canvas.restore()
        canvas.restore()


GREY = parse_color("#8a8f98")


def _span(P, a, b):
    return clamp01((P - a) / (b - a))


class TextBox:
    def __init__(self, txt: str, st):
        self.text = txt
        self.lay = layout(txt, st) if txt else None
        self.w = self.lay.width if self.lay else 0.0
        self.h = self.lay.height if self.lay else 0.0
        self.x = self.y = 0.0

    def draw(self, canvas, mode: str, k: float, color: str):
        if not self.lay:
            return
        lay = self.lay
        canvas.save()
        canvas.translate(self.x, self.y)
        if mode == "none":
            if k > 0:
                draw_glyphs(canvas, lay, lambda g, pt=paint_of(color): pt)
        elif mode == "fade":
            if k > 0:
                draw_glyphs(canvas, lay, lambda g, pt=paint_of(color, k): pt)
        elif mode == "wipe":
            canvas.clipRect(skia.Rect.MakeLTRB(-0.05 * self.w, -0.2 * self.h, self.w * k, 1.2 * self.h))
            draw_glyphs(canvas, lay, lambda g, pt=paint_of(color): pt)
        else:
            words = word_index(lay.graphemes)
            n = max(words, default=-1) + 1 or 1
            c = parse_color(color) or (255, 255, 255, 1)
            paints = []
            for i in range(n):
                q = clamp01(k * (n + 1) / 2 - i / 2)
                col = css_color([g + (cc - g) * q for g, cc in zip(GREY, c)])
                paints.append(paint_of(col, clamp01(q * 3)))
            draw_glyphs(canvas, lay, lambda g: paints[words[g]] if 0 <= words[g] < n else None)
        canvas.restore()


def _kids_on(node, ctx) -> bool:
    vf = ctx.time * node.scope.fps
    return any(ch.on(vf) for ch in node.children)


def _progress(p: dict, t: float, duration: float) -> float:
    if num(p.get("progress")):
        return clamp01(p["progress"])
    pin = clamp01(t / p["enter_duration"]) if p["enter_duration"] > 0 else 1
    pout = clamp01((duration - t) / p["exit_duration"]) if p["exit_duration"] > 0 else 1
    return min(pin, pout)


def _ends(p: dict, W: float, H: float) -> tuple:
    T = (p["target"][0] * W, p["target"][1] * H)
    E = (T[0] + p["elbow"][0] * W, T[1] + p["elbow"][1] * H) if p["elbow_offset"] else \
        (p["elbow"][0] * W, p["elbow"][1] * H)
    return T, E


@native_layer("callout")
class Callout(LayerKind):
    def layout(self, node, st, ctx):
        st.data["defer"] = bool(node.children) and _kids_on(node, ctx)
        st.data["overflow"] = node.scope.H * 0.25
        p, W, H = st.params, node.scope.W, node.scope.H
        m = skia.Matrix()
        if p["style"] == "lens":
            T, E = _ends(p, W, H)
            k = easing_fn("easeOutBack")(_span(_progress(p, ctx.t, ctx.duration), 0.35, 0.7))
            m = skia.Matrix.Translate(E[0], E[1])
            m.preScale(k * p["zoom"], k * p["zoom"])
            m.preTranslate(-T[0], -T[1])
        st.data["lens"] = m
        return W, H

    def child_matrix(self, st):
        return np.array(st.data["lens"].get9(), np.float64).reshape(3, 3)

    def draw(self, canvas, node, st, ctx):
        if not st.data.get("defer"):
            flat(canvas, st, ctx.session, lambda c: self.paint(c, node, st, ctx, None, ctx.session))

    def draw_children(self, canvas, item, session, ctx) -> bool:
        flat(canvas, item.st, session, lambda c: self.paint(c, item.node, item.st, ctx, item.children, session))
        return True

    def paint(self, canvas, node, st, ctx, kids, session):
        p, W, H = st.params, node.scope.W, node.scope.H
        P = _progress(p, ctx.t, ctx.duration)
        ez = easing_fn(p["easing"])

        def ph(a, b):
            return ez(_span(P, a, b))
        T, E = _ends(p, W, H)
        lw, col = p["line_width"] * H, p["line_color"]
        right = E[0] >= T[0] if p["side"] == "auto" else p["side"] == "right"
        ti = TextBox(str(p.get("text") or "").replace("\r\n", "\n").replace("\r", "\n"),
                     style(p["font"], p["size"] * H, p["weight"], line_height=1.15))
        su = TextBox(str(p.get("subtext") or "").replace("\r\n", "\n").replace("\r", "\n"),
                     style(p["font"], p["sub_size"] * H, 400, line_height=1.15))
        tw, th, sw, sh = ti.w, ti.h, su.w, (su.h if p.get("subtext") else 0)
        gap, pad = max(lw * 2, 0.008 * H), p["padding"] * H
        ops: list = []
        box = None
        dim = None
        lens = None

        def place(tb, x, y):
            tb.x, tb.y = x, y

        def text_at(x, y_top, align_right):
            place(ti, x - tw if align_right else x, y_top)
            place(su, x - sw if align_right else x, y_top + th + gap * 0.5)

        def dot():
            k = ph(0, 0.2)
            if p["dot_size"] > 0:
                r = p["dot_size"] * H * easing_fn("easeOutBack")(_span(P, 0, 0.2))
                if r > 0:
                    ops.append(("fill", circle(T[0], T[1], r), paint_of(col)))
            if p["ring"] and p["dot_size"] > 0 and k > 0:
                q = _span(P, 0.05, 0.45)
                if q < 1:
                    r = p["dot_size"] * H * (1 + 2.5 * easing_fn("easeOutCubic")(q))
                    ops.append(("fill", circle(T[0], T[1], r), stroke_paint(col, lw, 1 - q, "round", "round")))

        def drawn(pts, k, head=False):
            ln = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
            if k <= 0 or ln <= 0:
                return
            left = ln * k
            out = [pts[0]]
            for a, b in zip(pts, pts[1:]):
                if left <= 0:
                    break
                s = math.hypot(b[0] - a[0], b[1] - a[1])
                f = min(1, left / max(s, 1e-9))
                out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                left -= s
            sp = stroke_paint(col, lw, 1, "round", "round")
            if p["dash"] > 0:
                sp.setPathEffect(skia.DashPathEffect.Make([p["dash"] * H, p["dash"] * H * 0.7], 0))
            ops.append(("fill", polyline(out), sp))
            if head:
                a, b = out[-2], out[-1]
                ang, hs = math.atan2(b[1] - a[1], b[0] - a[0]), max(lw * 4, 0.012 * H)
                ops.append(("fill", polyline([b, (b[0] - hs * math.cos(ang - 0.45), b[1] - hs * math.sin(ang - 0.45)),
                                              (b[0] - hs * math.cos(ang + 0.45), b[1] - hs * math.sin(ang + 0.45))],
                                             True), paint_of(col)))
        s = p["style"]
        if s == "bubble" or (s == "box" and p.get("fill")):
            text_k, sub_k = (ph(0.24, 0.75), ph(0.32, 0.85)) if s == "bubble" else (ph(0.47, 0.75), ph(0.55, 0.85))
        else:
            text_k, sub_k = ph(0.55, 0.9), ph(0.7, 1)
        rw, rh = p["region"][0] * W, p["region"][1] * H
        if s == "ring":
            R, k = p["lens_size"] * H, ph(0, 0.35)
            if k > 0:
                arc = skia.Path()
                arc.addArc(skia.Rect.MakeLTRB(T[0] - R, T[1] - R, T[0] + R, T[1] + R), -90, 360 * min(k, 0.9999))
                ops.append(("fill", arc, stroke_paint(col, lw, 1)))
            if p["dot_size"] > 0 and ph(0.1, 0.3) > 0:
                ops.append(("fill", circle(T[0], T[1], p["dot_size"] * H * ph(0.1, 0.3)), paint_of(col)))
            d = math.hypot(E[0] - T[0], E[1] - T[1]) or 1
            ux, uy = (E[0] - T[0]) / d, (E[1] - T[1]) / d
            sl = p["shoulder"] * W if p["shoulder"] > 0 else tw
            S = (E[0] + (sl if right else -sl), E[1])
            drawn([(T[0] + ux * R, T[1] + uy * R), E], ph(0.3, 0.55))
            drawn([E, S], ph(0.5, 0.7))
            text_at(E[0], E[1] - th - gap, not right)
            place(su, E[0] if right else E[0] - sw, E[1] + gap)
        elif s in ("line", "lens"):
            if s == "lens":
                R, k = p["lens_size"] * H, easing_fn("easeOutBack")(_span(P, 0.35, 0.7))
                lens = (E, R, k)
                r0 = R / p["zoom"]
                d = math.hypot(E[0] - T[0], E[1] - T[1]) or 1
                ux, uy = (E[0] - T[0]) / d, (E[1] - T[1]) / d
                if p["ring"] and d + r0 > R:
                    ops.append(("fill", outside(T, r0, E, (R - lw / 2) * max(k, 0)), stroke_paint(col, lw, ph(0, 0.2))))
                if d > r0 + R:
                    drawn([(T[0] + ux * r0, T[1] + uy * r0), (E[0] - ux * R, E[1] - uy * R)], ph(0.15, 0.4))
                tx = E[0] + (1 if right else -1) * (R + gap * 2)
                text_at(tx, E[1] - (th + sh + gap * 0.5) / 2, not right)
            else:
                if not p["arrow"]:
                    dot()
                sl = p["shoulder"] * W if p["shoulder"] > 0 else tw
                S = (E[0] + (sl if right else -sl), E[1])
                if p["arrow"]:
                    drawn([E, S], ph(0.05, 0.3))
                    drawn([S, T], ph(0.3, 0.7), True)
                else:
                    drawn([T, E], ph(0.15, 0.5))
                    drawn([E, S], ph(0.45, 0.7))
                text_at(E[0], E[1] - th - gap, not right)
                place(su, E[0] if right else E[0] - sw, E[1] + gap)
        elif s == "bubble":
            dot()
            k = easing_fn("easeOutBack")(_span(P, 0.2, 0.55))
            bw, bh = max(tw, sw) + 2 * pad, th + (sh + gap * 0.5 if sh else 0) + 2 * pad
            bx, by, r = E[0] - bw / 2, E[1] - bh / 2, min(p["radius"] * H, bw / 2, bh / 2)
            d = math.hypot(T[0] - E[0], T[1] - E[1]) or 1
            ux, uy = (T[0] - E[0]) / d, (T[1] - E[1]) / d
            tb = min(bw, bh) / 3
            tip = (T[0] - ux * (p["dot_size"] * H * 1.6), T[1] - uy * (p["dot_size"] * H * 1.6))
            box = {"x": bx, "y": by, "w": bw, "h": bh, "r": r, "k": k, "origin": tip}
            if k > 0:
                tail = polyline([(E[0] - uy * tb / 2, E[1] + ux * tb / 2), tip,
                                 (E[0] + uy * tb / 2, E[1] - ux * tb / 2)], True)
                m = skia.Matrix.Translate(tip[0], tip[1])
                m.preScale(k, k)
                m.preTranslate(-tip[0], -tip[1])
                tail.transform(m)
                tfill = p["fill"] if isinstance(p.get("fill"), str) and p["fill"] else "#000"
                ops.append(("fill", tail, paint_of(tfill)))
            place(ti, E[0] - tw / 2, by + pad)
            place(su, E[0] - sw / 2, by + pad + th + gap * 0.5)
        elif s == "bracket":
            sgn = 1 if right else -1
            bxp, arm = T[0] + sgn * (rw / 2 + gap), max(0.012 * H, rw * 0.06)
            top, bot = T[1] - rh / 2, T[1] + rh / 2
            drawn([(bxp - sgn * arm, top), (bxp, top), (bxp, bot), (bxp - sgn * arm, bot)], ph(0, 0.45))
            drawn([(bxp, T[1]), (bxp + sgn * gap * 2, T[1])], ph(0.4, 0.55))
            text_at(bxp + sgn * gap * 3, T[1] - (th + sh + gap * 0.5) / 2, not right)
        elif s in ("box", "spotlight"):
            x0, y0, r = T[0] - rw / 2, T[1] - rh / 2, min(p["radius"] * H, rw / 2, rh / 2)
            shape = self._region(p["shape"], T, rw, rh, x0, y0, r)
            if s == "spotlight":
                k = ph(0, 0.5)
                full = skia.Path()
                full.addRect(skia.Rect.MakeWH(W, H))
                full.addPath(shape)
                full.setFillType(skia.PathFillType.kEvenOdd)
                dim = (full, paint_of(p["dim_color"], round(p["dim"] * k * 1000) / 1000))
            else:
                if p["shape"] == "ellipse":
                    per = math.pi * (3 * (rw + rh) / 2 - math.sqrt((3 * rw / 2 + rh / 2) * (rw / 2 + 3 * rh / 2)))
                else:
                    per = 2 * (rw + rh) - (8 - 2 * math.pi) * r
                k = ph(0, 0.5)
                if k > 0:
                    meas = skia.PathMeasure(shape, False)
                    seg = skia.Path()
                    meas.getSegment(0, min(per * k, meas.getLength()), seg, True)
                    ops.append(("fill", seg, stroke_paint(col, lw, 1, "round", "round")))
            lx = x0
            ly = y0 - gap - th - (sh + gap * 0.5 if sh else 0) - pad
            if p.get("fill") and s == "box":
                k = ph(0.45, 0.7)
                box = {"x": lx, "y": ly - pad, "w": (max(tw, sw) + 2 * pad) * k,
                       "h": th + (sh + gap * 0.5 if sh else 0) + 2 * pad, "r": p["radius"] * H, "k": 1,
                       "origin": (lx, ly - pad)}
                text_at(lx + pad, ly, False)
            else:
                text_at(lx, ly + pad, False)
        if dim is not None:
            canvas.drawPath(*dim)
        if lens is not None:
            self._lens(canvas, p, lens, T, lw, col, kids, session)
        for _, path, pt in ops:
            canvas.drawPath(path, pt)
        if box and box["k"] > 0 and box["w"] > 0:
            canvas.save()
            ox, oy = box["origin"]
            canvas.translate(ox, oy)
            canvas.scale(box["k"], box["k"])
            canvas.translate(-ox, -oy)
            rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box["x"], box["y"], box["w"], box["h"]), box["r"], box["r"])
            if p.get("fill"):
                canvas.save()
                canvas.translate(box["x"], box["y"])
                canvas.drawRRect(rr.makeOffset(-box["x"], -box["y"]), fill_paint(p["fill"], box["w"], box["h"]))
                canvas.restore()
            canvas.restore()
        ti.draw(canvas, p["text_reveal"], text_k, p["color"])
        su.draw(canvas, p["text_reveal"], sub_k, p["sub_color"])

    @staticmethod
    def _region(shape, T, rw, rh, x0, y0, r) -> skia.Path:
        path = skia.Path()
        if shape == "ellipse":
            path.moveTo(T[0] - rw / 2, T[1])
            path.arcTo(rw / 2, rh / 2, 0, skia.Path.ArcSize.kLarge_ArcSize, skia.PathDirection.kCCW,
                       T[0] + rw / 2, T[1])
            path.arcTo(rw / 2, rh / 2, 0, skia.Path.ArcSize.kLarge_ArcSize, skia.PathDirection.kCCW,
                       T[0] - rw / 2, T[1])
            path.close()
            return path
        path.moveTo(x0 + r, y0)
        path.lineTo(x0 + rw - r, y0)
        path.quadTo(x0 + rw, y0, x0 + rw, y0 + r)
        path.lineTo(x0 + rw, y0 + rh - r)
        path.quadTo(x0 + rw, y0 + rh, x0 + rw - r, y0 + rh)
        path.lineTo(x0 + r, y0 + rh)
        path.quadTo(x0, y0 + rh, x0, y0 + rh - r)
        path.lineTo(x0, y0 + r)
        path.quadTo(x0, y0, x0 + r, y0)
        path.close()
        return path

    @staticmethod
    def _lens(canvas, p, lens, T, lw, col, kids, session):
        E, R, k = lens
        if k <= 0:
            return
        canvas.save()
        canvas.translate(E[0], E[1])
        canvas.scale(k, k)
        if p.get("fill"):
            canvas.save()
            canvas.translate(-R, -R)
            canvas.drawPath(circle(R, R, R), fill_paint(p["fill"], 2 * R, 2 * R))
            canvas.restore()
        if kids:
            canvas.save()
            canvas.clipPath(circle(0, 0, max(R - lw, 0)), doAntiAlias=True)
            canvas.scale(p["zoom"], p["zoom"])
            canvas.translate(-T[0], -T[1])
            compositor.draw_children(canvas, kids, session)
            canvas.restore()
        if lw > 0:
            canvas.drawPath(circle(0, 0, R - lw / 2), stroke_paint(col, lw))
        canvas.restore()
