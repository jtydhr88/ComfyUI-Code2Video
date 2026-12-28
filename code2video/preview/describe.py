from __future__ import annotations

import asyncio
import json
import re

from ..findings import Finding, of_issues, on_nodes
from ..media import MediaResolver
from ..render.native.thread import urgent
from ..schema.build import composition as build_comp
from ..schema.report import Issue
from ..schema.timing import content_duration
from .evaluate import NotRun, _evaluate
from .fields import Film
from ..plain import GIVEN_AS, Place, input_of, said, told
from .prompt import DescribeError, _ancestry, _target, called
from .tags import Tags
from .timeline import _tracks, timeline


def describe(prompt: dict, node: str | None = None, canvas: dict | None = None, placeholders: bool = True) -> dict:
    if not isinstance(prompt, dict) or not prompt:
        raise DescribeError("bad_prompt", "prompt must be an API-format object {node id: {class_type, inputs}}")
    prompt = json.loads(json.dumps(prompt))
    root, out_index = _target(prompt, node)
    rep = asyncio.run(_evaluate(prompt, root, placeholders, checked=True))
    value = rep["results"].out.get(root)
    if not value or out_index >= len(value) or not value[out_index]:
        raise DescribeError("no_output", f"node {root} gave no output {out_index}")
    v = value[out_index][0]
    if not isinstance(v, dict) or v.get("kind") is None:
        raise DescribeError("not_a_composition", f"node {root} ({prompt[root]['class_type']}) output {out_index} is "
                            "not a composition or a layer")
    tags: Tags = rep["tags"]
    if v.get("kind") != "composition":
        c = canvas or {}
        v = build_comp([v], width=int(c.get("width") or 1920), height=int(c.get("height") or 1080),
                       fps=float(c.get("fps") or 30.0), duration=float(c.get("duration") or content_duration([v])
                                                                         or 5.0))
    sub = rep["prompt"]
    return {"composition": json.loads(json.dumps(v)),
            "layers": timeline(v, sub, rep["derived"], tags, rep["stale_nodes"]), "node_at": lambda path: _node_at(v, tags, sub, path),
            "place_at": lambda path: place_at(v, tags, sub, path),
            "audio": _tracks(v, sub, tags), "node": root, "composition_node": tags.node(v),
            "stale": rep["stale"], "cached": rep["cached"], "executed": rep["executed"], "memo": rep["memo"],
            "node_errors": rep["node_errors"], "prompt": sub, "mistakes": {
                k: wrong for k, wrong in rep["mistakes"].items() if not {*_ancestry(sub, k)[:-1]} & {*rep["mistakes"]}}}


def outputs(prompt: dict, links: list) -> list | None:
    prompt, out = json.loads(json.dumps(prompt)), []
    for node, i in links:
        try:
            rep = asyncio.run(_evaluate(prompt, node, placeholders=False))
        except NotRun:
            return None
        out.append(rep["results"].out[node][i][0])
    return out


def node_finder(prompt: dict, node: str):
    return describe(prompt, node)["node_at"]


def _inside(layer: dict) -> list:
    return layer["params"]["composition"]["layers"] if layer.get("kind") == "precomp" else layer.get("children") or []


def _maker(comp: dict, tags: Tags, path: str) -> tuple[str | None, str]:
    at, made, rest = comp, None, path
    for m in re.finditer(r"([^.\[\]/]+(?=[.\[]|$))|(/?)(\d+)", path):
        name, inner, index = m.groups()
        at = _inside(at) if inner else at
        step = int(index) if index else name
        if not (isinstance(at, dict) and step in at or isinstance(at, list) and isinstance(step, int) and step < len(at)):
            break
        at = at[step]
        if isinstance(at, dict) and (nid := tags.node(at)):
            made, rest = nid, path[m.end():].lstrip("].")
    return made, rest


def _node_at(comp: dict, tags: Tags, prompt: dict, path: str) -> str | None:
    made = _maker(comp, tags, path)[0] or path.startswith("canvas.") and tags.node(comp)
    return f"node {made} ({prompt[made]['class_type']})" if made else None


def place_at(comp: dict, tags: Tags, prompt: dict, path: str) -> Place:
    made, rest = _maker(comp, tags, path)
    made = made or tags.node(comp)
    if made not in prompt:
        return Place("", None, input_of(rest))
    own = input_of(rest)
    inputs = {k.split(".")[0] for k in prompt[made].get("inputs") or {}}
    return Place(called(prompt, made), made, next((k for k, v in GIVEN_AS.items() if v == own and k in inputs), own))


def places(prompt: dict, node: str):
    return describe(prompt, node)["place_at"]


def _texts(layers: list, prefix: str = "") -> dict[str, str]:
    out = {}
    for i, lyr in enumerate(layers):
        params, path = lyr.get("params") or {}, f"{prefix}{i}"
        if isinstance(params.get("text"), str):
            out[path] = params["text"]
        out |= _texts(_inside(lyr), path + "/")
    return out


def _film(prompt: dict, node: str | None, values: dict | None, placeholders: bool = True) -> Film | None:
    if not isinstance(prompt, dict) or not prompt:
        return None
    if values is not None and not isinstance(values, dict):
        raise DescribeError("bad_values", "values must be an object {name: value}")
    root, _ = _target(prompt, node)
    _ancestry(prompt, root)

    def read(link):
        out = asyncio.run(_evaluate(prompt, link[0], placeholders))["results"].out.get(link[0])
        return out[link[1]][0] if out and link[1] < len(out) and out[link[1]] else None
    asked = prompt.get(str(node)) or {}
    own = asked.get("class_type") == "C2V_RenderComposition" or \
        str((asked.get("inputs") or {}).get("param_values") or "").strip()
    try:
        film = Film(prompt, read, root, str(node) if own else None).lay(values)
        film.values(root)
    except ValueError as e:
        raise DescribeError("bad_values", str(e)) from None
    return film


def _apart(d: dict, checks: list[Finding]) -> tuple[list[Finding], list[tuple[str, Issue]]]:
    at = [(f, f.level == "error" and d["place_at"](f.where).node) for f in checks]
    alone = [(k, i) for k, wrong in d["mistakes"].items() for i in wrong if not any(n == k and f.problem == i.message for f, n in at)]
    elsewhere = {i.message for _, i in alone}
    return [f for f, n in at if not n or n in d["mistakes"] or f.problem not in elsewhere], alone


@urgent()
def describe_checked(prompt: dict, node: str | None = None, values: dict | None = None,
                     canvas: dict | None = None, placeholders: bool = True, thumbnail: bool = True) -> dict:
    from ..nodes.render import code_findings, look_findings, look_lines, native_findings, native_lines
    from ..placed import sight
    from ..schema import resolve_composition, validate
    from . import engine as E
    from .film import poster
    film = _film(prompt, node, values, placeholders)
    try:
        d = describe(film.wf if film else prompt, node, canvas, placeholders)
    except NotRun as e:
        e.extra["fields"] = film.fields([_target(film.wf, node)[0]])
        raise
    comp, values = d["composition"], film.values(d["node"])
    rep = validate(comp, values=values, media_exists=MediaResolver(allow_files=False).exists)
    notes = []
    checks, apart = _apart(d, of_issues(rep.issues))
    ok = rep.ok and not apart
    out = {"node": d["node"], "composition_node": d["composition_node"], "composition": comp,
           "valid": ok, "issues": rep.to_json()["issues"]}
    if ok:
        shown, _ = resolve_composition(comp, values)
        texts = _texts(shown["layers"])
        for lyr in d["layers"]:
            if lyr["path"] in texts:
                lyr["text"] = texts[lyr["path"]]
        look, native = look_findings(shown) + sight(shown), native_findings(shown)
        if ((film.wf.get(node) or {}).get("inputs") or {}).get("transparent") is True:
            look = [f for f in look if f.where != "first frame"]
        notes = look_lines(look) + native_lines(native)
        checks += code_findings(shown) + look + native
        c = E.register(comp, values)
        out.update(E.info(c))
        out.update({"hash": c.id, "fields": film.fields([d["node"]]), "poster": poster([(comp, values)]) if thumbnail else None})
    else:
        cv = comp.get("canvas") or {}
        out.update({"id": None, "hash": None, "width": cv.get("width"), "height": cv.get("height"),
                    "fps": cv.get("fps"), "duration": cv.get("duration"), "params": comp.get("params") or {},
                    "fields": [], "poster": None})
    apart = [(called(d["prompt"], k), k, i) for k, i in apart]
    out.update({"findings": notes, "checks": [f.to_json() for f in [*on_nodes(checks, d["node_at"]), *(
                    Finding("error", None, f"node {k} ({d['prompt'][k]['class_type']}), {i.path.lstrip('.')}", i.message, i.fix) for _, k, i in apart)]],
                "told": [*told(checks, d["place_at"]), *({"level": "error", "node": k, "title": title, "input": input_of(i.path),
                                                          "text": f"{title}: {said(i)}"} for title, k, i in apart)], "layers": d["layers"],
                "audio_tracks": d["audio"], "stale": d["stale"], "cached": d["cached"], "executed": d["executed"],
                "memo": d["memo"], "node_errors": d["node_errors"]})
    return out
