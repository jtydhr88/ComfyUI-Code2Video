"""Converts API-format prompts into front-end (graph) workflows laid out by depth, with one group per layer branch.

    python -m code2video.agent.api_to_workflow film.json --out workflows --object-info http://127.0.0.1:8189
"""
from __future__ import annotations

import argparse
import json
import urllib.request
import uuid
from pathlib import Path
from typing import Callable

from ..schema.presets import presets
from .client import levels, part_of
from .layout import NODE_TITLE, layout

WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO", "CURVE", "CAMERA_INFO_STATE", "COMFY_DYNAMICCOMBO_V3"}
UNSERIALIZED = {"CAMERA_INFO_STATE"}
PANELS = {"C2V_COMPOSITION_EDITOR"}
CURVE_DEFAULT = {"points": [[0, 0], [1, 1]], "interpolation": "monotone_cubic"}
SIZES = json.loads((Path(__file__).with_name("node_sizes.json")).read_text(encoding="utf-8"))
FRONT_END_WIDGETS = {"PreviewAny"}
FRONT_END_INPUTS = {"video-preview"}
MISSING = object()
HOST_WIDTH, PICTURE, PICTURE_GAP = 300, 228, 4
FIELD, TEXT_AREA = (20, 24), (66, 54)
PART_FIELDS = json.loads((Path(__file__).with_name("part_fields.json")).read_text(encoding="utf-8"))
EVERY_EDITOR = frozenset(kind for kind, *_ in PART_FIELDS["editors"].values())
LINK = ("id", "origin_id", "origin_slot", "target_id", "target_slot", "type")


def load_object_info(src: str) -> dict:
    if src.startswith("http"):
        with urllib.request.urlopen(src.rstrip("/") + "/api/object_info", timeout=120) as r:
            return json.loads(r.read())
    return json.loads(Path(src).read_text(encoding="utf-8"))


def _spec_type(spec: list) -> str:
    return "COMBO" if isinstance(spec[0], list) else spec[0]


def _opts(spec: list) -> dict:
    return spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}


def _default(spec: list):
    t, o = _spec_type(spec), _opts(spec)
    if "default" in o:
        return o["default"]
    if t == "COMBO" or t == "COMFY_DYNAMICCOMBO_V3":
        opts = spec[0] if isinstance(spec[0], list) else o.get("options", [])
        opts = [x["key"] if isinstance(x, dict) else x for x in opts]
        return opts[0] if opts else None
    return {"INT": 0, "FLOAT": 0, "STRING": "", "BOOLEAN": False, "CURVE": CURVE_DEFAULT}.get(t)


def _saved(spec: list) -> bool:
    return _spec_type(spec) not in UNSERIALIZED and _opts(spec).get("widgetType") not in PANELS


def _is_widget(spec: list) -> bool:
    return _spec_type(spec) in WIDGET_TYPES and not _opts(spec).get("forceInput")


def _slots(info: dict, api_inputs: dict) -> list[dict]:
    out = []
    for section in ("required", "optional"):
        specs = info["input"].get(section, {})
        for name in info.get("input_order", {}).get(section, list(specs)):
            spec = specs[name]
            t, o = _spec_type(spec), _opts(spec)
            opt = section == "optional"
            if t == "COMFY_AUTOGROW_V3":
                tpl = o["template"]
                sub = next(v for v in tpl["input"].values() if v)
                sub_type = _spec_type(next(iter(sub.values())))
                names = tpl.get("names") or [f"{tpl['prefix']}{i}" for i in range(tpl["max"])]
                used = [i for i, n in enumerate(names) if f"{name}.{n}" in api_inputs]
                count = min(len(names), max(tpl.get("min", 0), (max(used) + 1) if used else 0) + 1)
                out.append({"name": name, "type": t, "widget": False, "optional": False, "spec": spec, "parent": True})
                for i in range(count):
                    out.append({"name": f"{name}.{names[i]}", "type": sub_type, "widget": False,
                                "optional": i >= tpl.get("min", 0), "spec": [sub_type, {}]})
                continue
            out.append({"name": name, "type": t, "widget": _is_widget(spec), "optional": opt, "spec": spec})
            if t == "COMFY_DYNAMICCOMBO_V3":
                key = api_inputs.get(name, _default(spec))
                chosen = next(x for x in o["options"] if x["key"] == key)
                for s2 in ("required", "optional"):
                    for sub, sspec in chosen["inputs"].get(s2, {}).items():
                        out.append({"name": f"{name}.{sub}", "type": _spec_type(sspec), "widget": _is_widget(sspec),
                                    "optional": s2 == "optional", "spec": sspec})
    return out


def preset_values(cls: str, inputs: dict) -> dict:
    if cls != "C2V_ParticlesLayer":
        return {}
    p = (presets()["particles"].get(inputs.get("preset")) or {}).get("params") or {}
    text = {"bursts": lambda v: "\n".join(f"{t:g}: {n:g}" for t, n in v), "colors": ", ".join, "gravity": json.dumps}
    pictured = {k: "image" for k in ("emitter", "sprite") if inputs.get(f"{k}_image")}
    return {k: text[k](v) if k in text else v for k, v in p.items()} | pictured


def _widget_values(slots: list[dict], api_inputs: dict) -> list:
    vals = []
    for s in slots:
        if not s["widget"] or not _saved(s["spec"]):
            continue
        v = api_inputs.get(s["name"])
        vals.append(_default(s["spec"]) if v is None or isinstance(v, list) else v)
        o = _opts(s["spec"])
        if s["type"] == "INT" and (o.get("control_after_generate") or s["name"] in ("seed", "noise_seed")):
            vals.append("fixed")
        if o.get("image_upload") or o.get("video_upload"):
            vals.append("image")
        elif o.get("audio_upload"):
            vals.append("")
    return vals


def form_height(params: str) -> int:
    rows = []
    for d in json.loads(params).values():
        if isinstance(d, dict):
            kind, v = d.get("type"), d.get("default")
            text = json.dumps(v, ensure_ascii=False, separators=(",", ":")) if kind == "json" else str(v or "")
            many = kind == "json" or kind in (None, "string") and ("\n" in text or len(text) > 48)
            rows.append(min(6, max(2, text.count("\n") + 1)) if many else 1)
    return max(150, 38 + sum(6 + (24 if n == 1 else 10 + 16 * n) for n in rows))


def _shows_advanced(slots: list[dict], inputs: dict) -> bool:
    return any(_opts(s["spec"]).get("advanced") and s["name"] in inputs and (
        isinstance(inputs[s["name"]], list) or not same(inputs[s["name"]], _default(s["spec"]))) for s in slots)


def _node_size(cls: str, slots: list[dict], advanced: bool, inputs: dict, editors: frozenset = frozenset()) -> list[int]:
    if cls not in SIZES["nodes"]:
        return [300, 40 + 40 * len(slots)]
    edits = cls in SIZES["editors"] and any(_opts(s["spec"]).get("widgetType") in editors for s in slots)
    width, height, height_advanced, classic, classic_advanced, sockets = SIZES["editors" if edits else "nodes"][cls]
    if cls == "C2V_CompositionParams" and isinstance(inputs.get("params"), str):
        return [width, 38 + form_height(inputs["params"])]
    extra = (sum(1 for s in slots if not s["widget"]) - sockets) * SIZES["slot"]
    return [width, (max(height_advanced, classic_advanced) if advanced else max(height, classic)) + extra]


def opening(cls: str, info: dict, inputs: dict, editors: frozenset = frozenset()) -> tuple[bool, int]:
    slots = _slots(info, inputs)
    closed, open_ = (_node_size(cls, slots, on, inputs, editors)[1] for on in (False, True))
    return _shows_advanced(slots, inputs), open_ - closed


def _room(cls: str, slots: list[dict], advanced: bool, inputs: dict) -> list[int]:
    every = frozenset(w for s in slots if (w := _opts(s["spec"]).get("widgetType")))
    return [max(a) for a in zip(*(_node_size(cls, slots, advanced, inputs, on) for on in (frozenset(), every)))]


def _pictures(info: dict, ran: bool) -> int:
    specs = [s for section in info["input"].values() for s in section.values()]
    return any(_opts(s).get(k) for s in specs for k in ("image_upload", "video_upload")) or \
        ran and bool(info.get("output_node")) and any(_spec_type(s) in ("IMAGE", "VIDEO") for s in specs)


def _host_field(cls: str, name: str, spec: list, editors: frozenset) -> tuple[int, int]:
    kind, *shown = PART_FIELDS["editors"].get(f"{cls}.{name}", [None])
    if kind in editors:
        return tuple(shown)
    if found := PART_FIELDS["fields"].get(f"{cls}.{name}"):
        return tuple(found)
    return TEXT_AREA if _spec_type(spec) == "STRING" and _opts(spec).get("multiline") else FIELD


def picture_height(prompt: dict, oi: dict, path: str, ran: bool = False) -> int:
    n = sum(bool(_pictures(oi[x["class_type"]], ran)) for x in prompt.values() if part_of(x) == path and x["class_type"] in oi)
    return PICTURE * n + PICTURE_GAP * (n - 1) if n else 0


def host_height(sockets: int, fields: list[tuple[int, int]]) -> int:
    drawn, least = (sum(f[i] for f in fields) for i in (0, 1))
    return 20 * max(sockets, 1) + max(42 + drawn, 14 + least)


def part_height(prompt: dict, oi: dict, path: str, inside: set[str], editors: frozenset, ran: bool = False) -> int:
    ins, outs = _boundary(prompt, inside)
    fields: dict[tuple[str, int], list[tuple[int, int]]] = {}
    for k in inside:
        info = oi.get(prompt[k]["class_type"])
        for name, v in prompt[k]["inputs"].items() if info else ():
            if isinstance(v, list) and str(v[0]) not in inside and (spec := _input_spec(info, name, prompt[k]["inputs"])) and _is_widget(spec):
                fields.setdefault((str(v[0]), v[1]), []).append(_host_field(prompt[k]["class_type"], name, spec, editors))
    return host_height(max(len(ins) - len(fields), len(outs)), [max(f) for f in fields.values()]) + picture_height(prompt, oi, path, ran)


def part_heights(prompt: dict, oi: dict, editors: frozenset = frozenset()) -> dict[str, int]:
    inside: dict[str, set[str]] = {}
    for k, n in prompt.items():
        for path in levels(part_of(n)):
            inside.setdefault(path, set()).add(k)
    return {path: part_height(prompt, oi, path, nodes, editors) for path, nodes in inside.items()}


def _resolve_types(prompt: dict, oi: dict) -> dict[tuple[str, int], str]:
    memo: dict[tuple[str, int], str] = {}

    def out_type(nid: str, slot: int) -> str:
        if (nid, slot) in memo:
            return memo[(nid, slot)]
        node = prompt[nid]
        info = oi[node["class_type"]]
        t = info["output"][slot]
        memo[(nid, slot)] = "*"
        if t == "COMFY_MATCHTYPE_V3":
            tid = (info.get("output_matchtypes") or [None] * (slot + 1))[slot]
            t = "*"
            for section in ("required", "optional"):
                for name, spec in info["input"].get(section, {}).items():
                    tpl = _opts(spec).get("template", {})
                    if spec[0] == "COMFY_MATCHTYPE_V3" and tpl.get("template_id") == tid:
                        v = node["inputs"].get(name)
                        if isinstance(v, list):
                            t = out_type(str(v[0]), v[1])
        memo[(nid, slot)] = t
        return t

    for nid, node in prompt.items():
        for slot in range(len(oi[node["class_type"]]["output"])):
            out_type(nid, slot)
    return memo


def _out_name(oi: dict, prompt: dict, ref: tuple[str, int]) -> str:
    info = oi[prompt[ref[0]]["class_type"]]
    return str((info.get("output_name") or info["output"])[ref[1]]).lower()


def canvas_numbers(prompt: dict, known: dict | None = None) -> dict[str, int]:
    num, taken = dict(known or {}), set((known or {}).values())
    for k in prompt:
        if k not in num and k.isdecimal() and k == str(int(k)) != "0" and int(k) not in taken:
            num[k] = int(k)
            taken.add(num[k])
    hosts = [":" + path for n in prompt.values() for path in levels(part_of(n))]
    last = max(num.values(), default=0)
    for k in (*(k for k, n in prompt.items() if not part_of(n)), *hosts, *prompt):
        if k not in num:
            num[k] = last = last + 1
    return num


def _boundary(prompt: dict, inside: set[str]) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    ins, outs = {}, {}
    for k, n in prompt.items():
        for v in n["inputs"].values():
            if isinstance(v, list) and (str(v[0]) in inside) != (k in inside):
                (ins if k in inside else outs)[(str(v[0]), v[1])] = None
    return list(ins), list(outs)


def _sockets(prompt: dict, oi: dict, refs: list[tuple[str, int]]) -> list[str]:
    out: list[str] = []
    for nid, slot in refs:
        name = f"{_out_name(oi, prompt, (nid, slot))} {nid}" if slot or nid.isdecimal() else nid
        while name in out:
            name += "_"
        out.append(name)
    return out


class _Film:
    def __init__(self, prompt: dict, oi: dict, name: str, num: dict[str, int], editors: frozenset | None,
                 heights: dict[str, int] | None = None, drawn: dict[str, list[int]] | None = None):
        self.prompt, self.oi, self.name, self.num, self.editors, self.heights = prompt, oi, name, num, editors, heights
        self.drawn = drawn or {}
        self.types, self.definitions = _resolve_types(prompt, oi), []

    def level(self, path: str) -> tuple[dict, list, Callable]:
        at, kids = {}, {}
        for k, n in self.prompt.items():
            part = part_of(n)
            if path and part != path and not part.startswith(path + "/"):
                continue
            below = levels(part)[len(levels(path)):]
            at[k] = ":" + below[0] if below else k
            if below:
                kids.setdefault(at[k], set()).add(k)
        edges = {h: _boundary(self.prompt, nodes) for h, nodes in kids.items()}

        def seen(ref: tuple[str, int]) -> list | None:
            h = at.get(ref[0])
            return [h, edges[h][1].index(ref)] if h in edges else h and [*ref]
        nodes, entering, oi, types, sizes = {}, [], dict(self.oi), dict(self.types), {}
        for k, h in at.items():
            if h == k:
                links = {name: (str(v[0]), v[1]) for name, v in self.prompt[k]["inputs"].items() if isinstance(v, list)}
                nodes[k] = {**self.prompt[k], "inputs": self.prompt[k]["inputs"] | {name: seen(r) for name, r in links.items()}}
                entering += [(k, name, r) for name, r in links.items() if r[0] not in at]
        for h, (ins, outs) in edges.items():
            names = _sockets(self.prompt, self.oi, ins)
            oi[h] = {"input": {"required": {name: [types[r], {"forceInput": True}] for name, r in zip(names, ins)}},
                     "input_order": {"required": names}, "output": [types[r] for r in outs],
                     "output_name": _sockets(self.prompt, self.oi, outs), "display_name": h.rpartition("/")[2].lstrip(":")}
            nodes[h] = {"class_type": h, "inputs": dict(zip(names, map(seen, ins)))}
            entering += [(h, name, r) for name, r in zip(names, ins) if r[0] not in at]
            types |= {(h, j): types[r] for j, r in enumerate(outs)}
            sizes[h] = [[HOST_WIDTH, self.heights[h[1:]] if self.heights else part_height(self.prompt, self.oi, h[1:], kids[h], on, ran)]
                        for on, ran in ((self.editors or frozenset(), False), (EVERY_EDITOR if self.editors is None else self.editors, True))]
        graph = _graph(nodes, oi, types, self.num, sizes, self.editors, self.drawn)
        by_id = {n["id"]: n for n in graph["nodes"]}
        for h, (ins, outs) in edges.items():
            by_id[self.num[h]] |= {"type": self.define(h[1:], oi[h], ins, outs), "title": oi[h]["display_name"]}
        return graph, entering, seen

    def define(self, path: str, host: dict, ins: list, outs: list) -> str:
        sid = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([self.name, path])))
        place = len(self.definitions)
        graph, entering, seen = self.level(path)
        by_id = {n["id"]: n for n in graph["nodes"]}
        links = [dict(zip(LINK, lk)) for lk in graph["links"]]

        def socket(kind: str, i: int, name: str, ref: tuple, ends: list[tuple[int, int, int, int]]) -> dict:
            ids = []
            for end in ends:
                ids.append(len(links) + 1)
                links.append(dict(zip(LINK, (ids[-1], *end, self.types[ref]))))
            return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{sid}/{kind}/{i}")), "name": name, "type": self.types[ref], "linkIds": ids}
        inputs, outputs = [], []
        for i, (name, ref) in enumerate(zip(host["input_order"]["required"], ins)):
            ends = [(-10, i, self.num[k], next(j for j, s in enumerate(by_id[self.num[k]]["inputs"]) if s["name"] == slot))
                    for k, slot, r in entering if r == ref]
            inputs.append(socket("in", i, name, ref, ends))
            for lid, (_, _, nid, j) in zip(inputs[-1]["linkIds"], ends):
                by_id[nid]["inputs"][j]["link"] = lid
        for j, (name, ref) in enumerate(zip(host["output_name"], outs)):
            k, slot = seen(ref)
            outputs.append(socket("out", j, name, ref, [(self.num[k], slot, -20, j)]))
            out = by_id[self.num[k]]["outputs"][slot]
            out["links"] = [*(out["links"] or []), *outputs[-1]["linkIds"]]
        left, top = (min(n["pos"][i] for n in graph["nodes"]) for i in (0, 1))
        right = max(n["pos"][0] + n["size"][0] for n in graph["nodes"])
        self.definitions.insert(place, {
            "id": sid, "version": 1, "state": {"lastGroupId": len(graph["groups"]), "lastNodeId": max(self.num.values()),
                                               "lastLinkId": len(links), "lastRerouteId": 0},
            "revision": 0, "config": {}, "name": host["display_name"],
            "inputNode": {"id": -10, "bounding": [left - 280, top, 120, 40 + 20 * len(inputs)]},
            "outputNode": {"id": -20, "bounding": [right + 160, top, 120, 40 + 20 * len(outputs)]},
            "inputs": inputs, "outputs": outputs, "widgets": [], "nodes": graph["nodes"], "groups": graph["groups"],
            "links": links, "extra": {}})
        return sid


def as_the_page_sends(prompt: dict, oi: dict) -> dict:
    def value(s: dict, inputs: dict):
        v = inputs.get(s["name"], _default(s["spec"]))
        return {"__type__": "CURVE", "__value__": v} if s["type"] == "CURVE" and isinstance(v, dict) and "__type__" not in v else v
    return {k: {**n, "inputs": n["inputs"] | {s["name"]: value(s, preset_values(n["class_type"], n["inputs"]) | n["inputs"]) for s in _slots(oi[n["class_type"]], n["inputs"])
                                              if s["widget"] and _saved(s["spec"])} | ({"video-preview": ""} if n["class_type"] == "LoadVideo" else {})}
            if n["class_type"] in oi else n for k, n in prompt.items()}


def convert(prompt: dict, oi: dict, film: str = "", numbers: dict[str, int] | None = None, editors: frozenset | None = None,
            heights: dict[str, int] | None = None, drawn: dict[str, list[int]] | None = None) -> dict:
    missing = sorted({n["class_type"] for n in prompt.values()} - set(oi))
    if missing:
        raise ValueError(f"unknown node classes: {', '.join(missing)}")
    made = _Film(prompt, oi, film, numbers or canvas_numbers(prompt), editors, heights, drawn)
    graph = made.level("")[0]
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(prompt, sort_keys=True))), "revision": 0,
            "last_node_id": max(made.num.values()), "last_link_id": len(graph["links"]), **graph, "version": 0.4,
            **({"definitions": {"subgraphs": made.definitions}} if made.definitions else {})}


def _graph(prompt: dict, oi: dict, types: dict, ids: dict[str, int], hosts: dict[str, list[list[int]]], editors: frozenset | None,
           drawn: dict[str, list[int]]) -> dict:
    slots = {k: _slots(oi[n["class_type"]], n["inputs"]) for k, n in prompt.items()}
    adv = {k: _shows_advanced(slots[k], n["inputs"]) for k, n in prompt.items()}
    sizes = {k: hosts[k][0] if k in hosts else _node_size(n["class_type"], slots[k], adv[k], n["inputs"], editors or frozenset())
             for k, n in prompt.items()}
    room = {k: hosts[k][1] if k in hosts else _room(n["class_type"], slots[k], adv[k], n["inputs"]) if editors is None else sizes[k]
            for k, n in prompt.items()}
    sizes |= {k: drawn[str(ids[k])] for k in prompt if str(ids[k]) in drawn}
    room = {k: [max(a) for a in zip(room[k], sizes[k])] for k in prompt}
    pos, groups = layout(prompt, room, oi, types, ids)
    links, out_links = [], {}
    in_link: dict[tuple[str, str], int] = {}
    for k in sorted(prompt, key=ids.get):
        for s in slots[k]:
            v = prompt[k]["inputs"].get(s["name"])
            if isinstance(v, list):
                src, slot = str(v[0]), v[1]
                lid = len(links) + 1
                to_slot = slots[k].index(s)
                links.append([lid, ids[src], slot, ids[k], to_slot, types[(src, slot)]])
                out_links.setdefault((src, slot), []).append(lid)
                in_link[(k, s["name"])] = lid
    order = _topo(prompt, ids)
    nodes = []
    for k in sorted(prompt, key=ids.get):
        node, info = prompt[k], oi[prompt[k]["class_type"]]
        inputs = []
        for s in slots[k]:
            t = _opts(s["spec"])["template"]["allowed_types"] if s["type"] == "COMFY_MATCHTYPE_V3" else s["type"]
            e = {"name": s["name"], "type": t, "link": in_link.get((k, s["name"]))}
            if s["widget"]:
                e["widget"] = {"name": s["name"]}
            if s["optional"]:
                e["shape"] = 7
            inputs.append(e)
        outputs = [{"name": name, "type": types[(k, i)], "links": out_links.get((k, i)), "slot_index": i}
                   for i, name in enumerate(info.get("output_name") or info["output"])]
        n = {"id": ids[k], "type": node["class_type"], "pos": pos[k], "size": sizes[k], "flags": {},
             "order": order[k], "mode": 0, "inputs": inputs, "outputs": outputs,
             "properties": {} if k in hosts else {"Node name for S&R": node["class_type"], "c2v_id": k}}
        values = _widget_values(slots[k], preset_values(node["class_type"], node["inputs"]) | node["inputs"])
        if values or node["class_type"] in FRONT_END_WIDGETS:
            n["widgets_values"] = values
        if adv[k]:
            n["showAdvanced"] = True
        if node.get("_meta", {}).get("title"):
            n["title"] = node["_meta"]["title"]
        nodes.append(n)
    xs = [p[0] for p in pos.values()] + [g["bounding"][0] for g in groups]
    ys = [p[1] - NODE_TITLE for p in pos.values()] + [g["bounding"][1] for g in groups]
    w = max(p[0] + room[k][0] for k, p in pos.items()) - min(xs)
    h = max(p[1] + room[k][1] for k, p in pos.items()) - min(ys)
    scale = round(max(0.2, min(1.0, 1550 / (w + 100), 900 / (h + 100))), 3)
    return {"nodes": nodes, "links": links, "groups": groups, "config": {},
            "extra": {"ds": {"scale": scale, "offset": [110 / scale - min(xs), 110 / scale - min(ys)]}}}


def _topo(prompt: dict, ids: dict[str, int]) -> dict[str, int]:
    order: dict[str, int] = {}
    done: list[str] = []

    def visit(n: str) -> None:
        if n in order:
            return
        order[n] = -1
        for v in prompt[n]["inputs"].values():
            if isinstance(v, list) and str(v[0]) in prompt:
                visit(str(v[0]))
        order[n] = len(done)
        done.append(n)

    for n in sorted(prompt, key=ids.get):
        visit(n)
    return order


def same(a, b) -> bool:
    if isinstance(a, dict) and a.get("__type__") == "CURVE":
        a = a["__value__"]
    if isinstance(b, dict) and b.get("__type__") == "CURVE":
        b = b["__value__"]
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def _input_spec(info: dict, name: str, values: dict) -> list | None:
    specs = {**info["input"].get("required", {}), **info["input"].get("optional", {})}
    if name in specs:
        return specs[name]
    head, _, sub = name.partition(".")
    spec = specs.get(head)
    if spec and spec[0] == "COMFY_DYNAMICCOMBO_V3":
        key = values.get(head, _default(spec))
        for opt in _opts(spec)["options"]:
            if opt["key"] == key:
                for s in ("required", "optional"):
                    if sub in opt["inputs"].get(s, {}):
                        return opt["inputs"][s][sub]
    return None


def dumps(wf: dict) -> str:
    return json.dumps(wf, indent=1, ensure_ascii=False) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--object-info", required=True, help="ComfyUI URL or a saved /object_info JSON")
    ap.add_argument("--prefix", default="", help="prepended to each output file name")
    a = ap.parse_args()
    oi = load_object_info(a.object_info)
    a.out.mkdir(parents=True, exist_ok=True)
    for p in a.inputs:
        dest = a.out / f"{a.prefix}{p.name}"
        dest.write_text(dumps(convert(json.loads(p.read_text(encoding="utf-8")), oi, p.stem)), encoding="utf-8")
        print(dest)


if __name__ == "__main__":
    main()
