from __future__ import annotations

from ..schema.timing import intrinsic, sequence_starts
from .prompt import is_link, is_primitive
from .tags import Tags


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _input_ref(prompt: dict, nid: str, name: str) -> dict | None:
    ins = (prompt.get(nid) or {}).get("inputs") or {}
    if name not in ins:
        return {"node": nid, "input": name, "value": None}
    v = ins[name]
    if is_link(v):
        src = prompt.get(v[0]) or {}
        if is_primitive(src):
            return {"node": v[0], "input": "value", "value": (src.get("inputs") or {}).get("value")}
        return {"node": nid, "input": name, "linked": v, "editable": False}
    return {"node": nid, "input": name, "value": v}


def _input_names(prompt: dict, nid: str) -> set[str]:
    import nodes as comfy_nodes
    node = prompt.get(nid) or {}
    names = set((node.get("inputs") or {}).keys())
    cd = comfy_nodes.NODE_CLASS_MAPPINGS.get(node.get("class_type"))
    try:
        it = cd.INPUT_TYPES() if cd else {}
        names |= set((it.get("required") or {}).keys()) | set((it.get("optional") or {}).keys())
    except Exception:
        pass
    return names


def _write_back(prompt: dict, layer: dict, nid: str | None, parent_kind: str | None, derived: list[str]) -> dict | None:
    if not nid:
        return None
    names = _input_names(prompt, nid)
    out = {"node": nid, "class_type": (prompt.get(nid) or {}).get("class_type"), "derived_by": derived}
    s = _input_ref(prompt, nid, "start") if "start" in names else None
    if s is not None:
        if parent_kind == "sequence":
            s = {**s, "editable": False, "why": "a sequence places its scenes one after another"}
        else:
            s["offset"] = round((_num(layer.get("start")) or 0.0) - (_num(s.get("value")) or 0.0), 9)
    d = _input_ref(prompt, nid, "duration") if "duration" in names else None
    if d is not None:
        d_in = _num(d.get("value")) or 0.0
        d_out = _num(layer.get("duration"))
        d["auto"] = d_in == 0
        d["scale"] = None if d_in == 0 or d_out is None else round(d_out / d_in, 9)
    out["start"], out["duration"] = s, d
    return out


def timeline(comp: dict, prompt: dict, derived: dict, tags: Tags | None = None, stale: set | None = None) -> list[dict]:
    out = []
    stale = stale or set()
    dur = _num(comp["canvas"].get("duration")) or 0.0
    tag = (lambda d: tags.get(d)) if tags else (lambda d: None)

    def walk(layers, p_start, p_end, prefix, depth, parent, parent_kind, seq):
        starts = sequence_starts(seq) if seq else None
        for i, lyr in enumerate(layers or []):
            if not isinstance(lyr, dict):
                continue
            rel = starts[i] if starts else (_num(lyr.get("start")) or 0.0)
            s = p_start + rel
            d = intrinsic(lyr)
            e = max(s, min(p_end, s + d) if d is not None else p_end)
            path = f"{prefix}{i}"
            m = tag(lyr)
            nid = m.split("#", 1)[0] if m else None
            chain = []
            for c in lyr.get("chain") or []:
                if isinstance(c, dict):
                    cm = tag(c)
                    chain.append({"kind": c.get("kind"), "node": cm.split("#", 1)[0] if cm else None})
            out.append({"path": path, "parent": parent, "depth": depth, "kind": lyr.get("kind"),
                        "id": lyr.get("id"), "name": lyr.get("name"), "start": round(s, 9), "end": round(e, 9),
                        "local_start": _num(lyr.get("start")) or 0.0, "duration": _num(lyr.get("duration")),
                        "source": _write_back(prompt, lyr, nid, parent_kind, derived.get(m, []) if m else []),
                        "chain": chain, "stale": nid in stale})
            kind = lyr.get("kind")
            if lyr.get("children"):
                walk(lyr["children"], s, e, path + "/", depth + 1, path, kind, lyr if kind == "sequence" else None)
            inner = (lyr.get("params") or {}).get("composition") if kind == "precomp" else None
            if isinstance(inner, dict):
                walk(inner.get("layers") or [], s, e, path + "/", depth + 1, path, "precomp", None)

    walk(comp.get("layers") or [], 0.0, dur, "", 0, None, None, None)
    return out


def _tracks(comp: dict, prompt: dict, tags: Tags) -> list[dict]:
    out = []
    for i, t in enumerate(comp.get("audio") or []):
        p = t.get("params") or {}
        nid = tags.node(t)
        out.append({"index": i, "node": nid, "src": p.get("src"), "start": _num(p.get("start")) or 0.0,
                    "duration": _num(p.get("duration")), "loop": bool(p.get("loop")),
                    "start_input": _input_ref(prompt, nid, "start") if nid else None})
    return out
