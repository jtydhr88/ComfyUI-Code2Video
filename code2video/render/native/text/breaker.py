from __future__ import annotations

from functools import lru_cache

from uniseg.linebreak import line_break_boundaries

NO_START = set("!),.:;?]}¢°’”‰′″℃、。〉》」』】〕〗〙〛〞〟ゝゞーァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ・！％），．：；？］｝～｠｡｣､･ｰ")
NO_END = set("([{£¥‘“〈《「『【〔〖〘〚〝（［｛｟｢＄")


def cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF
            or 0x20000 <= o <= 0x3FFFF or 0x3000 <= o <= 0x303F)


@lru_cache(maxsize=512)
def _breaks(graphemes: tuple) -> frozenset:
    at_cp = set(line_break_boundaries("".join(graphemes)))
    raw, pos = set(), 0
    for i, g in enumerate(graphemes):
        if i and pos in at_cp:
            raw.add(i)
        pos += len(g)
    out = set()
    for i in raw:
        a, b = graphemes[i - 1], graphemes[i]
        if (b and b[0] in NO_START) or (a and a[-1] in NO_END) or a == "\n":
            continue
        if a == "/" and b[:1].isalnum():
            continue
        out.add(i)
    return frozenset(out)


def breaks(graphemes: list[str]) -> set[int]:
    return set(_breaks(tuple(graphemes)))
