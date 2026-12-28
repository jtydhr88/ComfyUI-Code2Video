from __future__ import annotations

import math
import re

import numpy as np
import skia

from ..values import parse_color
from .engine import CodeError, NeedsBrowser

BM = skia.BlendMode
MODES = {"source-over": BM.kSrcOver, "source-in": BM.kSrcIn, "source-out": BM.kSrcOut, "source-atop": BM.kSrcATop,
         "destination-over": BM.kDstOver, "destination-in": BM.kDstIn, "destination-out": BM.kDstOut,
         "destination-atop": BM.kDstATop, "lighter": BM.kPlus, "copy": BM.kSrc, "xor": BM.kXor,
         "multiply": BM.kMultiply, "screen": BM.kScreen, "overlay": BM.kOverlay, "darken": BM.kDarken,
         "lighten": BM.kLighten, "color-dodge": BM.kColorDodge, "color-burn": BM.kColorBurn,
         "hard-light": BM.kHardLight, "soft-light": BM.kSoftLight, "difference": BM.kDifference,
         "exclusion": BM.kExclusion, "hue": BM.kHue, "saturation": BM.kSaturation, "color": BM.kColor,
         "luminosity": BM.kLuminosity}
WHOLE = {"source-in", "source-out", "destination-in", "destination-atop", "copy"}
TAU = math.tau
_FILTER = re.compile(r"([\w-]+)\(((?:[^()]|\([^()]*\))*)\)")
MAX_COLOR, MAX_FILTER, MAX_SVG = 200, 500, 1_000_000
_SYSTEM = re.compile(r"(?:currentcolor|canvas(?:text)?|linktext|visitedtext|activetext|button(?:face|text|border)|field(?:text)?|"
                     r"highlight(?:text)?|selecteditem(?:text)?|mark(?:text)?|graytext|accentcolor(?:text)?|"
                     r"(?:oklch|oklab|lab|lch|hwb|color|color-mix|light-dark|var|contrast-color)\(.*)", re.I | re.S)
_COLOR = re.compile(r"#\w+|\w+\([^()]*\)|[a-zA-Z]+$")


class State:
    __slots__ = ("fill", "stroke", "fill_shader", "stroke_shader", "alpha", "comp", "width", "cap", "join", "miter",
                 "dash", "dash_offset", "blur", "shadow", "sx", "sy", "font", "spacing", "align", "base", "filter",
                 "smooth", "fill_paint", "stroke_paint")

    def __init__(self):
        self.fill = self.stroke = (0, 0, 0, 1)
        self.fill_shader = self.stroke_shader = self.dash = self.filter = self.fill_paint = self.stroke_paint = None
        self.alpha, self.comp, self.width, self.cap, self.join = 1.0, "source-over", 1.0, "butt", "miter"
        self.miter, self.dash_offset, self.blur, self.sx, self.sy = 10.0, 0.0, 0.0, 0.0, 0.0
        self.shadow, self.font, self.spacing = (0, 0, 0, 0), "10px sans-serif", "0px"
        self.align, self.base, self.smooth = "start", "alphabetic", True

    def copy(self) -> "State":
        s = State.__new__(State)
        for k in State.__slots__:
            setattr(s, k, getattr(self, k))
        return s

    def casts_shadow(self) -> bool:
        return self.shadow[3] > 0 and bool(self.blur or self.sx or self.sy)


class Canvas:
    def __init__(self, raster, w: int, h: int):
        self.raster, self.surface, self.w, self.h = raster, raster.surface(w, h), w, h
        self.reset()

    def reset(self) -> None:
        self.st, self.stack = State(), []
        self.path, self.moved, self.outer = skia.Path(), None, []
        self.saved, self.clips, self.recorder = [], [[]], skia.PictureRecorder()
        self.record()
        self.cv.clear(0)
        self.draws = 1

    def record(self) -> None:
        self.cv, self.draws = self.recorder.beginRecording(skia.Rect.MakeWH(self.w, self.h)), 0

    def save(self) -> None:
        self.saved.append(self.cv.getTotalMatrix())
        self.clips.append([])
        self.cv.save()

    def restore(self) -> None:
        self.saved.pop()
        self.clips.pop()
        self.cv.restore()

    def clip(self, path: skia.Path) -> None:
        self.clips[-1].append((self.cv.getTotalMatrix(), skia.Path(path)))
        self.cv.clipPath(path, skia.ClipOp.kIntersect, True)

    def paint(self) -> None:
        if not self.draws:
            return
        saved = [*self.saved, self.cv.getTotalMatrix()]
        self.raster.flush()
        self.surface.getCanvas().drawPicture(self.recorder.finishRecordingAsPicture())
        self.raster.flush()
        self.record()
        for i, (m, clips) in enumerate(zip(saved, self.clips)):
            if i:
                self.cv.save()
            for at, path in clips:
                self.cv.setMatrix(at)
                self.cv.clipPath(path, skia.ClipOp.kIntersect, True)
            self.cv.setMatrix(m)

    def image(self) -> skia.Image:
        self.paint()
        return self.surface.makeImageSnapshot()

    def matrix_changes(self) -> None:
        if self.moved is None and not self.path.isEmpty():
            self.moved = self.cv.getTotalMatrix()

    def local_path(self) -> skia.Path:
        if self.moved is not None:
            m, inv = self.cv.getTotalMatrix(), skia.Matrix()
            if m != self.moved:
                if m.invert(inv):
                    self.path.transform(skia.Matrix.Concat(inv, self.moved))
                else:
                    self.path.reset()
            self.moved = None
        return self.path


def limited(s: str, most: int, what: str) -> str:
    if len(s) > most:
        raise CodeError(f"a {what} of {len(s)} characters; the limit is {most}")
    return s


def color(s: str):
    if _SYSTEM.fullmatch(limited(s, MAX_COLOR, "colour").strip()):
        raise NeedsBrowser(f"the colour {s.strip()[:60]}")
    try:
        c = parse_color(s)
    except (ValueError, IndexError):
        return None
    return None if c is None else (c[0] / 255, c[1] / 255, c[2] / 255, c[3])


def gradient(kind: int, a: tuple, stops: tuple) -> skia.Shader:
    cols = [skia.ColorSetARGB(*(round(v * 255) for v in (c[3], c[0], c[1], c[2])))
            for c in (color(s) or (0, 0, 0, 0) for _, s in stops or ((0, "transparent"),))]
    pos = [p for p, _ in stops] or [0]
    if len(cols) == 1:
        cols, pos = cols * 2, [0.0, 1.0]
    clamp, make = skia.TileMode.kClamp, skia.GradientShader
    if kind == 0:
        return make.MakeLinear([skia.Point(a[0], a[1]), skia.Point(a[2], a[3])], cols, pos, clamp)
    if kind == 1:
        return make.MakeTwoPointConical(skia.Point(a[0], a[1]), a[2], skia.Point(a[3], a[4]), a[5], cols, pos, clamp)
    return make.MakeSweep(a[1], a[2], cols, pos, clamp, 0, 360, 0,
                          skia.Matrix.RotateDeg(math.degrees(a[0]), skia.Point(a[1], a[2])))


def _amount(s: str, default: float) -> float:
    s = s.strip()
    return default if not s else float(s[:-1]) / 100 if s.endswith("%") else float(re.sub(r"[a-z]+$", "", s))


def css_filters(text: str) -> skia.ImageFilter | None:
    from ..compositor import compose
    from ..kinds.effects import css_filter
    if text.strip() in ("", "none"):
        return None
    out = []
    for fn, arg in _FILTER.findall(limited(text, MAX_FILTER, "filter")):
        if fn == "drop-shadow":
            c = _COLOR.search(arg.strip())
            x, y, blur = ([float(v) for v in re.findall(r"-?[\d.]+(?=px|\s|$)", arg.replace(c.group() if c else " ", " "))]
                          + [0.0] * 3)[:3]
            p = {"x": x, "y": y, "blur": blur, "color": c.group() if c else "#000"}
        elif fn == "blur":
            p = {"radius": _amount(arg, 0)}
        elif fn == "hue-rotate":
            p = {"angle": _amount(arg, 0) * (360 if arg.endswith("turn") else 180 / math.pi if arg.endswith("rad") else 1)}
        elif fn in ("brightness", "contrast", "saturate", "grayscale", "sepia", "invert"):
            p = {"amount": _amount(arg, 1)}
        else:
            raise NeedsBrowser(f"the filter {fn}()")
        out.append(css_filter({"css": fn + "(", "params": {k: {} for k in p}}, p, 1.0))
    return compose(out)


def arc(p: skia.Path, r: skia.Rect, a0: float, a1: float, ccw: float) -> None:
    s = a1 - a0
    if ccw:
        s = -TAU if s <= -TAU else (s % TAU) - TAU if s % TAU else 0.0
    else:
        s = TAU if s >= TAU else s % TAU
    start, sweep = math.degrees(a0), math.degrees(s)
    if abs(s) >= TAU - 1e-6:
        p.arcTo(r, start, sweep / 2, False)
        p.arcTo(r, start + sweep / 2, sweep / 2, False)
    else:
        p.arcTo(r, start, sweep, False)


def path_from(verbs: np.ndarray, pts: np.ndarray) -> skia.Path:
    b = np.array([5, len(pts) // 2, 0, len(verbs)], "<i4").tobytes() + pts.tobytes() + verbs.tobytes()
    p = skia.Path()
    if not p.readFromMemory(b + bytes(-len(b) % 4)):
        raise CodeError("bad path data")
    return p
