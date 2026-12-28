from __future__ import annotations

import io
import json
import math
import struct
from collections import OrderedDict

import numpy as np
import skia
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from ..lottie_doc import font_texts, read
from ..registry import LayerKind, native_layer
from ..text.fontbook import WEIGHT_WORDS, book
from .media import fit_rect

_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone)
MAX_SIDE = 4096
_engine = None
_fonts: set = set()


def _tvg():
    global _engine
    import thorvg_python as tvg
    if _engine is None:
        _engine = tvg.Engine()
    return tvg


def lottie_frame(p: dict, t: float, fr: float, ip: float, op: float) -> float:
    if isinstance(p.get("frame"), (int, float)):
        f = float(p["frame"])
    else:
        a = max(float(p.get("segment_start") or 0), ip)
        b = min(float(p["segment_end"]), op) if (p.get("segment_end") or 0) > 0 else op
        n = max(b - a, 1e-6)
        local = max(t, 0) * float(p.get("speed", 1)) * fr
        local = math.fmod(local, n) if p.get("loop", True) else min(local, max(n - 1, 0))
        f = a + local
    return min(max(f, ip), op - 1e-3)


def _sfnt(tf: skia.Typeface) -> bytes:
    tags = tf.getTableTags()
    tables = [(t, bytes(tf.getTableData(t))) for t in sorted(tags)]
    n = len(tables)
    es = int(math.log2(n)) if n else 0
    head = struct.pack(">IHHHH", 0x00010000 if tf.getTableData(0x676C7966) else 0x4F54544F, n, 16 << es, es,
                       n * 16 - (16 << es))
    off = 12 + 16 * n
    dirs, body = b"", b""
    for tag, data in tables:
        padded = data + b"\0" * (-len(data) % 4)
        csum = sum(struct.unpack(f">{len(padded) // 4}I", padded)) & 0xFFFFFFFF
        dirs += struct.pack(">IIII", tag, csum, off + len(body), len(data))
        body += padded
    return head + dirs + body


def _font_bytes(family: str, style: str, text: str) -> bytes | None:
    words = str(style or "").lower().replace("-", " ").split()
    weight = next((WEIGHT_WORDS[w] for w in words if w in WEIGHT_WORDS), 400)
    italic = any(w in ("italic", "oblique") for w in words)
    bk = book()
    faces = list(bk.faces(f"{family}, sans-serif", weight, italic))
    cps = sorted({ord(c) for c in text if not c.isspace()})
    for cp in cps:
        fb = bk.fallback(cp, weight, italic)
        if fb is not None and fb not in faces:
            faces.append(fb)
    if not faces:
        return None
    face = next((f for f in faces if all(f.covers(cp) for cp in cps)), faces[0])
    blob = _sfnt(face.typeface(weight))
    font = TTFont(io.BytesIO(blob))
    axis = next((a for a in font["fvar"].axes if a.axisTag == "wght"), None) if "fvar" in font else None
    if axis is None:
        return blob
    if text:
        sub = subset.Subsetter()
        sub.populate(unicodes={ord(c) for c in text} | {32})
        sub.subset(font)
    instancer.instantiateVariableFont(font, {"wght": min(max(weight, axis.minValue), axis.maxValue)}, inplace=True)
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def _register_fonts(data: dict) -> None:
    texts = font_texts(data)
    for f in (data.get("fonts") or {}).get("list") or []:
        if not isinstance(f, dict):
            continue
        names = {n for n in (f.get("fName"), f.get("fFamily")) if isinstance(n, str) and n}
        text = "".join(texts.get(n, "") for n in names)
        key = (frozenset(names), str(f.get("fStyle")))
        if key in _fonts:
            continue
        blob = _font_bytes(f.get("fFamily") or f.get("fName") or "", f.get("fStyle") or "", text)
        if blob is None:
            continue
        for n in names:
            _load_font(n, blob)
        _fonts.add(key)


def _load_font(name: str, blob: bytes) -> None:
    import ctypes
    lib = _engine.thorvg_lib
    lib.tvg_font_load_data.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p,
                                       ctypes.c_bool]
    lib.tvg_font_load_data.restype = ctypes.c_int
    lib.tvg_font_load_data(name.encode(), blob, len(blob), b"ttf", True)


class _Anim:
    def __init__(self, tvg, data: dict):
        self.tvg = tvg
        _register_fonts(data)
        self.anim = tvg.LottieAnimation(_engine)
        self.pic = self.anim.get_picture()
        r = self.pic.load_data(json.dumps(data).encode("utf-8"), "lottie", None, True)
        if r != 0:
            raise RuntimeError(f"ThorVG could not load the animation (result {int(r)})")
        self.canvas = tvg.SwCanvas(_engine, tvg.EngineOption.DEFAULT)
        self.canvas.add(self.pic)
        self.size = None

    def render(self, frame: float, w: int, h: int, sx: float, sy: float) -> np.ndarray:
        if self.size != (w, h):
            self.canvas.set_target(w, h)
            self.size = (w, h)
        self.pic.set_size(sx, sy)
        self.anim.set_frame(frame)
        self.canvas.update()
        self.canvas.draw(True)
        self.canvas.sync()
        return np.frombuffer(self.canvas.buffer_arr, np.uint8).reshape(h, w, 4).copy()


_anims: OrderedDict = OrderedDict()


def _anim(path) -> tuple[_Anim, dict]:
    import os
    st = os.stat(path)
    key = (str(path), st.st_size, st.st_mtime_ns)
    hit = _anims.get(key)
    if hit is None:
        tvg = _tvg()
        data, _ = read(path)
        hit = _anims[key] = (_Anim(tvg, data), data)
        while len(_anims) > 8:
            _anims.popitem(last=False)
    _anims.move_to_end(key)
    return hit


def _device_scale(canvas) -> float:
    m = canvas.getTotalMatrix()
    return max(math.hypot(m.getScaleX(), m.getSkewY()), math.hypot(m.getSkewX(), m.getScaleY()), 1e-6)


@native_layer("lottie")
class LottieLayer(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        return max(p["width"] * node.scope.W, 0), max(p["height"] * node.scope.H, 0)

    def draw(self, canvas, node, st, ctx):
        w, h = st.w, st.h
        if w <= 0 or h <= 0:
            return
        anim, data = _anim(ctx.session.media_path(st.params["src"]))
        aw, ah = float(data.get("w") or 1), float(data.get("h") or 1)
        fit = st.params.get("fit", "contain")
        rect = fit_rect("contain" if fit == "none" else fit, w, h, aw, ah)
        side = max(rect.width(), rect.height(), 1)
        k = min(_device_scale(canvas), MAX_SIDE / side)
        if _device_scale(canvas) * side > MAX_SIDE:
            note = f"{node.label()}: the Lottie is {_device_scale(canvas) * side:.0f} px on its longer side; it is drawn " \
                f"at {MAX_SIDE} px and scaled up"
            if note not in ctx.session.warnings:
                ctx.session.warnings.append(note)
        pw, ph = max(1, math.ceil(rect.width() * k)), max(1, math.ceil(rect.height() * k))
        ip, op, fr = float(data.get("ip") or 0), float(data["op"]), float(data["fr"])
        f = lottie_frame(st.params, st.ct, fr, ip, op)
        px = anim.render(f - ip, pw, ph, pw, ph)
        img = skia.Image.fromarray(px, colorType=skia.ColorType.kRGBA_8888_ColorType,
                                   alphaType=skia.AlphaType.kPremul_AlphaType)
        canvas.save()
        canvas.clipRect(skia.Rect.MakeWH(w, h), doAntiAlias=True)
        canvas.drawImageRect(img, skia.Rect.MakeXYWH(rect.left(), rect.top(), pw / k, ph / k), _SAMPLING)
        canvas.restore()
