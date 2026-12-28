from __future__ import annotations

import copy
import math
from collections import defaultdict

from .findings import Finding
from .media import MediaError, MediaResolver
from .schema import registry
from .schema.timing import spans
from .unseen import choices_not_a_list, nothing_drawn, without_amount

BOXES = {"image", "video", "lottie", "shader", "code", "scene3d", "spectrum", "chart", "route", "regions"}
PLACED = BOXES | {"text", "shape", "counter"}
WHOLE = {"particles", "captions", "cursor", "background"}
TIMES = (0.02, 0.25, 0.5, 0.75, 0.98)
FAR = 10
MOST = 120
EDGE = 0.05


def _light(layers: list) -> list:
    out = []
    for lyr in layers:
        kind, p = lyr["kind"], lyr.get("params") or {}
        lyr = {**lyr, "chain": [e for e in lyr.get("chain") or [] if e["kind"] not in ("effect", "mask", "videoMatte")]}
        if kind in BOXES | WHOLE:
            own = registry().get("layer", kind).param if kind in BOXES else None
            box = {k: p.get(k, own(k).default) if own else 1.0 for k in ("width", "height")}
            lyr |= {"kind": "shape", "params": {"shape": "rect", **box}}
            lyr["chain"] = [e for e in lyr["chain"] if str((e.get("params") or {}).get("property")) in ("params.width", "params.height")
                            or not str((e.get("params") or {}).get("property")).startswith("params.")]
        elif kind == "precomp":
            inner = p["composition"]
            lyr["params"] = {**p, "composition": {**inner, "layers": _light(inner["layers"])}}
        if lyr.get("children"):
            lyr["children"] = _light(lyr["children"])
        out.append(lyr)
    return out


def _follows(v) -> bool:
    if isinstance(v, dict):
        return v.get("kind") == "ref" and "v" in v or any(map(_follows, v.values()))
    return isinstance(v, list) and any(map(_follows, v))


def _boxes(session, frame: int) -> dict[str, list]:
    from .render.native.evaluate import evaluate_frame
    from .render.native.kinds.refs import apply, box_matrix, corners
    found = defaultdict(list)

    def walk(items):
        for it in items:
            c = apply(box_matrix(it.node, it.st), corners(0.0, 0.0, float(it.st.w), float(it.st.h)))
            found[it.node.path.split("~")[0]].append((float(c[:, 0].min()) / session.width, float(c[:, 1].min()) / session.height,
                                                      float(c[:, 0].max()) / session.width, float(c[:, 1].max()) / session.height))
            walk(it.children)
    walk(evaluate_frame(session, session.roots, float(frame)))
    return found


def _outside(b) -> bool:
    return b[2] < -EDGE or b[3] < -EDGE or b[0] > 1 + EDGE or b[1] > 1 + EDGE


def _huge(b) -> bool:
    return b[2] - b[0] > FAR and b[3] - b[1] > FAR


def _found(session, shown: list) -> list[Finding]:
    fps, last, cache = session.fps, session.frames - 1, {}

    def always(wrong, path: str, frames) -> bool:
        for f in frames:
            if f not in cache:
                cache[f] = _boxes(session, f)
            if not cache[f].get(path) or not all(map(wrong, cache[f][path])):
                return False
        return True
    out = []
    for s in shown:
        a, b = math.ceil(s.start * fps - 1e-6), min(math.ceil(s.end * fps - 1e-6) - 1, last)
        few = [round(a + (b - a) * t) for t in TIMES]
        for wrong in (_outside, _huge) if b >= a else ():
            if always(wrong, s.path, few) and always(wrong, s.path, range(a, b + 1, max(1, (b - a) // MOST))):
                out.append(_said(s, wrong is _huge, few[2] / fps, cache[few[2]][s.path][0]))
                break
    return out


def _said(s, huge: bool, t: float, box: tuple) -> Finding:
    x0, y0, x1, y1 = box
    if not huge:
        return Finding("warning", s.start, f"layers[{s.path}]", f"is outside the picture all the time it is on: at {t:.2f} s it reaches from "
                       f"{x0:.2f} to {x1:.2f} across and from {y0:.2f} to {y1:.2f} down, and the picture is 0 to 1",
                       "bring it back with x and y of its Transform")
    size = (s.layer.get("params") or {}).get("size")
    fix = f"size counts in canvas heights and is {size:g}: 0.08 is a headline" if s.layer["kind"] in ("text", "counter") and isinstance(
        size, (int, float)) else "its width, height and scale count in canvas sizes: 1 is the whole canvas"
    return Finding("warning", s.start, f"layers[{s.path}]", f"is {x1 - x0:.0f} times as wide and {y1 - y0:.0f} times as high as the canvas all the "
                   "time it is on, so at most a scrap of it can be seen", fix)


def _measurable(comp: dict) -> list:
    inside: dict[str, bool] = {"": True}
    out = []
    for s in spans(comp):
        kind, chain = s.layer["kind"], s.layer.get("chain") or []
        fine = inside[s.path.rpartition("/")[0]] and not _follows([None if kind == "precomp" else s.layer.get("params"), chain])
        inside[s.path] = fine and kind not in ("callout", "device")
        if fine and kind in PLACED and s.end > s.start and not any(e["kind"] == "textAnimator" for e in chain):
            out.append(s)
    return out


def out_of_sight(comp: dict) -> list[Finding]:
    from .render import native
    from .render.native import NativeSession, thread
    from .render.prepare import prepare
    shown = [] if native.missing() else _measurable(comp)
    if not shown:
        return []
    light = copy.deepcopy(comp)
    light["layers"] = _light(light["layers"])
    light.pop("audio", None)
    light["canvas"].pop("motion_blur", None)

    def go():
        session = NativeSession(prep)
        try:
            return _found(session, shown)
        finally:
            session.close()
    try:
        prep = prepare(light, resolver=MediaResolver(allow_files=False), check=False)
        return thread.call(go)
    except (MediaError, KeyError, ValueError, RuntimeError):
        return []


def sight(comp: dict) -> list[Finding]:
    return choices_not_a_list(comp) + nothing_drawn(comp) + without_amount(comp) + out_of_sight(comp)
