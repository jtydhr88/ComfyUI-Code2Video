from __future__ import annotations

import unicodedata

from .layout import Layout

try:
    from uniseg.wordbreak import words as _segments
except ImportError:  # pragma: no cover
    import regex

    def _segments(s):
        return regex.findall(r"\s+|\w+|[^\w\s]", s)


def _word_like(seg: str) -> bool:
    return any(unicodedata.category(c)[0] in "LN" for c in seg)


def words(lay: Layout) -> list[int]:
    hit = lay.cache.get("words")
    if hit is not None:
        return hit
    gs = lay.graphemes
    text = "".join(gs)
    starts, pos = [], 0
    for g in gs:
        starts.append(pos)
        pos += len(g)
    out = [-1] * len(gs)
    w, wi, gi, at = -1, 0, 0, 0
    for seg in _segments(text):
        sp = seg.isspace()
        if not sp and (_word_like(seg) or w < 0 or wi == 0):
            w += 1
        wi = 0 if sp else wi + 1
        at += len(seg)
        while gi < len(gs) and starts[gi] < at:
            out[gi] = -1 if sp else w
            gi += 1
    lay.cache["words"] = out
    return out
