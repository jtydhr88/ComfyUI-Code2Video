from __future__ import annotations

import numpy as np
import skia

from .. import compositor
from ..paint import color4f, fill_paint
from ..registry import LayerKind, native_layer
from ..tree import Scope
from ..values import js_round, resolve
from .datadraw import draw_text, flat, layout, paint_of, stroke_paint, style

ASPECT = {"phone": 9 / 19.5, "tablet": 3 / 4, "laptop": 16 / 10, "browser": 16 / 10, "monitor": 16 / 9,
          "window": 4 / 3}
THEME = {
    "dark": {"body": "#1c1d21", "edge": "#3a3c44", "accent": "#2d2f36", "chrome": "#202124", "bar": "#35363a",
             "text": "#e8eaed", "dim": "#9aa0a6"},
    "light": {"body": "#dcdee3", "edge": "#b9bcc4", "accent": "#c4c7ce", "chrome": "#eceef1", "bar": "#ffffff",
              "text": "#202124", "dim": "#5f6368"},
}
DOTS = ["#ff5f57", "#febc2e", "#28c840"]
SANS = '"Inter", sans-serif'


def geometry(kind: str, a: float, dw: float) -> dict:
    g = {"kind": kind}
    if kind in ("phone", "tablet"):
        bez = (0.04 if kind == "phone" else 0.05) * dw
        sw = dw - 2 * bez
        sh = sw / a
        g.update(w=dw, h=sh + 2 * bez, bez=bez, R=(0.15 if kind == "phone" else 0.07) * dw)
        g["screen"] = {"x": bez, "y": bez, "w": sw, "h": sh, "r": max(g["R"] - bez, 0)}
    elif kind == "laptop":
        lw = dw / 1.16
        bez, chin = 0.028 * lw, 0.05 * lw
        sw = lw - 2 * bez
        sh = sw / a
        lid_h = sh + bez + chin
        g.update(w=dw, h=lid_h + 0.04 * dw, lid={"x": (dw - lw) / 2, "y": 0, "w": lw, "h": lid_h, "r": 0.025 * lw},
                 baseH=0.04 * dw, R=0.02 * dw)
        g["screen"] = {"x": (dw - lw) / 2 + bez, "y": bez, "w": sw, "h": sh, "r": 0.006 * lw}
    elif kind == "monitor":
        bez, chin = 0.018 * dw, 0.045 * dw
        sw = dw - 2 * bez
        sh = sw / a
        body_h = sh + bez + chin
        g.update(w=dw, h=body_h + 0.22 * dw * 0.6, bodyH=body_h, R=0.012 * dw)
        g["screen"] = {"x": bez, "y": bez, "w": sw, "h": sh, "r": 0.004 * dw}
    else:
        bar = (0.085 if kind == "browser" else 0.05) * dw
        sh = dw / a
        g.update(w=dw, h=sh + bar, bar=bar, R=0.014 * dw)
        g["screen"] = {"x": 0, "y": bar, "w": dw, "h": sh, "r": g["R"], "bottomOnly": True}
    return g


def geometry_of(p: dict, W: float, H: float) -> dict:
    a = p["screen_aspect"] if (p.get("screen_aspect") or 0) > 0 else ASPECT.get(p["device"], 1)
    dw = (p.get("width") or 0) * W
    if not dw > 0:
        if p["device"] in ("phone", "tablet"):
            dw = 0.8 * H * 1000 / geometry(p["device"], a, 1000)["h"]
        else:
            dw = 0.6 * W
    return geometry(p["device"], a, dw)


def rrect(x, y, w, h, r) -> skia.Path:
    p = skia.Path()
    p.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r))
    return p


def screen_rrect(s: dict) -> skia.RRect:
    rect = skia.Rect.MakeXYWH(s["x"], s["y"], s["w"], s["h"])
    rr = skia.RRect()
    r = min(s["r"], s["w"] / 2, s["h"] / 2)
    rad = [skia.Point(0, 0)] * 2 + [skia.Point(r, r)] * 2 if s.get("bottomOnly") else [skia.Point(r, r)] * 4
    rr.setRectRadii(rect, rad)
    return rr


@native_layer("device")
class Device(LayerKind):
    def child_scope(self, layer: dict, scope: Scope) -> Scope:
        from ..values import kind_defaults
        p = {**kind_defaults("layer", "device"), **resolve(layer.get("params") or {}, 0, scope.values)}
        s = geometry_of(p, scope.W, scope.H)["screen"]
        return Scope(float(js_round(s["w"])), float(js_round(s["h"])), scope.values, scope.fps, px=scope.px)

    def layout(self, node, st, ctx):
        g = geometry_of(st.params, node.scope.W, node.scope.H)
        g["H"] = node.scope.H
        st.data["g"] = g
        st.data["defer"] = bool(node.children) and any(ch.on(ctx.time * node.scope.fps) for ch in node.children)
        st.data["overflow"] = g["h"] * 0.15 + g["w"] * 0.02
        s = g["screen"]
        st.anchors["screen"] = {"x": s["x"] + s["w"] / 2, "y": s["y"] + s["h"] / 2, "w": s["w"], "h": s["h"]}
        return g["w"], g["h"]

    def child_matrix(self, st):
        s = st.data["g"]["screen"]
        return np.array([[1, 0, s["x"]], [0, 1, s["y"]], [0, 0, 1]], np.float64)

    def draw(self, canvas, node, st, ctx):
        m = canvas.getTotalMatrix()
        if m.isTranslate():
            px, py = (st.tr["x"] + st.mod["dx"]) * node.scope.W, (st.tr["y"] + st.mod["dy"]) * node.scope.H
            canvas.translate(js_round(px) - px, js_round(py) - py)
        if not st.data.get("defer"):
            flat(canvas, st, ctx.session, lambda c: self.paint(c, st, None, ctx.session))

    def draw_children(self, canvas, item, session, ctx) -> bool:
        flat(canvas, item.st, session, lambda c: self.paint(c, item.st, item.children, session))
        return True

    def paint(self, canvas, st, kids, session):
        p, g = st.params, st.data["g"]
        th = THEME.get(p["theme"]) or THEME["dark"]
        body, accent = p.get("color") or th["body"], p.get("accent") or th["accent"]
        s = g["screen"]
        self._back(canvas, p, g, th, body, accent)
        srr = screen_rrect(s)
        canvas.drawRRect(srr, paint_of(p["screen_color"]))
        if kids:
            canvas.saveLayer(srr.rect(), None)
            canvas.save()
            canvas.translate(s["x"], s["y"])
            compositor.draw_children(canvas, kids, session)
            canvas.restore()
            outside = skia.Path()
            outside.addRRect(srr)
            outside.setFillType(skia.PathFillType.kInverseWinding)
            canvas.drawPath(outside, skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kClear))
            canvas.restore()
        if p["reflection"] > 0:
            self._glare(canvas, s, srr, p["reflection"])
        self._front(canvas, p, g, th, accent)

    def _shadow(self, canvas, p, g):
        if p["shadow"] <= 0:
            return False
        c = color4f(f"rgba(0,0,0,{p['shadow']})")
        f = skia.ImageFilters.DropShadow(0, g["h"] * 0.03, g["h"] * 0.045, g["h"] * 0.045, c.toColor())
        canvas.saveLayer(None, skia.Paint(ImageFilter=f))
        return True

    def _back(self, canvas, p, g, th, body, accent):
        w, h, k = g["w"], g["h"], g["kind"]
        if k in ("phone", "tablet"):
            shadowed = self._shadow(canvas, p, g)
            path = rrect(0, 0, w, h, g["R"])
            canvas.drawPath(path, paint_of(body))
            canvas.drawPath(path, stroke_paint(th["edge"], w * 0.006))
            if shadowed:
                canvas.restore()
            if k == "phone":
                bw = w * 0.012
                for x, y, bh in ((-bw, h * 0.2, h * 0.05), (-bw, h * 0.28, h * 0.08), (w, h * 0.25, h * 0.1)):
                    canvas.drawPath(rrect(x, y, bw, bh, bw / 2), paint_of(p.get("accent") or th["edge"]))
        elif k == "laptop":
            L = g["lid"]
            shadowed = self._shadow(canvas, p, g)
            lid = rrect(L["x"], L["y"], L["w"], L["h"] + L["r"], L["r"])
            canvas.drawPath(lid, paint_of(body))
            canvas.drawPath(lid, stroke_paint(th["edge"], w * 0.003))
            by, bh = L["h"], g["baseH"]
            base = skia.Path()
            base.moveTo(0, by)
            base.lineTo(w, by)
            base.lineTo(w, by + bh * 0.55)
            base.quadTo(w, by + bh, w - bh, by + bh)
            base.lineTo(bh, by + bh)
            base.quadTo(0, by + bh, 0, by + bh * 0.55)
            base.close()
            canvas.drawPath(base, paint_of(accent))
            canvas.drawPath(base, stroke_paint(th["edge"], w * 0.002))
            notch = skia.Path()
            notch.moveTo(w * 0.43, by)
            notch.lineTo(w * 0.57, by)
            notch.lineTo(w * 0.57, by + bh * 0.25)
            notch.quadTo(w * 0.57, by + bh * 0.4, w * 0.55, by + bh * 0.4)
            notch.lineTo(w * 0.45, by + bh * 0.4)
            notch.quadTo(w * 0.43, by + bh * 0.4, w * 0.43, by + bh * 0.25)
            notch.close()
            canvas.drawPath(notch, paint_of(th["edge"]))
            if shadowed:
                canvas.restore()
        elif k == "monitor":
            neck, base_w, stand_y, base_y = w * 0.08, w * 0.3, g["bodyH"], h - w * 0.02
            shadowed = self._shadow(canvas, p, g)
            st = skia.Path()
            st.moveTo((w - neck) / 2, stand_y - 2)
            st.lineTo((w + neck) / 2, stand_y - 2)
            st.lineTo((w + neck * 1.3) / 2, base_y)
            st.lineTo((w - neck * 1.3) / 2, base_y)
            st.close()
            canvas.drawPath(st, paint_of(accent))
            canvas.drawPath(rrect((w - base_w) / 2, base_y, base_w, w * 0.02, w * 0.008), paint_of(accent))
            bodyp = rrect(0, 0, w, g["bodyH"], g["R"])
            canvas.drawPath(bodyp, paint_of(body))
            canvas.drawPath(bodyp, stroke_paint(th["edge"], w * 0.002))
            if shadowed:
                canvas.restore()
        else:
            shadowed = self._shadow(canvas, p, g)
            path = rrect(0, 0, w, h, g["R"])
            canvas.drawPath(path, paint_of(th["chrome"]))
            canvas.drawPath(path, stroke_paint(th["edge"], max(1, w * 0.0012)))
            if shadowed:
                canvas.restore()

    def _front(self, canvas, p, g, th, accent):
        w, k, s = g["w"], g["kind"], g["screen"]
        if k == "phone":
            iw, ih = s["w"] * 0.3, s["w"] * 0.085
            canvas.drawPath(rrect((w - iw) / 2, s["y"] + s["w"] * 0.03, iw, ih, ih / 2), paint_of(p.get("accent") or "#050506"))
        elif k == "tablet":
            canvas.drawCircle(w / 2, g["bez"] / 2, g["bez"] * 0.18, paint_of(accent))
        elif k == "laptop":
            canvas.drawCircle(w / 2, s["y"] / 2, s["y"] * 0.18, paint_of(p.get("accent") or th["edge"]))
        elif k in ("browser", "window"):
            bar = g["bar"]
            r = bar * (0.11 if k == "browser" else 0.16)
            cy = bar * 0.27 if k == "browser" else bar / 2
            fs = bar * (0.2 if k == "browser" else 0.34)
            if k == "browser":
                tx = bar * 0.32 + r * 9
                tw = min(w * 0.28, w - tx - bar)
                tab = skia.Path()
                tab.moveTo(tx, bar * 0.52)
                tab.lineTo(tx, bar * 0.12 + r)
                tab.quadTo(tx, bar * 0.12, tx + r, bar * 0.12)
                tab.lineTo(tx + tw - r, bar * 0.12)
                tab.quadTo(tx + tw, bar * 0.12, tx + tw, bar * 0.12 + r)
                tab.lineTo(tx + tw, bar * 0.52)
                tab.close()
                canvas.drawPath(tab, paint_of(th["bar"]))
                canvas.drawRect(skia.Rect.MakeXYWH(0, bar * 0.52, w, bar * 0.48), paint_of(th["bar"]))
            for i, c in enumerate(DOTS):
                canvas.drawCircle(bar * 0.32 + i * r * 3.2, cy, r, paint_of(p.get("accent") or c))
            if k == "browser":
                us = (p.get("url_size") or 0) * g["H"]
                ah = max(bar * 0.32, us * 1.35)
                ax, ay = bar * 1.2, bar * 0.76 - ah / 2
                aw = w - ax - bar * 0.5
                canvas.drawPath(rrect(ax, ay, aw, ah, ah / 2), paint_of(th["chrome"]))
                arrows = skia.Path()
                mid = ay + ah / 2
                for x0, sx in ((bar * 0.3, 1), (bar * 0.7, -1)):
                    for sy in (-1, 1):
                        arrows.moveTo(x0, mid)
                        arrows.rLineTo(sx * ah * 0.35, sy * ah * 0.3)
                canvas.drawPath(arrows, stroke_paint(th["dim"], ah * 0.09, 1, "round"))
                self._label(canvas, p.get("title"), tx + r * 2, bar * 0.12, tw - r * 4, bar * 0.4, fs, 400,
                            th["text"], "left")
                self._label(canvas, p.get("url"), ax + ah * 0.6, ay, aw - ah, ah, us or ah * 0.5, 400,
                            p.get("url_color") or th["dim"], "left")
            else:
                self._label(canvas, p.get("title"), 0, 0, w, bar, fs, 600, th["text"], "center")

    @staticmethod
    def _label(canvas, txt, x, y, bw, bh, fs, weight, color, align):
        if not txt or fs <= 0:
            return
        lay = layout(str(txt), style(SANS, fs, weight, line_height=bh / fs))
        ln = lay.lines[0]
        dx = (bw - ln.width) / 2 if align == "center" else 0.0
        box = skia.Rect.MakeXYWH(x, y, bw, bh)
        cut = ln.width > bw
        canvas.save()
        if cut:
            canvas.saveLayer(box, None)
        canvas.translate(x + dx - ln.x, y)
        draw_text(canvas, lay, paint_of(color))
        if cut:
            canvas.resetMatrix()
            canvas.restore()
        canvas.restore()

    @staticmethod
    def _glare(canvas, s, srr, k):
        w, h = s["w"], s["h"]
        a0, a1 = round(k * 0.55 * 1000) / 1000, round(k * 0.12 * 1000) / 1000
        fill = {"type": "linear", "angle": 118, "stops": [[0, f"rgba(255,255,255,{a0})"],
                                                          [0.38, f"rgba(255,255,255,{a1})"],
                                                          [0.385, "rgba(255,255,255,0)"]]}
        canvas.save()
        canvas.clipRRect(srr, doAntiAlias=True)
        canvas.translate(s["x"], s["y"])
        canvas.drawRect(skia.Rect.MakeWH(w, h), fill_paint(fill, w, h, css=True))
        canvas.restore()
