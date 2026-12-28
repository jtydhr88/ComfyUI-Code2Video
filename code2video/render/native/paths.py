from __future__ import annotations

import math
import re
from functools import lru_cache

import skia

_TOKENS = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


@lru_cache(maxsize=256)
def _svg_path(d: str) -> skia.Path:
    toks = _TOKENS.findall(d)
    path = skia.Path()
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    last_c = last_q = None

    def nums(k):
        nonlocal i
        v = [float(t) for t in toks[i:i + k]]
        i += k
        return v
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                path.close()
                x, y = sx, sy
                last_c = last_q = None
                continue
        if cmd is None:
            raise ValueError(f"path data does not start with a command: {d[:40]!r}")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            x, y = [a + b for a, b in zip(nums(2), (ox, oy))]
            path.moveTo(x, y)
            sx, sy = x, y
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = [a + b for a, b in zip(nums(2), (ox, oy))]
            path.lineTo(x, y)
        elif c == "H":
            x = nums(1)[0] + (x if rel else 0)
            path.lineTo(x, y)
        elif c == "V":
            y = nums(1)[0] + (y if rel else 0)
            path.lineTo(x, y)
        elif c == "C":
            v = nums(6)
            x1, y1, x2, y2, x, y = v[0] + ox, v[1] + oy, v[2] + ox, v[3] + oy, v[4] + ox, v[5] + oy
            path.cubicTo(x1, y1, x2, y2, x, y)
            last_c = (x2, y2)
        elif c == "S":
            v = nums(4)
            x1, y1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
            x2, y2, x, y = v[0] + ox, v[1] + oy, v[2] + ox, v[3] + oy
            path.cubicTo(x1, y1, x2, y2, x, y)
            last_c = (x2, y2)
        elif c == "Q":
            v = nums(4)
            last_q = (v[0] + ox, v[1] + oy)
            path.quadTo(*last_q, v[2] + ox, v[3] + oy)
            x, y = v[2] + ox, v[3] + oy
        elif c == "T":
            v = nums(2)
            q = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
            x, y = v[0] + ox, v[1] + oy
            path.quadTo(*q, x, y)
            last_q = q
        elif c == "A":
            v = nums(7)
            x, y = v[5] + ox, v[6] + oy
            path.arcTo(v[0], v[1], v[2], skia.Path.ArcSize.kLarge_ArcSize if v[3] else skia.Path.ArcSize.kSmall_ArcSize,
                       skia.PathDirection.kCW if v[4] else skia.PathDirection.kCCW, x, y)
        if c not in "CS":
            last_c = None
        if c not in "QT":
            last_q = None
    return path


def svg_path(d: str) -> skia.Path:
    return skia.Path(_svg_path(d or ""))


def star_points(n: int, w: float, h: float, sw: float, inner: float | None) -> list[tuple[float, float]]:
    rx, ry = (w - sw) / 2, (h - sw) / 2
    out = []
    for i in range(int(n)):
        a = -math.pi / 2 + i * 2 * math.pi / n
        k = inner if inner is not None and i % 2 else 1
        out.append((w / 2 + rx * k * math.cos(a), h / 2 + ry * k * math.sin(a)))
    return out
