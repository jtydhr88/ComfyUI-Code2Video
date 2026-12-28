from __future__ import annotations

from itertools import zip_longest
from typing import Any

from ..media import MediaResolver
from ..schema.timing import _num, intrinsic, spans
from ..schema.validate import names_used
from ..schema.values import resolve_composition
from .audio import plan
from .native import missing
from .prepare import _fill_video_durations, _place_film_keys, plain_media


class Placed:
    def __init__(self, comp: dict, resolver: MediaResolver):
        from .native.kinds import load_all
        from .native.tree import Scope, build, param_defaults
        load_all()
        comp = plain_media(comp)
        _place_film_keys(comp, comp["layers"])
        c = comp["canvas"]
        self.fps, self.end = float(c["fps"]), float(c["duration"])
        self.roots = build(comp["layers"], Scope(float(c["width"]), float(c["height"]), param_defaults(comp), self.fps), 0.0, self.end, "", None)
        self.shown, self.whole = ({s.path: s for s in spans(comp, on)} for on in (True, False))
        self.sound = plan(comp, resolver)

    def reach(self, node, until: float) -> float:
        a, b = (self.shown[node.path], self.whole[node.path]) if node else (None, None)
        ends = (until - node.start, a.content, (b.end - b.zero) / b.rate) if node else (self.end,)
        return round(max(ends) + 1 / self.fps, 6)


def _named(v: Any) -> bool:
    if isinstance(v, dict):
        return "id" in v or any(map(_named, v.values()))
    return isinstance(v, list) and any(map(_named, v))


def _reads_end(node, until: float) -> bool:
    from .native.registry import CHAINS
    return node.end > until and (node.impl.reads_end(node.layer) or any(CHAINS[e["kind"]].ends for e in node.chain)
                                 or any(_reads_end(k, until) for k in node.children))


def _inside(node, until: float) -> float:
    from .native.tree import seen_until
    return seen_until(node) if node.remapped else node.content_end if _reads_end(node, until) else min(node.content_end, until)


def _nothing(start: float, ended: bool) -> dict:
    return {"v": 1, "kind": "group", "params": {}, "start": start, "chain": [], "children": [], **({"duration": 1.0} if ended else {})}


class Settle:
    def __init__(self, placed: Placed, resolver: MediaResolver):
        self.placed, self.resolver = placed, resolver

    def late(self, node, layer: dict, until: float) -> bool:
        from .native.check import uncovered
        return node.start >= until and not node.blur and not _named(layer) and not uncovered({"layers": [layer]}, self.resolver.resolve)

    def layer(self, node, layer: dict, until: float, length: float, movable: bool) -> dict:
        out, d, inside = dict(layer), intrinsic(layer), _inside(node, until)
        if movable and d is not None and d > length and not _reads_end(node, until):
            out["duration"] = length
        params, kids = layer.get("params") or {}, layer.get("children")
        if kids:
            reach = self.placed.reach(node, inside)
            out["children"] = self.layers(node, kids, inside, reach, node.kind == "group" and params.get("layout", "none") == "none")
            was, left = (intrinsic({**layer, "duration": None, "children": k}) for k in (kids, out["children"]))
            if (node.remapped or _num(layer.get("duration")) is None) and (
                    (was is None) != (left is None) or left is not None and left < min(was, reach - 1e-5) or node.remapped and not out["children"]):
                out["children"].append(_nothing(reach, was is not None))
            if not movable and intrinsic(out) != d:
                out["duration"] = d
        if node.kind == "precomp":
            inner = self.composition(params["composition"], node, inside, self.placed.reach(node, inside))
            out["params"] = {**params, "composition": inner, "values": {k: v for k, v in (params.get("values") or {}).items() if k in inner["params"]}}
        return out

    def layers(self, parent, layers: list[dict], until: float, reach: float, free: bool) -> list[dict]:
        nodes = parent.children if parent else self.placed.roots
        zero, fixed = (parent.start, parent.kind == "sequence") if parent else (0.0, False)
        late = [free and self.late(n, x, until) for n, x in zip(nodes, layers)]
        out = [_nothing(reach, intrinsic(x) is not None) if gone else
               self.layer(n, x, until, max(round(reach - (n.start - zero), 6), 1.0), not fixed or n is nodes[-1]) for n, x, gone in zip(nodes, layers, late)]
        return out[:max((i + 1 for i, gone in enumerate(late) if not gone), default=0)]

    def composition(self, comp: dict, parent, until: float, reach: float) -> dict:
        out = {**comp, "layers": self.layers(parent, comp.get("layers") or [], until, reach, True)}
        used = names_used(out.get("canvas") or {}, out["layers"], out.get("audio") or [])
        return {**out, "params": {k: v for k, v in (comp.get("params") or {}).items() if k in used}}


def _agree(plain: list, other: list, until: float, seen: list[str]) -> bool:
    for a, b in zip_longest(plain, other):
        if a is None or a.start >= until and not a.blur:
            if b is not None and b.start < until:
                return False
            continue
        if b is None or any(getattr(a, k) != getattr(b, k) for k in ("kind", "key", "start", "startF", "blur", "remapped")):
            return False
        inside = _inside(a, until)
        if (a.end, a.endF) != (b.end, b.endF) and (_reads_end(a, until) or b.end <= until) or \
                a.content_end != b.content_end and min(a.content_end, b.content_end) <= inside or inside != _inside(b, until):
            return False
        seen.append(a.path)
        if not _agree(a.children, b.children, inside, seen) or not _agree(a.copies, b.copies, until, []):
            return False
    return True


def _same(plain: Placed, other: Placed) -> bool:
    seen: list[str] = []
    return _agree(plain.roots, other.roots, plain.end, seen) and plain.sound == other.sound and all(
        (x.start, x.end, x.zero, x.rate, x.content) == (y.start, y.end, y.zero, y.rate, y.content)
        for a, b in ((plain.shown, other.shown), (plain.whole, other.whole)) for x, y in ((a[p], b[p]) for p in seen))


def settled(comp: dict, values: dict | None, resolver: MediaResolver) -> dict:
    out, _ = resolve_composition(comp, values)
    _fill_video_durations(out["layers"], resolver)
    if missing():
        return out
    plain = Placed(out, resolver)
    short = Settle(plain, resolver).composition(out, None, plain.end, plain.reach(None, plain.end))
    return short if _same(plain, Placed(short, resolver)) else out
