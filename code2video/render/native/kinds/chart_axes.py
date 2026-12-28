from __future__ import annotations

import math

import skia

from ..values import lerp
from .chart_parts import Out, color, hl_style, legend_row, nice_step, scale_of, stagger, tip
from .datadraw import clamp01, format_number, num, polyline, round_right, round_top


def cartesian(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    series, labels = d.get("series") or [], d.get("labels") or []
    n, m = len(labels), len(series)
    horizontal = p["chart"] == "hbar"
    allv = [v for s in series for v in (s.get("values") or [])]
    lo, hi, ticks = scale_of(allv, p)
    tick_text = [format_number(v, p) for v in ticks]
    legend_h = fs * 1.8 if p["legend"] else 0
    value_h = fs * 1.4 if p["values"] else fs * 0.6
    if horizontal:
        lab_w = max([0.0] + [o.width(lb) for lb in labels]) + fs * 0.6 if p["labels"] else fs * 0.3
        val_w = max([0.0] + [o.width(format_number(v, p)) for v in allv]) + fs * 0.6 if p["values"] else fs * 0.5
        x0, x1, y0, y1 = lab_w, w - val_w, legend_h + fs * 0.3, h - (fs * 1.8 if p["axis"] else fs * 0.3)
    else:
        tick_w = max([0.0] + [o.width(s) for s in tick_text]) + fs * 0.6 if p["axis"] else fs * 0.3
        x0, x1, y0, y1 = tick_w, w - fs * 0.5, legend_h + value_h, h - (fs * 1.8 if p["labels"] else fs * 0.3)
    span = hi - lo or 1

    def vy(v):
        return y1 - ((v - lo) / span) * (y1 - y0)

    def vx(v):
        return x0 + ((v - lo) / span) * (x1 - x0)
    if p["legend"]:
        legend_row(o, [(s.get("name") or f"series {j + 1}", color(p, s, j)) for j, s in enumerate(series)], x0, fs)
    for v, tt in zip(ticks, tick_text):
        if horizontal:
            x = vx(v)
            if p.get("grid_color"):
                o.line(x, y0, x, y1, p["grid_color"], 1)
            if p["axis"]:
                o.text(tt, x, y1 + fs * 1.3, "middle")
        else:
            y = vy(v)
            if p.get("grid_color"):
                o.line(x0, y, x1, y, p["grid_color"], 1)
            if p["axis"]:
                o.text(tt, x0 - fs * 0.4, y + fs * 0.35, "end")
    zero = min(max(0, lo), hi)
    if p["axis"]:
        aw = max(1, fs * 0.06)
        if horizontal:
            o.line(vx(zero), y0, vx(zero), y1, p["axis_color"], aw)
        else:
            o.line(x0, vy(zero), x1, vy(zero), p["axis_color"], aw)
    slot = ((y1 - y0) if horizontal else (x1 - x0)) / max(n, 1)
    if p["chart"] in ("bar", "hbar"):
        group = slot * (1 - p["bar_gap"])
        bw = group / max(m, 1)
        r = p["bar_radius"] * h / (p["height"] or 1)
        for j, s in enumerate(series):
            c = color(p, s, j)
            for i, v in enumerate(s.get("values") or []):
                if not num(v):
                    continue
                e = stagger(P, i * m + j, n * m, p["entrance"])
                shown = zero + (v - zero) * e
                fill, op = hl_style(p, i, j, c)
                lab = labels[i] if i < len(labels) else None
                if horizontal:
                    y = y0 + i * slot + slot * p["bar_gap"] / 2 + j * bw
                    xa, xb = vx(min(zero, shown)), vx(max(zero, shown))
                    o.path(round_right(xa, y, xb - xa, bw * 0.96, r), fill, op, anchor=f"bar{j}_{i}")
                    if p["values"] and e > 0:
                        o.text(label_of(v, e), xb + fs * 0.3, y + bw * 0.48 + fs * 0.35,
                               alpha=round(min(1, e * 2) * op, 2))
                    tip(o, i, j, xb, y + bw * 0.48, v, lab, s.get("name"), "right")
                else:
                    x = x0 + i * slot + slot * p["bar_gap"] / 2 + j * bw
                    ya, yb = vy(max(zero, shown)), vy(min(zero, shown))
                    o.path(round_top(x, ya, bw * 0.96, yb - ya, r), fill, op, anchor=f"bar{j}_{i}")
                    if p["values"] and e > 0:
                        o.text(label_of(v, e), x + bw * 0.48, ya - fs * 0.35, "middle",
                               alpha=round(min(1, e * 2) * op, 2))
                    tip(o, i, j, x + bw * 0.48, ya, v, lab, s.get("name"), "up")
        if p["labels"]:
            for i, lb in enumerate(labels):
                if horizontal:
                    o.text(lb, x0 - fs * 0.4, y0 + (i + 0.5) * slot + fs * 0.35, "end")
                else:
                    o.text(lb, x0 + (i + 0.5) * slot, y1 + fs * 1.3, "middle")
        return

    def px(i):
        return x0 + (i + 0.5) * slot
    reveal = P if p["entrance"] == "draw" else 1
    rise = 1 if p["entrance"] == "draw" else P
    clip_w = (x1 - x0) * reveal
    clip = skia.Rect.MakeXYWH(x0 - fs, 0, clip_w + fs * (2 if reveal >= 1 else 1), h)
    lw = p["line_width"] * h / (p["height"] or 1)
    for j, s in enumerate(series):
        c = color(p, s, j)
        pts = [(px(i), vy(zero + (v - zero) * rise), v, i) for i, v in enumerate(s.get("values") or []) if num(v)]
        if not pts:
            continue
        for x, y, v, i in pts:
            o.anchors[f"point{j}_{i}"] = {"x": x, "y": y, "w": 0.0, "h": 0.0}

        def build(pts=pts, c=c, s=s, j=j):
            line = [(q[0], q[1]) for q in pts]
            if p["chart"] == "area":
                o.path(polyline(line + [(pts[-1][0], vy(zero)), (pts[0][0], vy(zero))], True), c, 0.3)
            o.stroke(polyline(line), c, lw, cap="round", join="round")
            for x, y, v, i in pts:
                if x - x0 > clip_w + 1e-6 and reveal < 1:
                    continue
                on = bool(p["_hl"]) and p["_hl"]["k"] > 0 and p["_hl"]["i"] == i and p["_hl"]["j"] == j
                rr = lw * 1.6 * (1 + p["_hl"]["k"] if on else 1)
                if p["dots"] or on:
                    dot = skia.Path()
                    dot.addCircle(x, y, rr)
                    o.path(dot, hl_style(p, i, j, c)[0] if on else c)
                tip(o, i, j, x, y - rr, v, labels[i] if i < len(labels) else None, s.get("name"), "up")
                if p["values"]:
                    o.text(label_of(v, rise), x, y - fs * 0.6, "middle", alpha=round(min(1, P * 2), 2))
        o.clip(clip, build)
    if p["labels"]:
        for i, lb in enumerate(labels):
            o.text(lb, px(i), y1 + fs * 1.3, "middle")


def race(o: Out, p, d, w, h, P, label_of, t):
    fs = o.fs
    labels, series = d.get("labels") or [], d.get("series") or []
    n = len(labels)
    if not n:
        return
    pos = min(max(t / p["period"], 0), n - 1)

    def value_at(s, q):
        vs = s.get("values") or []
        i = min(math.floor(q), n - 1)
        f = q - i
        a = vs[i] if i < len(vs) and vs[i] is not None else 0
        j = min(i + 1, n - 1)
        b = vs[j] if j < len(vs) and vs[j] is not None else a
        return a + (b - a) * f
    K = 4
    q0 = math.floor(pos * K) / K
    q1 = min(q0 + 1 / K, n - 1)
    f = (pos - q0) / (q1 - q0) if q1 > q0 else 0

    def rank_at(q):
        order = sorted(((value_at(s, q), j) for j, s in enumerate(series)), key=lambda a: (-a[0], a[1]))
        r = [0] * len(series)
        for k, (_, j) in enumerate(order):
            r[j] = k
        return r
    ra, rb, k = rank_at(q0), rank_at(q1), f * f * (3 - 2 * f)
    top = min(p["top_n"], len(series))
    vals = [value_at(s, pos) for s in series]
    lo = p["min"] if num(p.get("min")) else 0.0
    hi = p["max"] if num(p.get("max")) else max([lo + 1e-9] + vals)
    span = hi - lo or 1
    lab_w = max([0.0] + [o.width(s.get("name") or "") for s in series]) + fs * 0.6 if p["labels"] else fs * 0.3
    val_w = o.width(format_number(max(hi, *vals), p)) + fs * 0.8 if p["values"] else fs * 0.5
    head = fs * 3.4 if p["period_position"] == "top" else 0
    x0, x1, y0, y1 = lab_w, w - val_w, fs * 0.3 + head + (fs * 1.6 if p["axis"] else 0), h - fs * 0.3
    if p["axis"]:
        step = nice_step(span)
        tf = {**p, "decimals": 0} if float(step).is_integer() and float(lo).is_integer() else p
        q = 0
        while q * step <= span * (1 + 1e-9):
            x = x0 + (x1 - x0) * q * step / span
            if p.get("grid_color"):
                o.line(x, y0 - fs * 0.3, x, y1, p["grid_color"], 1)
            o.text(format_number(lo + q * step, tf), x, y0 - fs * 0.6, "middle", alpha=0.7)
            q += 1
    slot = (y1 - y0) / top
    bh = slot * (1 - p["bar_gap"])
    H = p["_hl"]
    for j, s in enumerate(series):
        rank = ra[j] + (rb[j] - ra[j]) * k
        if rank >= top:
            continue
        y = y0 + rank * slot + slot * p["bar_gap"] / 2
        ln = (x1 - x0) * max(vals[j] - lo, 0) / span * P
        fade = round(clamp01(top - rank), 2)
        c = color(p, s, j)
        if H and H["k"] > 0 and p.get("highlight_color"):
            c = lerp(c, p["highlight_color"], round(clamp01(1 - abs(rank - H["i"])) * H["k"], 3))
        o.path(round_right(x0, y, ln, bh, p["bar_radius"] * h / (p["height"] or 1)), c, fade)
        if p["labels"]:
            o.text(s.get("name") or "", x0 - fs * 0.4, y + bh / 2 + fs * 0.35, "end", alpha=fade)
        if p["values"]:
            o.text(label_of(vals[j], 1), x0 + ln + fs * 0.3, y + bh / 2 + fs * 0.35, alpha=fade)
    period = labels[min(n - 1, math.floor(pos + 1e-9))]
    if p["period_position"] == "top":
        o.text(period, w, fs * 2.8, "end", weight=800, size=fs * 3)
    elif p["period_position"] == "bottom":
        o.text(period, x1 - fs * 0.2, y1 - fs * 0.4, "end", alpha=0.35, weight=800, size=fs * 3)


def stacked(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    labels, series = d.get("labels") or [], d.get("series") or []
    n = len(labels)

    def val(s, i):
        vs = s.get("values") or []
        v = vs[i] if i < len(vs) else None
        return v if num(v) else 0

    totals = [sum(max(0, val(s, i)) for s in series) for i in range(n)]
    lo, hi, ticks = scale_of([0, *totals], p)
    tick_w = max([0.0] + [o.width(format_number(v, p)) for v in ticks]) + fs * 0.6 if p["axis"] else fs * 0.3
    legend_h = fs * 1.8 if p["legend"] else 0
    x0, x1 = tick_w, w - fs * 0.5
    y0, y1 = legend_h + (fs * 1.4 if p["values"] else fs * 0.6), h - (fs * 1.8 if p["labels"] else fs * 0.3)

    def vy(v):
        return y1 - ((v - lo) / (hi - lo or 1)) * (y1 - y0)
    if p["legend"]:
        legend_row(o, [(s.get("name") or f"series {j + 1}", color(p, s, j)) for j, s in enumerate(series)], x0, fs)
    for v in ticks:
        if p.get("grid_color"):
            o.line(x0, vy(v), x1, vy(v), p["grid_color"], 1)
        if p["axis"]:
            o.text(format_number(v, p), x0 - fs * 0.4, vy(v) + fs * 0.35, "end")
    slot = (x1 - x0) / max(n, 1)
    bw, r = slot * (1 - p["bar_gap"]), p["bar_radius"] * h / (p["height"] or 1)
    for i, lb in enumerate(labels):
        e = stagger(P, i, n, p["entrance"])
        x = x0 + i * slot + slot * p["bar_gap"] / 2
        acc = 0.0
        for j, s in enumerate(series):
            v = max(0, val(s, i)) * e
            if v <= 0:
                continue
            fill, op = hl_style(p, i, j, color(p, s, j))
            ya, yb = vy(acc + v), vy(acc)
            last = j == len(series) - 1 or all(not (val(q, i) > 0) for q in series[j + 1:])
            if last:
                path = round_top(x, ya, bw, yb - ya, r)
            else:
                path = skia.Path()
                path.addRect(skia.Rect.MakeXYWH(x, ya, bw, yb - ya))
            o.path(path, fill, op)
            tip(o, i, j, x + bw / 2, ya, val(s, i), lb, s.get("name"), "up")
            acc += v
        if p["values"] and e > 0:
            o.text(label_of(totals[i], e), x + bw / 2, vy(acc) - fs * 0.35, "middle", alpha=round(min(1, e * 2), 2))
        if p["labels"]:
            o.text(lb, x + bw / 2, y1 + fs * 1.3, "middle")
    if p["axis"]:
        o.line(x0, vy(0), x1, vy(0), p["axis_color"], max(1, fs * 0.06))
