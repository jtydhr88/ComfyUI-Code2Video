from __future__ import annotations

import io
import json
import threading
from collections import OrderedDict
from pathlib import Path

import skia
import uharfbuzz as hb

from ....media import kept

FONTS = Path(__file__).resolve().parents[4] / "web" / "runtime" / "fonts"
TABLE = json.loads((FONTS / "fonts.json").read_text("utf-8"))
GENERIC, FALLBACK = TABLE["generic"], TABLE["fallback"]
WEIGHT_WORDS = {"thin": 100, "hairline": 100, "extralight": 200, "ultralight": 200, "light": 300, "regular": 400,
                "book": 400, "medium": 500, "semibold": 600, "demibold": 600, "bold": 700, "extrabold": 800,
                "ultrabold": 800, "black": 900, "heavy": 900}
WGHT = 0x77676874
_lock = threading.RLock()


def tag_int(tag: str) -> int:
    return int.from_bytes(tag.encode("latin-1")[:4].ljust(4, b" "), "big")


class _LRU(OrderedDict):
    def __init__(self, size: int):
        super().__init__()
        self.size = size

    def get_or(self, key, make):
        if key in self:
            self.move_to_end(key)
            return self[key]
        v = self[key] = make()
        if len(self) > self.size:
            self.popitem(last=False)
        return v


class Face:
    def __init__(self, tf: skia.Typeface, data: bytes | None = None, ranges: list[tuple[int, int]] | None = None):
        self.tf = tf
        self.family = tf.getFamilyName()
        if data is not None:
            self.hb_face = hb.Face(hb.Blob(data))
        else:
            tables: dict[str, bytes] = {}

            def table(face, tag, ud):
                if tag not in tables:
                    tables[tag] = tf.getTableData(int.from_bytes(tag.encode(), "big")) or b""
                return tables[tag]
            self._tables = tables
            self.hb_face = hb.Face.create_for_tables(table, None)
        self.upem = tf.getUnitsPerEm()
        try:
            axes = tf.getVariationDesignParameters() or []
        except RuntimeError:
            axes = []
        self.axes = {a.tag: (a.min, a.max) for a in axes}
        self.wght = WGHT in self.axes
        self.weight = tf.fontStyle().weight()
        self.ranges = ranges
        self._tfs = _LRU(96)
        self._hb = _LRU(96)
        self._covers: dict[int, bool] = {}

    def covers(self, cp: int) -> bool:
        r = self._covers.get(cp)
        if r is None:
            r = self._covers[cp] = ((self.ranges is None or any(a <= cp <= b for a, b in self.ranges))
                                    and self.tf.unicharToGlyph(cp) != 0)
        return r

    def coords(self, weight: int, variation: tuple = ()) -> tuple:
        if not self.axes:
            return ()
        out = {}
        if self.wght:
            out[WGHT] = float(weight)
        for tag, v in variation:
            t = tag_int(tag) if isinstance(tag, str) else tag
            if t in self.axes:
                out[t] = float(v)
        return tuple(sorted((t, min(max(v, self.axes[t][0]), self.axes[t][1])) for t, v in out.items()))

    def typeface(self, weight: int, variation: tuple = ()) -> skia.Typeface:
        c = self.coords(weight, variation)
        if not c:
            return self.tf

        def make():
            VP = skia.FontArguments.VariationPosition
            coords = VP.Coordinates([VP.Coordinate(t, v) for t, v in c])
            args = skia.FontArguments()
            args.setVariationDesignPosition(VP(coords))
            return self.tf.makeClone(args)
        return self._tfs.get_or(c, make)

    def hb_font(self, weight: int, variation: tuple = ()) -> hb.Font:
        c = self.coords(weight, variation)

        def make():
            f = hb.Font(self.hb_face)
            f.scale = (self.upem, self.upem)
            if c:
                f.set_variations({t.to_bytes(4, "big").decode("latin-1"): v for t, v in c})
            return f
        return self._hb.get_or(c, make)


def named(css: str) -> list[str]:
    out = []
    for raw in css.split(","):
        out += GENERIC.get(raw.strip().lower()) or [raw.strip().strip("\"'").strip()]
    return [n for n in out if n]


def _parse_ranges(s: str | None):
    if not s:
        return None
    out = []
    for part in s.split(","):
        part = part.strip()[2:]
        a, _, b = part.partition("-")
        out.append((int(a, 16), int(b or a, 16)))
    return out


def _ttf(woff2: Path, folder: Path | None = None) -> bytes:
    cache = folder or kept("fonts")
    out = cache / (woff2.stem + f"-{woff2.stat().st_size}.ttf")
    if out.is_file():
        return out.read_bytes()
    from fontTools.ttLib import TTFont
    f = TTFont(str(woff2))
    f.flavor = None
    b = io.BytesIO()
    f.save(b)
    cache.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_bytes(b.getvalue())
    tmp.replace(out)
    return b.getvalue()


def _style(weight: int, italic: bool) -> skia.FontStyle:
    return skia.FontStyle(weight, skia.FontStyle.kNormal_Width,
                          skia.FontStyle.kItalic_Slant if italic else skia.FontStyle.kUpright_Slant)


class FontBook:
    def __init__(self):
        self.mgr = skia.FontMgr()
        self.bundled: dict[str, list[Face]] = {}
        self.spec = {f["family"].lower(): f for f in TABLE["fonts"]}
        self._system: dict = {}
        self._fallback: dict = {}
        self._faces: dict = {}
        self._by_tf: dict = {}
        self.files: dict[str, tuple] = {}
        self.folder: Path | None = None

    def unpack(self, folder: Path) -> None:
        self.folder = folder
        for font in self.spec.values():
            for f in font["files"]:
                _ttf(FONTS / f["file"], folder)

    def add_file(self, ref: str, path: Path) -> None:
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
        if self.files.get(ref.lower(), (None,))[0] != key:
            data = _ttf(path, self.folder) if path.suffix.lower() in (".woff", ".woff2") else path.read_bytes()
            tf = skia.Typeface.MakeFromData(skia.Data.MakeWithCopy(data))
            if tf is None:
                raise ValueError(f"font {ref} ({path.name}) is not a font file")
            self.files[ref.lower()] = (key, [Face(tf, data)])
            self._faces.clear()

    def bundled_faces(self, name: str) -> list[Face] | None:
        key = name.lower()
        if key in self.files:
            return self.files[key][1]
        if key not in self.spec:
            return None
        if key not in self.bundled:
            faces = []
            for f in self.spec[key]["files"]:
                data = _ttf(FONTS / f["file"], self.folder)
                tf = skia.Typeface.MakeFromData(skia.Data.MakeWithCopy(data))
                faces.append(Face(tf, data, _parse_ranges(f.get("unicode_range"))))
            self.bundled[key] = faces
        return self.bundled[key]

    def _face(self, tf: skia.Typeface) -> Face:
        key = (tf.getFamilyName(), tf.fontStyle().weight(), tf.fontStyle().slant(), tf.fontStyle().width())
        f = self._by_tf.get(key)
        if f is None:
            f = self._by_tf[key] = Face(tf)
        return f

    def system(self, name: str, weight: int, italic: bool) -> Face | None:
        key = (name.lower(), weight, italic)
        if key not in self._system:
            face = None
            tf = self.mgr.matchFamilyStyle(name, _style(weight, italic))
            if tf is not None and tf.getFamilyName().lower() == name.lower():
                face = self._face(tf)
            else:
                base, _, word = name.rpartition(" ")
                w = WEIGHT_WORDS.get(word.lower().replace("-", ""))
                if base and w:
                    tf = self.mgr.matchFamilyStyle(base, _style(w, italic))
                    if tf is not None and tf.getFamilyName().lower() == base.lower():
                        face = self._face(tf)
            self._system[key] = face
        return self._system[key]

    def fallback(self, cp: int, weight: int, italic: bool, as_text: bool = False) -> Face | None:
        key = (cp, weight, italic, as_text)
        if key not in self._fallback:
            face = None
            for name in FALLBACK:
                if as_text and "emoji" in name.lower():
                    continue
                for f in self.bundled_faces(name) or [self.system(name, weight, italic)]:
                    if f and f.covers(cp):
                        face = f
                        break
                if face:
                    break
            if face is None:
                tf = self.mgr.matchFamilyStyleCharacter("", _style(weight, italic), ["en"], cp)
                if tf is not None:
                    face = self.system(tf.getFamilyName(), weight, italic) or self._face(tf)
            self._fallback[key] = face
        return self._fallback[key]

    def emoji(self, weight: int, italic: bool) -> Face | None:
        key = ("emoji", weight, italic)
        if key not in self._fallback:
            tf = self.mgr.matchFamilyStyleCharacter("", _style(weight, italic), ["und-Zsye"], 0x1F600)
            self._fallback[key] = self._face(tf) if tf is not None else None
        return self._fallback[key]

    def faces(self, css: str, weight: int, italic: bool) -> list[Face]:
        key = (css, weight, italic)
        hit = self._faces.get(key)
        if hit is not None:
            return hit
        out = []
        for name in named(str(css or "sans-serif")):
            b = self.bundled_faces(name)
            if b:
                out.extend(b)
                continue
            f = self.system(name, weight, italic)
            if f:
                out.append(f)
        if not out:
            out.extend(self.bundled_faces(FALLBACK[0]))
        self._faces[key] = out
        return out


_book: FontBook | None = None


def book() -> FontBook:
    global _book
    with _lock:
        if _book is None:
            _book = FontBook()
        return _book
