from __future__ import annotations

import math
import re
from functools import lru_cache

import numpy as np
import skia

N = 48
_T = np.arange(N + 1) / N
_U = 1 - _T
_B = np.stack([_U * _U * _U, 3 * _U * _U * _T, 3 * _U * _T * _T, _T * _T * _T])


def _hypot(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    x, y = np.abs(x), np.abs(y)
    m = np.maximum(x, y)
    s = np.where(m == 0, 1.0, m)
    a, b = x / s, y / s
    return np.where(m == 0, 0.0, np.sqrt(a * a + b * b) * m)
_CMD = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]")
_NUM = re.compile(r"[+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?")
_ARGC = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}


class Sub:
    __slots__ = ("segs", "closed", "_tab")

    def __init__(self, segs, closed: bool):
        self.segs = np.asarray(segs, dtype=np.float64).reshape(-1, 8)
        self.closed = closed
        self._tab = None

    @property
    def tab(self) -> np.ndarray:
        if self._tab is None:
            g = self.segs
            xs = _B[0] * g[:, 0:1] + _B[1] * g[:, 2:3] + _B[2] * g[:, 4:5] + _B[3] * g[:, 6:7]
            ys = _B[0] * g[:, 1:2] + _B[1] * g[:, 3:4] + _B[2] * g[:, 5:6] + _B[3] * g[:, 7:8]
            d = _hypot(np.diff(xs, axis=1), np.diff(ys, axis=1))
            self._tab = np.concatenate([np.zeros((len(g), 1)), np.cumsum(d, axis=1)], axis=1)
        return self._tab

    @property
    def seg_lens(self) -> np.ndarray:
        return self.tab[:, N]

    @property
    def length(self) -> float:
        return sum(self.seg_lens.tolist())


def _line(x0, y0, x1, y1):
    return [x0, y0, x0 + (x1 - x0) / 3, y0 + (y1 - y0) / 3, x0 + (x1 - x0) * 2 / 3, y0 + (y1 - y0) * 2 / 3, x1, y1]


def _arc(x0, y0, rx, ry, phi, large, sweep, x, y):
    if rx == 0 or ry == 0:
        return [_line(x0, y0, x, y)]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    f = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        f = -f
    cxp, cyp = f * rx * y1 / ry, -f * ry * x1 / rx
    cx, cy = cp * cxp - sp * cyp + (x0 + x) / 2, sp * cxp + cp * cyp + (y0 + y) / 2

    def ang(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    t1 = ang(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry)
    dt = ang((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    if sweep and dt < 0:
        dt += 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    step = dt / n
    k = 4 / 3 * math.tan(step / 4)

    def pt(a):
        return (cx + cp * rx * math.cos(a) - sp * ry * math.sin(a), cy + sp * rx * math.cos(a) + cp * ry * math.sin(a))

    def dpt(a):
        return (-cp * rx * math.sin(a) - sp * ry * math.cos(a), -sp * rx * math.sin(a) + cp * ry * math.cos(a))
    out, a, px, py = [], t1, x0, y0
    for i in range(n):
        b = a + step
        ex, ey = (x, y) if i == n - 1 else pt(b)
        da, db = dpt(a), dpt(b)
        out.append([px, py, px + k * da[0], py + k * da[1], ex - k * db[0], ey - k * db[1], ex, ey])
        a, px, py = b, ex, ey
    return out


def _tokens(d: str) -> list[str]:
    out, i, n = [], 0, len(d)
    while i < n:
        ch = d[i]
        if ch in " \t\r\n,":
            i += 1
        elif _CMD.match(ch):
            out.append(ch)
            i += 1
        else:
            m = _NUM.match(d, i)
            if not m:
                raise ValueError(f'bad SVG path data near "{d[i:i + 12]}"')
            out.append(m.group(0))
            i = m.end()
    return out


@lru_cache(maxsize=1024)
def _parse(d: str) -> tuple:
    tk = _tokens(d)
    subs: list[tuple[list, list]] = []
    cur = None
    x = y = sx = sy = 0.0
    cmd = lc = lq = None
    i = 0

    def start(nx, ny):
        nonlocal cur, x, y, sx, sy
        cur = ([], [False])
        subs.append(cur)
        x = sx = nx
        y = sy = ny

    def add(s):
        nonlocal x, y
        if cur is None:
            start(x, y)
        cur[0].append(s)
        x, y = s[6], s[7]
    while i < len(tk):
        if tk[i].isalpha():
            cmd = tk[i]
            i += 1
        elif cmd is None:
            raise ValueError("SVG path data must start with M")
        c, rel = cmd.lower(), cmd.islower()
        if c == "z":
            if cur is not None:
                if math.hypot(x - sx, y - sy) > 1e-9:
                    cur[0].append(_line(x, y, sx, sy))
                cur[1][0] = True
            x, y, cur, lc, lq = sx, sy, None, None, None
            continue
        a = [float(v) for v in tk[i:i + _ARGC[c]]]
        if len(a) < _ARGC[c] or not all(math.isfinite(v) for v in a):
            raise ValueError(f"SVG path data: {cmd} needs {_ARGC[c]} numbers")
        i += _ARGC[c]
        ox, oy = (x, y) if rel else (0.0, 0.0)
        nc = nq = None
        if c == "m":
            start(a[0] + ox, a[1] + oy)
            cmd = "l" if rel else "L"
        elif c == "l":
            add(_line(x, y, a[0] + ox, a[1] + oy))
        elif c == "h":
            add(_line(x, y, a[0] + (x if rel else 0), y))
        elif c == "v":
            add(_line(x, y, x, a[0] + (y if rel else 0)))
        elif c == "c":
            add([x, y, a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy, a[4] + ox, a[5] + oy])
            nc = (a[2] + ox, a[3] + oy)
        elif c == "s":
            r1 = (2 * x - lc[0], 2 * y - lc[1]) if lc else (x, y)
            add([x, y, r1[0], r1[1], a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy])
            nc = (a[0] + ox, a[1] + oy)
        elif c in ("q", "t"):
            q = (a[0] + ox, a[1] + oy) if c == "q" else ((2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y))
            ex, ey = (a[2] if c == "q" else a[0]) + ox, (a[3] if c == "q" else a[1]) + oy
            add([x, y, x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y), ex + 2 / 3 * (q[0] - ex),
                 ey + 2 / 3 * (q[1] - ey), ex, ey])
            nq = q
        elif c == "a":
            for s in _arc(x, y, a[0], a[1], a[2] * math.pi / 180, bool(a[3]), bool(a[4]), a[5] + ox, a[6] + oy):
                add(s)
        lc, lq = nc, nq
    return tuple((np.asarray(s, dtype=np.float64).reshape(-1, 8), c[0]) for s, c in subs if s)


def parse(d) -> list[Sub]:
    if not isinstance(d, str):
        return []
    return [Sub(s, c) for s, c in _parse(d)]


def scale(subs: list[Sub], sx: float, sy: float, dx: float = 0.0, dy: float = 0.0) -> list[Sub]:
    m = np.array([sx, sy] * 4)
    o = np.array([dx, dy] * 4)
    return [Sub(s.segs * m + o, s.closed) for s in subs]


def _fmt(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def to_d(subs: list[Sub]) -> str:
    out = []
    for s in subs:
        if not len(s.segs):
            continue
        g = s.segs
        d = [f"M{_fmt(g[0, 0])} {_fmt(g[0, 1])}"]
        d += ["C" + " ".join(_fmt(v) for v in row[2:]) for row in g]
        out.append("".join(d) + ("Z" if s.closed else ""))
    return "".join(out)


def to_skia(subs: list[Sub]) -> skia.Path:
    path = skia.Path()
    for s in subs:
        g = s.segs
        if not len(g):
            continue
        path.moveTo(g[0, 0], g[0, 1])
        for r in g:
            path.cubicTo(r[2], r[3], r[4], r[5], r[6], r[7])
        if s.closed:
            path.close()
    path.setIsVolatile(True)
    return path


def length(subs: list[Sub]) -> float:
    return sum(s.length for s in subs)


def _bez(g, t):
    u = 1 - t
    a, b, c, e = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return a * g[0] + b * g[2] + c * g[4] + e * g[6], a * g[1] + b * g[3] + c * g[5] + e * g[7]


def _tangent(g, t) -> float:
    u = 1 - t
    dx = 3 * u * u * (g[2] - g[0]) + 6 * u * t * (g[4] - g[2]) + 3 * t * t * (g[6] - g[4])
    dy = 3 * u * u * (g[3] - g[1]) + 6 * u * t * (g[5] - g[3]) + 3 * t * t * (g[7] - g[5])
    if abs(dx) + abs(dy) < 1e-12:
        dx, dy = g[6] - g[0], g[7] - g[1]
    return math.atan2(dy, dx)


def _t_at(tb: np.ndarray, s: float) -> float:
    L = tb[N]
    if s <= 0 or L <= 0:
        return 0.0
    if s >= L:
        return 1.0
    hi = max(int(np.searchsorted(tb, s, "left")), 1)
    lo = hi - 1
    return (lo + (s - tb[lo]) / max(tb[hi] - tb[lo], 1e-12)) / N


def _split(g, t):
    p0, p1, p2, p3 = (g[0], g[1]), (g[2], g[3]), (g[4], g[5]), (g[6], g[7])

    def l(a, b):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    a, b, c = l(p0, p1), l(p1, p2), l(p2, p3)
    d, e = l(a, b), l(b, c)
    f = l(d, e)
    return [*p0, *a, *d, *f], [*f, *e, *c, *p3]


def _part(g, t0, t1):
    if t0 <= 0 and t1 >= 1:
        return list(g)
    h = _split(g, t1)[0] if t1 < 1 else list(g)
    if t0 > 0:
        h = _split(h, t0 / t1)[1]
    return h


def cut(s: Sub, a: float, b: float) -> list:
    out, acc = [], 0.0
    tab, lens = s.tab, s.seg_lens
    for i, g in enumerate(s.segs):
        L = float(lens[i])
        lo, hi = acc, acc + L
        acc = hi
        if hi <= a or lo >= b or L <= 0:
            continue
        out.append(_part(g, _t_at(tab[i], a - lo) if a > lo else 0.0, _t_at(tab[i], b - lo) if b < hi else 1.0))
    return out


def _intervals(start, end, offset):
    s, e = min(start, end), max(start, end)
    if e - s >= 1 - 1e-9:
        return "all"
    if e - s <= 1e-9:
        return []
    s += offset
    e += offset
    k = math.floor(s)
    s -= k
    e -= k
    return [(s, e)] if e <= 1 else [(s, 1.0), (0.0, e - 1)]


def _open(segs) -> list[Sub]:
    return [Sub(segs, False)] if segs else []


def _trim_sub(s: Sub, iv, L: float) -> list[Sub]:
    if iv == "all":
        return [s]
    if not iv:
        return []
    if len(iv) == 2 and s.closed:
        return _open(cut(s, iv[0][0] * L, L) + cut(s, 0, iv[1][1] * L))
    return [x for a, b in iv for x in _open(cut(s, a * L, b * L))]


def trim(subs: list[Sub], start: float, end: float, offset: float = 0.0, mode: str = "sequential") -> list[Sub]:
    iv = _intervals(start, end, offset or 0.0)
    if iv == "all":
        return subs
    if mode == "simultaneous":
        return [x for s in subs for x in _trim_sub(s, iv, s.length)]
    total, out, acc = length(subs), [], 0.0
    for s in subs:
        L = s.length
        if L <= 0 or total <= 0:
            continue
        lo, hi = acc / total, (acc + L) / total
        acc += L
        local = []
        for a, b in iv:
            x, y = max(a, lo), min(b, hi)
            if y > x + 1e-12:
                local.append(((x - lo) / (hi - lo), (y - lo) / (hi - lo)))
        if len(local) == 1 and local[0][0] <= 1e-9 and local[0][1] >= 1 - 1e-9:
            out.append(s)
        elif len(local) == 2 and local[0][0] > local[1][0]:
            out += _trim_sub(s, local, L)
        else:
            out += [x for a, b in local for x in _open(cut(s, a * L, b * L))]
    return out


def at(subs: list[Sub], ln: float) -> tuple[float, float, float]:
    acc, last = 0.0, None
    for s in subs:
        tab, lens = s.tab, s.seg_lens
        for i, g in enumerate(s.segs):
            L = float(lens[i])
            if ln <= acc + L:
                t = _t_at(tab[i], ln - acc)
                x, y = _bez(g, t)
                return float(x), float(y), math.degrees(_tangent(g, t))
            acc += L
            last = g
    if last is None:
        return 0.0, 0.0, 0.0
    return float(last[6]), float(last[7]), math.degrees(_tangent(last, 1.0))


def trim_ends(subs: list[Sub], start: float, end: float, offset: float = 0.0) -> tuple[tuple, tuple]:
    total = length(subs)

    def pos(f):
        q = f + (offset or 0.0)
        r = q - math.floor(q)
        if r < 1e-9 and q > 1e-9:
            r = 1.0
        return r * total
    return at(subs, pos(max(start, end))), at(subs, pos(min(start, end)))


def _split2(segs: list) -> list:
    lens = [Sub([g], False).length for g in segs]
    bi = max(range(len(segs)), key=lambda i: (lens[i], -i))
    a, b = _split(segs[bi], 0.5)
    return segs[:bi] + [a, b] + segs[bi + 1:]


@lru_cache(maxsize=256)
def _pairs(a: str, b: str):
    A = [[list(r) for r in s.segs] for s in parse(a)]
    B = [[list(r) for r in s.segs] for s in parse(b)]
    ca = [s.closed for s in parse(a)]
    cb = [s.closed for s in parse(b)]
    if not A or not B:
        return None
    for X, C, n in ((A, ca, len(B)), (B, cb, len(A))):
        while len(X) < n:
            g = X[-1][-1]
            X.append([[g[6], g[7]] * 4])
            C.append(False)
    out = []
    for i in range(len(A)):
        ga, gb = A[i], B[i]
        while len(ga) < len(gb):
            ga = _split2(ga)
        while len(gb) < len(ga):
            gb = _split2(gb)
        closed = ca[i] and cb[i]
        if closed and len(gb) > 1:
            n, best, bd = len(gb), 0, math.inf
            for r in range(n):
                d = 0.0
                for j in range(len(ga)):
                    dx, dy = ga[j][0] - gb[(j + r) % n][0], ga[j][1] - gb[(j + r) % n][1]
                    d += dx * dx + dy * dy
                if d < bd:
                    bd, best = d, r
            gb = gb[best:] + gb[:best]
        out.append((np.asarray(ga, dtype=np.float64), np.asarray(gb, dtype=np.float64), closed))
    return out


def morph(a: str, b: str, k: float) -> str:
    pairs = _pairs(a, b)
    if pairs is None:
        return a if k < 1 else b
    return to_d([Sub(ga + (gb - ga) * k, c) for ga, gb, c in pairs])


PATHLIKE = re.compile(r"^\s*[Mm]\s*[-+.\d]")


def lerp_path(a, b, k: float):
    if isinstance(a, str) and isinstance(b, str) and PATHLIKE.match(a) and PATHLIKE.match(b):
        return a if k <= 0 else b if k >= 1 else morph(a, b, k)
    return None


K = 0.5522847498


def ellipse_d(cx, cy, rx, ry) -> str:
    cx, cy, rx, ry = (float(v) for v in (cx, cy, rx, ry))
    return (f"M{cx!r} {cy - ry!r}C{cx + K * rx!r} {cy - ry!r} {cx + rx!r} {cy - K * ry!r} {cx + rx!r} {cy!r}"
            f"C{cx + rx!r} {cy + K * ry!r} {cx + K * rx!r} {cy + ry!r} {cx!r} {cy + ry!r}"
            f"C{cx - K * rx!r} {cy + ry!r} {cx - rx!r} {cy + K * ry!r} {cx - rx!r} {cy!r}"
            f"C{cx - rx!r} {cy - K * ry!r} {cx - K * rx!r} {cy - ry!r} {cx!r} {cy - ry!r}Z")


def rect_d(x, y, w, h, r) -> str:
    x, y, w, h, r = (float(v) for v in (x, y, w, h, r))
    if r <= 0:
        return f"M{x!r} {y!r}H{x + w!r}V{y + h!r}H{x!r}Z"
    return (f"M{x + r!r} {y!r}H{x + w - r!r}A{r!r} {r!r} 0 0 1 {x + w!r} {y + r!r}V{y + h - r!r}"
            f"A{r!r} {r!r} 0 0 1 {x + w - r!r} {y + h!r}H{x + r!r}A{r!r} {r!r} 0 0 1 {x!r} {y + h - r!r}"
            f"V{y + r!r}A{r!r} {r!r} 0 0 1 {x + r!r} {y!r}Z")


def poly_d(pts) -> str:
    return "M" + "L".join(f"{float(x)!r} {float(y)!r}" for x, y in pts) + "Z"
