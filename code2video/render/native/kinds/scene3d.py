from __future__ import annotations

import skia

from ..registry import LayerKind, native_layer
from ..surfaces import image_from_array
from ..three_d.scene import cuts
from ..values import js_round


def scene_layer(node, ctx):
    from ..three_d.client import Scene3DLayer
    lay = node.cache.get("scene3d")
    if lay is None:
        s = ctx.session
        params = {**node.defaults, **(node.layer.get("params") or {})}
        cls = Scene3DLayer
        if params.get("engine") == "raycast":
            from ..three_d.raycast_engine import RaycastLayer as cls
        if params.get("engine") == "blender":
            from ..three_d.blender_engine import BlenderLayer as cls
        lay = cls(params, f"3d scene layer {node.label()}", s.media_path, s.video_frames, node.scope.values, node.path)
        lay.interrupt = s.interrupt
        node.cache["scene3d"] = lay
        if params.get("engine") == "raycast":
            s.ray_layers.append(lay)
        if params.get("engine") == "blender":
            lay.store, lay.shot = s.store, s.shot
    return lay


def exposed(lay, node, st, session):
    key = (id(node), int(st.w), int(st.h), lay.form)
    if key not in session.exposures:
        opened, (t, lay.params) = (m.get(id(node), (st.ct, st.params)) for m in session.shutter)
        session.exposures[key] = lay.frame(t, *key[1:3], opened)
    return session.exposures[key]


@native_layer("scene3d", raw=("objects", "typefaces"))
class Scene3D(LayerKind):
    def steady(self, layer):
        return ("camera",) if cuts(layer) else ()

    def layout(self, node, st, ctx):
        p = st.params
        w, h = max(1, js_round(p["width"] * node.scope.W)), max(1, js_round(p["height"] * node.scope.H))
        lay = scene_layer(node, ctx)
        lay.params = p
        ctx.session.wanted += lay.screens(st.ct)
        if ctx.session.metered is not None:
            ctx.session.metered[id(node)] = (st.ct, p)
        st.anchors = lay.anchors(max(st.ct, 0.0), int(w), int(h))
        return w, h

    def anchor_visible(self, st, name):
        return st.anchors.visible(name)

    def anchor_distance(self, st, name):
        return st.anchors.distance(name)

    def draw(self, canvas, node, st, ctx):
        lay = scene_layer(node, ctx)
        lay.params = st.params
        s = ctx.session
        lay.form = "open" if s.open else "deep" if s.raster.deep else ""
        if lay.exposes and s.shutter and (node.blur or not s.layered):
            rgba = exposed(lay, node, st, s)
        else:
            rgba = lay.frame(st.ct, int(st.w), int(st.h))
        for w in lay.warnings:
            if w not in ctx.session.warnings:
                ctx.session.warnings.append(w)
        canvas.drawImage(image_from_array(rgba, premultiplied=True), 0, 0, skia.SamplingOptions())
