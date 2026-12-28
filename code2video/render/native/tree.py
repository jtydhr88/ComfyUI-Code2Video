from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from types import SimpleNamespace

from ...schema.presets import presets
from ..motion_blur import switched
from ...schema.timing import intrinsic, sequence_starts
from .registry import CHAINS, LAYERS, LayerKind
from .values import has_anim, is_anim, kind_defaults, resolve, resolve_params


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


@dataclass
class Scope:
    W: float
    H: float
    values: dict
    fps: float
    ids: dict = field(default_factory=dict)
    px: float = 1.0


@dataclass
class Node:
    layer: dict
    kind: str
    impl: LayerKind
    path: str
    key: int
    scope: Scope
    start: float
    end: float
    startF: int
    endF: int
    chain: list
    defaults: dict
    parent: "Node | None" = None
    children: list = field(default_factory=list)
    seams: list | None = None
    remapped: bool = False
    content_end: float = 0.0
    cache: dict = field(default_factory=dict)
    copies: list = field(default_factory=list)
    order: list | None = None
    blur: bool = False
    p_start: float = 0.0

    def on(self, vf: float) -> bool:
        return self.startF - 1e-6 <= vf < self.endF - 1e-6

    def label(self) -> str:
        name = self.layer.get("name") or self.layer.get("id")
        return f"layers[{self.path}] ({self.kind}" + (f" {name!r}" if name else "") + ")"


BUILT: list = []


def path_key(path: str) -> int:
    return zlib.crc32(path.encode())


def param_defaults(comp: dict) -> dict:
    return {k: d.get("default") for k, d in (comp.get("params") or {}).items() if isinstance(d, dict)}


def content_end(chain: list, scope: Scope, s: float, e: float) -> float:
    fps, ctx = scope.fps, SimpleNamespace(duration=e - s, fps=scope.fps)
    remaps = [(CHAINS[c["kind"]], c) for c in chain if CHAINS[c["kind"]].remaps]

    def params(impl, c: dict, t: float) -> dict:
        return resolve_params(c.get("params"), kind_defaults("chain", c["kind"]), t, scope.values, impl.raw)

    def at(t: float) -> float:
        ct = t
        for impl, c in remaps:
            ct = impl.remap(params(impl, c, t), ct, ctx)
        return ct
    end, steady = e - s, True
    for p in (params(impl, c, 0.0) for impl, c in remaps):
        if p.get("curve") is None and p["speed"] > 0:
            end = end * p["speed"] + (max(p["offset"], 0.0) if p["reverse"] else p["offset"])
        else:
            steady = False
    if not steady:
        times = [f / fps - s for f in range(round(s * fps), round(e * fps))]
        if max(map(at, times), default=0.0) > end + 1e-6:
            end = max(at(t) + e - s - t for t in [*times, e - s])
    return s + max(end, 0.0)


def seen_until(node: Node) -> float:
    fps = node.scope.fps
    params = [c.get("params") or {} for c in node.chain if CHAINS[c["kind"]].remaps]
    if any(p.get("curve") is not None or has_anim(p) or not (_num(p.get("speed", 1.0)) or 0.0) > 0 for p in params):
        return node.content_end
    return min(node.content_end, content_end(node.chain, node.scope, node.start, node.end + 1 / fps) + 1 / fps)


def build(layers: list, scope: Scope, p_start: float, p_end: float, prefix: str, seq: dict | None,
          parent: Node | None = None) -> list[Node]:
    fps = scope.fps
    starts = sequence_starts(seq) if seq else None
    seams = ((seq.get("params") or {}).get("transitions") or []) if seq else None
    out = []
    for i, layer in enumerate(layers or []):
        kind = layer.get("kind")
        impl = LAYERS[kind]
        path = prefix + str(i)
        s = p_start + (starts[i] if starts else (_num(layer.get("start")) or 0.0))
        d = intrinsic(layer)
        e = max(s, min(p_end, s + d) if d is not None else p_end)
        extra = []
        if seams is not None:
            tr = presets()["transitions"]
            tin = seams[i - 1] if i > 0 and i - 1 < len(seams) and isinstance(seams[i - 1], dict) else None
            tout = seams[i] if i < len(seams) and isinstance(seams[i], dict) and i < len(layers) - 1 else None
            if tin and tr[tin["preset"]].get("in"):
                extra.append({"v": 1, "kind": "enter", "params": {"preset": tr[tin["preset"]]["in"], "duration":
                              tin.get("duration") or 0, "easing": tin.get("easing") or "auto"}})
            if tout and tr[tout["preset"]].get("out"):
                extra.append({"v": 1, "kind": "exit", "params": {"preset": tr[tout["preset"]]["out"], "duration":
                              tout.get("duration") or 0, "easing": tout.get("easing") or "auto"}})
        chain = [*(layer.get("chain") or []), *extra]
        remapped = any(CHAINS[c["kind"]].remaps for c in chain)
        own = intrinsic({**layer, "duration": None}) if remapped else None
        node = Node(layer, kind, impl, path, path_key(path), scope, s, e, round(s * fps),
                    round(e * fps) if e != float("inf") else e, chain,
                    kind_defaults("layer", kind), parent, remapped=remapped,
                    content_end=(s + own if own is not None else float("inf")) if remapped else e, p_start=p_start)
        if layer.get("id") is not None:
            scope.ids.setdefault(layer["id"], node)
        p = layer.get("params") or {}
        if remapped and own is None and layer.get("children"):
            node.content_end = content_end(chain, scope, s, e)
        if kind == "precomp":
            comp = p["composition"]
            vals = param_defaults(comp)
            given = resolve(p.get("values") or {}, 0, scope.values)
            vals.update({k: v for k, v in given.items() if not is_anim(v)})
            inner = Scope(float(comp["canvas"]["width"]), float(comp["canvas"]["height"]), vals, fps, px=scope.px)
            node.children = build(comp.get("layers") or [], inner, s, node.content_end, path + "/", None, node)
        elif layer.get("children"):
            node.children = build(layer["children"], impl.child_scope(layer, scope), s, node.content_end, path + "/",
                                  layer if kind == "sequence" else None, node)
            if kind == "sequence":
                node.seams = [x if isinstance(x, dict) else {} for x in p.get("transitions") or []]
        a = node
        while a is not None and not node.blur:
            node.blur = switched(a.chain)
            a = a.parent
        node.blur = node.blur or any(c.blur for c in node.children)
        for f in BUILT:
            f(node)
        out.append(node)
    return out


def walk(nodes: list[Node]):
    for n in nodes:
        yield n
        yield from walk(n.children)
