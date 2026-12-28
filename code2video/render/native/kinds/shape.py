from __future__ import annotations

import math
import warnings
from functools import lru_cache

import skia

from .. import geometry as G
from .. import text as T
from ..errors import NotCovered
from ..paint import fill_paint, fill_rect
from ..paths import star_points
from ..registry import LayerKind, native_layer
from ..values import LERPERS

if G.lerp_path not in LERPERS:
    LERPERS.append(G.lerp_path)

CAPS = {"butt": skia.Paint.kButt_Cap, "round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}
JOINS = {"miter": skia.Paint.kMiter_Join, "round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}
_warned: set = set()


@native_layer("background", ends=False)
class Background(LayerKind):
    def layout(self, node, st, ctx):
        return node.scope.W, node.scope.H

    def draw(self, canvas, node, st, ctx):
        fill_rect(canvas, skia.Rect.MakeWH(st.w, st.h), st.params["fill"], st.w, st.h, css=True)

    def static(self, node):
        return True


def _text_subs(p: dict, H: float, label: str) -> tuple[list, float, float]:
    chars = (p.get("glyphs") or {}).get("chars") or {}
    return _text_cached(str(p.get("text") if p.get("text") is not None else ""), p.get("font") or "Inter",
                        p["font_size"] * H, int(p.get("weight") or 400), float(p.get("letter_spacing") or 0),
                        tuple(sorted(chars.items())), label)


@lru_cache(maxsize=64)
def _text_cached(text: str, font: str, fs: float, weight: int, ls: float, glyphs: tuple, label: str):
    lay = T.layout(text, T.Style(font, fs, weight, False, ls, 1.2, 0.0, "left", 0.0))
    chars = dict(glyphs)
    subs = []
    for ln in lay.lines:
        seen = set()
        for r in ln.runs:
            for x, gi in zip(r.xs, r.graphemes):
                if gi in seen:
                    continue
                seen.add(gi)
                ch = lay.graphemes[gi]
                if ch.isspace():
                    continue
                d = chars.get(ch)
                if d is None:
                    if (label, ch) not in _warned:
                        _warned.add((label, ch))
                        warnings.warn(f"shape text {label}: no outline for {ch!r} (outlines are prepared by the "
                                      "Python render path for bundled fonts)")
                    continue
                subs += G.scale(G.parse(d), fs, fs, ln.x + x, ln.baseline)
    return subs, float(round(lay.width)), float(round(lay.height))


def _math_runs(p: dict, H: float) -> tuple[list, float, float]:
    m = (p.get("glyphs") or {}).get("math") or {"w": 0, "h": 0, "parts": []}
    fs = p["font_size"] * H
    want = {x.strip() for x in str(p.get("part") or "").split(",") if x.strip()}
    runs = [(q["color"], G.scale(G.parse(q["d"]), fs, fs)) for q in m["parts"]
            if not want or (q["class"] or "rest") in want]
    return runs, m["w"] * fs, m["h"] * fs


def _trim_runs(runs: list, t0: float, t1: float, off: float, mode: str) -> list:
    if mode == "simultaneous":
        return [(c, G.trim(s, t0, t1, off, mode)) for c, s in runs]
    iv = G._intervals(t0, t1, off)
    if iv == "all":
        return runs
    lens = [G.length(s) for _, s in runs]
    total, acc, out = sum(lens), 0.0, []
    for (c, s), L in zip(runs, lens):
        lo, hi = acc / total if total else 0, (acc + L) / total if total else 0
        acc += L
        shown = []
        for a, b in iv:
            x, y = max(a, lo), min(b, hi)
            if y > x + 1e-12:
                shown += G.trim(s, (x - lo) / (hi - lo), (y - lo) / (hi - lo))
        out.append((c, shown))
    return out


def _geometry(p: dict, w: float, h: float, sw: float, H: float) -> list:
    k = p["shape"]
    return _geometry_cached(k, w, h, sw, H, p.get("radius") if k == "rect" else None,
                            p.get("sides") if k == "polygon" else None, p.get("points") if k == "star" else None,
                            p.get("inner_radius") if k == "star" else None, p.get("path") if k == "path" else None)


@lru_cache(maxsize=256)
def _geometry_cached(kind, w, h, sw, H, radius, sides, points, inner, path) -> list:
    p = {"shape": kind, "radius": radius, "sides": sides, "points": points, "inner_radius": inner, "path": path}
    if kind == "ellipse":
        return G.parse(G.ellipse_d(w / 2, h / 2, max((w - sw) / 2, 0), max((h - sw) / 2, 0)))
    if kind == "polygon":
        return G.parse(G.poly_d(star_points(p["sides"], w, h, sw, None)))
    if kind == "star":
        return G.parse(G.poly_d(star_points(p["points"] * 2, w, h, sw, p["inner_radius"])))
    if kind == "line":
        return G.parse(f"M0 {h / 2!r}H{float(w)!r}")
    if kind == "path":
        return G.scale(G.parse(p.get("path") or ""), w, h)
    if kind == "rect":
        r = max(min(p["radius"] * H, (w - sw) / 2, (h - sw) / 2), 0)
        return G.parse(G.rect_d(sw / 2, sw / 2, max(w - sw, 0), max(h - sw, 0), r))
    raise NotCovered(f"shape {kind!r} is not a shape the native backend knows")


def _native(p: dict, w: float, h: float, sw: float, H: float) -> skia.Path | None:
    kind, path = p["shape"], skia.Path()
    if kind == "ellipse":
        rx, ry = max((w - sw) / 2, 0), max((h - sw) / 2, 0)
        path.addOval(skia.Rect.MakeLTRB(w / 2 - rx, h / 2 - ry, w / 2 + rx, h / 2 + ry))
    elif kind in ("polygon", "star"):
        pts = star_points(p["sides"] if kind == "polygon" else p["points"] * 2, w, h, sw,
                          None if kind == "polygon" else p["inner_radius"])
        path.addPoly([skia.Point(x, y) for x, y in pts], True)
    elif kind == "line":
        path.moveTo(0, h / 2)
        path.lineTo(w, h / 2)
    elif kind == "rect":
        r = max(min(p["radius"] * H, (w - sw) / 2, (h - sw) / 2), 0)
        path.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sw / 2, sw / 2, max(w - sw, 0), max(h - sw, 0)),
                                            r, r))
    else:
        return None
    return path


def _paint(f, w: float, h: float) -> skia.Paint:
    return fill_paint(f, w, h, css=isinstance(f, dict) and f.get("type") == "conic")


def _dash(p: dict, H: float) -> skia.PathEffect | None:
    d = p.get("dash")
    if not isinstance(d, list) or not d or not any(isinstance(v, (int, float)) and v > 0 for v in d):
        return None
    iv = [max(float(v), 0.0) * H for v in d]
    if len(iv) % 2:
        iv += iv
    total = sum(iv)
    return skia.DashPathEffect.Make(iv, ((p.get("dash_offset") or 0) * H) % total)


def _tapered(p: dict) -> bool:
    return p.get("taper_start", 1) != 1 or p.get("taper_end", 1) != 1 or bool(p.get("taper_profile"))


def _ribbon(subs: list, sw: float, p: dict) -> skia.Path:
    stops = sorted([[0, p["taper_start"]], *(p.get("taper_profile") or []), [1, p["taper_end"]]], key=lambda s: s[0])

    def k(f):
        for (a, va), (b, vb) in zip(stops, stops[1:]):
            if f <= b:
                return va + (vb - va) * (f - a) / (b - a) if b > a else vb
        return stops[-1][1]
    total, acc, path = G.length(subs), 0.0, skia.Path()
    for s in subs:
        L = s.length
        n = max(2, math.ceil(L / 2))
        left, right = [], []
        for j in range(n + 1):
            x, y, ang = G.at([s], L * j / n)
            a = math.radians(ang)
            r = max(k((acc + L * j / n) / total if total > 0 else 0), 0) * sw / 2
            left.append((x - math.sin(a) * r, y + math.cos(a) * r, a, r))
            right.append((x + math.sin(a) * r, y - math.cos(a) * r))
        acc += L

        def cap(c, t0):
            if p.get("line_cap") != "round":
                return []
            x0, y0, a, r = c
            cx, cy = x0 + math.sin(a) * r, y0 - math.cos(a) * r
            return [(cx + math.cos(a + t0 - math.pi * i / 12) * r, cy + math.sin(a + t0 - math.pi * i / 12) * r)
                    for i in range(1, 12)]
        pts = [(v[0], v[1]) for v in left] + cap(left[n], math.pi / 2) + right[::-1] + cap(left[0], -math.pi / 2)
        path.addPoly([skia.Point(x, y) for x, y in pts], True)
    return path


M32 = 0xFFFFFFFF
STYLES = {"pencil": (2, 0.55, 0.65, 0.6, 0.15, 0.06, 1.2, (0.01, 0.03, 0.0002, 0.0007)),
          "crayon": (3, 0.5, 0.55, 0.5, 0.03, 0.03, 0.8, (0.002, 0.006, 0.0004, 0.0015)),
          "chalk": (3, 0.45, 0.75, 0.3, 0.004, 0.0, 0.7, (0.001, 0.005, 0.0008, 0.0025))}


def _imul(a: int, b: int) -> int:
    return (a * b) & M32


def rand(seed: int, a: int, b: int, c: int) -> float:
    t = (_imul(seed, 73856093) ^ _imul(a, 19349663) ^ _imul(b, 83492791) ^ _imul(c, 2654435761)) & M32
    t = (t + 0x6D2B79F5) & M32
    t = _imul(t ^ (t >> 15), t | 1)
    t = t ^ ((t + _imul(t ^ (t >> 7), t | 61)) & M32)
    return ((t ^ (t >> 14)) & M32) / 4294967296


def _noise(seed: int, a: int, b: int, x: float) -> float:
    i = math.floor(x)
    f = x - i
    v0, v1 = rand(seed, a, b, i), rand(seed, a, b, i + 1)
    return (v0 + (v1 - v0) * f * f * (3 - 2 * f)) * 2 - 1


def _poly(pts: list) -> str:
    return "M" + "L".join(f"{x!r} {y!r}" for x, y in pts)


def sketch_passes(subs: list, style: str, sw: float, H: float, seed: int) -> list:
    n, _, _, amp, wave, over, sk, _ = STYLES[style]
    out = []
    for k in range(n):
        shift = (rand(seed, 1, k, 0) - 0.5) * sw * sk
        pas = []
        for j, s in enumerate(subs):
            L = s.length
            if L <= 0:
                continue
            span = L * (1 + over) if s.closed else L
            m = max(2, math.ceil(span / max(2.0, sw)))
            pts = []
            for i in range(m + 1):
                d = span * i / m
                x, y, ang = G.at([s], d - L if d > L else d)
                a = math.radians(ang)
                o = shift + _noise(seed, 2 + k, j, d / (wave * H)) * amp * sw
                pts.append((x - math.sin(a) * o, y + math.cos(a) * o))
            pas += G.parse(_poly(pts))
        out.append(pas)
    return out


def _bez(g, t: float) -> tuple:
    u = 1 - t
    return (u * u * u * g[0] + 3 * u * u * t * g[2] + 3 * u * t * t * g[4] + t * t * t * g[6],
            u * u * u * g[1] + 3 * u * u * t * g[3] + 3 * u * t * t * g[5] + t * t * t * g[7])


def hatch_lines(subs: list, angle: float, gap: float, seed: int, sets: int) -> list:
    poly = [[(float(s.segs[0][0]), float(s.segs[0][1]))] + [_bez(g, i / 8) for g in s.segs.tolist() for i in range(1, 9)]
            for s in subs if len(s.segs)]
    pts = [q for r in poly for q in r]
    if not pts or gap <= 0:
        return []
    out = []
    for k in range(sets):
        a = math.radians(angle + 90 * k)
        dx, dy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
        ns = [x * nx + y * ny for x, y in pts]
        lo, hi = min(ns), max(ns)
        i = 0
        while lo + (i + 0.5) * gap < hi:
            c = lo + (i + 0.5) * gap
            us = []
            for r in poly:
                for (px, py), (qx, qy) in zip(r, r[1:] + r[:1]):
                    sp, sq = px * nx + py * ny - c, qx * nx + qy * ny - c
                    if (sp < 0) != (sq < 0):
                        f = sp / (sp - sq)
                        us.append((px + (qx - px) * f) * dx + (py + (qy - py) * f) * dy)
            us.sort()
            for j in range(0, len(us) - 1, 2):
                u0 = us[j] + (rand(seed, 10 + k, i, 4 * j) - 0.5) * gap * 0.6
                u1 = us[j + 1] + (rand(seed, 10 + k, i, 4 * j + 1) - 0.5) * gap * 0.6
                c0 = c + (rand(seed, 10 + k, i, 4 * j + 2) - 0.5) * gap * 0.2
                c1 = c + (rand(seed, 10 + k, i, 4 * j + 3) - 0.5) * gap * 0.2
                if u1 > u0:
                    out += G.parse(_poly([(u0 * dx + c0 * nx, u0 * dy + c0 * ny),
                                          (u1 * dx + c1 * nx, u1 * dy + c1 * ny)]))
            i += 1
    return out


def sketch_dash(style: str, H: float, seed: int, k: int) -> skia.PathEffect:
    d0, d1, g0, g1 = STYLES[style][7]
    iv = []
    for i in range(16):
        iv += [(d0 + (d1 - d0) * rand(seed, 30 + k, i, 0)) * H, (g0 + (g1 - g0) * rand(seed, 30 + k, i, 1)) * H]
    return skia.DashPathEffect.Make(iv, rand(seed, 30 + k, 99, 0) * sum(iv))


def _seed(p: dict, t: float) -> int:
    b = p.get("boil") or 0
    return int(p.get("seed") or 0) + (math.floor(t * b + 1e-6) if b > 0 else 0)


@native_layer("shape", ends=False)
class Shape(LayerKind):
    def static(self, node):
        return not ((node.layer.get("params") or {}).get("boil") or 0) > 0

    def layout(self, node, st, ctx):
        p, H = st.params, node.scope.H
        sw = p["stroke_width"] * H
        runs = None
        if p["shape"] == "text":
            subs, w, h = _text_subs(p, H, node.label())
        elif p["shape"] == "math":
            mk = (p["font_size"] * H, p.get("part"), p.get("text"))
            if node.cache.get("math", (None,))[0] != mk:
                runs, w, h = _math_runs(p, H)
                node.cache["math"] = (mk, runs, w, h, [x for _, r in runs for x in r])
            runs, w, h, subs = node.cache["math"][1:]
        else:
            w, h = max(p["width"] * node.scope.W, 0), max(p["height"] * H, 0)
            subs = _geometry(p, w, h, sw, H)
        reveal = min(max(st.mod["reveal"], 0.0), 1.0)
        t0 = p["trim_start"]
        t1 = t0 + (p["trim_end"] - t0) * reveal
        off = p.get("trim_offset") or 0.0
        key = (t0, t1, off, p.get("trim_mode") or "sequential")
        memo = node.cache.get("trim")
        if memo is None or memo[0] is not subs or memo[1] != key:
            memo = node.cache["trim"] = (subs, key, G.trim(subs, t0, t1, off, key[3]), G.trim_ends(subs, t0, t1, off),
                                         runs and (len(runs) > 1 or runs[0][0]) and _trim_runs(runs, t0, t1, off, key[3]))
        shown, (head, tail) = memo[2], memo[3]
        st.anchors["head"] = {"x": head[0], "y": head[1], "angle": head[2]}
        st.anchors["tail"] = {"x": tail[0], "y": tail[1], "angle": tail[2]}
        st.data.update(subs=subs, shown=shown, runs=memo[4], sketch=None, hatch=None)
        style, fills = p.get("stroke_style") or "solid", p.get("fill_style") or "solid"
        if style != "solid" or fills != "solid":
            seed = _seed(p, ctx.t)
            sk = (subs, style, fills, p["stroke_width"] * H, H, seed, p.get("hatch_angle"), p.get("hatch_gap"))
            hit = node.cache.get("sketch")
            if hit is None or hit[0][0] is not subs or hit[0][1:] != sk[1:]:
                hit = node.cache["sketch"] = (sk, style != "solid" and sketch_passes(subs, style, sk[3], H, seed),
                                              fills != "solid" and hatch_lines(subs, p["hatch_angle"], p["hatch_gap"] * H,
                                                                               seed, 2 if fills == "crosshatch" else 1))
            if hit[1]:
                st.data["sketch"] = [G.trim(x, t0, t1, off, key[3]) for x in hit[1]]
            if fills != "solid":
                st.data["hatch"] = G.trim(hit[2], t0, t1) if hit[2] else []
        st.data["outline"] = lambda: G.to_skia(shown)
        return w, h

    def draw(self, canvas, node, st, ctx):
        p, H, w, h = st.params, node.scope.H, st.w, st.h
        subs, shown = st.data["subs"], st.data["shown"]
        sw = p["stroke_width"] * H
        dash = _dash(p, H)
        taper = sw > 0 and p["shape"] != "text" and _tapered(p)
        path = (_native(p, w, h, sw, H) if shown is subs and dash is None and not taper else None) or G.to_skia(shown)
        stroke = sw > 0 and bool(p.get("stroke_color"))
        sketch = st.data["sketch"]
        outer = p["shape"] == "text" and sw > 0 and sketch is None
        style = p.get("stroke_style") or "solid"
        whole = {id(s) for s in subs} if p["shape"] == "math" and shown is not subs else None
        if st.data["hatch"] is not None:
            if p.get("fill"):
                hp = _paint(p["fill"], w, h)
                hp.setStyle(skia.Paint.kStroke_Style)
                hp.setStrokeWidth(p["hatch_width"] * H)
                hp.setStrokeCap(skia.Paint.kRound_Cap)
                if style != "solid":
                    hp.setPathEffect(sketch_dash(style, H, _seed(p, ctx.t), 9))
                    hp.setAlphaf(hp.getAlphaf() * STYLES[style][2])
                canvas.drawPath(G.to_skia(st.data["hatch"]), hp)
        elif st.data["runs"]:
            for c, r in st.data["runs"]:
                if c or p.get("fill"):
                    canvas.drawPath(G.to_skia([x for x in r if whole is None or id(x) in whole]),
                                    _paint(c or p["fill"], w, h))
        elif p.get("fill") and p["shape"] != "line":
            canvas.drawPath(path if whole is None else G.to_skia([x for x in shown if id(x) in whole]),
                            _paint(p["fill"], w, h))
        if not stroke:
            return
        if sketch is not None:
            k, a = STYLES[style][1:3]
            for i, x in enumerate(sketch):
                sp = _paint(p["stroke_color"], w, h)
                sp.setStyle(skia.Paint.kStroke_Style)
                sp.setStrokeWidth(sw * k)
                sp.setStrokeCap(skia.Paint.kButt_Cap)
                sp.setStrokeJoin(skia.Paint.kRound_Join)
                sp.setAlphaf(sp.getAlphaf() * a)
                sp.setPathEffect(sketch_dash(style, H, _seed(p, ctx.t), i))
                canvas.drawPath(G.to_skia(x), sp)
            return
        if taper:
            canvas.drawPath(_ribbon(shown, sw, p), _paint(p["stroke_color"], w, h))
            return
        sp = _paint(p["stroke_color"], w, h)
        sp.setStyle(skia.Paint.kStroke_Style)
        sp.setStrokeWidth(2 * sw if outer else sw)
        sp.setStrokeCap(CAPS.get(p.get("line_cap"), skia.Paint.kButt_Cap))
        sp.setStrokeJoin(JOINS.get(p.get("line_join"), skia.Paint.kMiter_Join))
        sp.setStrokeMiter(10)
        if dash is not None:
            sp.setPathEffect(dash)
        if outer:
            r = path.computeTightBounds().makeOutset(2 * sw, 2 * sw)
            canvas.saveLayer(r, None)
            canvas.drawPath(path, sp)
            canvas.drawPath(G.to_skia(subs), skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kDstOut))
            canvas.restore()
        else:
            canvas.drawPath(path, sp)
