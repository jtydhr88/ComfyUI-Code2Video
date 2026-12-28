from __future__ import annotations

import math

from ....kinds.motion import hash01
from ..registry import CHAINS, ChainKind, native_chain
from ..tree import BUILT, build
from ..values import js_round, kind_defaults, lerp, resolve, set_path, set_tr

COPYING = ("repeater", "echo")


def _specs(kind: str, p: dict) -> list[tuple[int, float, float]]:
    if kind == "repeater":
        n = max(1, js_round(p["copies"]))
        return [(i, n, i * p["delay"]) for i in range(1, n)]
    return [(k, p["count"], -k * p["time"]) for k in range(1, js_round(p["count"]) + 1)]


def build_copies(node) -> None:
    for upto, e in enumerate(node.chain):
        kind = e.get("kind")
        if kind not in COPYING:
            continue
        p = {**kind_defaults("chain", kind), **resolve(e.get("params") or {}, 0, node.scope.values)}
        chain = [c for i, c in enumerate(node.chain) if not (c.get("kind") in COPYING and i <= upto)]
        gone = {f"@{c['id']}" for c in node.chain[:upto] if c.get("kind") in COPYING and c.get("id")}
        chain = [c for c in chain if c.get("kind") != "animate" or c["params"]["property"].partition(".")[0] not in gone]
        span = node.end - node.start
        if node.order is None:
            node.order = [node]
        made = []
        for index, count, delay in _specs(kind, p):
            layer = {**node.layer, "start": node.start - node.p_start, "duration": span if math.isfinite(span) else None,
                     "chain": [*chain, {"v": 1, "kind": "_copy", "id": e.get("id"), "params": {
                         **kind_defaults("chain", kind), **(e.get("params") or {}),
                         "_op": kind, "_index": index, "_count": count}}]}
            layer.pop("id", None)
            [copy] = build([layer], node.scope, node.p_start + delay, node.end + delay,
                           f"{node.path}~{kind[0]}{index}.", None, node.parent)
            copy.endF = min(copy.endF, node.endF)
            made.append(copy)
            node.copies.append(copy)
        at = node.order.index(node)
        if (p.get("stack") or "below") == "below":
            node.order[at:at] = made[::-1]
        else:
            node.order[at + 1:at + 1] = made


BUILT.append(build_copies)


def repeat(st, p: dict, i: int, n: int, W: float, H: float) -> None:
    tr = st.tr
    if p["mode"] == "radial":
        a = (p["angle"] or 360 / n) * i
        r = math.radians(a)
        cx, cy = p["center"]
        dx, dy = (tr["x"] - cx) * W, (tr["y"] - cy) * H
        tr["x"] = cx + (dx * math.cos(r) - dy * math.sin(r)) / W
        tr["y"] = cy + (dx * math.sin(r) + dy * math.cos(r)) / H
        if p["orient"]:
            tr["rotation"] += a
    elif p["mode"] == "grid":
        cols = max(1, p["columns"])
        tr["x"] += (i % cols) * p["x"]
        tr["y"] += math.floor(i / cols) * p["y"]
    else:
        tr["x"] += i * p["x"]
        tr["y"] += i * p["y"]
    tr["rotation"] += i * p["rotation"]
    k = p["scale"] ** i
    tr["scale"] = [s * k for s in tr["scale"]] if isinstance(tr["scale"], list) else tr["scale"] * k
    so, eo = p["start_opacity"], p["end_opacity"]
    tr["opacity"] *= so + (eo - so) * i / (n - 1) if n > 1 else so
    for v in p.get("vary") or []:
        f = i / (n - 1) if n > 1 else 0
        mode = v.get("mode")
        q = 1 - abs(2 * f - 1) if mode == "pingpong" else hash01(v.get("seed") or 0, i) if mode == "random" else f
        val, prop = lerp(v["from"], v["to"], q), v["property"]
        if prop.startswith("params."):
            set_path(st.params, prop[7:], val)
        else:
            set_tr(tr, prop, val)


@native_chain("repeater")
class Repeater(ChainKind):
    def late(self, st, p, ctx, r):
        repeat(st, p, 0, max(1, js_round(p["copies"])), ctx.W, ctx.H)


@native_chain("echo")
class Echo(ChainKind):
    pass


class Copy(ChainKind):
    sparse = True

    def late(self, st, p, ctx, r):
        if p["_op"] == "repeater":
            repeat(st, p, p["_index"], p["_count"], ctx.W, ctx.H)
        else:
            st.tr["opacity"] *= p["intensity"] * p["decay"] ** p["_index"]
            if p.get("blend") and p["blend"] != "normal":
                st.tr["blend"] = p["blend"]


CHAINS["_copy"] = Copy()
