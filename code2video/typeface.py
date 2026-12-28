from __future__ import annotations

import hashlib
import json
import sys
from functools import lru_cache
from pathlib import Path

from .fonts import FONTS_DIR, bundled, font_faces

TYPEFACE_DIR = FONTS_DIR / "typeface"
SHIPPED = {("Inter", 400), ("Inter", 700), ("Bebas Neue", 400), ("JetBrains Mono", 400), ("Noto Sans SC", 400)}
LATIN = "".join(map(chr, [*range(0x20, 0x7F), *range(0xA0, 0x180), 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D,
                          0x2022, 0x2026, 0x20AC, 0x2122]))


def file_name(family: str, weight: int) -> str:
    return f"{family.lower().replace(' ', '-')}-{int(weight)}.json"


def shipped_chars(family: str, weight: int) -> str | None:
    p = TYPEFACE_DIR / file_name(family, weight)
    if not p.is_file():
        return None
    return "".join(_shipped_glyphs(str(p)))


@lru_cache(maxsize=8)
def _shipped_glyphs(path: str) -> tuple[str, ...]:
    return tuple(json.loads(Path(path).read_text(encoding="utf-8"))["glyphs"])


def _font_files(family: str) -> list[Path]:
    for f in bundled():
        if f["family"] == family:
            return [FONTS_DIR / x["file"] for x in f["files"]]
    raise ValueError(f"no bundled font {family!r}")


class _Outline:
    def __init__(self):
        self.out: list[str] = []
        self.cur = (0.0, 0.0)

    def _p(self, *pts):
        return " ".join(f"{round(v)}" for pt in pts for v in pt)

    def moveTo(self, p):
        self.out.append("m " + self._p(p))
        self.cur = p

    def lineTo(self, p):
        self.out.append("l " + self._p(p))
        self.cur = p

    def qCurveTo(self, *pts):
        from fontTools.pens.basePen import decomposeQuadraticSegment
        if pts[-1] is None:
            raise ValueError("closed off-curve contours are not supported")
        for c, e in decomposeQuadraticSegment(pts):
            self.out.append("q " + self._p(e, c))
            self.cur = e

    def curveTo(self, *pts):
        from fontTools.pens.basePen import decomposeSuperBezierSegment
        segs = decomposeSuperBezierSegment(pts) if len(pts) > 3 else [pts]
        for c1, c2, e in segs:
            self.out.append("b " + self._p(e, c1, c2))
            self.cur = e

    def closePath(self):
        pass

    def endPath(self):
        pass

    def addComponent(self, name, transform):
        raise NotImplementedError


def make(family: str, weight: int, chars: str, resolver=None) -> dict:
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.ttLib import TTFont

    glyphs: dict[str, dict] = {}
    head = None
    for font in font_faces(family, weight, resolver) or [TTFont(str(path)) for path in _font_files(family)]:
        axes = {a.axisTag: a for a in font["fvar"].axes} if "fvar" in font else {}
        loc = {"wght": max(axes["wght"].minValue, min(axes["wght"].maxValue, weight))} if "wght" in axes else None
        gs = font.getGlyphSet(location=loc) if loc else font.getGlyphSet()
        cmap = font.getBestCmap()
        upm = font["head"].unitsPerEm
        if head is None:
            hhea, post, h = font["hhea"], font["post"], font["head"]
            head = {"resolution": upm, "ascender": hhea.ascent, "descender": hhea.descent,
                    "underlinePosition": post.underlinePosition, "underlineThickness": post.underlineThickness,
                    "boundingBox": {"xMin": h.xMin, "yMin": h.yMin, "xMax": h.xMax, "yMax": h.yMax}}
        for ch in dict.fromkeys(chars):
            if ch in glyphs or ord(ch) not in cmap:
                continue
            name = cmap[ord(ch)]
            g = gs[name]
            rec = DecomposingRecordingPen(gs)
            g.draw(rec)
            pen = _Outline()
            rec.replay(pen)
            bp = BoundsPen(gs)
            g.draw(bp)
            b = bp.bounds or (0, 0, 0, 0)
            glyphs[ch] = {"ha": round(g.width), "x_min": round(b[0]), "x_max": round(b[2]), "o": " ".join(pen.out)}
    if head is None:
        raise ValueError(f"no font files for {family!r}")
    return {"glyphs": glyphs, "familyName": family, "cssFontWeight": str(weight), "cssFontStyle": "normal",
            "original_font_information": {"source": "code2video.typeface from the bundled font, SIL OFL 1.1"},
            **head}


def ensure(family: str, weight: int, chars: str, store: Path, resolver=None) -> Path | None:
    have = shipped_chars(family, weight)
    need = "".join(sorted(set(chars) - set("\n\r\t")))
    if have is not None and set(need) <= set(have):
        return None
    try:
        import brotli  # noqa: F401
        import fontTools  # noqa: F401
    except ImportError:
        raise RuntimeError(f"3D text in {family} {weight} with characters outside the shipped set needs the Python "
                           "package fontTools (pip install fonttools brotli)") from None
    file = f"|{resolver.resolve(family).stat().st_mtime_ns}" if family.startswith("input:") else ""
    key = hashlib.sha256(f"{family}|{weight}|{need}{file}".encode()).hexdigest()[:20]
    out = Path(store) / f"typeface-{key}.json"
    if not out.is_file():
        out.parent.mkdir(parents=True, exist_ok=True)
        data = make(family, weight, (have or "") + need if have and len(have) < 2000 else need, resolver)
        out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return out


def main() -> int:
    TYPEFACE_DIR.mkdir(exist_ok=True)
    for family, weight in sorted(SHIPPED):
        chars = LATIN if family != "Noto Sans SC" else "".join(map(chr, range(0x20, 0x7F)))
        data = make(family, weight, chars)
        p = TYPEFACE_DIR / file_name(family, weight)
        p.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{p.name}: {len(data['glyphs'])} glyphs, {p.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
