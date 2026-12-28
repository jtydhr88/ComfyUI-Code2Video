from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace

import skia

from ....schema.markup import parse
from .. import text as T
from ..errors import NotCovered
from ..paint import color4f, fill_paint, fill_rect, is_gradient
from ..registry import LayerKind, native_layer
from ..text.bidi import BidiControls
from ..values import parse_color
from .text_paint import caret_on, decorate, draw_caret, draw_marked, marked
from .text_place import is_ws, path_places, snap_position, snapped


def text_of(p: dict, st) -> str:
    t = p.get("text")
    t = "" if t is None else (t if isinstance(t, str) else _js_str(t))
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    return t.replace("{frame}", str(st.frame)).replace("{time}", f"{st.time:.2f}")


def _js_str(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def variation_of(p: dict) -> tuple:
    v = p.get("variation") or {}
    if not isinstance(v, dict):
        return ()
    return tuple(sorted((str(k), round(float(x), 3)) for k, x in v.items() if isinstance(x, (int, float))))


def style(p: dict, W: float, H: float, size: float | None = None, path: bool = False, features: str = "") -> T.Style:
    feats = ", ".join(x for x in (str(p.get("font_features") or ""), features) if x)
    return T.Style(p.get("font") or '"Inter", sans-serif', p["size"] * H if size is None else size, int(p["weight"]),
                   bool(p.get("italic")), float(p["letter_spacing"]), float(p["line_height"]),
                   p["max_width"] * W if p["max_width"] > 0 and not path else 0.0, p.get("align", "center"),
                   0.0 if path else p["padding"] * H, variation_of(p), feats)


def splits_chars(node) -> bool:
    return any(e.get("kind") == "textAnimator" and ((e.get("params") or {}).get("split", "char") == "char" or
                                                     (e.get("params") or {}).get("preset") == "scramble")
               for e in node.chain)


class TextAnchors(Mapping):
    def __init__(self, rects):
        self._rects = rects
        self._cache = None

    def _all(self):
        if self._cache is None:
            self._cache = self._rects()
        return self._cache

    def __getitem__(self, name):
        rs = self._all()
        if not rs:
            raise KeyError(name)
        if name == "last":
            return rs[-1][1]
        if name.startswith("char") and name[4:].isdigit():
            k = int(name[4:])
            if k < len(rs):
                return rs[k][1]
        elif name.startswith("line") and name[4:].isdigit():
            k = int(name[4:])
            lines: dict = {}
            for ln, r in rs:
                lines.setdefault(ln, []).append(r)
            keys = sorted(lines)
            if k < len(keys):
                b = lines[keys[k]]
                return (min(r[0] for r in b), min(r[1] for r in b), max(r[2] for r in b), max(r[3] for r in b))
        raise KeyError(name)

    def __iter__(self):
        rs = self._all()
        return iter([f"char{i}" for i in range(len(rs))] + (["last"] if rs else []))

    def __len__(self):
        return len(self._all()) + (1 if self._all() else 0)


def _bounds(m: skia.Matrix, r) -> tuple:
    q = m.mapRect(skia.Rect.MakeLTRB(*r))
    return (q.left(), q.top(), q.right(), q.bottom())


@native_layer("text", ends=False)
class Text(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        W, H = node.scope.W, node.scope.H
        txt = text_of(p, st)
        feats = "liga 0, clig 0, calt 0, dlig 0" if splits_chars(node) else ""
        try:
            return self._layout(node, st, p, W, H, txt, feats)
        except BidiControls as e:
            raise NotCovered(f"{node.label()}: {e}; remove the controls (U+202A-202E, U+2066-2069) from the text")

    def _layout(self, node, st, p, W, H, txt, feats):
        if p.get("markup") and p.get("path"):
            txt = "".join(s for s, _ in parse(txt))
        if p.get("path"):
            lay = T.layout(txt.replace("\n", " "), style(p, W, H, path=True, features=feats))
            st.data["layout"] = lay
            w, h = W, H
        else:
            stl = style(p, W, H, features=feats)
            if p.get("markup"):
                txt, stl, st.data["marks"] = marked(txt, stl, H, node.label())
            lay = T.layout(txt, stl)
            if p.get("auto_fit", "none") != "none" and p.get("fit_width", 0) > 0 and not p["max_width"] > 0:
                pad = stl.padding
                natural = round(lay.width) - 2 * pad
                k = (p["fit_width"] * W - 2 * pad) / natural if natural > 0 else 1.0
                if p["auto_fit"] == "shrink":
                    k = min(k, 1.0)
                if k > 0 and abs(k - 1) > 1e-6:
                    lay = T.layout(txt, replace(stl, size=stl.size * k))
            st.data["layout"] = lay
            w, h = lay.width, lay.height
        if is_gradient(p.get("color")) and p.get("shadow_color"):
            sc = parse_color(p["shadow_color"]) or (0, 0, 0, 0)
            sig = p["shadow_blur"] * H / 2
            st.image_filters.append(skia.ImageFilters.DropShadow(
                p["shadow_x"] * H, p["shadow_y"] * H, sig, sig,
                skia.ColorSetARGB(round(sc[3] * 255), int(sc[0]), int(sc[1]), int(sc[2]))))
        st.anchors = TextAnchors(lambda: self.rects(node, st))
        return w, h

    def static(self, node):
        p = node.layer.get("params") or {}
        t = str(p.get("text") or "")
        return "{frame}" not in t and "{time}" not in t and (p.get("caret") or "none") == "none"

    def reveal_n(self, st) -> int | None:
        lay = st.data["layout"]
        r = st.mod["reveal"]
        return None if r >= 1 else math.floor(len(lay.graphemes) * max(r, 0) + 1e-9)

    def rects(self, node, st) -> list:
        lay = st.data["layout"]
        p = st.params
        ta = st.data.get("ta")
        if p.get("path"):
            places = path_places(p, lay, node.scope.W, node.scope.H, st.mod["reveal"] if ta is None else ta["reveal"])
            mats = st.data.get("ta_mats") or {}
            out = []
            for i, (x, y, a, hw, vis) in enumerate(places):
                if not vis or (ta and i in ta["hidden"]):
                    continue
                m = mats.get(i) or self.path_matrix(p, (x, y, a, hw), node.scope.H, lay)
                b = lay.grapheme_box(i)
                ln = lay.lines[0]
                out.append((0, _bounds(m, (-hw, b[1] - lay.pad - ln.baseline, hw, b[3] - lay.pad - ln.baseline))))
            return out
        n = self.reveal_n(st) if ta is None else None
        mats = st.data.get("ta_mats") or {}
        out = []
        for i, g in enumerate(lay.graphemes):
            if is_ws(g) or (n is not None and i >= n) or (ta and i in ta["hidden"]):
                continue
            r = lay.grapheme_box(i)
            m = mats.get(i)
            out.append((lay.gline[i], _bounds(m, r) if m is not None else r))
        return out

    def path_matrix(self, p, place, H, lay) -> skia.Matrix:
        x, y, a, hw = place[:4]
        m = skia.Matrix.Translate(x, y)
        m.preRotate(a)
        if p.get("path_shift"):
            m.preTranslate(0, -p["path_shift"] * lay.style.size)
        return m

    def paints(self, p, st, H, fill_mult: float = 1.0):
        shadow = stroke = fill = None
        if p.get("shadow_color") and not is_gradient(p.get("color")):
            shadow = skia.Paint(AntiAlias=True)
            shadow.setColor4f(color4f(p["shadow_color"]))
            if p["shadow_blur"] > 0:
                shadow.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, p["shadow_blur"] * H / 2))
        if p["stroke_width"] > 0:
            stroke = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=p["stroke_width"] * H)
            stroke.setStrokeJoin(skia.Paint.kRound_Join)
            stroke.setColor4f(color4f(p["stroke_color"]))
        c = p.get("color")
        if is_gradient(c):
            fill = fill_paint(c, st.w, st.h, css=True)
        else:
            col = parse_color(c) or (0, 0, 0, 0)
            if col[3] * fill_mult > 0:
                fill = skia.Paint(AntiAlias=True)
                fill.setColor4f(skia.Color4f(col[0] / 255, col[1] / 255, col[2] / 255, col[3] * fill_mult))
        return shadow, stroke, fill

    def draw(self, canvas, node, st, ctx):
        if st.data.get("ta") is None and canvas.getTotalMatrix().hasPerspective():
            from .datadraw import flat
            p, H = st.params, node.scope.H
            reach = (p.get("stroke_width") or 0) + abs(p.get("shadow_x") or 0) + abs(p.get("shadow_y") or 0) + \
                1.5 * (p.get("shadow_blur") or 0)
            st.data["overflow"] = max(st.data.get("overflow", 0), reach * H + 0.3 * st.data["layout"].style.size)
            flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))
            return
        self._draw(canvas, node, st, ctx)

    def _draw(self, canvas, node, st, ctx):
        p, H, lay = st.params, node.scope.H, st.data["layout"]
        if not p.get("path"):
            snap_position(canvas, node, st)
        if p.get("background") and not p.get("path"):
            fill_rect(canvas, snapped(canvas, skia.Rect.MakeWH(st.w, st.h)), p["background"], st.w, st.h, css=True)
        if st.data.get("ta") is not None:
            from .textanim import draw_units
            draw_units(self, canvas, node, st, ctx)
            return
        if p.get("path"):
            self.draw_path(canvas, node, st)
            return
        rn = self.reveal_n(st)
        marks = st.data.get("marks")
        shown = (lambda g: True) if rn is None else (lambda g: g < rn)
        if marks:
            decorate(canvas, lay, marks, p, H, shown)
        shadow, stroke, fill = self.paints(p, st, H)
        if shadow is not None:
            canvas.save()
            canvas.translate(p["shadow_x"] * H, p["shadow_y"] * H)
            T.draw(canvas, lay, shadow, rn)
            canvas.restore()
        if stroke is not None:
            T.draw(canvas, lay, stroke, rn)
        if marks:
            draw_marked(canvas, lay, marks, fill, shown)
        elif fill is not None:
            T.draw(canvas, lay, fill, rn)
        if p.get("caret", "none") != "none":
            n = len(lay.graphemes) if rn is None else rn
            typing = 0 < st.mod["reveal"] < 1
            if caret_on(p, ctx.t, typing):
                draw_caret(canvas, p, lay, n, None)

    def draw_path(self, canvas, node, st, _=None):
        p, H, lay = st.params, node.scope.H, st.data["layout"]
        places = path_places(p, lay, node.scope.W, node.scope.H, st.mod["reveal"])
        ln = lay.lines[0] if lay.lines else None
        if ln is None:
            return
        shadow, stroke, fill = self.paints(p, st, H)
        runs: dict = {}
        for r in ln.runs:
            for k, g in enumerate(r.graphemes):
                pl = places[g]
                if not pl[4]:
                    continue
                m = self.path_matrix(p, pl, H, lay)
                gx = lay.pad + ln.x + r.xs[k] - (lay.gx0[g] + pl[3])
                sx, sy = m.getScaleX(), m.getSkewY()
                tx = m.getTranslateX() + sx * gx - sy * r.ys[k]
                ty = m.getTranslateY() + sy * gx + sx * r.ys[k]
                e = runs.setdefault(id(r.font), (r.font, [], []))
                e[1].append(r.glyphs[k])
                e[2].append(skia.RSXform(sx, sy, tx, ty))
        if not runs:
            return
        b = skia.TextBlobBuilder()
        for font, gl, xf in runs.values():
            b.allocRunRSXform(font, gl, xf)
        tb = b.make()
        if shadow is not None:
            canvas.save()
            canvas.translate(p["shadow_x"] * H, p["shadow_y"] * H)
            T.put(canvas, tb, shadow, lay.size)
            canvas.restore()
        for paint in (stroke, fill):
            if paint is not None:
                T.put(canvas, tb, paint, lay.size)


__all__ = ["Text", "text_of", "style"]
