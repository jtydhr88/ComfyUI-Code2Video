from __future__ import annotations

import json
import uuid

from ..agent import api_to_workflow as a2w
from ..agent.client import levels, part_of
from ..agent.layout import chain_title, is_autogrow
from ..agent.workflow_to_api import same
from . import films
from .scope import inside as _inside, owner


def is_link(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and type(v[1]) is int


def _default(n: dict, name: str, info: dict):
    spec = a2w._input_spec(info[n["class_type"]], name, n["inputs"]) if n["class_type"] in info else None
    return a2w._default(spec) if spec and a2w._is_widget(spec) else None


def _value(n: dict, name: str, info: dict):
    v = n["inputs"].get(name)
    v = v["__value__"] if isinstance(v, dict) and v.keys() == {"__value__"} else v
    return _default(n, name, info) if v is None else v


def _title(n: dict, info: dict) -> str:
    title = films.title_of(n)
    return "" if title == (info.get(n["class_type"]) or {}).get("display_name") else title


def trimmed(n: dict, info: dict) -> dict:
    needed = ((info.get(n["class_type"]) or {}).get("input") or {}).get("required") or {}
    meta = {k: v for k, v in (n.get("_meta") or {}).items() if k == "part" or k == "title" and _title(n, info)}
    return {"class_type": n["class_type"], **({"_meta": meta} if meta else {}), "inputs": {
        k: _value(n, k, info) for k, v in n["inputs"].items()
        if k not in a2w.FRONT_END_INPUTS and (is_link(v) or k in needed or not same(_value(n, k, info), _default(n, k, info)))}}


def diff(old: dict, new: dict, info: dict) -> dict:
    old, new = films.packed(old), films.packed(new)
    gone = [k for k, n in old.items() if k not in new or new[k]["class_type"] != n["class_type"]]
    out: dict = {"remove": gone, "add": {k: trimmed(n, info) for k, n in new.items() if k not in old or k in gone}, "set": {}, "parts": {},
                 "titles": {}}
    for k, n in new.items():
        if k in out["add"]:
            continue
        if part_of(n) != part_of(old[k]):
            out["parts"][k] = part_of(n)
        if (title := _title(n, info)) != _title(old[k], info):
            out["titles"][k] = title
        for name in dict.fromkeys([*n["inputs"], *old[k]["inputs"]]):
            if name not in a2w.FRONT_END_INPUTS and not same(_value(old[k], name, info), _value(n, name, info)):
                out["set"][f"{k}.{name}"] = _value(n, name, info) if name in n["inputs"] else None
    return out


def merged(wf: dict, d: dict) -> dict:
    after = {k: n for k, n in wf.items() if k not in d["remove"]} | d["add"]
    return films.packed(films.changed(wf, [k for k in d["remove"] if k in wf], d["add"],
                                {k: v for k, v in d["set"].items() if owner(k, after)},
                                {k: v for k, v in d["parts"].items() if k in after},
                                {k: v for k, v in d.get("titles", {}).items() if k in after}))


def renamed(before: dict[str, str], after: dict[str, str]) -> dict[str, str]:
    known = {path for part in before.values() for path in levels(part)}
    out: dict[str, str] = {}
    for path in sorted(known, key=lambda p: (p.count("/"), p)):
        inside = {k: part[len(path):] for k, part in before.items() if _inside(part, path)}
        names = {after[k].removesuffix(rest) if after[k].endswith(rest) else "" for k, rest in inside.items()}
        if len(names) == 1 and not names & {"", *known} and not any(_inside(path, r) for r in out):
            out[path] = names.pop()
    return out


def _parts(wf: dict, d: dict) -> dict[str, str]:
    return {k: part_of(n) for k, n in wf.items() if k not in d["add"] and k not in d["remove"]}


def _pieces(units: dict[str, set[str]], wf: dict) -> list[list[str]]:
    at = {k: u for u, nodes in units.items() for k in nodes}
    near: dict[str, set[str]] = {u: set() for u in units}
    for k, u in at.items():
        for v in wf[k]["inputs"].values():
            if is_link(v) and v[0] in at:
                near[u].add(at[v[0]])
                near[at[v[0]]].add(u)
    left, out = dict.fromkeys(units), []
    while left:
        piece = [next(iter(left))]
        for u in piece:
            piece += [x for x in near[u] if x not in piece]
        out.append([u for u in units if u in piece])
        left = {u: None for u in left if u not in piece}
    return out


def _branch(piece: dict, target: dict, info: dict) -> str:
    known = {k: n for k, n in target.items() if n["class_type"] in info}
    for n in known.values():
        for name, v in n["inputs"].items():
            if is_link(v) and v[0] in piece and v[0] in known and is_autogrow(info, n["class_type"], name.split(".")[0]):
                return chain_title(known, info, a2w._resolve_types(known, info), v[0], name.split(".")[-1])
    return ""


def _block(path: str, new: bool, nodes: set[str], moved: set[str], shown: dict, target: dict, info: dict, editors: frozenset, heights: dict[str, int]) -> dict:
    piece = {k: n for k, n in target.items() if k in nodes}
    graph = a2w.convert({k: {**films.in_part(n, part_of(n)[len(path):].lstrip("/")), "inputs": {
        name: v for name, v in n["inputs"].items() if not is_link(v) or v[0] in piece}} for k, n in piece.items()}, info, editors=editors,
        heights={at[len(path):].lstrip("/"): h for at, h in heights.items() if at != path and (not path or _inside(at, path))})
    near = [v[0] for n in piece.values() for v in n["inputs"].values() if is_link(v)]
    near += [k for k, n in target.items() if any(is_link(v) and v[0] in piece for v in n["inputs"].values())]
    out: dict = {"part": path, "title": "" if new else _branch(piece, target, info), "groups": graph["groups"] if new else [],
                 "near": [k for k in dict.fromkeys(near) if k in shown and k not in piece], "nodes": [], "moved": [], "parts": []}
    for n in graph["nodes"]:
        k = n["properties"].get("c2v_id")
        if k in moved:
            out["moved"].append({"id": k, "pos": n["pos"], "size": n["size"]})
        elif k:
            out["nodes"].append(n)
        else:
            out["parts"].append({"id": str(uuid.uuid4()), "name": n["title"], "pos": n["pos"], "size": n["size"],
                                 "pictures": a2w.picture_height(piece, info, f"{path}/{n['title']}".lstrip("/"))})
    return out


def _blocks(come: list[str], moved: set[str], here: set[str], shown: dict, target: dict, info: dict, editors: frozenset, heights: dict[str, int]) -> list[dict]:
    units: dict[str, dict[str, set[str]]] = {}
    for k in come:
        path = part_of(target[k])
        units.setdefault(path, {})[k] = {k}
        for above, part in zip(["", *levels(path)], levels(path)):
            if part not in here:
                units.setdefault(above, {}).setdefault(":" + part, set()).add(k)
    return [_block(path, path not in here, set().union(*(units[path][u] for u in piece)), moved, shown, target, info, editors, heights)
            for path in sorted(units, key=lambda p: (len(levels(p)), p))
            for piece in ([list(units[path])] if path not in here else _pieces(units[path], target))]


def _opened(nid: str, shown: dict, target: dict, info: dict, editors: frozenset) -> list[list]:
    kind = target[nid]["class_type"]
    (was, _), (now, by) = (a2w.opening(kind, info[kind], trimmed(wf[nid], info)["inputs"], editors) for wf in (shown, target))
    return [[nid, now, by]] if was != now else []


def steps(d: dict, shown: dict, info: dict, editors: frozenset = frozenset()) -> dict:
    target = merged(shown, d)
    names = {old: new for old, new in renamed(_parts(shown, d), _parts(target, d)).items()
             if old.rpartition("/")[0] == new.rpartition("/")[0]}
    now = {}
    for k, n in shown.items():
        old = next((x for x in names if _inside(part_of(n), x)), None)
        now[k] = part_of(n) if old is None else names[old] + part_of(n)[len(old):]
    moved = {k for k in d["parts"] if k in now and k in target and part_of(target[k]) != now[k]}
    come = [k for k in target if k in d["add"] or k in moved]
    links = [(k, name, *v) for k, n in target.items() for name, v in n["inputs"].items() if is_link(v) and (k in come or v[0] in come)]
    out: dict = {"rename": list(names.items()), "remove": [k for k in d["remove"] if k in shown], "unlink": [], "set": [],
                 "title": [[k, v] for k, v in d.get("titles", {}).items() if k in target],
                 "blocks": _blocks(come, moved, {"", *(path for part in now.values() for path in levels(part))}, shown, target, info, editors,
                                   a2w.part_heights(target, info, editors))}
    for key, v in d["set"].items():
        nid = owner(key, target)
        if nid is None:
            continue
        name, n = key[len(nid) + 1:], target[nid]
        if is_link(v):
            links.append((nid, name, *v))
            continue
        if is_link(shown[nid]["inputs"].get(name)):
            out["unlink"].append([nid, name])
        v = _default(n, name, info) if v is None else v
        if v is not None:
            out["set"].append([nid, name, v])
    out["set"].sort(key=lambda x: x[1].count("."))
    owners = dict.fromkeys(owner(key, target) for key in d["set"])
    opened = [x for k in owners if k in shown and k not in d["add"] and target[k]["class_type"] in info for x in _opened(k, shown, target, info, editors)]
    return {**out, "links": list(dict.fromkeys(links)), "open": [[k, now, 0 if k in moved else by] for k, now, by in opened]}


def _fields(wf: dict, key: str) -> dict | None:
    nid = owner(key, wf)
    if nid is None or wf[nid]["class_type"] != "C2V_CompositionParams" or key != f"{nid}.params":
        return None
    try:
        out = json.loads(wf[nid]["inputs"]["params"])
    except (KeyError, TypeError, ValueError):
        return None
    return out if isinstance(out, dict) else None


def with_fields(base: dict, theirs: dict, now: dict) -> dict:
    out = {}
    for key, v in theirs["set"].items():
        old, mine = _fields(base, key), _fields(now, key)
        new = None if old is None or mine is None else _fields({(k := owner(key, now)): {**now[k], "inputs": {"params": v}}}, key)
        if new is not None:
            both = {k: new[k] if new.get(k) != old.get(k) else mine.get(k, new[k]) for k in new if k in mine or new[k] != old.get(k)}
            both |= {k: d for k, d in mine.items() if k not in old and k not in new}
            v = now[owner(key, now)]["inputs"]["params"] if both == mine else json.dumps(both, ensure_ascii=False)
        out[key] = v
    return {**theirs, "set": out}


def told(before: dict, after: dict, info: dict) -> dict:
    d, fields = diff(before, after, info), {}
    for key in list(d["set"]):
        old, new = _fields(before, key), _fields(after, key)
        if old is not None and new is not None and all(isinstance(x, dict) for x in new.values()) and old.keys() == new.keys():
            fields |= {k: v.get("default") for k, v in new.items() if v != old[k]}
            del d["set"][key]
    names, inside = renamed(_parts(before, d), _parts(after, d)), {}
    for k in dict.fromkeys([*(owner(key, after) for key in d["set"]), *d["add"], *d["titles"]]):
        if k and part_of(after[k]):
            inside.setdefault(part_of(after[k]), []).append(k)
    moved = {k: path for k, path in d["parts"].items() if not any(_inside(part_of(before[k]), old) for old in names)}
    return {k: v for k, v in {"fields": fields, "set": d["set"], "added": list(d["add"]), "removed": d["remove"], "parts": moved, "titles": d["titles"],
                              "renamed": names, "inside": inside}.items() if v}
