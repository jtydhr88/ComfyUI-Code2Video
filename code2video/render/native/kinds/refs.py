from __future__ import annotations

import math
import weakref
from types import SimpleNamespace

import numpy as np
import skia

from .. import compositor
from ..evaluate import CURRENT, EPOCH, REF_PASS, Item, evaluate, evaluate_frame, evaluate_item
from ..registry import native_anim
from ..values import kind_defaults, resolve

MEASURES = ("left", "right", "centerX", "x", "width", "top", "bottom", "centerY", "y", "height", "point", "visible", "distance")
_plans: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_phase = {"on": False, "pass1": {}}


def ref_ids(v, out: set) -> set:
    if isinstance(v, list):
        for x in v:
            ref_ids(x, out)
    elif isinstance(v, dict):
        if v.get("kind") == "ref" and "v" in v and isinstance((v.get("params") or {}).get("layer"), str):
            out.add(v["params"]["layer"])
        for k, x in v.items():
            if k not in ("composition", "source"):
                ref_ids(x, out)
    return out


class Plan:
    def __init__(self, roots: list):
        self.ids: dict[int, set] = {}
        self.dep: dict[int, bool] = {}
        nodes = []

        def walk(ns, parent):
            for n in ns:
                ids = ref_ids([n.layer.get("params"), [e.get("params") for e in n.chain]], set())
                ids |= set(n.impl.refs(n.layer))
                self.ids[id(n)] = ids
                self.dep[id(n)] = bool(ids) or bool(parent is not None and self.dep[id(parent)])
                nodes.append(n)
                walk(n.children, n)
                walk(n.copies, parent)
        walk(roots, None)
        self.order: list = []
        mark: dict[int, int] = {}

        def owner(n):
            while n is not None:
                if self.ids.get(id(n)):
                    return n
                n = n.parent
            return None

        def visit(n, trail):
            if mark.get(id(n)) == 2:
                return
            if mark.get(id(n)) == 1:
                cyc = [x.label() for x in trail[trail.index(n):]] + [n.label()]
                raise ValueError(f"{n.label()}: layer refs form a cycle: {' -> '.join(cyc)}")
            mark[id(n)] = 1
            for lid in sorted(self.ids[id(n)]):
                t = n.scope.ids.get(lid)
                if t is None:
                    known = ", ".join(sorted(map(str, n.scope.ids)))
                    raise ValueError(f"{n.label()}: ref to unknown layer id {lid!r}. Give the layer that id (Layer ID "
                                     "node), in the same composition" + (f"; ids here: {known}" if known else ""))
                o = owner(t)
                if o is n:
                    raise ValueError(f"{n.label()}: a layer cannot ref itself or a layer inside it ({lid!r}).")
                if o is not None:
                    visit(o, trail + [n])
            mark[id(n)] = 2
            self.order.append(n)
        for n in nodes:
            if self.ids[id(n)]:
                visit(n, [])


def plan_of(session) -> Plan:
    p = _plans.get(session)
    if p is None:
        p = _plans[session] = Plan(session.roots)
    return p


def fresh(n) -> bool:
    st = n.cache.get("st")
    return st is not None and st.epoch == EPOCH[0]


def is_final(session, n) -> bool:
    if not fresh(n):
        return False
    if not plan_of(session).dep.get(id(n), False):
        return True
    return _phase["on"] and id(n.cache["st"]) not in _phase["pass1"]


def _underlay(session, n) -> bool:
    if n.parent is not None or session.solo is not None or not session.cache_static:
        return False
    k = session.static_prefix()
    if not any(r is n for r in session.roots[:k]):
        return False
    evaluate(session, n, 0.0, None)
    return True


def m3(m: skia.Matrix) -> np.ndarray:
    return np.array(m.get9(), np.float64).reshape(3, 3)


def local(n, st=None) -> np.ndarray:
    return m3(compositor.matrix(Item(n, st or n.cache["st"])))


def content_frame(n) -> np.ndarray:
    if n is None:
        return np.eye(3)
    return box_matrix(n) @ np.asarray(n.impl.child_matrix(n.cache["st"]), np.float64)


def box_matrix(n, st=None) -> np.ndarray:
    return content_frame(n.parent) @ local(n, st)


def apply(m: np.ndarray, pts) -> np.ndarray:
    p = np.asarray(pts, np.float64).reshape(-1, 2)
    q = np.c_[p, np.ones(len(p))] @ m.T
    return q[:, :2] / q[:, 2:3]


def corners(l, t, r, b) -> list:
    return [(l, t), (r, t), (l, b), (r, b)]


def anchor_box(n, st, name: str):
    try:
        a = st.anchors[name]
    except (KeyError, TypeError, IndexError):
        a = None
    if a is None:
        a = _fallback(n, st, name)
    if a is None:
        return None
    if isinstance(a, dict):
        w, h = a.get("w") or 0.0, a.get("h") or 0.0
        return a["x"] - w / 2, a["y"] - h / 2, a["x"] + w / 2, a["y"] + h / 2
    return tuple(a)


def _fallback(n, st, name):
    if n.kind == "text" and "layout" in st.data:
        return _text_anchor(st, name)
    if n.kind == "shape" and name in ("head", "tail"):
        path = outline(n, st)
        if path is None or path.isEmpty():
            return None
        if name == "tail":
            p = path.getPoint(0)
            return {"x": p.x(), "y": p.y()}
        p = path.getPoint(path.countPoints() - 1)
        return {"x": p.x(), "y": p.y()}
    return None


def text_rects(st) -> list[tuple[int, tuple]]:
    lay = st.data["layout"]
    r = st.mod.get("reveal", 1.0)
    shown = len(lay.graphemes) if r >= 1 else math.floor(len(lay.graphemes) * max(r, 0) + 1e-9)
    out = []
    for li, ln in enumerate(lay.lines):
        left: dict[int, float] = {}
        for run in ln.runs:
            for x, g in zip(run.xs, run.graphemes):
                left[g] = min(left.get(g, x), x)
        gs = sorted(left)
        top = lay.pad + ln.baseline - lay.ascent
        bottom = lay.pad + ln.baseline + lay.descent
        for k, g in enumerate(gs):
            if g >= shown or not lay.graphemes[g].strip():
                continue
            right = left[gs[k + 1]] if k + 1 < len(gs) else ln.width
            out.append((li, (lay.pad + ln.x + left[g], top, lay.pad + ln.x + right, bottom)))
    return out


def _text_anchor(st, name: str):
    rs = text_rects(st)
    if not rs:
        return None
    if name == "last":
        return rs[-1][1]
    if name.startswith("char") and name[4:].isdigit():
        k = int(name[4:])
        return rs[k][1] if k < len(rs) else None
    if name.startswith("line") and name[4:].isdigit():
        lines: dict[int, list] = {}
        for li, b in rs:
            lines.setdefault(li, []).append(b)
        keys = sorted(lines)
        k = int(name[4:])
        if k >= len(keys):
            return None
        b = lines[keys[k]]
        return min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)
    return None


def outline(n, st) -> skia.Path | None:
    o = st.data.get("outline")
    if callable(o):
        o = o()
    if o is not None:
        return o
    return None


def measure(target, anchor: str, consumer) -> dict | None:
    st = target.cache["st"]
    if anchor:
        b = anchor_box(target, st, anchor)
        if b is None:
            return None
        pts = corners(*b)
    else:
        pts = corners(0.0, 0.0, st.w, st.h)
    m = np.linalg.inv(content_frame(consumer.parent)) @ box_matrix(target)
    c = apply(m, pts) / [consumer.scope.W, consumer.scope.H]
    left, top = c[:, 0].min(), c[:, 1].min()
    w, h = c[:, 0].max() - left, c[:, 1].max() - top
    return {"left": left, "right": left + w, "centerX": left + w / 2, "x": left + w / 2, "width": w, "top": top,
            "bottom": top + h, "centerY": top + h / 2, "y": top + h / 2, "height": h,
            "point": [left + w / 2, top + h / 2]}


def holder(session, n, anchor: str):
    if n.kind == "group":
        return next((h for c in reversed(n.children) if is_final(session, c) and (h := holder(session, c, anchor))), None)
    return n if anchor_box(n, n.cache["st"], anchor) is not None else None


def visible(target, anchor: str) -> float:
    st = target.cache["st"]
    if not anchor:
        return 1.0
    if anchor_box(target, st, anchor) is None:
        return 0.0
    return target.impl.anchor_visible(st, anchor)


def distance(session, target, anchor: str) -> float | None:
    if target.kind == "group":
        return next((d for c in reversed(target.children) if is_final(session, c) and (d := distance(session, c, anchor)) is not None), None)
    return target.impl.anchor_distance(target.cache["st"], anchor)


def target_of(session, consumer, lid: str):
    t = consumer.scope.ids.get(lid)
    if t is None:
        return None
    if is_final(session, t) or (not fresh(t) and _underlay(session, t)):
        return t
    return None


@native_anim("ref")
def sample(p: dict, t: float, values: dict):
    q = {**kind_defaults("anim", "ref"), **p}
    pt = q["measure"] == "point"
    dflt = [q["default"], q["default"]] if pt else q["default"]
    cur = CURRENT[0]
    if cur is None:
        return dflt
    session, consumer = cur
    target = target_of(session, consumer, q["layer"])
    if target is None or q["measure"] not in MEASURES:
        return dflt
    if q["measure"] == "distance":
        far = distance(session, target, q.get("anchor") or "")
        return dflt if far is None else far * q["scale"] + q["offset"]
    if q.get("anchor"):
        target = holder(session, target, q["anchor"]) or target
    if q["measure"] == "visible":
        return visible(target, q.get("anchor") or "") * q["scale"] + q["offset"]
    m = measure(target, q.get("anchor") or "", consumer)
    if m is None:
        return dflt
    if pt:
        return [v * q["scale"] + q["offset"] for v in m["point"]]
    return m[q["measure"]] * q["scale"] + q["offset"]


def read_at(session, n: int, asked: list[tuple]) -> list:
    evaluate_frame(session, session.roots, float(n))
    _phase.update(on=True, pass1={})
    try:
        out = []
        for inside, ref, t in asked:
            scope = (inside.children if inside else session.roots)[0].scope
            CURRENT[0] = (session, SimpleNamespace(parent=inside, scope=scope))
            out.append(resolve(ref, t, scope.values))
        return out
    finally:
        CURRENT[0], session.wanted = None, []
        _phase.update(on=False, pass1={})


def ref_pass(session, items: list) -> None:
    plan = plan_of(session)
    if not plan.order:
        return
    where: dict[int, tuple] = {}
    pass1: dict[int, object] = {}

    def index(lst, parent):
        for it in lst:
            where[id(it.node)] = (lst, parent)
            pass1[id(it.st)] = it.st
            index(it.children, it)
    index(items, None)
    _phase.update(on=True, pass1=pass1)
    try:
        for n in plan.order:
            at = where.get(id(n))
            if at is None or not fresh(n) or is_final(session, n):
                continue
            lst, parent = at
            old = n.cache["st"]
            new = evaluate_item(session, n, old.own, old.parent, old.vf)
            k = next(i for i, it in enumerate(lst) if it.node is n)
            lst[k] = new

            def reindex(it, lst=lst, parent=parent):
                where[id(it.node)] = (lst, parent)
                for c in it.children:
                    reindex_child(c, it)

            def reindex_child(c, parent_item):
                where[id(c.node)] = (parent_item.children, parent_item)
                for g in c.children:
                    reindex_child(g, c)
            reindex(new)
            if parent is not None:
                parent.node.impl.after_children(parent, session)
    finally:
        _phase.update(on=False, pass1={})


REF_PASS.append(ref_pass)
