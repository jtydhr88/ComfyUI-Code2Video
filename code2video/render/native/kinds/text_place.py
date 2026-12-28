from __future__ import annotations

import math
from functools import lru_cache

import skia

from ..paths import svg_path
from ..values import has_anim


def is_ws(g: str) -> bool:
    return g.isspace() if g else True


class PathGeo:
    def __init__(self, d: str, W: float, H: float):
        path = svg_path(d)
        path.transform(skia.Matrix.Scale(W, H))
        self.parts = []
        pm = skia.PathMeasure(path, False)
        k = 0
        while True:
            L = pm.getLength()
            if L > 0:
                m = skia.PathMeasure(path, False)
                for _ in range(k):
                    m.nextContour()
                self.parts.append((L, m))
            k += 1
            if not pm.nextContour():
                break
        self.length = sum(L for L, _ in self.parts)

    def at(self, s: float) -> tuple[float, float, float]:
        acc = 0.0
        for L, m in self.parts:
            if s <= acc + L:
                pos, tan = m.getPosTan(max(s - acc, 0.0))
                return pos.x(), pos.y(), math.degrees(math.atan2(tan.y(), tan.x()))
            acc += L
        if not self.parts:
            return 0.0, 0.0, 0.0
        L, m = self.parts[-1]
        pos, tan = m.getPosTan(L)
        return pos.x(), pos.y(), math.degrees(math.atan2(tan.y(), tan.x()))


@lru_cache(maxsize=64)
def path_geo(d: str, W: float, H: float) -> PathGeo:
    return PathGeo(d, W, H)


def path_places(p: dict, lay, W: float, H: float, reveal: float) -> list:
    geo = path_geo(p["path"], W, H)
    L = geo.length
    width = lay.content_w
    s0 = p["path_offset"] * L
    if p.get("align") == "center":
        s0 -= width / 2
    elif p.get("align") == "right":
        s0 -= width
    n = len(lay.graphemes)
    shown = n if reveal >= 1 else math.floor(n * max(reveal, 0) + 1e-9)
    period = max(L, width)
    out = []
    for i, g in enumerate(lay.graphemes):
        x0, x1 = lay.gx0[i], lay.gx1[i]
        c = s0 + (x0 + x1) / 2
        if p.get("path_loop") and period > 0:
            c = c % period
        hide = i >= shown or is_ws(g) or c < 0 or c > L
        x, y, a = geo.at(min(max(c, 0.0), L))
        out.append((x, y, a, (x1 - x0) / 2, not hide))
    return out


_QUIET = None


def _quiet_presets() -> set:
    global _QUIET
    if _QUIET is None:
        from ....schema.presets import presets
        quiet = {"opacity", "reveal", "blur", "clip_top", "clip_right", "clip_bottom", "clip_left"}
        _QUIET = {k for k, v in presets()["enter_exit"].items() if set(v.get("hidden") or {}) <= quiet and
                  set(v.get("enter") or {}) <= quiet and set(v.get("exit") or {}) <= quiet}
    return _QUIET


def static_place(node) -> bool:
    hit = node.cache.get("static_place")
    if hit is None:
        hit = True
        for e in node.chain:
            k, p = e.get("kind"), e.get("params") or {}
            if k == "transform":
                ok = not has_anim(p)
            elif k in ("enter", "exit"):
                ok = p.get("preset") in _quiet_presets()
            elif k == "animate":
                prop = str(p.get("property", ""))
                ok = prop.startswith("params.") or prop in ("opacity", "transform.opacity", "blend")
            else:
                ok = k in ("textAnimator", "effect", "mask", "videoMatte")
            if not ok:
                hit = False
                break
        node.cache["static_place"] = hit
    return hit


def snap_position(canvas: skia.Canvas, node, st) -> None:
    m = canvas.getTotalMatrix()
    if not m.isTranslate() or not static_place(node):
        return
    W, H = node.scope.W, node.scope.H
    sx, sy = st.data.get("paint_snap") or (0.0, 0.0)
    px, py = (st.tr["x"] + st.mod["dx"]) * W + sx, (st.tr["y"] + st.mod["dy"]) * H + sy
    canvas.translate(round(px) - px, round(py) - py)


def snapped(canvas: skia.Canvas, r: skia.Rect) -> skia.Rect:
    m = canvas.getTotalMatrix()
    if not m.isTranslate():
        return r
    tx, ty = m.getTranslateX(), m.getTranslateY()
    return skia.Rect.MakeLTRB(round(r.left() + tx) - tx, round(r.top() + ty) - ty, round(r.right() + tx) - tx,
                              round(r.bottom() + ty) - ty)
