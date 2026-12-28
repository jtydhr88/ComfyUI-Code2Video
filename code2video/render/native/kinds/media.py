from __future__ import annotations

import math

import skia

from ..cache import draw_picture, image_file
from ..registry import LayerKind, native_layer
from .mask import matte_frame_path, matte_index

_LUMA_ALPHA = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.299, 0.587, 0.114, 0, 0]
_LUMA_ALPHA_INV = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -0.299, -0.587, -0.114, 0, 1]


def fit_rect(fit: str, w: float, h: float, iw: float, ih: float) -> skia.Rect:
    if fit == "fill":
        dw, dh = w, h
    elif fit == "none":
        dw, dh = iw, ih
    else:
        k = (max if fit == "cover" else min)(w / iw, h / ih)
        dw, dh = iw * k, ih * k
    return skia.Rect.MakeXYWH((w - dw) / 2, (h - dh) / 2, dw, dh)


def draw_box_image(canvas, st, scope, img: skia.Image, matte: tuple | None = None) -> None:
    p, w, h = st.params, st.w, st.h
    rect = fit_rect(p.get("fit", "contain"), w, h, img.width() * scope.px, img.height() * scope.px)
    canvas.save()
    r = p.get("radius", 0) * scope.H
    if r > 0:
        canvas.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeWH(w, h), r, r), doAntiAlias=True)
    else:
        canvas.clipRect(skia.Rect.MakeWH(w, h))
    if matte is None:
        draw_picture(canvas, img, rect)
    else:
        canvas.saveLayer(rect, None)
        draw_picture(canvas, img, rect)
        mp = skia.Paint(ColorFilter=skia.ColorFilters.Matrix(_LUMA_ALPHA_INV if matte[1] else _LUMA_ALPHA))
        mp.setBlendMode(skia.BlendMode.kDstIn)
        draw_picture(canvas, matte[0], rect, mp)
        canvas.restore()
    canvas.restore()


def _box(node, st):
    p = st.params
    return max(p["width"] * node.scope.W, 0), max(p["height"] * node.scope.H, 0)


@native_layer("image", ends=False)
class ImageLayer(LayerKind):
    def layout(self, node, st, ctx):
        return _box(node, st)

    def draw(self, canvas, node, st, ctx):
        draw_box_image(canvas, st, node.scope, image_file(ctx.session.media_path(st.params["src"])))

    def static(self, node):
        return True


def video_frame_index(local: float, vf: dict, loop: bool) -> int:
    idx = math.floor(local * vf["fps"] + 1e-6)
    if loop and vf["count"] > 0:
        idx %= vf["count"]
    return min(max(idx, 0), vf["count"] - 1)


@native_layer("video", ends=False)
class VideoLayer(LayerKind):
    def layout(self, node, st, ctx):
        return _box(node, st)

    def draw(self, canvas, node, st, ctx):
        p = st.params
        vf = ctx.session.video_frames(node.path, p["src"])
        local = max(st.ct, 0)
        img = image_file(vf["path"].format(i=video_frame_index(local, vf, bool(p.get("loop")))))
        mp = st.data.get("matte")
        matte = None
        if mp and mp.get("frames"):
            f = mp["frames"]
            matte = (image_file(matte_frame_path(ctx.session, f, matte_index(local, f, bool(p.get("loop"))))),
                     bool(mp.get("invert")))
        draw_box_image(canvas, st, node.scope, img, matte)
