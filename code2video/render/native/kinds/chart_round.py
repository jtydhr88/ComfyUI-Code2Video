from __future__ import annotations

import math

import skia

from .chart_parts import Out, color, hl_style, legend_row, scale_of, stagger, tip
from .datadraw import clamp01, format_number, num, polyline, sector


def pie(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    s = (d.get("series") or [{"values": []}])[0]
    labels = d.get("labels") or []
    vals = [v if num(v) and v > 0 else 0 for v in s.get("values") or []]
    total = sum(vals) or 1
    legend_h = fs * 1.8 * math.ceil(len(labels) / 4) if p["legend"] else 0
    R = max(1.0, min(w, h - legend_h) / 2 - (fs * 0.4 if p["labels"] else 0))
    cx, cy = w / 2, legend_h + (h - legend_h) / 2
    r0 = R * p["inner_radius"] if p["chart"] == "donut" else 0
    acc, n = 0.0, len(vals)
    for i, v in enumerate(vals):
        a0 = -math.pi / 2 + (acc / total) * math.pi * 2
        acc += v
        a1 = -math.pi / 2 + (acc / total) * math.pi * 2
        b0, b1, k = a0, a1, 1.0
        if p["entrance"] == "draw":
            k = stagger(P, i, n, "draw")
        else:
            b1 = min(a1, -math.pi / 2 + P * math.pi * 2)
        if b1 <= b0 or k <= 0:
            continue
        fill, op = hl_style(p, i, 0, color(p, None, i))
        path = sector(cx, cy, r0 * k, R * k, b0, b1)

        def build(path=path, fill=fill):
            o.path(path, fill)
            o.stroke(path, "rgba(0,0,0,0.25)", 1)
        o.group(op, build)
        mid = (b0 + b1) / 2
        lab = labels[i] if i < len(labels) else None
        tip(o, i, 0, cx + R * k * math.cos(mid), cy + R * k * math.sin(mid), v, lab, s.get("name"), "up")
        if (p["labels"] or p["values"]) and (b1 - b0) > 0.12:
            rr = (r0 + R) / 2 if r0 > 0 else R * 0.62
            lx, ly = cx + rr * math.cos(mid) * k, cy + rr * math.sin(mid) * k
            lines = []
            if p["labels"]:
                lines.append(lab)
            if p["values"]:
                lines.append(label_of(v, P if p["entrance"] == "count" else 1))
            for q, t in enumerate(lines):
                o.text(t, lx, ly + (q - (len(lines) - 1) / 2) * fs * 1.15 + fs * 0.35, "middle",
                       weight=700 if q == 0 and p["labels"] else 400)
    if p["legend"]:
        row = 0
        while row * 4 < len(labels):
            legend_row(o, [(lb, color(p, None, row * 4 + q)) for q, lb in enumerate(labels[row * 4:row * 4 + 4])],
                       fs * 0.3, fs * (1 + row * 1.8))
            row += 1


def segments(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    labels = d.get("labels") or []
    s = (d.get("series") or [{"values": []}])[0]
    n = len(labels)
    vals = [v if num(v) else 0 for v in s.get("values") or []]
    mx = p["max"] if num(p.get("max")) else max([1e-9] + vals)
    lab_w = max([0.0] + [o.width(lb) for lb in labels]) + fs * 0.8 if p["labels"] else 0
    val_w = max([o.width(format_number(v, p)) for v in vals] + [o.width(format_number(mx, p))]) + fs * 0.8 \
        if p["values"] else 0
    row_h, cells_w, N = h / max(n, 1), max(1, w - lab_w - val_w), max(1, int(p["cells"]))
    cw = cells_w / N
    gap, chh = cw * p["cell_gap"], min(row_h * 0.6, fs * 1.3)
    rx = min(p["bar_radius"] * h / (p["height"] or 1), (cw - gap) / 2)
    for i, lb in enumerate(labels):
        e, cy = stagger(P, i, n, p["entrance"]), (i + 0.5) * row_h
        v = vals[i] if i < len(vals) else 0
        shown = v * e
        lit = math.floor(max(0, min(1, shown / mx)) * N + 0.5)
        fill, op = hl_style(p, i, 0, color(p, s if s.get("color") else None, i))
        ro = round(min(1, e * 3) * op, 2)
        if p["labels"]:
            o.text(lb, 0, cy + fs * 0.35, alpha=ro)
        for k in range(N):
            cell = skia.Path()
            cell.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(lab_w + k * cw + gap / 2, cy - chh / 2, cw - gap,
                                                                    chh), rx, rx))
            o.path(cell, fill if k < lit else p["cell_color"], ro)
        if p["values"]:
            o.text(format_number(shown, p), w, cy + fs * 0.35, "end", alpha=ro)
        tip(o, i, 0, lab_w + lit * cw, cy - chh / 2, v, lb, s.get("name"), "up")


def gauge(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    s = (d.get("series") or [{"values": []}])[0]
    vs = s.get("values") or []
    v = vs[0] if vs and num(vs[0]) else 0
    mx = p["max"] if num(p.get("max")) else 100
    mn = p["min"] if num(p.get("min")) else 0
    R = min(w, h) / 2 * 0.96
    th = R * (1 - p["inner_radius"])
    rm, cx, cy = R - th / 2, w / 2, h / 2
    a0, sweep = math.radians(p["start_angle"] - 90), math.radians(p["sweep"])
    frac = clamp01((v - mn) / (mx - mn or 1)) * P

    def arc(b0, b1):
        if b1 - b0 >= math.pi * 2 - 1e-6:
            b1 = b0 + math.pi * 2 - 1e-4
        path = skia.Path()
        path.moveTo(cx + rm * math.cos(b0), cy + rm * math.sin(b0))
        path.arcTo(skia.Rect.MakeLTRB(cx - rm, cy - rm, cx + rm, cy + rm), math.degrees(b0), math.degrees(b1 - b0),
                   False)
        return path
    o.stroke(arc(a0, a0 + sweep), p["track_color"], th, cap="round")
    if frac > 0:
        o.stroke(arc(a0, a0 + sweep * frac), color(p, s, 0), th, cap="round")
    if p["values"]:
        o.text(label_of(v, P), cx, cy + fs * 0.9, "middle", weight=700, size=fs * 2.4)
    labels = d.get("labels") or []
    if p["labels"] and labels and labels[0]:
        o.text(labels[0], cx, cy + fs * 2.2, "middle", alpha=0.75)


def radar(o: Out, p, d, w, h, P, label_of):
    fs = o.fs
    labels, series = d.get("labels") or [], d.get("series") or []
    n = len(labels)
    if n < 3:
        return
    allv = [v for s in series for v in (s.get("values") or []) if num(v)]
    mx = p["max"] if num(p.get("max")) else scale_of(allv, p)[1]
    R, cx, cy = max(1.0, min(w, h) / 2 - fs * 0.6), w / 2, h / 2

    def at(i, r):
        return cx + r * math.sin(i / n * math.pi * 2), cy - r * math.cos(i / n * math.pi * 2)
    for ring in range(1, 5):
        o.stroke(polyline([at(i, R * ring / 4) for i in range(n)], True), p["track_color"], 1)
    for i, lb in enumerate(labels):
        x, y = at(i, R)
        o.line(cx, cy, x, y, p["track_color"], 1)
        if p["labels"]:
            lx, ly = at(i, R + fs * 0.8)
            sx = math.sin(i / n * math.pi * 2)
            o.text(lb, lx, ly + fs * 0.35, "middle" if abs(sx) < 0.2 else "start" if sx > 0 else "end")
    lw = p["line_width"] * h / (p["height"] or 1)
    for j, s in enumerate(series):
        e, c = stagger(P, j, len(series), p["entrance"]), color(p, s, j)
        fill, op = hl_style(p, -1, j, c)
        vs = s.get("values") or []
        pts = [at(i, R * clamp01((vs[i] if i < len(vs) and num(vs[i]) else 0) / (mx or 1)) * e) for i in range(n)]
        poly = polyline(pts, True)

        def build(poly=poly, fill=fill):
            o.path(poly, fill, 0.25)
            o.stroke(poly, fill, lw, join="round")
        o.group(op, build)
        for i, q in enumerate(pts):
            if p["dots"]:
                dot = skia.Path()
                dot.addCircle(q[0], q[1], lw * 1.6)
                o.path(dot, hl_style(p, i, j, c)[0])
            tip(o, i, j, q[0], q[1], vs[i] if i < len(vs) else None, labels[i], s.get("name"), "up")
