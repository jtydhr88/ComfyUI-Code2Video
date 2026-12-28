from __future__ import annotations

import math

import skia

from .values import parse_color

DITHER = True


def color4f(s) -> skia.Color4f:
    c = parse_color(s) or (0, 0, 0, 0)
    return skia.Color4f(c[0] / 255, c[1] / 255, c[2] / 255, c[3])


def color_int(s) -> int:
    c = parse_color(s) or (0, 0, 0, 0)
    return skia.ColorSetARGB(round(c[3] * 255), int(c[0]), int(c[1]), int(c[2]))


def is_gradient(fill) -> bool:
    return isinstance(fill, dict)


def svg_stops(stops: list) -> list:
    cs = [parse_color(c) or (0, 0, 0, 0) for _, c in stops]
    out = []
    for i, (p, c) in enumerate(stops):
        if cs[i][3] == 0:
            near = next((cs[j] for j in [*range(i - 1, -1, -1), *range(i + 1, len(cs))] if cs[j][3] > 0), None)
            if near is not None:
                c = f"rgba({near[0]},{near[1]},{near[2]},0)"
        out.append((p, c))
    return out


def gradient_shader(fill: dict, w: float, h: float, css: bool = True) -> skia.Shader:
    stops = fill.get("stops") or []
    colors = [color_int(c) for _, c in (stops if css else svg_stops(stops))]
    pos = [float(p) for p, _ in stops]
    flags = skia.GradientShader.kInterpolateColorsInPremul_Flag if css else 0
    kind = fill.get("type", "linear")
    if kind == "radial":
        cx, cy = fill.get("cx", 0.5) * w, fill.get("cy", 0.5) * h
        if fill.get("size") == "closest-side":
            rx, ry = max(min(cx, w - cx), 1e-6), max(min(cy, h - cy), 1e-6)
            return skia.GradientShader.MakeRadial(skia.Point(cx, cy), rx, colors, pos, skia.TileMode.kClamp, flags,
                                                  skia.Matrix().setScale(1, ry / rx, cx, cy))
        r = max(math.hypot(x - cx, y - cy) for x, y in ((0, 0), (w, 0), (0, h), (w, h)))
        return skia.GradientShader.MakeRadial(skia.Point(cx, cy), max(r, 1e-6), colors, pos, skia.TileMode.kClamp,
                                              flags)
    if kind == "conic":
        cx, cy = fill.get("cx", 0.5) * w, fill.get("cy", 0.5) * h
        return skia.GradientShader.MakeSweep(cx, cy, colors, pos, skia.TileMode.kClamp, 0, 360, flags,
                                             skia.Matrix.RotateDeg(fill.get("angle", 0) - 90, skia.Point(cx, cy)))
    a = math.radians(fill.get("angle", 180))
    dx, dy = math.sin(a), -math.cos(a)
    L = (abs(w * dx) + abs(h * dy)) / 2
    return skia.GradientShader.MakeLinear([skia.Point(w / 2 - dx * L, h / 2 - dy * L),
                                           skia.Point(w / 2 + dx * L, h / 2 + dy * L)], colors, pos,
                                          skia.TileMode.kClamp, flags)


def fill_paint(fill, w: float, h: float, css: bool = True) -> skia.Paint:
    paint = skia.Paint(AntiAlias=True)
    if is_gradient(fill):
        paint.setShader(gradient_shader(fill, w, h, css))
        paint.setDither(DITHER)
    else:
        paint.setColor4f(color4f(fill))
    return paint


def fill_rect(canvas: skia.Canvas, rect: skia.Rect, fill, w: float, h: float, css: bool = True) -> None:
    if fill:
        canvas.drawRect(rect, fill_paint(fill, w, h, css))
