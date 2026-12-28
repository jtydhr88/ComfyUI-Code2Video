from __future__ import annotations

from typing import Callable

from ..findings import Finding
from ..render.backend import PER_SCENE
from .build import NotAnOption, Ref, Workflow, catalogue, unknown
from .client import _links, film_renders, film_sections, transparent_renders, upstream


def render_engine(wf: dict, comp: str) -> str | None:
    renders = [i for k in film_renders(wf) if isinstance(link := (i := wf[k]["inputs"]).get("composition"), list) and link[0] == comp]
    return next((e for i in renders if isinstance(e := i.get("engine_3d", PER_SCENE), str) and e != PER_SCENE), None)


def unknown_findings(wf: dict) -> list[Finding]:
    return [Finding("error", None, where, text.lstrip(": "), "") for where, text in unknown(wf)]


def problems(wf: dict) -> list[Finding]:
    out = unknown_findings(wf)
    flagged = [f.where for f in out]
    w = Workflow()
    for nid, n in wf.items():
        out += [Finding("error", None, f"node {nid} ({n['class_type']})", f"input {k} links to node {v[0]}, which is "
                        "not in the workflow", "") for k, v in _links(n) if v[0] not in wf]
        out += [Finding("error", None, f"node {nid} ({n['class_type']})", f"input {k} links to output {v[1]} of node {v[0]} "
                        f"({wf[v[0]]['class_type']}), which has outputs 0..{len(outs) - 1}", "")
                for k, v in _links(n) if v[0] in wf and (outs := (catalogue().get(wf[v[0]]["class_type"]) or {}).get("outputs"))
                and not 0 <= v[1] < len(outs)]
    if len(out) > len(flagged):
        flagged = [f.where for f in out]
        dead = {k: {i for i, v in _links(n) if v[0] not in wf} for k, n in wf.items()}
        wf = {k: {**n, "inputs": {i: v for i, v in (n.get("inputs") or {}).items() if i not in dead[k]}} for k, n in wf.items()}
    if film_sections(wf):
        out += [Finding("error", None, f"node {nid} (C2V_RenderComposition)", "input transparent is on in a film of sections, "
                        "and the joined video has no transparency", "put the sections as scenes into one Composition (C2V_Sequence) "
                        "and render that one") for nid in transparent_renders(wf)]
    order = upstream(wf, *wf)
    at = {nid: i for i, nid in enumerate(order)}
    loops = [Finding("error", None, f"node {nid} ({n['class_type']})", f"is part of a loop of links with node {v[0]}", "")
             for nid, n in order.items() for _, v in _links(n) if at[v[0]] >= at[nid]]
    if loops:
        return out + loops
    for nid, n in order.items():
        ct, where = n["class_type"], f"node {nid} ({n['class_type']})"
        if where not in flagged and ct.startswith("C2V_"):
            try:
                w.add(ct, _id=nid, **{**(n.get("inputs") or {}), **{k: Ref(w, *v) for k, v in _links(n)}})
            except NotAnOption as e:
                out.append(Finding("error", None, where, str(e), e.fix))
            except ValueError as e:
                out.append(Finding("error", None, where, str(e), ""))
            else:
                out += [Finding("error", None, where, x, "") for x in w.incomplete(n)]
        w.nodes[nid] = n
    return out


def _seconds(wf: dict, comp: str) -> float | None:
    seen = set()
    while comp in wf and comp not in seen:
        seen.add(comp)
        ins = wf[comp].get("inputs") or {}
        if "duration" in ins or not isinstance(ins.get("composition"), list):
            d = ins.get("duration")
            return float(d) if isinstance(d, (int, float)) and d > 0 else None
        comp = str(ins["composition"][0])
    return None


def sections(wf: dict, measure: Callable[[list[str]], list[float]] | None = None) -> list[dict]:
    parts = film_sections(wf)
    lengths = [_seconds(wf, comp) for _, comp, _ in parts]
    if measure and None in lengths:
        lengths = measure([comp for _, comp, _ in parts])
    out, t = [], 0.0
    for i, ((render, comp, title), d) in enumerate(zip(parts, lengths), 1):
        d = d or 0.0
        out.append({"n": i, "name": title, "path": comp, "render": render, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out
