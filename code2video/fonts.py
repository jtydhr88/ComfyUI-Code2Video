from __future__ import annotations

import io
import json
import struct
from functools import lru_cache
from pathlib import Path

from .media import _comfy_roots

FONTS_DIR = Path(__file__).resolve().parents[1] / "web" / "runtime" / "fonts"
FONT_FILES = (".ttf", ".otf", ".woff", ".woff2")
SYSTEM = ("sans-serif", "serif", "monospace")
SYSTEM_PREFIX = "system: "


@lru_cache(maxsize=1)
def bundled() -> list[dict]:
    return json.loads((FONTS_DIR / "fonts.json").read_text(encoding="utf-8"))["fonts"]


@lru_cache(maxsize=1)
def installed() -> list[str]:
    try:
        import skia
    except ImportError:
        return []
    mgr = skia.FontMgr()
    names = {mgr.getFamilyName(i) for i in range(mgr.countFamilies())} - {f["family"] for f in bundled()}
    return sorted((n for n in names if n and n[0] not in ".@"), key=str.lower)


def installed_font(family: str, weight: float):
    import skia
    from fontTools.ttLib import TTFont
    tf = skia.FontMgr().matchFamilyStyle(family, skia.FontStyle(int(weight), skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant))
    if tf is None:
        raise ValueError(f"the font {family!r} is not installed on this machine")
    tables = [(t.to_bytes(4, "big"), bytes(tf.getTableData(t) or b"")) for t in sorted(tf.getTableTags())]
    kind, at, head, body = (b"OTTO" if any(t == b"CFF " for t, _ in tables) else b"\0\1\0\0"), 12 + 16 * len(tables), b"", b""
    for tag, data in tables:
        head += tag + struct.pack(">III", 0, at + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return TTFont(io.BytesIO(kind + struct.pack(">HHHH", len(tables), 0, 0, 0) + head + body))


def known_font(name: str, exists=None) -> bool:
    if name.startswith("input:"):
        return exists is None or exists(name)
    return name in installed() or any(f["family"] == name for f in bundled())


def font_faces(family: str, weight: float, resolver) -> list:
    if any(f["family"] == family for f in bundled()):
        return []
    if family.startswith("input:"):
        from fontTools.ttLib import TTFont
        return [TTFont(str(resolver.resolve(family)), fontNumber=0)]
    return [installed_font(family, weight)]


def font_options() -> list[str]:
    return [f["family"] for f in bundled()] + [SYSTEM_PREFIX + s for s in SYSTEM]


def input_fonts() -> list[str]:
    root = _comfy_roots().get("input")
    if root is None or not root.is_dir():
        return []
    found = [p for p in root.iterdir() if p.suffix.lower() in FONT_FILES]
    if (root / "fonts").is_dir():
        found += [p for p in (root / "fonts").rglob("*") if p.suffix.lower() in FONT_FILES]
    return sorted("input:" + p.relative_to(root).as_posix() for p in found if p.is_file())


def font_css(choice: str, override: str = "") -> str:
    if override and override.strip():
        return override.strip()
    c = (choice or "").strip()
    if c.startswith("input:"):
        return f'"{c}", sans-serif'
    if c.startswith(SYSTEM_PREFIX):
        name = c[len(SYSTEM_PREFIX):].strip()
        return name if name in SYSTEM else f'"{name}", sans-serif'
    for f in bundled():
        if f["family"] == c:
            return f'"{c}", {f["fallback"]}'
    return c or "sans-serif"
