from __future__ import annotations

import html
import re

ATTRS = ("color", "background", "weight", "italic", "font", "size", "underline")
TAGS = {"b": {"weight": 700}, "i": {"italic": True}, "u": {"underline": True}}
WEIGHTS = {"normal": 400, "bold": 700}
TOKEN = re.compile(r"<(/?)([A-Za-z]+)((?:\s+[A-Za-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*>")
ATTR = re.compile(r"([A-Za-z]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
ENTITY = re.compile(r"&(#\d+|#[xX][0-9A-Fa-f]+|lt|gt|amp|quot|apos);")


class MarkupError(ValueError):
    pass


def _flag(v: str) -> bool:
    if v not in ("true", "false"):
        raise MarkupError(f"expected true or false, got {v!r}")
    return v == "true"


def _value(name: str, v: str):
    if name == "weight":
        w = WEIGHTS.get(v, v)
        if not str(w).isdigit() or not 100 <= int(w) <= 900:
            raise MarkupError(f"weight is 100-900, normal or bold, got {v!r}")
        return int(w)
    if name == "size":
        try:
            s = float(v)
        except ValueError:
            raise MarkupError(f"size is a fraction of the canvas height, got {v!r}") from None
        if s <= 0:
            raise MarkupError(f"size must be above 0, got {v!r}")
        return s
    if name in ("italic", "underline"):
        return _flag(v)
    return html.unescape(v)


def _unescape(s: str) -> str:
    return ENTITY.sub(lambda m: html.unescape(m.group(0)), s)


def parse(text: str) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    stack: list[tuple[str, dict]] = []
    cur: dict = {}
    pos = 0

    def emit(s: str) -> None:
        if s:
            if out and out[-1][1] == cur:
                out[-1] = (out[-1][0] + s, cur)
            else:
                out.append((s, cur))

    for m in TOKEN.finditer(text):
        name = m.group(2).lower()
        if name != "span" and name not in TAGS:
            continue
        emit(_unescape(text[pos:m.start()]))
        pos = m.end()
        if m.group(1):
            if m.group(3).strip() or not stack or stack[-1][0] != name:
                raise MarkupError(f"</{name}> at character {m.start()} does not close the last open tag")
            cur = stack.pop()[1]
            continue
        new = dict(cur)
        new.update(TAGS.get(name, {}))
        for a in ATTR.finditer(m.group(3)):
            k = a.group(1)
            if k not in ATTRS:
                raise MarkupError(f"unknown attribute {k!r} at character {m.start()}; use {', '.join(ATTRS)}")
            new[k] = _value(k, a.group(2) if a.group(2) is not None else a.group(3))
        if new.get("underline") and not cur.get("underline"):
            new["underlineColor"] = new.get("color")
        if name == "span" and not m.group(3).strip():
            raise MarkupError(f"<span> at character {m.start()} has no attributes")
        stack.append((name, cur))
        cur = new
    emit(_unescape(text[pos:]))
    if stack:
        raise MarkupError(f"<{stack[-1][0]}> is not closed")
    return out


def plain(text: str) -> str:
    return "".join(s for s, _ in parse(text))


def escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
