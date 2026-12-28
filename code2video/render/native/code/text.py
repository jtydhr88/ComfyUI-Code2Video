from __future__ import annotations

import re
import time
from functools import lru_cache

import skia

from ..text import Style, blob, book, layout
from ..text.layout import content_box
from .canvas import color, limited
from .engine import NeedsBrowser

MAX_TEXT, MAX_FONT = 2000, 500
WEIGHTS = {"normal": 400, "bold": 700, "bolder": 700, "lighter": 300}
UNITS = {"px": 1, "pt": 4 / 3, "em": 16, "rem": 16}
_SIZE = re.compile(r"(?<![\w.])(\d*\.?\d+)(px|pt|rem|em)(?:\s*/\s*\S+)?\s+")


def zone(ts: int) -> float:
    if ts < -172800:
        raise NeedsBrowser("local time before 1970")
    try:
        return time.localtime(max(ts, 0)).tm_gmtoff
    except (OSError, OverflowError, ValueError):
        raise NeedsBrowser("local time that far ahead") from None


def parse_font(css: str, spacing: str) -> Style:
    m = _SIZE.search(limited(css, MAX_FONT, "font"))
    if not m:
        return Style("sans-serif", 10, align="left")
    size = float(m.group(1)) * UNITS[m.group(2)]
    weight, italic = 400, False
    for k in css[:m.start()].lower().split():
        italic = italic or k in ("italic", "oblique")
        weight = int(k) if k.isdecimal() else WEIGHTS.get(k, weight)
    space = float(spacing[:-2]) / size if spacing.endswith("px") and size else 0
    return Style(css[m.end():].strip(), size, min(max(weight, 1), 1000), italic, space, align="left")


def shaped(text: str, st: Style):
    lay = layout.__wrapped__(limited(text, MAX_TEXT, "text"), st)
    ln = lay.lines[0]
    b = blob(lay, "all") if text.strip() else None
    asc, desc = content_box(st)
    box = skia.Rect.MakeEmpty()
    for run in ln.runs if b else ():
        for x, g in zip(run.xs, run.font.getBounds(run.glyphs)):
            box.join(g.makeOffset(x, 0))
    em = asc * st.size / max(asc + desc, 1)
    os2 = book().faces(st.font, st.weight, st.italic)[0].tf.getTableData(0x4F532F32)
    if os2 is not None and len(bytes(os2)) >= 72:
        up, down = (int.from_bytes(bytes(os2)[i:i + 2], "big", signed=True) for i in (68, 70))
        if up - down > 0:
            em = up * st.size / (up - down)
    return ln.width, asc, desc, b, ln.baseline, box, em


class Text:
    def __init__(self):
        self.font = lru_cache(256)(parse_font)
        self.shaped = lru_cache(256)(shaped)

    def host(self, kind: str, text: str) -> list[float]:
        if kind == "\x01color":
            c = color(text)
            return [0.0] * 9 if c is None else [1.0, *(round(v * 255) for v in c[:3]), c[3], 0, 0, 0, 0]
        if kind == "\x01zone":
            return [zone(int(text))] + [0.0] * 8
        css, _, spacing = kind.rpartition("|")
        st = self.font(css, spacing)
        w, asc, desc, _, _, box, em = self.shaped(text, st)
        return [w, asc, desc, st.size, box.left(), box.top(), box.right(), box.bottom(), em]
