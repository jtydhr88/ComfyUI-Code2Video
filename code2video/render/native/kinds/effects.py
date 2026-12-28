from __future__ import annotations

import base64
import hashlib
import io
import math

import numpy as np
import skia
from PIL import Image

from .. import compositor, lens_film
from ..errors import NotCovered
from ..evaluate import Item
from ..gl import fx
from ..gl.context import ShaderError, compile_error
from ..registry import ChainKind, LayerKind, native_chain, native_layer
from ..surfaces import image_from_array, to_array
from ..values import has_anim, js_round, parse_color, resolve_params


@native_chain("effect", sparse=False, ends=False)
class Effect(ChainKind):
    def apply(self, st, p, ctx, r):
        hold = p.get("hold") or 0
        if hold > 0:
            fps = ctx.fps
            lf = js_round(ctx.t * fps)
            back = lf - math.floor(lf / hold) * hold
            f = ctx.frame - back
            raw = {k: v for k, v in (r["entry"].get("params") or {}).items() if has_anim(v)}
            again = resolve_params(raw, {}, ctx.t - back / fps, ctx.node.scope.values)
            p["_held"] = {"time": f / fps, "frame": f, "params": {**p, **again}}
        st.effects.append(p)


@native_chain("lensFilm", ends=False)
class LensFilm(ChainKind):
    def apply(self, st, p, ctx, r):
        if not lens_film.rests(p):
            st.effects.append({"_film": p})


def custom_def(p: dict) -> dict:
    s = p.get("shader")
    if not isinstance(s, dict) or not isinstance(s.get("glsl"), str):
        raise ValueError("effect custom: shader.glsl is missing")
    return {"params": s.get("params") or {}, "inline": s["glsl"], "pad": s.get("pad") or {}}


def effect_def(p: dict) -> dict:
    if p.get("name") == "custom":
        return custom_def(p)
    d = fx.catalogue().get(p.get("name"))
    if d is None:
        raise ValueError(f"unknown effect: {p.get('name')}")
    return d


def _param_values(d: dict, p: dict) -> dict:
    return {k: (p.get(k) if p.get(k) is not None else dd.get("default")) for k, dd in (d.get("params") or {}).items()}


def _matrix_filter(m20, crop=None) -> skia.ImageFilter:
    return skia.ImageFilters.ColorFilter(skia.ColorFilters.Matrix([float(x) for x in m20]), None, crop)


def svg_filter(d: dict, p: dict, H: float, w: float, h: float) -> skia.ImageFilter:
    v = _param_values(d, p)
    region = skia.Rect.MakeXYWH(-0.2 * w, -0.2 * h, 1.4 * w, 1.4 * h)
    crop = region.roundOut()
    if d["svg"] == "colorMatrix":
        m = list(v["matrix"] or [])
        return _matrix_filter((m + [0] * 20)[:20], crop)
    fr = float(v["frequency"]) / H
    octaves, seed = int(v["octaves"]), float(v["seed"])
    make = skia.PerlinNoiseShader.MakeTurbulence if v["noise"] == "turbulence" else \
        skia.PerlinNoiseShader.MakeFractalNoise
    rec = skia.PictureRecorder()
    rec.beginRecording(region).drawRect(region, skia.Paint(Shader=make(fr, fr, octaves, seed)))
    noise = skia.ImageFilters.Picture(rec.finishRecordingAsPicture(), region)
    return skia.ImageFilters.DisplacementMap(skia.ColorChannel.kR, skia.ColorChannel.kG, float(v["amount"]) * H,
                                             noise, skia.ImageFilters.Offset(0, 0), crop)


def css_filter(d: dict, p: dict, H: float, w: float = 0, h: float = 0) -> skia.ImageFilter:
    if d.get("svg"):
        return svg_filter(d, p, H, w, h)
    v = _param_values(d, p)
    fn = d["css"].split("(", 1)[0]
    a = float(v.get("amount", 0) or 0)
    if fn == "blur":
        r = float(v["radius"]) * H
        return skia.ImageFilters.Blur(r, r)
    if fn == "drop-shadow":
        c = parse_color(v["color"]) or (0, 0, 0, 1)
        s = float(v["blur"]) * H
        return skia.ImageFilters.DropShadow(float(v["x"]) * H, float(v["y"]) * H, s, s,
                                            skia.ColorSetARGB(round(c[3] * 255), *map(int, c[:3])))
    if fn == "hue-rotate":
        t = math.radians(float(v["angle"]))
        c, s = math.cos(t), math.sin(t)
        m = [0.213 + c * 0.787 - s * 0.213, 0.715 - c * 0.715 - s * 0.715, 0.072 - c * 0.072 + s * 0.928,
             0.213 - c * 0.213 + s * 0.143, 0.715 + c * 0.285 + s * 0.140, 0.072 - c * 0.072 - s * 0.283,
             0.213 - c * 0.213 - s * 0.787, 0.715 - c * 0.715 + s * 0.715, 0.072 + c * 0.928 + s * 0.072]
    elif fn == "saturate":
        m = [0.213 + 0.787 * a, 0.715 - 0.715 * a, 0.072 - 0.072 * a, 0.213 - 0.213 * a, 0.715 + 0.285 * a,
             0.072 - 0.072 * a, 0.213 - 0.213 * a, 0.715 - 0.715 * a, 0.072 + 0.928 * a]
    elif fn == "grayscale":
        k = 1 - min(a, 1)
        m = [0.2126 + 0.7874 * k, 0.7152 - 0.7152 * k, 0.0722 - 0.0722 * k, 0.2126 - 0.2126 * k,
             0.7152 + 0.2848 * k, 0.0722 - 0.0722 * k, 0.2126 - 0.2126 * k, 0.7152 - 0.7152 * k, 0.0722 + 0.9278 * k]
    elif fn == "sepia":
        k = 1 - min(a, 1)
        m = [0.393 + 0.607 * k, 0.769 - 0.769 * k, 0.189 - 0.189 * k, 0.349 - 0.349 * k, 0.686 + 0.314 * k,
             0.168 - 0.168 * k, 0.272 - 0.272 * k, 0.534 - 0.534 * k, 0.131 + 0.869 * k]
    elif fn in ("brightness", "contrast", "invert"):
        a = min(a, 1) if fn == "invert" else a
        sl, ic = {"brightness": (a, 0), "contrast": (a, 0.5 - 0.5 * a), "invert": (1 - 2 * a, a)}[fn]
        return _matrix_filter([sl, 0, 0, 0, ic, 0, sl, 0, 0, ic, 0, 0, sl, 0, ic, 0, 0, 0, 1, 0])
    else:
        raise NotCovered(f"CSS filter {fn} is not drawn by the native backend")
    return _matrix_filter([*m[0:3], 0, 0, *m[3:6], 0, 0, *m[6:9], 0, 0, 0, 0, 0, 1, 0])


def _is_gl(e: dict) -> bool:
    return "_step" in e or "_film" in e or fx.is_gl(effect_def(e))


def plan(item, session) -> tuple[list, list, list]:
    st, H = item.st, item.node.scope.H
    effects = st.effects
    if all("_op" in e for e in effects):
        if not st.data.get("masks_as_ops"):
            st.data["masks_as_ops"] = True
            st.pixel_ops[:0] = [e["_op"] for e in effects]
        return [], [], []
    gl_at = [i for i, e in enumerate(effects) if _is_gl(e)]

    def css(es):
        return [css_filter(effect_def(e), e, H, st.w, st.h) for e in es]
    if item.node.kind == "adjustment":
        return ([], list(effects), []) if gl_at else (css(effects), [], [])
    if not gl_at:
        return css(effects), [], []
    return css(effects[:gl_at[0]]), effects[gl_at[0]:gl_at[-1] + 1], css(effects[gl_at[-1] + 1:])


def _pre_pad(item) -> float:
    st, H = item.st, item.node.scope.H
    out = 0.0
    for e in st.effects:
        if _is_gl(e):
            break
        out += fx.pad_of(effect_def(e), e, H)
    return out


def _image_loader(session, ref: str):
    def load():
        if ref.startswith("data:"):
            raw = base64.b64decode(ref.split(",", 1)[1])
            pil = Image.open(io.BytesIO(raw))
        else:
            pil = Image.open(session.media_path(ref))
        a = np.asarray(pil.convert("RGBA"), np.float32)
        a[..., :3] *= a[..., 3:4] / 255.0
        return np.rint(a).astype(np.uint8)
    return load


def build_step(e: dict, item, session, w: int, h: int) -> dict:
    H = item.node.scope.H
    if "_step" in e:
        return e["_step"](w, h, H)
    d = effect_def(e)
    held = e.get("_held")
    p = held["params"] if held else e
    if d.get("inline") is not None:
        key, text = "custom:" + hashlib.sha1(d["inline"].encode()).hexdigest()[:16], d["inline"]
    elif d.get("file"):
        key, text = e["name"], fx.source(d["file"])
    else:
        raise ValueError(f"effect {e['name']} has no WebGL version")
    images = {}
    for n, dd in (d.get("params") or {}).items():
        if dd.get("type") != "image":
            continue
        ref = p.get(n) if p.get(n) is not None else dd.get("default")
        if not ref:
            raise ValueError(f"effect {e['name']}: image param {n} has no picture")
        images["u_" + n] = (hashlib.sha1(ref.encode()).hexdigest(), _image_loader(session, ref))
    return {"key": key, "params": d.get("params") or {}, "values": fx.values_of(d, p, H),
            "pad": fx.pad_of(d, p, H), "passes": fx.split_passes(text), "images": images,
            "time": (held["time"], held["frame"]) if held else None, "inline": d.get("inline")}


def _run(img: np.ndarray, steps: list, item) -> np.ndarray:
    try:
        return fx.run_chain(img, steps, item.st.time, item.st.frame)
    except ShaderError as e:
        for s in steps:
            if s.get("inline") is not None and s["key"] in str(e):
                orig = any(o for o, _ in s["passes"])
                raise ValueError(compile_error(e, s["inline"], fx.preamble_lines(s["params"], orig),
                                               f"{item.node.label()}: custom effect")) from None
        raise ValueError(f"{item.node.label()}: {e}") from None


def _scenes(item):
    if item.node.kind == "scene3d":
        yield item
    for c in item.children:
        yield from _scenes(c)


def film_pad(item, p: dict) -> float:
    st, scope = item.st, item.node.scope
    return 0 if st.w >= scope.W and st.h >= scope.H else min(lens_film.reach(p) * st.h, max(scope.W, scope.H))


def run_film(shown, light, p: dict, item, pad: int):
    from ..raycast import api
    scene = next((s.st.params["tone_mapping"] for s in _scenes(item)), "none")
    display = scene if p["tone_mapping"] == "scene" else p["tone_mapping"]
    return lens_film.developed(shown, light, p, item.st.h, round(item.st.own), scene, display, pad, api().device)


def shown_and_light(item, session, pad: int, pre: list) -> list[np.ndarray]:
    blurred, out = session.blurred, []
    for on in (False, True) if any(_scenes(item)) else (False,):
        session.blurred = dict(blurred)
        with session.light(on):
            img = compositor.content_image(item, session, pad, pre)
            session.raster.flush()
        out.append(to_array(img))
    return out


def run_gl(item, session, entries: list, pre: list) -> tuple[skia.Image, int]:
    films = [e["_film"] for e in entries if "_film" in e]
    probe = [build_step(e, item, session, 0, 0) for e in entries if "_step" not in e and "_film" not in e]
    pad = 0 if item.node.kind == "adjustment" else math.ceil(sum([s["pad"] for s in probe] + [film_pad(item, p) for p in films])) + \
        math.ceil(_pre_pad(item))
    if films:
        arrs = shown_and_light(item, session, pad, pre)
    else:
        img = compositor.content_image(item, session, pad, pre)
        session.raster.flush()
        arrs = [to_array(img)]
    h, w = arrs[0].shape[:2]
    it, steps = iter(probe), []
    for e in entries:
        if "_film" in e:
            arrs = [_run(a, steps, item) for a in arrs]
            arrs, steps = [run_film(arrs[0], arrs[-1], e["_film"], item, pad)], []
        else:
            steps.append(build_step(e, item, session, w, h) if "_step" in e else next(it))
    return image_from_array(_run(arrs[0], steps, item)), pad


compositor.HOOKS["effects"] = plan
compositor.HOOKS["effects_gl"] = run_gl


@native_layer("adjustment")
class Adjustment(LayerKind):
    def layout(self, node, st, ctx):
        st.tr.update({"x": 0.5, "y": 0.5, "anchor": [0.5, 0.5], "scale": 1, "rotation": 0, "rotation_x": 0,
                      "rotation_y": 0, "perspective": 0, "opacity": 1, "blend": "normal"})
        for k in ("opacity", "scale"):
            st.mod[k] = 1.0
        for k in ("dx", "dy", "rotation", "blur"):
            st.mod[k] = 0.0
        return node.scope.W, node.scope.H

    def draw(self, canvas, node, st, ctx):
        pass


def adjust_siblings(items: list) -> list:
    k = next((i for i in range(len(items) - 1, -1, -1) if items[i].node.kind == "adjustment"), None)
    if k is None:
        return items
    adj = items[k]
    below = adjust_siblings(items[:k])
    under = below if any(e.get("kind") == "mask" for e in adj.node.chain) else []
    return [*under, Item(adj.node, adj.st, [*adj.children, *below]), *items[k + 1:]]


compositor.HOOKS["siblings"] = adjust_siblings
