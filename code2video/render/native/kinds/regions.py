from __future__ import annotations

import skia

from ..paths import svg_path
from ..registry import LayerKind, native_layer
from ..values import easing_fn, lerp
from .datadraw import clamp01, flat, num, paint_of, snap, stroke_paint


def region_state(p: dict, t: float) -> tuple[dict, dict]:
    ids = [s["id"] for s in p.get("shapes") or []]
    fill, op = dict.fromkeys(ids, p["fill"]), dict.fromkeys(ids, 1.0)
    for s in p.get("steps") or []:
        at = s.get("at") if isinstance(s, dict) else None
        if not num(at) or t < at:
            break
        du = s.get("duration", 0.5)
        k = easing_fn(s.get("easing") or "easeInOutCubic")(clamp01((t - at) / du)) if num(du) and du > 0 else 1.0
        for i, c in (s.get("fill") or {}).items():
            if i in fill:
                fill[i] = c if k >= 1 else lerp(fill[i], c, k)
        for i, v in (s.get("opacity") or {}).items():
            if i in op:
                op[i] = op[i] + (float(v) - op[i]) * k
    return fill, op


@native_layer("regions", raw=("shapes", "steps", "view_box"))
class Regions(LayerKind):
    def layout(self, node, st, ctx):
        p, W, H = st.params, node.scope.W, node.scope.H
        w, h = max(1.0, p["width"] * W), max(1.0, p["height"] * H)
        vx, vy, vw, vh = p.get("view_box") or [0.0, 0.0, 1.0, 1.0]
        key = (w, h, vx, vy, vw, vh)
        cache = node.cache.get("regions")
        if cache is None or cache[0] != key:
            m = skia.Matrix.Scale(w / vw, h / vh)
            m.preTranslate(-vx, -vy)
            paths = []
            for s in p.get("shapes") or []:
                path = svg_path(s["d"])
                path.transform(m)
                paths.append((s["id"], path))
            cache = node.cache["regions"] = (key, paths)
        fill, op = region_state(p, ctx.t)
        for rid, path in cache[1]:
            r = path.computeTightBounds()
            st.anchors[f"region_{rid}"] = {"x": r.centerX(), "y": r.centerY(), "w": r.width(), "h": r.height()}
        st.data.update(paths=cache[1], fill=fill, op=op)
        return w, h

    def draw(self, canvas, node, st, ctx):
        flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))

    def _draw(self, canvas, node, st, ctx):
        p, d = st.params, st.data
        snap(canvas, st)
        canvas.save()
        canvas.clipRect(skia.Rect.MakeWH(st.w, st.h), doAntiAlias=True)
        sw = p["stroke_width"] * node.scope.H
        sp = stroke_paint(p["stroke_color"], sw, 1, "round", "round") if p.get("stroke_color") and sw > 0 else None
        for rid, path in d["paths"]:
            a = clamp01(d["op"][rid])
            if a > 0:
                canvas.drawPath(path, paint_of(d["fill"][rid], a))
            if sp is not None:
                canvas.drawPath(path, sp)
        canvas.restore()
