from __future__ import annotations

import unicodedata

CONTROLS = {0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}
_PAIRS = "()[]{}\u0f3a\u0f3b\u0f3c\u0f3d\u169b\u169c\u2045\u2046\u207d\u207e\u208d\u208e\u2329\u232a\u2768\u2769" \
         "\u276a\u276b\u276c\u276d\u276e\u276f\u2770\u2771\u2772\u2773\u2774\u2775\u27e6\u27e7\u27e8\u27e9" \
         "\u27ea\u27eb\u2983\u2984\u2985\u2986\u3008\u3009\u300a\u300b\u300c\u300d\u300e\u300f\u3010\u3011" \
         "\u3014\u3015\u3016\u3017\u3018\u3019\u301a\u301b\ufe59\ufe5a\ufe5b\ufe5c\ufe5d\ufe5e\uff08\uff09" \
         "\uff3b\uff3d\uff5b\uff5d\uff5f\uff60\uff62\uff63"
OPEN = {_PAIRS[i]: i for i in range(0, len(_PAIRS), 2)}
CLOSE = {_PAIRS[i + 1]: i for i in range(0, len(_PAIRS), 2)}


class BidiControls(ValueError):
    pass


def classes(text: str) -> list[str]:
    return [unicodedata.bidirectional(c) or "L" for c in text]


def has_rtl(text: str) -> bool:
    return any(unicodedata.bidirectional(c) in ("R", "AL", "AN") for c in text)


def levels(text: str) -> list[int]:
    if any(ord(c) in CONTROLS for c in text):
        raise BidiControls("explicit bidi controls (embeddings, overrides, isolates) are not supported")
    t = classes(text)
    n = len(t)
    for i in range(n):
        if t[i] == "BN":
            t[i] = t[i - 1] if i else "L"
    prev = "L"
    for i in range(n):
        if t[i] == "NSM":
            t[i] = "ON" if prev in ("LRI", "RLI", "FSI", "PDI") else prev
        prev = t[i] if t[i] != "B" else "L"
    last = "L"
    for i in range(n):
        c = t[i]
        if c in ("L", "R", "AL"):
            last = c
        elif c == "B":
            last = "L"
        elif c == "EN" and last == "AL":
            t[i] = "AN"
        if t[i] == "AL":
            t[i] = "R"
    for i in range(1, n - 1):
        if t[i] == "ES" and t[i - 1] == "EN" and t[i + 1] == "EN":
            t[i] = "EN"
        elif t[i] == "CS" and t[i - 1] == t[i + 1] and t[i - 1] in ("EN", "AN"):
            t[i] = t[i - 1]
    i = 0
    while i < n:
        if t[i] == "ET":
            j = i
            while j < n and t[j] == "ET":
                j += 1
            if (i > 0 and t[i - 1] == "EN") or (j < n and t[j] == "EN"):
                for k in range(i, j):
                    t[k] = "EN"
            i = j
        else:
            i += 1
    for i in range(n):
        if t[i] in ("ES", "ET", "CS"):
            t[i] = "ON"
    last = "L"
    for i in range(n):
        if t[i] in ("L", "R"):
            last = t[i]
        elif t[i] == "B":
            last = "L"
        elif t[i] == "EN" and last == "L":
            t[i] = "L"
    ni = ("B", "S", "WS", "ON")

    def strong(c):
        return "R" if c in ("R", "EN", "AN") else c
    stack, pairs = [], []
    for i, ch in enumerate(text):
        if t[i] != "ON":
            continue
        if ch in OPEN:
            if len(stack) == 63:
                break
            stack.append((OPEN[ch], i))
        elif ch in CLOSE:
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == CLOSE[ch]:
                    pairs.append((stack[k][1], i))
                    del stack[k:]
                    break
    for a, b in sorted(pairs):
        inside = {strong(t[k]) for k in range(a + 1, b)} & {"L", "R"}
        if "L" in inside:
            d = "L"
        elif "R" in inside:
            d = "L"
            for k in range(a - 1, -1, -1):
                s = strong(t[k])
                if s in ("L", "R"):
                    d = s
                    break
                if t[k] == "B":
                    break
        else:
            continue
        t[a] = t[b] = d
    i = 0
    while i < n:
        if t[i] in ni and t[i] != "B":
            j = i
            while j < n and t[j] in ni and t[j] != "B":
                j += 1
            before = strong(t[i - 1]) if i > 0 and t[i - 1] != "B" else "L"
            after = strong(t[j]) if j < n and t[j] != "B" else "L"
            d = before if before == after else "L"
            for k in range(i, j):
                t[k] = d
            i = j
        else:
            i += 1
    out = []
    for c in t:
        out.append(1 if c == "R" else 2 if c in ("AN", "EN") else 0)
    return out


def line_levels(units: list[str], lv: list[int]) -> list[int]:
    def cls(u):
        return unicodedata.bidirectional(u[0]) if u else "WS"
    out = list(lv)
    i = len(units) - 1
    while i >= 0 and cls(units[i]) in ("WS", "S", "B", "BN"):
        out[i] = 0
        i -= 1
    for k, u in enumerate(units):
        if cls(u) in ("S", "B"):
            out[k] = 0
            j = k - 1
            while j >= 0 and cls(units[j]) in ("WS", "BN"):
                out[j] = 0
                j -= 1
    return out


def visual_order(lv: list[int]) -> list[int]:
    order = list(range(len(lv)))
    if not lv:
        return order
    hi = max(lv)
    lo_odd = min((x for x in lv if x % 2), default=None)
    if lo_odd is None:
        return order
    for level in range(hi, lo_odd - 1, -1):
        i = 0
        while i < len(order):
            if lv[order[i]] >= level:
                j = i
                while j < len(order) and lv[order[j]] >= level:
                    j += 1
                order[i:j] = order[i:j][::-1]
                i = j
            else:
                i += 1
    return order
