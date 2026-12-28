from __future__ import annotations

import math
import re
from functools import lru_cache

EMPTY = frozenset("a an the of on in to into at by for from with without and or as is are be it its that this one another what which how when "
                  "while my some make makes made let lets do does i want have has so then over through".split())
CAMEL = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+[a-zA-Z]?\b|[^\W\d_]+|\d+")
START = 4
LIKE = ((1, 3), (1, 2), (0.5, 1))


@lru_cache(maxsize=None)
def _root(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        stem = word.removesuffix(end)
        if stem != word and len(stem) >= 3 and not (end == "s" and stem[-1] in "su"):
            word = stem[:-1] if end in ("ing", "ed") and stem[-1] == stem[-2] and stem[-1] not in "sl" else stem
            break
    return word.removesuffix("e") if len(word) > 3 else word


def _roots(text: str) -> frozenset[str]:
    words = re.findall(r"\w+", text)
    return frozenset(_root(p.lower()) for w in words for p in (w, *CAMEL.findall(w)))


def _has(root: str, roots: frozenset[str]) -> bool:
    return root in roots or len(root) >= START and any(r.startswith(root) for r in roots)


def _held(asked: list[str], entries: dict[str, tuple[str, str]]) -> dict[str, tuple[float, float]]:
    parts = {k: (_roots(k), _roots(told), _roots(more)) for k, (told, more) in entries.items()}
    at = {k: {w: next((i for i, roots in enumerate(p) if _has(w, roots)), None) for w in asked} for k, p in parts.items()}
    rare = {w: math.log((1 + len(entries)) / (1 + sum(x[w] is not None for x in at.values()))) for w in asked}
    found = {k: (sum(LIKE[i][0] for i in x.values() if i is not None), sum(rare[w] * LIKE[i][1] for w, i in x.items() if i is not None))
             for k, x in at.items()}
    return {k: v for k, v in found.items() if v[0]}


def ranked(query: str, kinds: dict[str, dict[str, tuple[str, str]]], most: int) -> dict[str, list[str]]:
    typed = re.findall(r"\w+", query.lower())
    asked = list(dict.fromkeys(_root(w) for w in typed if w not in EMPTY)) or [_root(w) for w in typed]
    found = {kind: _held(asked, entries) for kind, entries in kinds.items()}
    least = max((n for f in found.values() for n, _ in f.values()), default=0) / 2
    own = {kind: max((n for n, _ in f.values()), default=0) / 2 if kind == "examples" else least for kind, f in found.items()}
    return {kind: sorted((k for k, (n, _) in f.items() if n >= own[kind]), key=lambda k: f[k], reverse=True)[:most] for kind, f in found.items()}
