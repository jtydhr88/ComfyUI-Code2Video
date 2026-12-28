from __future__ import annotations

import math
from functools import lru_cache

import skia

from ....schema.timing import matte_sources
from .. import compositor
from ..cache import image_file
from ..evaluate import evaluate_list
from ..gl import fx
from ..paths import svg_path
from ..registry import ChainKind, native_chain
from ..tree import build, content_end

_MASK_SKSL = """
uniform shader src; uniform shader m; uniform float luma; uniform float inv;
half4 main(float2 p) {
  half4 c = m.eval(p);
  float a = luma > 0.5 ? dot(float3(c.rgb), float3(0.2126, 0.7152, 0.0722)) : float(c.a);
  if (inv > 0.5) a = 1.0 - a;
  return src.eval(p) * half(a);
}
"""


MASK_GLSL = """vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 m = texture2D(u_mask, uv);
  float a = u_mode == 1 ? luminance(m.a > 0.0 ? m.rgb / m.a : vec3(0.0)) * m.a : m.a;
  if (u_invert) a = 1.0 - a;
  return texture2D(tex, uv) * a;
}"""
MASK_PARAMS = {"mode": {"type": "enum", "options": ["alpha", "luma"]}, "invert": {"type": "bool"}}


@lru_cache(maxsize=1)
def _effect() -> skia.RuntimeEffect:
    return skia.RuntimeEffect.MakeForShader(_MASK_SKSL)


def apply_mask(img: skia.Image, mask: skia.Image, luma: bool, invert: bool, session) -> skia.Image:
    b = skia.RuntimeShaderBuilder(_effect())
    near = skia.SamplingOptions()
    b.setChild("src", img.makeShader(skia.TileMode.kDecal, skia.TileMode.kDecal, near))
    b.setChild("m", mask.makeShader(skia.TileMode.kDecal, skia.TileMode.kDecal, near))
    b.setUniform("luma", 1.0 if luma else 0.0)
    b.setUniform("inv", 1.0 if invert else 0.0)
    surf = session.raster.surface(img.width(), img.height())
    p = skia.Paint(Shader=b.makeShader())
    p.setBlendMode(skia.BlendMode.kSrc)
    surf.getCanvas().drawRect(skia.Rect.MakeWH(img.width(), img.height()), p)
    return surf.makeImageSnapshot()


def shape_path(p: dict, w: float, h: float, H: float) -> skia.Path:
    cx, cy, bw, bh = p["x"] * w, p["y"] * h, p["width"] * w, p["height"] * h
    kind = p.get("shape", "rect")
    local = skia.Path()
    if kind == "ellipse":
        local.addOval(skia.Rect.MakeLTRB(-max(bw / 2, 0), -max(bh / 2, 0), max(bw / 2, 0), max(bh / 2, 0)))
    elif kind == "path":
        local = svg_path(p.get("path") or "")
        local.transform(skia.Matrix.Translate(-bw / 2, -bh / 2).preScale(bw, bh))
    else:
        r = min(p["radius"] * H, bw / 2, bh / 2) if kind == "roundedRect" else 0
        rect = skia.Rect.MakeXYWH(-bw / 2, -bh / 2, bw, bh)
        if r > 0:
            local.addRRect(skia.RRect.MakeRectXY(rect, r, r))
        else:
            local.addRect(rect)
    m = skia.Matrix.Translate(cx, cy)
    m.preRotate(p.get("rotation") or 0)
    local.transform(m)
    return local


def _paint(feather: float) -> skia.Paint:
    paint = skia.Paint(AntiAlias=True, Color=skia.ColorWHITE)
    if feather > 0:
        paint.setImageFilter(skia.ImageFilters.Blur(feather, feather))
    return paint


def _surface_like(img: skia.Image, session) -> skia.Surface:
    return session.raster.surface(img.width(), img.height())


def mask_image(p: dict, st, H: float, session, w: int, h: int, pad: float) -> skia.Image:
    surf = session.raster.surface(w, h)
    c = surf.getCanvas()
    c.translate(pad, pad)
    paint = _paint(p["feather"] * H)
    if p["mode"] == "image":
        if p.get("src"):
            c.drawImageRect(image_file(session.media_path(p["src"])), skia.Rect.MakeWH(st.w, st.h),
                            skia.SamplingOptions(skia.FilterMode.kLinear), paint)
    else:
        c.drawPath(shape_path(p, st.w, st.h, H), paint)
    return surf.makeImageSnapshot()


def box_mask_op(p: dict):
    def op(img, pad, item, session):
        m = mask_image(p, item.st, item.node.scope.H, session, img.width(), img.height(), pad)
        return apply_mask(img, m, p["matte"] == "luma", bool(p["invert"]), session), pad
    return op


def box_mask_step(p: dict, st, session):
    def step(w, h, H):
        pad = (w - max(1, math.ceil(st.w))) / 2
        img = mask_image(p, st, H, session, w, h, pad)
        session.raster.flush()
        return {"key": "#mask", "params": MASK_PARAMS, "passes": fx.split_passes(MASK_GLSL), "pad": 0, "images": {},
                "values": {"mode": 1 if p["matte"] == "luma" else 0, "invert": bool(p["invert"])}, "time": None,
                "inline": None, "mask": img.toarray(colorType=skia.ColorType.kRGBA_8888_ColorType,
                                                    alphaType=skia.AlphaType.kPremul_AlphaType)}
    return step


def matte_op(p: dict, mattes: list):
    def op(img, pad, item, session):
        surf = _surface_like(img, session)
        c = surf.getCanvas()
        inv = skia.Matrix()
        if mattes and compositor.matrix(item).invert(inv):
            c.translate(pad, pad)
            c.concat(inv)
            compositor.draw_children(c, mattes, session)
        return apply_mask(img, surf.makeImageSnapshot(), p["matte"] == "luma", bool(p["invert"]), session), pad
    return op


@native_chain("mask", raw=("source",))
class Mask(ChainKind):
    def apply(self, st, p, ctx, r):
        if p["mode"] != "layer":
            q = dict(p)
            st.effects.append({"_step": box_mask_step(q, st, ctx.session), "_op": box_mask_op(q)})
            return
        node = ctx.node
        if "mattes" not in node.cache:
            sources = matte_sources(node.layer)
            end = content_end(node.chain, node.scope, node.start, node.end) if node.remapped else node.end
            built = build(sources, node.scope, node.p_start, end, node.path + "/m", None, node)
            node.cache["mattes"] = {id(s): [n] for s, n in zip(sources, built)}
        vf = (node.start + st.ct) * node.scope.fps if node.remapped else ctx.time * node.scope.fps
        mattes = evaluate_list(ctx.session, node.cache["mattes"][id(r["entry"]["params"]["source"])], vf if ctx.shot is None else ctx.shot,
                               ctx.parent_state, sub=None if ctx.shot is None else vf)
        st.data.setdefault("mattes", []).extend(mattes)
        st.pixel_ops.append(matte_op(dict(p), mattes))


@native_chain("videoMatte")
class VideoMatte(ChainKind):
    def apply(self, st, p, ctx, r):
        st.data["matte"] = p


def matte_frame_path(session, frames: dict, idx: int) -> str:
    rel = frames["url"].split("/vf/", 1)[1].format(i=idx)
    return str(session.prepared.assets["vf"] / rel)


def matte_index(local: float, frames: dict, loop: bool) -> int:
    idx = math.floor(local * frames["fps"] + 1e-6)
    if loop and frames["count"] > 0:
        idx %= frames["count"]
    return min(max(idx, 0), frames["count"] - 1)
