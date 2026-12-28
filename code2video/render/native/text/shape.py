from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import regex
import uharfbuzz as hb

from . import bidi
from .fontbook import Face, book

GRAPHEME = regex.compile(r"\X")
EMOJI = regex.compile(r"\p{Emoji_Presentation}(?!\uFE0E)|\p{Emoji}(?:\uFE0F|\p{Emoji_Modifier})")
KEYCAP = "\u20e3"
NO_LIGATURES = {"liga": False, "clig": False, "dlig": False, "calt": False}

_SCRIPTS = [(0x0590, 0x05FF, "Hebr"), (0xFB1D, 0xFB4F, "Hebr"), (0x0600, 0x06FF, "Arab"), (0x0750, 0x077F, "Arab"),
            (0x08A0, 0x08FF, "Arab"), (0xFB50, 0xFDFF, "Arab"), (0xFE70, 0xFEFF, "Arab"), (0x0700, 0x074F, "Syrc"),
            (0x0780, 0x07BF, "Thaa"), (0x0900, 0x0DFF, None), (0x0E00, 0x0E7F, "Thai"), (0x0E80, 0x0EFF, "Laoo"),
            (0x0F00, 0x0FFF, "Tibt"), (0x1000, 0x109F, "Mymr"), (0x1780, 0x17FF, "Khmr"), (0x1100, 0x11FF, "Hang"),
            (0xAC00, 0xD7AF, "Hang")]


def script(cp: int) -> str | None:
    for a, b, s in _SCRIPTS:
        if a <= cp <= b:
            return s if s else f"ind{(cp - 0x0900) // 0x80}"
    return None


def parse_features(s: str) -> dict:
    out = {}
    for item in str(s or "").split(","):
        parts = item.replace('"', "").replace("'", "").split()
        if not parts:
            continue
        tag, val = parts[0][:4], parts[1] if len(parts) > 1 else None
        v = 1 if val is None or val == "on" else 0 if val == "off" else int(float(val))
        out[tag] = bool(v) if v in (0, 1) else v
    return out


@dataclass
class Glyph:
    gid: int
    adv: float
    dx: float
    dy: float
    g: int


@dataclass
class ShapedRun:
    face: Face
    level: int
    start: int
    end: int
    glyphs: list = field(default_factory=list)
    style: object = None


def _base_cps(g: str) -> list[int]:
    return [ord(c) for c in g if c == KEYCAP or not unicodedata.category(c).startswith(("M", "C"))]


def _choose(bk, faces, g: str, st) -> Face:
    if g in ("\n", "\t"):
        return faces[0]
    cps = _base_cps(g)
    if not cps:
        return faces[0]
    if not EMOJI.search(g):
        for f in faces:
            if all(f.covers(c) for c in cps):
                return f
    else:
        for f in faces:
            if "emoji" in f.family.lower() and all(f.covers(c) for c in cps):
                return f
        e = bk.emoji(st.weight, st.italic)
        if e is not None and e.covers(cps[0]):
            return e
    return bk.fallback(cps[-1], st.weight, st.italic, "\ufe0e" in g) or faces[0]


def shape(graphemes: list[str], st, styles: list | None = None) -> list[ShapedRun]:
    bk = book()
    styles = styles or [st] * len(graphemes)
    faces = {}
    text = "".join(graphemes)
    lv = bidi.levels(text) if bidi.has_rtl(text) else None
    chosen, levels, scripts = [], [], []
    pos = 0
    prev = None
    for g, s in zip(graphemes, styles):
        if id(s) not in faces:
            faces[id(s)] = bk.faces(s.font, s.weight, s.italic)
        chosen.append(_choose(bk, faces[id(s)], g, s))
        levels.append(lv[pos] if lv else 0)
        s = script(ord(g[0])) if g else None
        scripts.append(s if s is not None else prev)
        prev = scripts[-1]
        pos += len(g)
    for i in range(len(scripts) - 2, -1, -1):
        if scripts[i] is None:
            scripts[i] = scripts[i + 1]
    features = {"kern": True}
    if st.letter_spacing:
        features.update(NO_LIGATURES)
    features.update(parse_features(getattr(st, "features", "")))
    variation = getattr(st, "variation", ())
    out: list[ShapedRun] = []
    i = 0
    while i < len(graphemes):
        j = i
        while j < len(graphemes) and chosen[j] is chosen[i] and levels[j] == levels[i] and scripts[j] == scripts[i] \
                and styles[j] is styles[i]:
            j += 1
        face, level, sty = chosen[i], levels[i], styles[i]
        run = ShapedRun(face, level, i, j, style=sty)
        cp_to_g = []
        for gi in range(i, j):
            cp_to_g.extend([gi] * len(graphemes[gi]))
        buf = hb.Buffer()
        buf.add_codepoints([ord(c) for c in "".join(graphemes[i:j])])
        buf.guess_segment_properties()
        buf.direction = "rtl" if level % 2 else "ltr"
        hb.shape(face.hb_font(sty.weight, variation), buf, features)
        s = sty.size / face.upem
        for info, p in zip(buf.glyph_infos, buf.glyph_positions):
            gi = cp_to_g[info.cluster]
            adv = 0.0 if graphemes[gi] == "\n" else p.x_advance * s
            run.glyphs.append(Glyph(info.codepoint, adv, p.x_offset * s, -p.y_offset * s, gi))
        out.append(run)
        i = j
    return out
