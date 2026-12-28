from __future__ import annotations

import math

from ..schema.timing import spans
from ..schema.values import resolve_composition
from . import engine as E
from .poster import seen_time


def _num(v, default: float = 0.0) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _animated(layer: dict) -> tuple[float, float]:
    lead = tail = 0.0
    text = str((layer.get("params") or {}).get("text") or "")
    for e in layer.get("chain") or []:
        p, kind = e.get("params") or {}, e.get("kind")
        if kind == "enter":
            lead = max(lead, _num(p.get("delay")) + _num(p.get("duration"), 0.6))
        elif kind == "exit":
            tail = max(tail, _num(p.get("duration"), 0.6))
        elif kind == "textAnimator" and p.get("mode", "in") != "loop":
            units = {"word": len(text.split()), "line": text.count("\n") + 1}.get(p.get("split"),
                                                                                    len("".join(text.split())))
            d = _num(p.get("delay")) + _num(p.get("duration"), 0.5) + _num(p.get("stagger"), 0.05) * max(units - 1, 0)
            if p.get("mode") == "out":
                tail = max(tail, d)
            else:
                lead = max(lead, d)
    return lead, tail


def settled_time(comp: dict, values: dict | None = None) -> float:
    comp = resolve_composition(comp, values)[0]
    fps, dur = float(comp["canvas"]["fps"]), float(comp["canvas"]["duration"])
    shown: dict[str, tuple[float, float]] = {}
    texts, others = [], []
    for s in spans(comp):
        lead, tail = _animated(s.layer)
        a, b = s.start + lead * s.rate, s.end - tail * s.rate
        if a > b:
            a = b = (s.start + s.end) / 2
        up = shown.get(s.path.rpartition("/")[0])
        if up:
            a, b = max(a, up[0]), min(b, up[1])
        shown[s.path] = a, b
        if s.end <= s.start or a > b:
            continue
        if s.layer.get("kind") == "text" and str((s.layer.get("params") or {}).get("text") or "").strip():
            texts.append((a, b))
        elif s.depth == 0:
            others.append((a, b))
    moments = texts or others
    if not moments:
        return 0.0
    t = max(sorted(a for a, _ in moments), key=lambda x: sum(a <= x <= b for a, b in moments))
    return round(min(math.ceil(t * fps - 1e-6), max(round(dur * fps) - 1, 0)) / fps, 6)


def poster(comps: list[tuple[dict, dict]], t: float | None = None) -> dict:
    (comp, values), start = comps[0], 0.0
    if t is None:
        c = E.register(comp, values)
        local = seen_time(c, settled_time(comp, values))
    else:
        local = t
        for nxt in comps[1:]:
            if local < float(comp["canvas"]["duration"]):
                break
            start += float(comp["canvas"]["duration"])
            (comp, values), local = nxt, t - start
    return {"t": round(start + local, 6), "url": f"/api/code2video/preview/{E.register(comp, values).id}/frame?t={local:g}"}


def payload(film: str, title: str, workflow: dict, comps: list[tuple[dict, dict]], fields: list[dict], *,
            poster_t: float | None = None, video: dict | None = None, findings: list | None = None) -> dict:
    c = comps[0][0]["canvas"]
    return {"film": film, "title": title, "workflow": workflow, "fields": fields, "poster": poster(comps, poster_t),
            "video": video, "duration": round(sum(float(x["canvas"]["duration"]) for x, _ in comps), 6),
            "width": c["width"], "height": c["height"], "fps": c["fps"], "findings": [f.to_json() for f in findings or []]}
