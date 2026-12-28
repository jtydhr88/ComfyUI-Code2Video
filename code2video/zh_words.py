from __future__ import annotations

import gzip
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

HAN = re.compile(r"[\u3400-\u9fff]+")
LONGEST = 4
NEVER = -3.14e100
FIRST = {"B": -0.2627, "M": NEVER, "E": NEVER, "S": -1.4653}
NEXT = {"B": {"M": -0.9163, "E": -0.5108}, "M": {"M": -1.2604, "E": -0.3334},
        "E": {"B": -0.5897, "S": -0.8085}, "S": {"B": -0.7212, "S": -0.6659}}
BEFORE = {"B": "ES", "M": "MB", "E": "BM", "S": "SE"}


def _lines(name: str) -> list[list[str]]:
    text = gzip.decompress((Path(__file__).parent / "data" / name).read_bytes()).decode()
    return [line.split(" ") for line in text.split("\n")]


@lru_cache(maxsize=1)
def _weights() -> tuple[dict[str, float], float]:
    counts = {w: int(n) for w, n in _lines("zh_words.txt.gz")}
    total = math.log(sum(counts.values()))
    return {w: math.log(max(n, 1)) - total for w, n in counts.items()}, -total


@lru_cache(maxsize=1)
def _places() -> dict[str, dict[str, float]]:
    return {ch: {at: float(p) if p else NEVER for at, p in zip("BMES", row)} for ch, *row in _lines("zh_places.txt.gz")}


@lru_cache(maxsize=1)
def _affixes() -> tuple[Counter, Counter]:
    known = _weights()[0]
    three = [w for w in known if len(w) == 3]
    return Counter(w[0] for w in three if w[1:] in known), Counter(w[2] for w in three if w[:2] in known)


def _new_words(chars: str) -> list[int]:
    places, nowhere = _places(), dict.fromkeys("BMES", NEVER)
    best = {at: (p + places.get(chars[0], nowhere)[at], at) for at, p in FIRST.items()}
    for ch in chars[1:]:
        here = places.get(ch, nowhere)
        best = {at: max((best[b][0] + NEXT[b][at] + here[at], best[b][1] + at) for b in came) for at, came in BEFORE.items()}
    return [i for i, at in enumerate(max(best["E"], best["S"])[1]) if at in "BS"]


def _known_words(s: str, whole: list[tuple[int, int]]) -> list[int]:
    weights, unknown = _weights()
    inside, begins = {i for a, b in whole for i in range(a + 1, b)}, {b: a for a, b in whole}
    best = {0: (0.0, 0)}
    for j in range(1, len(s) + 1):
        if j not in inside:
            best[j] = max((best[i][0] + weights.get(s[i:j], unknown), i) for i in {*range(max(0, j - LONGEST), j), begins.get(j, j - 1)}
                          if i in best and (j - i == 1 or s[i:j] in weights or i == begins.get(j)))
    out, j = [], len(s)
    while j:
        j = best[j][1]
        out.append(j)
    return out[::-1]


def _cut(chars: str) -> list[int]:
    at = _new_words(chars)
    if max(b - a for a, b in zip(at, [*at[1:], len(chars)])) <= LONGEST:
        return at
    alone = [i for i, ch in enumerate(chars) if (p := _places().get(ch)) and p["S"] > max(p["B"], p["E"]) + 1]
    edges = sorted({0, len(chars), *alone, *(i + 1 for i in alone)})
    return [a + i for a, b in zip(edges, edges[1:]) for i in _new_words(chars[a:b])]


def _with_new_words(s: str, at: list[int]) -> list[int]:
    ends, out, k = [*at[1:], len(s)], [], 0
    while k < len(at):
        n = k
        while n < len(at) and ends[n] - at[n] == 1:
            n += 1
        out += [at[k] + i for i in _cut(s[at[k]:at[n - 1] + 1])] if n > k + 1 else [at[k]]
        k = max(n, k + 1)
    return out


def _leans(s: str, at: list[int]) -> set[int]:
    before, after = _affixes()
    out = set()
    for a, b, c, d in zip([0, *at], at, [*at[1:], len(s)], [*at[2:], len(s), len(s)]):
        ch, places = s[b], _places().get(s[b], dict.fromkeys("BMES", NEVER))
        lone = c - b == 1
        if lone and places["S"] > max(places["B"], places["E"]) + 0.1:
            continue
        if before[ch] >= max(5, 2 * after[ch]):
            if lone and d - c > 1:
                out.add(c)
        elif b - a > 1 and (after[ch] >= 5 or places["E"] > places["B"] + 1) and (lone or s[b:c] not in _weights()[0]):
            out.add(b)
    return out


def words(text: str, whole: list[tuple[int, int]]) -> tuple[set[int], set[int]]:
    starts: set[int] = set()
    leaning: set[int] = set()
    for run in HAN.finditer(text):
        a, b, s = run.start(), run.end(), run.group()
        at = _with_new_words(s, _known_words(s, [(max(x, a) - a, min(y, b) - a) for x, y in whole if x < b and y > a]))
        starts |= {a + i for i in at} | {b}
        leaning |= {a + i for i in _leans(s, at)}
    return starts, leaning
