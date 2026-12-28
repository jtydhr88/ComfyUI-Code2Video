from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable

import numpy as np
import skia

from ...schema.constants import BLEND_CSS, BLEND_GLSL
from .evaluate import Ctx, Item, State

SKIA_BLEND = {"normal": skia.BlendMode.kSrcOver, "multiply": skia.BlendMode.kMultiply,
              "screen": skia.BlendMode.kScreen, "overlay": skia.BlendMode.kOverlay,
              "darken": skia.BlendMode.kDarken, "lighten": skia.BlendMode.kLighten,
              "color-dodge": skia.BlendMode.kColorDodge, "color-burn": skia.BlendMode.kColorBurn,
              "hard-light": skia.BlendMode.kHardLight, "soft-light": skia.BlendMode.kSoftLight,
              "difference": skia.BlendMode.kDifference, "exclusion": skia.BlendMode.kExclusion,
              "hue": skia.BlendMode.kHue, "saturation": skia.BlendMode.kSaturation, "color": skia.BlendMode.kColor,
              "luminosity": skia.BlendMode.kLuminosity, "plus-lighter": skia.BlendMode.kPlus}

HOOKS: dict[str, Callable] = {}


def blend_name(st: State) -> str:
    b = st.tr.get("blend") or "normal"
    return b if b in BLEND_GLSL else BLEND_CSS.get(b, "normal")


def is_shader_blend(name: str) -> bool:
    return name in BLEND_GLSL


@lru_cache(maxsize=16)
def _blend_effect(name: str) -> skia.RuntimeEffect:
    src = ("uniform shader src; uniform shader dst;\n"
           f"float B(float i, float l) {{ {BLEND_GLSL[name]} }}\n"
           "half4 main(float2 p) {\n"
           "  float4 s = float4(src.eval(p)); float4 d = float4(dst.eval(p));\n"
           "  float3 cs = s.a > 0.0 ? s.rgb / s.a : float3(0.0);\n"
           "  float3 cb = d.a > 0.0 ? d.rgb / d.a : float3(0.0);\n"
           "  float3 m = clamp(float3(B(cb.r, cs.r), B(cb.g, cs.g), B(cb.b, cs.b)), 0.0, 1.0);\n"
           "  float3 rgb = s.rgb * (1.0 - d.a) + d.rgb * (1.0 - s.a) + s.a * d.a * m;\n"
           "  return half4(half3(rgb), half(s.a + d.a * (1.0 - s.a)));\n"
           "}\n")
    return skia.RuntimeEffect.MakeForShader(src)


def clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _t(m, x, y, z):
    t = np.eye(4)
    t[:3, 3] = (x, y, z)
    return m @ t


def _rot(axis: int, deg: float):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    r = np.eye(4)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    r[i, i], r[i, j], r[j, i], r[j, j] = c, -s, s, c
    return r


def matrix(item: Item) -> skia.Matrix:
    st, n = item.st, item.node
    tr, mod, W, H = st.tr, st.mod, n.scope.W, n.scope.H
    ax, ay = tr["anchor"]
    sx, sy = tr["scale"] if isinstance(tr["scale"], list) else (tr["scale"], tr["scale"])
    px, py = (tr["x"] + mod["dx"]) * W, (tr["y"] + mod["dy"]) * H
    if not (tr.get("perspective", 0) > 0 or tr.get("rotation_x") or tr.get("rotation_y")):
        r = math.radians(tr["rotation"] + mod["rotation"])
        c, s = math.cos(r), math.sin(r)
        a, d = sx * mod["scale"], sy * mod["scale"]
        m00, m01, m10, m11 = c * a, -s * d, s * a, c * d
        x0, y0 = -ax * st.w, -ay * st.h
        if snap := st.data.get("paint_snap"):
            px, py = px + snap[0], py + snap[1]
        return skia.Matrix.MakeAll(m00, m01, px + m00 * x0 + m01 * y0, m10, m11, py + m10 * x0 + m11 * y0, 0, 0, 1)
    m = _t(np.eye(4), px, py, 0)
    if tr.get("perspective", 0) > 0:
        p = np.eye(4)
        p[3, 2] = -1 / (tr["perspective"] * W)
        m = m @ p
    if tr.get("rotation_x"):
        m = m @ _rot(0, tr["rotation_x"])
    if tr.get("rotation_y"):
        m = m @ _rot(1, tr["rotation_y"])
    m = m @ _rot(2, tr["rotation"] + mod["rotation"])
    m = m @ np.diag([sx * mod["scale"], sy * mod["scale"], 1, 1])
    m = _t(m, -ax * st.w, -ay * st.h, 0)
    f = m[np.ix_([0, 1, 3], [0, 1, 3])]
    return skia.Matrix.MakeAll(*f.ravel().tolist())


def content_bounds(item: Item) -> tuple[float, float, float, float] | None:
    out = None
    for c in item.children:
        b = content_bounds(c) if c.node.kind == "group" else (0.0, 0.0, c.st.w, c.st.h)
        if b is None:
            continue
        r = matrix(c).mapRect(skia.Rect.MakeLTRB(*b))
        out = (r.left(), r.top(), r.right(), r.bottom()) if out is None else \
            (min(out[0], r.left()), min(out[1], r.top()), max(out[2], r.right()), max(out[3], r.bottom()))
    return out


def compose(filters) -> skia.ImageFilter | None:
    out = None
    for f in filters:
        if f is not None:
            out = f if out is None else skia.ImageFilters.Compose(f, out)
    return out


def ctx_of(item: Item, session) -> Ctx:
    st = item.st
    return Ctx(session, item.node, st.frame, st.time, st.ct, st)


def draw_children(canvas: skia.Canvas, items: list[Item], session, surface: skia.Surface | None = None) -> None:
    if f := HOOKS.get("siblings"):
        items = f(items)
    modes = [blend_name(it.st) for it in items]
    shader = any(is_shader_blend(m) for m in modes)
    if all(m == "normal" for m in modes) or (surface is not None and not shader):
        for it in items:
            draw_item(canvas, it, session)
        return
    if not shader:
        canvas.saveLayer(None, None)
        for it in items:
            draw_item(canvas, it, session)
        canvas.restore()
        return
    own = surface is None
    if own:
        size = canvas.getBaseLayerSize()
        surface = session.raster.surface(size.width(), size.height())
        surface.getCanvas().setMatrix(canvas.getTotalMatrix())
    sc = surface.getCanvas()
    for it, m in zip(items, modes):
        if not is_shader_blend(m):
            draw_item(sc, it, session)
            continue
        size = sc.getBaseLayerSize()
        layer = session.raster.surface(size.width(), size.height())
        layer.getCanvas().setMatrix(sc.getTotalMatrix())
        draw_item(layer.getCanvas(), it, session, blend="normal")
        b = skia.RuntimeShaderBuilder(_blend_effect(m))
        nearest = skia.SamplingOptions()
        b.setChild("src", layer.makeImageSnapshot().makeShader(skia.TileMode.kDecal, skia.TileMode.kDecal, nearest))
        b.setChild("dst", surface.makeImageSnapshot().makeShader(skia.TileMode.kDecal, skia.TileMode.kDecal, nearest))
        sc.save()
        sc.resetMatrix()
        p = skia.Paint(Shader=b.makeShader())
        p.setBlendMode(skia.BlendMode.kSrc)
        sc.drawRect(skia.Rect.MakeWH(size.width(), size.height()), p)
        sc.restore()
    if own:
        canvas.save()
        canvas.resetMatrix()
        canvas.drawImage(surface.makeImageSnapshot(), 0, 0)
        canvas.restore()


def content_image(item: Item, session, pad: int, pre: list | None = None) -> skia.Image:
    st = item.st
    cw, ch = max(1, math.ceil(st.w)) + 2 * pad, max(1, math.ceil(st.h)) + 2 * pad
    surf = session.raster.surface(cw, ch)
    c = surf.getCanvas()
    c.translate(pad, pad)
    if pre:
        c.saveLayer(None, skia.Paint(ImageFilter=compose(pre)))
    draw_content(c, item, session)
    if pre:
        c.restore()
    return surf.makeImageSnapshot()


def _share(k: float) -> skia.Paint:
    return skia.Paint(BlendMode=skia.BlendMode.kPlus, ColorFilter=skia.ColorFilters.Matrix(
        [1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, k, 0]))


def draw_blurred(canvas: skia.Canvas, items: list[Item], session, blend: str | None) -> None:
    size = canvas.getBaseLayerSize()
    w, h = size.width(), size.height()
    n, step = len(session.blur), max(8, math.isqrt(len(session.blur)))
    acc, part = (session.raster.surface(w, h, skia.ColorType.kRGBA_F16_ColorType) for _ in range(2))
    sample = session.raster.surface(w, h)
    sc = sample.getCanvas()
    for k in range(0, len(items), step):
        part.getCanvas().clear(skia.ColorTRANSPARENT)
        for it in items[k:k + step]:
            sc.clear(skia.ColorTRANSPARENT)
            sc.setMatrix(canvas.getTotalMatrix())
            draw_item(sc, it, session, "normal")
            part.getCanvas().drawImage(sample.makeImageSnapshot(), 0, 0, skia.SamplingOptions(), _share(1 / step))
        acc.getCanvas().drawImage(part.makeImageSnapshot(), 0, 0, skia.SamplingOptions(), _share(step / n))
    blend = blend or blend_name(items[0].st)
    canvas.save()
    canvas.resetMatrix()
    canvas.drawImage(acc.makeImageSnapshot(), 0, 0, skia.SamplingOptions(),
                     skia.Paint(BlendMode=SKIA_BLEND["normal" if is_shader_blend(blend) else blend]))
    canvas.restore()


def draw_item(canvas: skia.Canvas, item: Item, session, blend: str | None = None) -> None:
    if (subs := session.blurred.pop(id(item.node), None)) is not None:
        return draw_blurred(canvas, subs, session, blend)
    st, n = item.st, item.node
    w, h = st.w, st.h
    tr, mod = st.tr, st.mod
    opacity = clamp01(tr["opacity"] * mod["opacity"])
    if opacity <= 0:
        return
    blend = blend or blend_name(st)
    if is_shader_blend(blend):
        blend = "normal"
    canvas.save()
    canvas.concat(matrix(item))
    clip = [mod["clip_top"], mod["clip_right"], mod["clip_bottom"], mod["clip_left"]]
    if any(v > 0 for v in clip):
        scene = n.parent is not None and n.parent.kind == "sequence"
        L, T, R, B = (content_bounds(item) or (0, 0, 0, 0)) if n.kind == "group" and not scene else (0, 0, w, h)
        bw, bh = R - L, B - T
        x0, y0 = L + clip[3] * bw if clip[3] > 0 else 0, T + clip[0] * bh if clip[0] > 0 else 0
        x1, y1 = R - clip[1] * bw if clip[1] > 0 else w, B - clip[2] * bh if clip[2] > 0 else h
        canvas.clipRect(skia.Rect.MakeLTRB(x0, y0, x1, y1), doAntiAlias=True)
    paint = skia.Paint()
    paint.setAlphaf(opacity)
    paint.setBlendMode(SKIA_BLEND[blend])
    after = list(st.image_filters)
    if mod["blur"] > 0:
        r = mod["blur"] * n.scope.H
        after.append(skia.ImageFilters.Blur(r, r))
    pre, gl, post = HOOKS["effects"](item, session) if st.effects else ([], [], [])
    if gl or st.pixel_ops:
        pad = 0
        if gl:
            img, pad = HOOKS["effects_gl"](item, session, gl, pre)
            pre = []
        else:
            img = content_image(item, session, 0, pre)
        for op in st.pixel_ops:
            img, pad = op(img, pad, item, session)
        filt = compose([*post, *after])
        if filt:
            paint.setImageFilter(filt)
        canvas.drawImage(img, -pad, -pad, skia.SamplingOptions(skia.FilterMode.kLinear), paint)
        canvas.restore()
        return
    filters = [*pre, *post, *after]
    if filters:
        paint.setImageFilter(compose(filters))
    layer = opacity < 1 or blend != "normal" or bool(filters)
    if layer:
        m = max(0.05 * n.scope.H, st.data.get("overflow", 0)) + 3 * mod["blur"] * n.scope.H
        bounded = not n.children and not filters
        canvas.saveLayer(skia.Rect.MakeLTRB(-m, -m, w + m, h + m) if bounded else None, paint)
    draw_content(canvas, item, session)
    if layer:
        canvas.restore()
    canvas.restore()


def draw_content(canvas: skia.Canvas, item: Item, session) -> None:
    n = item.node
    ctx = ctx_of(item, session)
    n.impl.draw(canvas, n, item.st, ctx)
    if item.children:
        if not n.impl.draw_children(canvas, item, session, ctx):
            draw_children(canvas, item.children, session)
