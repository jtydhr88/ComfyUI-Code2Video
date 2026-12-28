from __future__ import annotations

import math

from ..values import js_round
from .motion import project
from .text_place import static_place

SPLITS = {"split2": (2, 1), "split2v": (1, 2), "split3": (3, 1), "split4": (2, 2)}
BOXED = {"image", "video", "shape", "chart", "shader", "code", "lottie"}


def explicit_axes(node) -> tuple[bool, bool]:
    hit = node.cache.get("axes")
    if hit is None:
        x = y = False
        for e in node.chain:
            p = e.get("params") or {}
            k = e.get("kind")
            if k == "motionPath":
                x = y = True
            elif k == "transform":
                x = x or p.get("x") is not None
                y = y or p.get("y") is not None
            elif k == "animate" and isinstance(p.get("property"), str):
                f = p["property"].removeprefix("transform.")
                x, y = x or f == "x", y or f == "y"
        hit = node.cache["axes"] = (x, y)
    return hit


def grid_of(p: dict, n: int) -> tuple[int, int]:
    cols, rows = SPLITS.get(p["layout"]) or (p.get("columns") or 0, p.get("rows") or 0)
    if not cols and not rows:
        cols = math.ceil(math.sqrt(n))
    if not cols:
        cols = math.ceil(n / rows)
    if not rows:
        rows = math.ceil(n / cols)
    return max(cols, 1), max(rows, 1)


def area_of(p: dict, W: float, H: float) -> tuple[float, float, float, float]:
    a = p.get("area")
    a = a if isinstance(a, list) and len(a) == 4 else [0, 0, 1, 1]
    return a[0] * W, a[1] * H, a[2] * W, a[3] * H


def along(align: str, room: float, size: float) -> float:
    return 0.0 if align == "start" else room - size if align == "end" else (room - size) / 2


def plan(node, st, ctx) -> None:
    p = st.params
    st.data.pop("group_layout", None)
    if p.get("layout", "none") == "none" or not node.children:
        return
    W, H = node.scope.W, node.scope.H
    vf = (node.start + ctx.t) * node.scope.fps
    grid = p["layout"] == "grid" or p["layout"] in SPLITS
    items = [c for c in node.children if c.on(vf) or (grid and not p.get("reflow"))]
    ax, ay, aw, ah = area_of(p, W, H)
    gap = p["gap"] * H
    cells: dict[int, tuple] = {}
    if grid:
        cols, rows = grid_of(p, len(items))
        cw, ch = (aw - gap * (cols - 1)) / cols, (ah - gap * (rows - 1)) / rows
        for k, c in enumerate(items):
            cells[id(c)] = (ax + (k % cols) * (cw + gap), ay + (k // cols) * (ch + gap), cw, ch)
    st.data["group_layout"] = {"grid": grid, "items": items, "cells": cells, "area": (ax, ay, aw, ah), "p": p}
    if grid and (p.get("fill") or p["layout"] in SPLITS):
        def fill(cst, cctx, n):
            cell = cells.get(id(n))
            if cell is None:
                return
            cst.data["layout_scale"] = 1.0
            if n.kind in BOXED:
                cst.params["width"], cst.params["height"] = cell[2] / cctx.W, cell[3] / cctx.H
            elif n.kind in ("group", "precomp"):
                k = min(cell[2] / cctx.W, cell[3] / cctx.H)
                cst.data["layout_scale"] = k
                s = cst.tr["scale"]
                cst.tr["scale"] = [v * k for v in s] if isinstance(s, list) else s * k
        st.child_hooks.insert(0, fill)


def place(item, session) -> None:
    gst, node = item.st, item.node
    pl = gst.data.get("group_layout")
    if pl is None:
        return
    p, W, H = pl["p"], node.scope.W, node.scope.H
    gap = p["gap"] * H
    cam = gst.data.get("camera")
    cam = cam["cam"] if cam and cam.get("parallax") else None
    by = {id(it.node): it for it in item.children}
    sized = []
    for c in pl["items"]:
        it = by.get(id(c))
        if it is None:
            continue
        k = it.st.data.get("layout_scale", 1.0)
        full = c.kind == "group"
        sized.append((it, (W if full else it.st.w) * k, (H if full else it.st.h) * k))

    def put(it, w, h, left, top):
        st = it.st
        ex, ey = explicit_axes(it.node)
        anx, any_ = st.tr["anchor"]
        L, T = left + anx * w, top + any_ * h
        if cam is not None:
            q = {"x": L / W, "y": T / H, "rotation": 0.0, "scale": 1.0}
            project(q, cam, st.tr.get("depth") or 0, W, H)
            L, T = q["x"] * W, q["y"] * H
        else:
            if static_place(it.node):
                st.data["paint_snap"] = (js_round(L) - L if not ex else 0.0, js_round(T) - T if not ey else 0.0)
        if not ex:
            st.tr["x"] = L / W
        if not ey:
            st.tr["y"] = T / H
    x0, y0, aw, ah = pl["area"]
    align = p.get("align", "center")
    if pl["grid"]:
        for it, w, h in sized:
            cell = pl["cells"].get(id(it.node))
            if cell:
                put(it, w, h, cell[0] + along(align, cell[2], w), cell[1] + along(align, cell[3], h))
        return
    row, n = p["layout"] == "row", len(sized)
    if not n:
        return
    room = aw if row else ah
    total = sum(w if row else h for _, w, h in sized)
    g, pos = gap, 0.0
    free = room - total - gap * (n - 1)
    j = p.get("justify", "start")
    if j == "center":
        pos = free / 2
    elif j == "end":
        pos = free
    elif j == "spaceBetween":
        g = (room - total) / (n - 1) if n > 1 else 0.0
    elif j == "spaceAround":
        g = (room - total) / n
        pos = g / 2
    elif j == "spaceEvenly":
        g = (room - total) / (n + 1)
        pos = g
    for it, w, h in sized:
        if row:
            put(it, w, h, x0 + pos, y0 + along(align, ah, h))
        else:
            put(it, w, h, x0 + along(align, aw, w), y0 + pos)
        pos += (w if row else h) + g
