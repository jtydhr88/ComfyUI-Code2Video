from __future__ import annotations

import math

from ..registry import LayerKind, native_layer
from ..values import easing_fn, is_param_ref
from .chart_axes import cartesian, race, stacked
from .chart_parts import Out, tooltip
from .chart_round import gauge, pie, radar, segments
from .datadraw import clamp01, flat, format_number, num, snap


def mix_data(a: dict, b: dict, k: float) -> dict:
    if k >= 1:
        return b
    la, lb = a.get("labels") or [], b.get("labels") or []
    sa, sb = a.get("series") or [], b.get("series") or []
    n = max(len(la), len(lb))
    pick = (lambda x, y: x if x is not None else y) if k < 0.5 else (lambda x, y: y if y is not None else x)
    labels = [pick(la[i] if i < len(la) else None, lb[i] if i < len(lb) else None) for i in range(n)]
    series = []
    for j in range(max(len(sa), len(sb))):
        x, y = (sa[j] if j < len(sa) else None), (sb[j] if j < len(sb) else None)
        vx, vy = (x or {}).get("values") or [], (y or {}).get("values") or []
        vals = []
        for i in range(n):
            u, v = (vx[i] if i < len(vx) else None), (vy[i] if i < len(vy) else None)
            if not num(u) and not num(v):
                vals.append(None)
                continue
            u, v = (u if num(u) else 0.0), (v if num(v) else 0.0)
            vals.append(u + (v - u) * k)
        series.append({**(pick(x, y) or {}), "values": vals})
    return {"labels": labels, "series": series}


def morph(p: dict, d: dict, t: float) -> dict:
    steps = p.get("steps")
    if not isinstance(steps, list):
        return d
    for s in steps:
        at = s.get("at") if isinstance(s, dict) else None
        if not num(at) or not isinstance(s.get("data"), dict) or t < at:
            break
        du = s.get("duration", 1.0)
        k = easing_fn(s.get("easing") or "easeInOutCubic")(clamp01((t - at) / du)) if num(du) and du > 0 else 1.0
        d = mix_data(d, s["data"], k)
    return d


KINDS = {"pie": pie, "donut": pie, "stacked": stacked, "segments": segments, "gauge": gauge, "radar": radar}


@native_layer("chart", raw=("data", "steps"), ends=False)
class Chart(LayerKind):
    def layout(self, node, st, ctx):
        p, W, H = st.params, node.scope.W, node.scope.H
        w, h, fs = max(1.0, p["width"] * W), max(1.0, p["height"] * H), p["font_size"] * H
        t = ctx.t
        if num(p.get("progress")):
            P = clamp01(p["progress"])
        elif p["entrance"] == "none" or not (p["entrance_duration"] > 0):
            P = 1.0
        else:
            P = easing_fn(p["easing"])(clamp01(t / p["entrance_duration"]))

        def label_of(v, e):
            return format_number(v * e if p["entrance"] == "count" else v, p)
        d = p.get("data") or {"labels": [], "series": []}
        if is_param_ref(d):
            d = node.scope.values[d["$param"]]
        d = morph(p, d, t)
        p["_hl"] = {"i": p["highlight"], "j": p["highlight_series"],
                    "k": easing_fn("easeOutCubic")(clamp01((t - p["highlight_at"]) / 0.3))} \
            if p["highlight"] >= 0 else None
        o = Out(p, fs)
        if p["chart"] == "race":
            race(o, p, d, w, h, P, label_of, max(t, 0))
        else:
            KINDS.get(p["chart"], cartesian)(o, p, d, w, h, P, label_of)
        p["_tip"] = o.tips.get(f"tip{p['_hl']['j']}_{p['_hl']['i']}") if p["_hl"] and p["_hl"]["k"] > 0 else None
        for name, a in o.tips.items():
            o.anchors[name] = {"x": a["x"], "y": a["y"], "w": 0.0, "h": 0.0}
        tooltip(o, p)
        st.anchors.update(o.anchors)
        st.data["ops"] = o.ops
        st.data["overflow"] = math.ceil(fs * 6) if p["chart"] == "radar" or p["highlight"] >= 0 else fs * 2
        return w, h

    def draw(self, canvas, node, st, ctx):
        flat(canvas, st, ctx.session, lambda c: self._draw(c, node, st, ctx))

    def _draw(self, canvas, node, st, ctx):
        snap(canvas, st)
        for op in st.data["ops"]:
            op(canvas)
