from __future__ import annotations

import copy
import difflib
import json
import re
from dataclasses import dataclass
from typing import Any, Callable

from ..agent.client import film_sections, part_of, section_of
from ..findings import Finding
from ..schema.validate import names_used, value_problem
from ..schema.values import looks_like_anim, param_names_used

RENDER, PRECOMP, TO_JSON = "C2V_RenderComposition", "C2V_Precomp", "C2V_CompositionToJSON"
GIVEN = {RENDER: "param_values", PRECOMP: "values"}
LIMITS = ("options", "min", "max", "step")
REF = re.compile(r'"\$param"\s*:\s*"([^"]+)"')


@dataclass
class Field:
    name: str
    node: str
    input: str
    decl: dict
    value: Any

    def to_json(self) -> dict:
        return {"name": self.name, "type": self.decl.get("type"), "label": self.decl.get("label") or self.name,
                **({"labels": self.decl["labels"]} if self.decl.get("labels") else {}),
                **{k: self.decl[k] for k in LIMITS if k in self.decl and (k != "options" or self.decl[k] and isinstance(self.decl[k], list))},
                "value": self.value, "node": self.node, "input": self.input}


def path_of(field: dict) -> list[str]:
    name = field["name"]
    return {"params": [name, "default"], "json": ["params", name, "default"]}.get(field["input"], [name])


def in_section(wf: dict, nodes: list[str]) -> Callable[[str], dict]:
    names = {render: name for render, _, name in film_sections(wf)}
    at = {path: names.get(section_of(wf, [*names], path)) or path.split("/")[0] for path in {part_of(wf[k]) for k in nodes}}
    apart = bool(names) or len(set(at.values())) > 1
    return lambda node: {"part": at[part_of(wf[node])]} if apart and at[part_of(wf[node])] else {}


def alike(fields: list[dict]) -> list[Finding]:
    named: dict = {}
    for f in fields:
        named.setdefault((f.get("part", ""), f["label"].strip().lower()), []).append(f)
    out = []
    for (part, _), same in named.items():
        if len(same) == 1:
            continue
        nodes = list(dict.fromkeys(f["node"] for f in same))
        out.append(Finding("warning", None, "form", f"{len(same)} fields named {same[0]['label']!r}" + (f" in the section {part!r}" if part else "") +
                           f" ({', '.join(f['node'] + '.' + f['name'] for f in same)}): nobody can tell them apart",
                           "give each its own label" + (f", or a heading: put the nodes {', '.join(nodes)} into parts of different names, c2v_film "
                                                        'op edit with parts {"<node id>": "<name>"}' if len(nodes) > 1 else "")))
    return out


class BadInput(ValueError):
    def __init__(self, node: str, class_type: str, input: str, why: str):
        super().__init__(f"node {node} ({class_type}) {input}{why}")
        self.node, self.input, self.where, self.problem = node, input, f"node {node} ({class_type})", input + why


def _is_link(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)


class Film:
    def __init__(self, wf: dict, read: Callable[[list], Any], comp: str | None = None, user: str | None = None):
        self.wf, self.read = copy.deepcopy(wf), read
        self.uses = [(k, c) for k, n in self.wf.items() if n.get("class_type") == RENDER and (c := self._made_from(k))]
        if user is not None:
            self.uses.insert(0, (user, comp))
        elif comp is not None and all(c != comp for _, c in self.uses):
            self.uses.append((self._render_of(comp), comp))
        self.loose: dict = {}
        self.before: dict = {}

    def _made_from(self, nid: str) -> str | None:
        ins = self.wf[nid].get("inputs") or {}
        link, text = ins.get("composition"), ins.get("json")
        if _is_link(text) and text[0] in self.wf and self.wf[text[0]]["class_type"] == TO_JSON:
            link = (self.wf[text[0]].get("inputs") or {}).get("composition")
        return link[0] if _is_link(link) and link[0] in self.wf else None

    def _render_of(self, comp: str) -> str | None:
        found = []
        for user, at in self.uses:
            chain = []
            while at and at not in chain:
                chain.append(at)
                at = self._made_from(at)
            if comp in chain:
                found.append((chain.index(comp), user))
        return min(found, key=lambda x: x[0])[1] if found else None

    def _use(self, node: str) -> tuple:
        return next((use for use in self.uses if use[0] == node), None) or next(use for use in self.uses if use[1] == node)

    def lay(self, values: dict | None) -> "Film":
        for key, v in (values or {}).items():
            hits = [f for use in self.uses if (f := self._find(use, key))]
            for f in hits:
                self._write(f, v)
            if not hits:
                self.loose[key] = v
                for user in {u for u, _ in self.uses if u}:
                    self._put(user, "param_values", {**self._json(user, "param_values"), key: v})
        return self

    def change(self, values: dict, before: dict | None = None) -> "Film":
        stray, bad, self.before = self.stray(), [], dict(before or {})
        for key, v in values.items():
            hits = [f for use in self.uses if (f := self._find(use, key))]
            given = {(f.node, f.name) for f in hits if f.input in GIVEN.values()} | {
                (node, name) for node, name, _ in stray if key in (name, f"{node}.{name}")}
            if v is None and given:
                for node, name in given:
                    self.take_away(node, name)
            elif not hits and key not in self._names(*(c for _, c in self.uses)):
                bad.append(self._no_field(key))
            elif v is None:
                back = [(f, own[0]) for f in hits if (own := self._own(f))]
                for f, own in back:
                    self._write(f, own)
                    self.before.pop(f"{f.node}.{f.name}", None)
                if not back:
                    bad.append(f"values {key!r}: null takes back what values set, and they set nothing here")
            elif param_names_used(v) or looks_like_anim(v):
                bad.append(f"values {key!r}: a field holds a plain value, not a reference or an animation")
            elif why := next((w for f in hits if (w := value_problem(v, f.name, f.decl))), ""):
                bad.append(f"values {key!r}: {why}")
            else:
                for f in hits:
                    if f.input not in GIVEN.values():
                        self.before[f"{f.node}.{f.name}"] = [*(self._own(f) or [f.value]), v]
                self.lay({key: v})
        if bad:
            raise ValueError("\n".join(bad))
        return self

    def _own(self, f: Field) -> list:
        kept = self.before.get(f"{f.node}.{f.name}")
        return kept[:1] if kept and kept[1] == f.value else []

    def take_away(self, node: str, name: str) -> None:
        at = GIVEN[self.wf[node]["class_type"]]
        self._put(node, at, {k: v for k, v in self._json(node, at).items() if k != name})

    def _no_field(self, key: str) -> str:
        fields = [(f["node"], f["name"]) for f in self.fields([c for _, c in self.uses])]
        full = [f"{node}.{name}" for node, name in fields]
        close = difflib.get_close_matches(key, dict.fromkeys([*(name for _, name in fields), *full]), n=4, cutoff=0.5)
        return f"values {key!r}: the film has no such field" + (f" (did you mean {', '.join(close)}?)" if close else "") + (
            f"; its fields: {', '.join(full)} (the name alone works too)" if full else
            "; it declares none (C2V_CompositionParams declares them)")

    def stray(self) -> list[tuple[str, str, str]]:
        out: list = []
        for node, n in self.wf.items():
            at, comp = GIVEN.get(n["class_type"]), self._made_from(node)
            if not at or not comp:
                continue
            given = self._json(node, at)
            decl = self._declared(comp)[2] if given else {}
            for name, v in given.items():
                if isinstance(decl.get(name), dict):
                    why = value_problem(v, name, decl[name])
                else:
                    why = "" if at == "param_values" and name in self._names(comp) else "the composition declares no such param"
                if why:
                    out.append((node, name, why))
        return out

    def _names(self, *comps: str) -> set:
        out: set = set()
        seen, at = set(), list(comps)
        while at:
            nid = at.pop()
            if nid in seen or nid not in self.wf:
                continue
            seen.add(nid)
            ct = self.wf[nid]["class_type"]
            if ct == "C2V_JSONToComposition" and self._made_from(nid) is None:
                c = self._json(nid, "json")
                out |= names_used(c.get("canvas") or {}, c.get("layers") or [], c.get("audio") or [])
                continue
            for k, v in (self.wf[nid].get("inputs") or {}).items():
                if _is_link(v) and (ct, k) != (PRECOMP, "composition"):
                    at.append(v[0])
                elif isinstance(v, str):
                    out |= param_names_used(v) | set(REF.findall(v))
        return out

    def values(self, node: str) -> dict:
        user = self._use(node)[0]
        return self._json(user, "param_values") if user else dict(self.loose)

    def fields(self, nodes: list[str]) -> list[dict]:
        out: dict = {}
        for node in nodes:
            for f in self._fields(self._use(node)):
                out.setdefault((f.node, f.name), f)
        part = in_section(self.wf, [f.node for f in out.values()])
        return [f.to_json() | part(f.node) for f in out.values()]

    def _find(self, use: tuple, key: str) -> Field | None:
        own = self._fields(use)
        return next((f for f in own if f"{f.node}.{f.name}" == key), None) or next((f for f in own if f.name == key), None)

    def _json(self, node: str, name: str) -> dict:
        v = (self.wf[node].get("inputs") or {}).get(name)
        if _is_link(v):
            v = self.read(v)
        if not isinstance(v, str) or not v.strip():
            return {}
        try:
            d = json.loads(v)
        except ValueError as e:
            raise BadInput(node, self.wf[node]["class_type"], name, f": not valid JSON ({e})") from None
        if not isinstance(d, dict):
            raise BadInput(node, self.wf[node]["class_type"], name, " must be a JSON object {name: value}")
        return d

    def _put(self, node: str, name: str, d: dict) -> None:
        if d or name != "param_values":
            self.wf[node]["inputs"][name] = json.dumps(d, ensure_ascii=False)
        else:
            self.wf[node]["inputs"].pop(name, None)

    def _write(self, f: Field, v) -> None:
        d = self._json(f.node, f.input)
        if f.input in ("params", "json"):
            decl = d if f.input == "params" else d["params"]
            decl[f.name] = {**decl[f.name], "default": v}
        else:
            d[f.name] = v
        self._put(f.node, f.input, d)

    def _declared(self, comp: str) -> tuple[str, str, dict]:
        n = self.wf[comp]
        ins = n.get("inputs") or {}
        made_from = self._made_from(comp)
        if n["class_type"] == "C2V_JSONToComposition" and made_from is None:
            return comp, "json", self._json(comp, "json").get("params") or {}
        if _is_link(ins.get("params")) and ins["params"][0] in self.wf:
            return ins["params"][0], "params", self._json(ins["params"][0], "params")
        if made_from:
            return self._declared(made_from)
        return comp, "", {}

    def _fields(self, use: tuple) -> list[Field]:
        out: dict[tuple, Field] = {}
        seen: set[str] = set()

        def visit(user: str | None, given_in: str, comp: str) -> None:
            given = self._json(user, given_in) if user else {}
            at, where, decl = self._declared(comp)
            for name, d in decl.items():
                if not isinstance(d, dict):
                    continue
                f = Field(name, user, given_in, d, given[name]) if name in given else \
                    Field(name, at, where, d, d.get("default"))
                if not param_names_used(f.value) and not looks_like_anim(f.value):
                    out.setdefault((f.node, name), f)
            reach(comp)

        def reach(nid: str) -> None:
            for v in (self.wf[nid].get("inputs") or {}).values():
                if not _is_link(v) or v[0] in seen or v[0] not in self.wf:
                    continue
                seen.add(v[0])
                inner = (self.wf[v[0]].get("inputs") or {}).get("composition")
                if self.wf[v[0]]["class_type"] == PRECOMP and _is_link(inner) and inner[0] in self.wf:
                    visit(v[0], "values", inner[0])
                else:
                    reach(v[0])
        visit(use[0], "param_values", use[1])
        return list(out.values())
