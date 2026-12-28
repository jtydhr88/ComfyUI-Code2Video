from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

TYPEFACES = Path(__file__).resolve().parents[4] / "web" / "runtime" / "fonts" / "typeface"
_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _bezier(ctrl: list, n: int) -> list:
    pts = np.asarray(ctrl, float)
    t = np.linspace(0, 1, n + 1)[1:, None]
    k = len(pts) - 1
    out = np.zeros((len(t), 2))
    for i, c in enumerate(pts):
        out += math.comb(k, i) * (1 - t) ** (k - i) * t ** i * c
    return [tuple(x) for x in out]


def typeface_rings(data: dict, text: str, size: float, curve_segments: int) -> tuple[list, list]:
    """Font.generateShapes of three.js: glyph outlines placed by advance `ha`, lines by the bounding-box height.
    Returns (rings, missing characters)."""
    scale = size / data["resolution"]
    bb = data["boundingBox"]
    line_h = (bb["yMax"] - bb["yMin"] + data["underlineThickness"]) * scale
    rings, missing, ox, oy = [], [], 0.0, 0.0
    for ch in text.replace("\r\n", "\n").replace("\r", "\n"):
        if ch == "\n":
            ox, oy = 0.0, oy - line_h
            continue
        g = data["glyphs"].get(ch)
        if g is None:
            missing.append(ch)
            g = data["glyphs"].get("?")
            if g is None:
                continue
        o = (g.get("o") or "").split()
        i, cur, pts = 0, None, []
        while i < len(o):
            a = o[i]
            i += 1
            if a == "m":
                if len(pts) > 2:
                    rings.append(pts)
                cur = (float(o[i]) * scale + ox, float(o[i + 1]) * scale + oy)
                pts, i = [cur], i + 2
            elif a == "l":
                cur = (float(o[i]) * scale + ox, float(o[i + 1]) * scale + oy)
                pts.append(cur)
                i += 2
            elif a in ("q", "b"):
                n = 2 if a == "q" else 3
                vals = [(float(o[i + 2 * k]) * scale + ox, float(o[i + 2 * k + 1]) * scale + oy) for k in range(n)]
                i += 2 * n
                pts.extend(_bezier([cur, *vals[1:], vals[0]], curve_segments))
                cur = vals[0]
        if len(pts) > 2:
            rings.append(pts)
        ox += g["ha"] * scale
    return rings, missing


def _arc(x0, y0, rx, ry, phi, large, sweep, x, y, n):
    if rx == 0 or ry == 0:
        return [(x, y)]
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    k = math.sqrt(max(num, 0) / max(rx * rx * y1 * y1 + ry * ry * x1 * x1, 1e-30))
    if large == sweep:
        k = -k
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx, cy = c * cx1 - s * cy1 + (x0 + x) / 2, s * cx1 + c * cy1 + (y0 + y) / 2

    def ang(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    out = []
    for i in range(1, n + 1):
        a = t1 + dt * i / n
        out.append((cx + rx * math.cos(a) * c - ry * math.sin(a) * s, cy + rx * math.cos(a) * s + ry * math.sin(a) * c))
    return out


def svg_rings(d: str, curve_segments: int) -> list:
    toks = _TOK.findall(d or "")
    rings, pts = [], []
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
                if len(pts) > 2:
                    rings.append(pts)
                pts, x, y = [], sx, sy
                last_c = last_q = None
                continue
        if cmd is None:
            raise ValueError(f"SVG path data does not start with a command: {d[:40]!r}")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            if len(pts) > 2:
                rings.append(pts)
            x, y = [a + b for a, b in zip(nums(2), (ox, oy))]
            pts, sx, sy = [(x, y)], x, y
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = [a + b for a, b in zip(nums(2), (ox, oy))]
            pts.append((x, y))
        elif c == "H":
            x = nums(1)[0] + (x if rel else 0)
            pts.append((x, y))
        elif c == "V":
            y = nums(1)[0] + (y if rel else 0)
            pts.append((x, y))
        elif c in "CS":
            if c == "C":
                v = nums(6)
                c1 = (v[0] + ox, v[1] + oy)
                c2, end = (v[2] + ox, v[3] + oy), (v[4] + ox, v[5] + oy)
            else:
                v = nums(4)
                c1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
                c2, end = (v[0] + ox, v[1] + oy), (v[2] + ox, v[3] + oy)
            pts.extend(_bezier([(x, y), c1, c2, end], curve_segments))
            last_c, (x, y) = c2, end
        elif c in "QT":
            if c == "Q":
                v = nums(4)
                q, end = (v[0] + ox, v[1] + oy), (v[2] + ox, v[3] + oy)
            else:
                v = nums(2)
                q = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
                end = (v[0] + ox, v[1] + oy)
            pts.extend(_bezier([(x, y), q, end], curve_segments))
            last_q, (x, y) = q, end
        elif c == "A":
            v = nums(7)
            end = (v[5] + ox, v[6] + oy)
            pts.extend(_arc(x, y, v[0], v[1], v[2], bool(v[3]), bool(v[4]), *end, curve_segments))
            x, y = end
        if c not in "CS":
            last_c = None
        if c not in "QT":
            last_q = None
    if len(pts) > 2:
        rings.append(pts)
    return [[(px, -py) for px, py in r] for r in rings]


def _winding(ring: np.ndarray, x: float, y: float) -> int:
    a, b = ring, np.roll(ring, -1, 0)
    side = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])
    up = (a[:, 1] <= y) & (b[:, 1] > y) & (side > 0)
    down = (a[:, 1] > y) & (b[:, 1] <= y) & (side < 0)
    return int(up.sum() - down.sum())


def shapes_of(rings: list) -> list:
    import shapely
    from shapely.geometry import LineString
    from shapely.geometry.polygon import orient
    rings = [np.asarray(r, float) for r in rings if len(r) > 2]
    if not rings:
        return []
    lines = shapely.unary_union([LineString([*r, r[0]]) for r in rings])
    faces = [f for f in shapely.get_parts(shapely.polygonize(shapely.get_parts(lines)))
             if f.area > 1e-12 and sum(_winding(r, *f.representative_point().coords[0]) for r in rings)]
    out = []
    for g in shapely.get_parts(shapely.unary_union(faces)):
        if g.geom_type == "Polygon" and not g.is_empty:
            out.append(orient(g, 1.0))
    return out


def typeface_data(font: str, weight: int, path: str | Path | None = None) -> dict:
    p = Path(path) if path else TYPEFACES / f"{font.lower().replace(' ', '-')}-{int(weight)}.json"
    if not p.is_file():
        raise ValueError(f"no glyphs for {font} {weight}: {p.name} is missing (the Python step makes it before a "
                         "render)")
    return json.loads(p.read_text("utf-8"))
