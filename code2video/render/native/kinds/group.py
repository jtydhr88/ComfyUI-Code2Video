from __future__ import annotations

import skia

from ....schema.presets import presets
from .. import compositor
from ..registry import LayerKind, native_layer
from . import layout
from ..surfaces import image_from_array, to_array
from ..values import easing_fn


def fit_scale(fit: str, w: float, h: float, W: float, H: float) -> tuple[float, float]:
    if fit == "none":
        return 1.0, 1.0
    if fit == "fill":
        return W / w, H / h
    k = max(W / w, H / h) if fit == "cover" else min(W / w, H / h)
    return k, k


@native_layer("group", ends=False)
class Group(LayerKind):
    def layout(self, node, st, ctx):
        layout.plan(node, st, ctx)
        return node.scope.W, node.scope.H

    def after_children(self, item, session):
        layout.place(item, session)

    def draw(self, canvas, node, st, ctx):
        pass


@native_layer("precomp", raw=("composition", "values"))
class Precomp(LayerKind):
    def layout(self, node, st, ctx):
        c = st.params["composition"]["canvas"]
        kx, ky = fit_scale(st.params.get("fit", "contain"), c["width"], c["height"], node.scope.W, node.scope.H)
        st.data["fit"] = (kx, ky)
        return c["width"] * kx, c["height"] * ky

    def draw(self, canvas, node, st, ctx):
        pass

    def child_matrix(self, st):
        kx, ky = st.data["fit"]
        return [[kx, 0, 0], [0, ky, 0], [0, 0, 1]]

    def draw_children(self, canvas, item, session, ctx) -> bool:
        canvas.save()
        canvas.clipRect(skia.Rect.MakeWH(item.st.w, item.st.h))
        canvas.scale(*item.st.data["fit"])
        compositor.draw_children(canvas, item.children, session)
        canvas.restore()
        return True


@native_layer("sequence")
class Sequence(LayerKind):
    def layout(self, node, st, ctx):
        return node.scope.W, node.scope.H

    def draw(self, canvas, node, st, ctx):
        pass

    def draw_children(self, canvas, item, session, ctx) -> bool:
        node, st = item.node, item.st
        if not node.seams:
            return False
        trs = presets()["transitions"]
        by_node = {id(it.node): it for it in item.children}
        kids = node.children
        for i in range(len(kids) - 1):
            s = node.seams[i] if i < len(node.seams) else {}
            tr = trs.get(s.get("preset") or "cut") or {}
            a, b = by_node.get(id(kids[i])), by_node.get(id(kids[i + 1]))
            if not tr.get("glsl") or a is None or b is None:
                continue
            from ..gl import fx, transition
            d = max(float(s.get("duration") or 0), 1e-6)
            ez = s.get("easing") if s.get("easing") and s.get("easing") != "auto" else "linear"
            progress = easing_fn(ez)(min(1.0, max(0.0, (st.time - kids[i + 1].start) / d)))
            values = {k: fx.value_of(decl, (s.get("params") or {}).get(k), node.scope.H)
                      for k, decl in (tr.get("params") or {}).items()}
            out = transition.transition(s["preset"], fx.source(tr["glsl"]), self._scene(a, node, session),
                                        self._scene(b, node, session), progress, values)
            canvas.drawImage(image_from_array(out), 0, 0)
            rest = [it for it in item.children if it is not a and it is not b
                    and kids.index(it.node) > i + 1]
            compositor.draw_children(canvas, rest, session)
            return True
        return False

    def _scene(self, item, parent, session):
        surf = session.raster.surface(int(-(-parent.scope.W // 1)), int(-(-parent.scope.H // 1)))
        compositor.draw_item(surf.getCanvas(), item, session)
        session.raster.flush()
        return to_array(surf.makeImageSnapshot())
