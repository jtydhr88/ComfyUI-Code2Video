from __future__ import annotations

import math

import numpy as np
import skia

from ....kinds.motion import hash01, ranks
from .. import text as T
from ..registry import ChainKind, native_chain
from ..values import easing_fn, resolve
from .text_paint import caret_on, decorate, draw_caret, draw_marked, solid, yield_paints
from .text_place import is_ws, path_places

SCRAMBLE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
PRESETS = {
    "none": ({}, "easeOutCubic"),
    "rise": ({"opacity": 0, "dy": 0.6}, "easeOutCubic"),
    "drop": ({"opacity": 0, "dy": -0.6}, "easeOutCubic"),
    "fade": ({"opacity": 0}, "easeOutQuad"),
    "scale": ({"opacity": 0, "scale": 0}, "easeOutBack"),
    "blur": ({"opacity": 0, "blur": 0.25}, "easeOutQuad"),
    "rotate": ({"opacity": 0, "rotation": -90, "dy": 0.3}, "easeOutBack"),
    "flip": ({"opacity": 0, "rotation_x": 90}, "easeOutCubic"),
    "wave": ({}, "linear"),
    "typewriter": ({}, "linear"),
    "scramble": ({}, "linear"),
}
IDENT = {"opacity": 1.0, "scale": 1.0, "dx": 0.0, "dy": 0.0, "rotation": 0.0, "rotation_x": 0.0, "rotation_y": 0.0,
         "blur": 0.0, "z": 0.0, "fill_opacity": 1.0}
DIST = {"dx", "dy", "blur", "rotation", "rotation_x", "rotation_y", "z"}
MUL = {"opacity", "scale", "fill_opacity"}
ALIAS = {"x": "dx", "y": "dy"}
_M = 0xFFFFFFFF


def js_hash(s: str) -> int:
    b = s.encode("utf-16-le")
    h = 2166136261
    for i in range(0, len(b), 2):
        h = ((h ^ (b[i] | b[i + 1] << 8)) * 16777619) & _M
    return h - (1 << 32) if h & 0x80000000 else h


def _int32(x) -> int:
    x = int(x) & _M
    return x - (1 << 32) if x & 0x80000000 else x


def timing(a: dict, rank: float, max_rank: float, duration: float) -> tuple[float, float, float]:
    d, stg = a["duration"], a["stagger"]
    total = max_rank * stg + d
    s = duration - a["delay"] - total + rank * stg if a["mode"] == "out" else a["delay"] + rank * stg
    u = a["t"] - s
    ez = a["_ez"]
    if a["mode"] == "loop":
        q = 0.0 if u < 0 or d <= 0 else (u % (2 * d)) / d
        p = q if q <= 1 else 2 - q
        shown = ez(p)
    else:
        p = min(1.0, max(0.0, u / d)) if d > 0 else (1.0 if u >= 0 else 0.0)
        shown = 1 - ez(p) if a["mode"] == "out" else ez(p)
    return u, p, shown


def _pick(v, a, ch, i):
    if isinstance(v, list):
        return float(v[0]) + (float(v[1]) - float(v[0])) * hash01(_int32(a["seed"]) * 131 + js_hash(ch), i)
    return float(v)


def channels(a: dict, tm: tuple, values: dict, i: int) -> dict:
    u, p, shown = tm
    hidden = PRESETS[a["preset"]][0]
    amount = a["amount"]
    out = {}
    for ch, h in hidden.items():
        hid = h * amount if ch in DIST else 1 - amount * (1 - h) if ch == "scale" else h
        out[ch] = hid + (IDENT[ch] - hid) * shown
    if a["preset"] == "wave":
        A, d = 0.35 * amount, max(a["duration"], 1e-6)
        out["dy"] = (0.0 if u < 0 else -A * math.sin(math.pi * u / d)) if a["mode"] == "loop" else \
            -A * math.sin(math.pi * p)
    for ch, v in (a.get("properties") or {}).items():
        ch = ALIAS.get(ch, ch)
        if isinstance(v, list):
            h, s = _pick(v[0], a, ch, i), _pick(v[1], a, ch, i)
            x = h + (s - h) * shown
        else:
            x = float(resolve(v, u, values))
        if ch in out:
            out[ch] = out[ch] * x if ch in MUL else out[ch] + x
        else:
            out[ch] = x
    return out


def _combine(acc: dict, ch: dict) -> None:
    for k, v in ch.items():
        acc[k] = acc[k] * v if k in MUL else acc[k] + v


def _T(x, y, z=0.0):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def _R(axis: int, deg: float):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    r = np.eye(4)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    r[i, i], r[i, j], r[j, i], r[j, j] = c, -s, s, c
    return r


def _P(d: float):
    m = np.eye(4)
    m[3, 2] = -1 / d
    return m


def css(m: dict, persp: float, em: float):
    x = _T(m["dx"] * em, m["dy"] * em)
    if m["rotation_x"] or m["rotation_y"] or m["z"]:
        if persp > 0:
            x = x @ _P(persp * em)
        if m["z"]:
            x = x @ _T(0, 0, m["z"] * em)
        x = x @ _R(0, m["rotation_x"]) @ _R(1, m["rotation_y"])
    if m["rotation"]:
        x = x @ _R(2, m["rotation"])
    if m["scale"] != 1:
        x = x @ np.diag([m["scale"], m["scale"], 1.0, 1.0])
    return x


def about(x, ox: float, oy: float):
    return _T(ox, oy) @ x @ _T(-ox, -oy)


def to_skia(m) -> skia.Matrix:
    return skia.Matrix.MakeAll(m[0, 0], m[0, 1], m[0, 3], m[1, 0], m[1, 1], m[1, 3], m[3, 0], m[3, 1], m[3, 3])


def is_3d(m: dict) -> bool:
    return bool(m["rotation_x"] or m["rotation_y"] or m["z"])


def is_ident(m: dict) -> bool:
    return not (m["dx"] or m["dy"] or m["rotation"] or is_3d(m)) and m["scale"] == 1


def affine(m: dict, em: float, ox: float, oy: float) -> skia.Matrix:
    k = skia.Matrix.Translate(ox + m["dx"] * em, oy + m["dy"] * em)
    if m["rotation"]:
        k.preRotate(m["rotation"])
    if m["scale"] != 1:
        k.preScale(m["scale"], m["scale"])
    k.preTranslate(-ox, -oy)
    return k


def units(lay, path: bool) -> dict:
    key = ("ta_units", path)
    hit = lay.cache.get(key)
    if hit is not None:
        return hit
    gs = lay.graphemes
    wo = T.words(lay)
    chars, words, lines = [], [], []
    cur_line, cur_word = None, None
    for i, g in enumerate(gs):
        if g == "\n":
            continue
        ln = 0 if path else lay.gline[i]
        if ln != cur_line:
            cur_line, cur_word = ln, None
            lines.append([])
        if is_ws(g):
            cur_word = None
            continue
        chars.append([i])
        lines[-1].append(i)
        if wo[i] != cur_word:
            cur_word = wo[i]
            words.append([])
        words[-1].append(i)
    if path:
        lines = [[i for ln in lines for i in ln]]
    out = {"char": chars, "word": words, "line": lines}
    lay.cache[key] = out
    return out


@native_chain("textAnimator", raw=("properties",))
class TextAnimator(ChainKind):
    def apply(self, st, p, ctx, r):
        pass

    def late(self, st, p, ctx, r):
        ta = st.data.get("ta")
        if ta is None:
            ta = st.data["ta"] = {"list": [], "reveal": st.mod["reveal"]}
            st.mod["reveal"] = 1.0
        ez = p.get("easing")
        ta["list"].append({**p, "t": ctx.t, "r": id(r),
                           "_ez": easing_fn(ez if ez and ez != "auto" else PRESETS[p["preset"]][1])})

    def post(self, st, p, ctx, r):
        ta = st.data.get("ta")
        if ta is None or ta["list"][0]["r"] != id(r):
            return
        if "layout" not in st.data:
            st.data.pop("ta", None)
            return
        compute(st, ctx)


def compute(st, ctx) -> None:
    ta = st.data["ta"]
    lay = st.data["layout"]
    p = st.params
    path = bool(p.get("path"))
    U = units(lay, path)
    acc: dict = {}
    hidden, scr = set(), {}
    duration = ctx.duration
    values = ctx.node.scope.values
    for a in ta["list"]:
        level = a["split"] if a["split"] in U else "char"
        us = U[level]
        rk = ranks(len(us), a["order"], a["seed"])
        mr = max([0.0, *rk])
        for i, unit in enumerate(us):
            tm = timing(a, rk[i], mr, duration)
            ch = channels(a, tm, values, i)
            key = ("g", unit[0]) if path else (level, i)
            if path:
                for g in unit:
                    _combine(acc.setdefault(("g", g), dict(IDENT)), ch)
            else:
                _combine(acc.setdefault(key, dict(IDENT)), ch)
            u, q, _ = tm
            if a["preset"] == "typewriter":
                vis = u >= 0 if a["mode"] == "in" else u < 0 if a["mode"] == "out" else q >= 0.5
                if not vis:
                    hidden.update(unit)
            elif a["preset"] == "scramble":
                before = q >= 1 if a["mode"] == "out" else u < 0
                done = u < 0 if a["mode"] == "out" else q >= 0.5 if a["mode"] == "loop" else q >= 1
                cs = list(a.get("characters") or SCRAMBLE)
                for g in unit:
                    if before:
                        hidden.add(g)
                    elif not done:
                        scr[g] = cs[math.floor(hash01(int(a["seed"]) + g * 7919, ctx.frame) * len(cs))]
    n = len(lay.graphemes)
    shown = n if ta["reveal"] >= 1 else math.floor(n * max(ta["reveal"], 0) + 1e-9)
    hidden.update(range(shown, n))
    shared = next((a for a in ta["list"] if a.get("space") == "layer"), None)
    persp = 0.0 if shared else max(float(a.get("perspective", 4) or 4) for a in ta["list"])
    em = lay.style.size
    pl = None
    if shared:
        pl = about(_P((shared.get("perspective") or 4) * em), st.w / 2, st.h / 2)
    mats, parents, alpha, blur, fillm = {}, {}, {}, {}, {}
    if path:
        places = path_places(p, lay, ctx.node.scope.W, ctx.node.scope.H, ta["reveal"])
        for i, pl_ in enumerate(places):
            if not pl_[4]:
                hidden.add(i)
            m = acc.get(("g", i), IDENT)
            base = skia.Matrix.Translate(pl_[0], pl_[1])
            base.preRotate(pl_[2])
            if p.get("path_shift"):
                base.preTranslate(0, -p["path_shift"] * em)
            if pl is None and not is_3d(m):
                mats[i] = skia.Matrix.Concat(base, affine(m, em, 0.0, 0.0))
            else:
                x = _T(pl_[0], pl_[1]) @ _R(2, pl_[2]) @ _T(0, -(p.get("path_shift") or 0) * em) @ css(m, persp, em)
                mats[i] = to_skia(pl @ x if pl is not None else x)
            alpha[i] = min(1.0, max(0.0, m["opacity"]))
            blur[i] = max(m["blur"], 0) * em
            fillm[i] = min(1.0, max(0.0, m["fill_opacity"]))
    else:
        asc, desc = lay.ascent, lay.descent
        lh = lay.line_height
        half = (lh - (asc + desc)) / 2
        base_off = (int(half * 64) // 64 if half >= 0 else -((-int(half * 64) + 63) // 64)) + asc
        line_of, word_of = {}, {}
        for li, unit in enumerate(U["line"]):
            for g in unit:
                line_of[g] = li
        for wi, unit in enumerate(U["word"]):
            for g in unit:
                word_of[g] = wi
        char_of = {u[0]: ci for ci, u in enumerate(U["char"])}

        def unit_m(level, idx, ox, oy):
            m = acc.get((level, idx))
            if m is None or is_ident(m):
                return None, m or IDENT
            if pl is not None:
                return about(css(m, persp, em), ox, oy), m
            if not is_3d(m):
                return affine(m, em, ox, oy), m
            return to_skia(about(css(m, persp, em), ox, oy)), m
        cache: dict = {}
        ident = skia.Matrix()
        for g, ci in char_of.items():
            li, wi = line_of.get(g), word_of.get(g)
            ln = lay.lines[lay.gline[g]]
            cy = lay.pad + ln.baseline - base_off + lh / 2
            if ("l", li) not in cache:
                cache[("l", li)] = unit_m("line", li, lay.pad + lay.content_w / 2, lay.pad + ln.top + ln.height / 2)
            if ("w", wi) not in cache:
                ws = U["word"][wi]
                cache[("w", wi)] = unit_m("word", wi, (lay.gx0[ws[0]] + max(lay.gx1[k] for k in ws)) / 2
                                          if ws else 0.0, cy)
            lm, lc = cache[("l", li)]
            wm, wc = cache[("w", wi)]
            cm, cc = unit_m("char", ci, (lay.gx0[g] + lay.gx1[g]) / 2, cy)
            if pl is not None:
                pfull = pl
                for x in (lm, wm):
                    if x is not None:
                        pfull = pfull @ x
                full = pfull @ cm if cm is not None else pfull
                mats[g], parents[g] = to_skia(full), to_skia(pfull)
            else:
                key = ("p", li, wi)
                pm = cache.get(key)
                if pm is None:
                    pm = ident
                    for x in (lm, wm):
                        if x is not None:
                            pm = skia.Matrix.Concat(pm, x)
                    cache[key] = pm
                parents[g] = pm
                mats[g] = skia.Matrix.Concat(pm, cm) if cm is not None else pm
            alpha[g] = (min(1.0, max(0.0, lc["opacity"])) * min(1.0, max(0.0, wc["opacity"])) *
                        min(1.0, max(0.0, cc["opacity"])))
            b = max(lc["blur"], 0) ** 2 + max(wc["blur"], 0) ** 2 + max(cc["blur"], 0) ** 2
            blur[g] = math.sqrt(b) * em if b > 0 else 0.0
            f = cc["fill_opacity"] if cc["fill_opacity"] != 1 else wc["fill_opacity"] if wc["fill_opacity"] != 1 \
                else lc["fill_opacity"]
            fillm[g] = min(1.0, max(0.0, f))
    level = "char" if any(a["split"] == "char" or a["preset"] == "scramble" for a in ta["list"]) or path else \
        "word" if any(a["split"] == "word" for a in ta["list"]) else "line"
    ta.update(hidden=hidden, scr=scr, level=level, units=U)
    st.data["ta_mats"] = mats
    st.data["ta_draw"] = {"parents": parents, "alpha": alpha, "blur": blur, "fill": fillm}


def _scramble_blob(lay, g: int, ch: str) -> skia.TextBlob | None:
    key = ("scr", g, ch)
    if key in lay.cache:
        return lay.cache[key]
    from dataclasses import replace
    sl = T.layout(ch, replace(lay.gstyle[g] if lay.gstyle else lay.style, max_width=0.0, padding=0.0, align="left"))
    ln = lay.lines[lay.gline[g]]
    w0 = lay.gx1[g] - lay.gx0[g]
    ox = lay.gx0[g] + (w0 - sl.content_w) / 2
    b = skia.TextBlobBuilder()
    ok = False
    for sln in sl.lines:
        for r in sln.runs:
            b.allocRunPos(r.font, r.glyphs, [skia.Point(ox + sln.x + x, lay.pad + ln.baseline + y)
                                            for x, y in zip(r.xs, r.ys)])
            ok = True
    out = b.make() if ok else None
    lay.cache[key] = out
    return out


def draw_units(kind, canvas, node, st, ctx) -> None:
    p, H, lay = st.params, node.scope.H, st.data["layout"]
    ta, d = st.data["ta"], st.data["ta_draw"]
    mats = st.data["ta_mats"]
    shadow, stroke, _ = kind.paints(p, st, H)
    fills: dict = {}
    marks = st.data.get("marks")
    path = bool(p.get("path"))
    hidden, scr = ta["hidden"], ta["scr"]
    groups = ta["units"][ta["level"]] if not path else [[i] for i in mats]
    for gi, unit in enumerate(groups):
        vis = [g for g in unit if g not in hidden and g in mats]
        if not vis:
            continue
        g0 = vis[0]
        a = d["alpha"][g0]
        if a <= 0:
            continue
        canvas.save()
        if path:
            places_cx = lay.gx0[g0] + (lay.gx1[g0] - lay.gx0[g0]) / 2
            canvas.concat(mats[g0])
            canvas.translate(-places_cx, -(lay.pad + lay.lines[0].baseline))
        else:
            canvas.concat(mats[g0])
        bl = d["blur"][g0]
        if bl > 0:
            canvas.saveLayer(None, skia.Paint(ImageFilter=skia.ImageFilters.Blur(bl, bl)))
        if g0 in scr:
            tb = _scramble_blob(lay, g0, scr[g0])
        elif len(vis) == len(unit):
            tb = T.blob(lay, ("unit", ta["level"], tuple(unit)), lambda g, s=frozenset(unit): g in s)
        else:
            s = frozenset(vis)
            tb = T.blob(lay, ("unitv", tuple(vis)), lambda g: g in s)
        if tb is not None:
            fm = d["fill"][g0]
            if fm not in fills:
                fills[fm] = kind.paints(p, st, H, fm)[2]
            fill, under, marked = fills[fm], None, None
            if marks:
                s = frozenset(vis)
                under = lambda sc, s=s: decorate(canvas, lay, marks, p, H, lambda g: g in s, sc)  # noqa: E731
                if g0 in scr:
                    fill = solid(marks[g0]["color"]) if marks[g0].get("color") else fill
                else:
                    marked = lambda f, sc, s=s: draw_marked(  # noqa: E731
                        canvas, lay, marks, f, lambda g: g in s, sc)
            yield_paints(canvas, tb, lay.size, p, H, shadow, stroke, fill, a, under, marked)
        if bl > 0:
            canvas.restore()
        canvas.restore()
    if p.get("caret", "none") != "none" and not path:
        chars = [u[0] for u in ta["units"]["char"]]
        vis = [g for g in chars if g not in hidden]
        typing = 0 < len(vis) < len(chars)
        if caret_on(p, ctx.t, typing):
            if vis:
                last = vis[-1]
                draw_caret(canvas, p, lay, last + 1, d["parents"].get(last))
            else:
                draw_caret(canvas, p, lay, 0, None)
