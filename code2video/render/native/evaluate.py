from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .registry import CHAINS
from .tree import Node
from .values import kind_defaults, resolve_params

IDENTITY_MOD = {"opacity": 1.0, "scale": 1.0, "dx": 0.0, "dy": 0.0, "rotation": 0.0, "blur": 0.0, "reveal": 1.0,
                "clip_top": 0.0, "clip_right": 0.0, "clip_bottom": 0.0, "clip_left": 0.0}


@dataclass
class State:
    tr: dict
    mod: dict
    params: dict
    frame: int
    time: float
    t: float
    ct: float
    effects: list = field(default_factory=list)
    image_filters: list = field(default_factory=list)
    pixel_ops: list = field(default_factory=list)
    by_id: dict = field(default_factory=dict)
    entries: list = field(default_factory=list)
    child_hooks: list = field(default_factory=list)
    w: float = 0.0
    h: float = 0.0
    anchors: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    child_vf: float = 0.0
    vf: float = 0.0
    own: float = 0.0
    parent: "State | None" = None
    epoch: int = 0


@dataclass
class Ctx:
    session: Any
    node: Node
    frame: int
    time: float
    t: float
    state: State | None = None
    parent_state: State | None = None
    shot: float | None = None

    @property
    def W(self) -> float:
        return self.node.scope.W

    @property
    def H(self) -> float:
        return self.node.scope.H

    @property
    def fps(self) -> float:
        return self.node.scope.fps

    @property
    def duration(self) -> float:
        return self.node.end - self.node.start

    @property
    def rng(self) -> np.random.Generator:
        return np.random.default_rng([self.node.key, self.frame])


@dataclass
class Item:
    node: Node
    st: State
    children: list = field(default_factory=list)


RefPass = Callable[[Any, list], None]
REF_PASS: list[RefPass] = []
EPOCH = [0]
STEPS = 360_000_000
CURRENT: list = [None]


def evaluate(session, node: Node, vf: float, parent_st: State | None, held: dict | None = None,
             shot: float | None = None) -> State:
    prev = CURRENT[0]
    CURRENT[0] = (session, node)
    try:
        return _evaluate(session, node, vf, parent_st, held or {}, shot)
    finally:
        CURRENT[0] = prev


def _evaluate(session, node: Node, vf: float, parent_st: State | None, held: dict, shot: float | None) -> State:
    fps = node.scope.fps
    frame = math.floor(vf + 1e-6)
    time = vf / fps
    t = round((vf - node.start * fps) * STEPS) / STEPS / fps
    sc = node.scope
    resolved = []
    for e in node.chain:
        impl = CHAINS[e["kind"]]
        resolved.append({"entry": e, "impl": impl, "params": resolve_params(
            e.get("params"), {} if impl.sparse else kind_defaults("chain", e["kind"]), t, sc.values, impl.raw)})
    ct = t
    ctx = Ctx(session, node, frame, time, t, None, parent_st, shot)
    if node.remapped:
        for r in resolved:
            ct = r["impl"].remap(r["params"], ct, ctx)
        ct = max(ct, 0.0)
        if math.isfinite(node.content_end):
            ct = min(ct, max(node.content_end - node.start - 0.5 / fps, 0.0))
    params = resolve_params(node.layer.get("params"), node.defaults, ct, sc.values, node.impl.raw)
    st = State(kind_defaults("chain", "transform"), dict(IDENTITY_MOD), params, frame,
               time, t, ct)
    for r in resolved:
        st.entries.append(r)
        if r["entry"].get("id"):
            st.by_id[r["entry"]["id"]] = r
    ctx.state = st
    for r in resolved:
        r["done"] = r["impl"].pre(st, r["params"], ctx, r)
    for r in resolved:
        if not r["done"]:
            r["impl"].apply(st, r["params"], ctx, r)
    for r in resolved:
        if not r["done"]:
            r["impl"].late(st, r["params"], ctx, r)
    if parent_st is not None:
        for h in parent_st.child_hooks:
            h(st, ctx, node)
    st.params = {**st.params, **held}
    ctx.t = ct
    st.w, st.h = node.impl.layout(node, st, ctx)
    for r in resolved:
        if not r["done"]:
            r["impl"].post(st, r["params"], ctx, r)
    st.child_vf = (node.start + ct) * fps
    st.vf, st.parent, st.epoch = vf, parent_st, EPOCH[0]
    node.cache["st"] = st
    return st


def evaluate_item(session, n: Node, vf: float, parent_st: State | None, sub: float | None = None) -> Item:
    moved = sub not in (None, vf)
    names = n.impl.steady(n.layer) if moved else ()
    own = evaluate(session, n, vf, parent_st) if names or (moved and n.remapped) else None
    shot = own.child_vf if own and n.remapped else vf
    st = evaluate(session, n, vf if sub is None else sub, parent_st, {k: own.params[k] for k in names}, shot if moved else None)
    st.own = vf
    item = Item(n, st)
    if n.children:
        item.children = evaluate_list(session, n.children, st.child_vf if n.remapped and not moved else shot, st,
                                      sub=st.child_vf if n.remapped and moved else sub)
    n.impl.after_children(item, session)
    return item


def evaluate_list(session, nodes: list[Node], vf: float, parent_st: State | None, solo: int | None = None,
                  sub: float | None = None) -> list:
    out = []
    for i, n in enumerate(nodes):
        own = sub if sub is not None and (n.blur or not session.layered) else None
        shot = n.parent is not None and n.parent.kind == "sequence"
        if not n.on(vf if own is None or shot else own) or (solo is not None and i != solo):
            continue
        if own is not None and shot:
            own = min(max(own, n.startF), n.endF - 2e-6)
        item = evaluate_item(session, n, vf, parent_st, own)
        if not n.copies:
            out.append(item)
            continue
        made = {id(c): evaluate_list(session, [c], vf, parent_st, sub=sub) for c in n.copies}
        for x in n.order:
            out.extend([item] if x is n else made[id(x)])
    return out


def evaluate_frame(session, roots: list[Node], vf: float, solo: int | None = None,
                   sub: float | None = None) -> list[Item]:
    EPOCH[0] += 1
    items = evaluate_list(session, roots, vf, None, solo, sub)
    for f in REF_PASS:
        f(session, items)
    return items
