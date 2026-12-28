from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..agent.build import CORE, _close, definitions
from ..catalogue import preset_tables
from ..schema.presets import presets
from . import films
from .search import ranked

PACK = Path(__file__).resolve().parents[2]
EXAMPLES = PACK / "examples" / "api"
SHOWS = PACK / "code2video" / "data" / "examples.json"
ONE = "example:"
EVERY = {"C2V_Composition", "C2V_CompositionParams", "C2V_RenderComposition"}
PER_NODE = 3
FOUND = 10
TABLES = ("enter_exit", "transitions", "effects", "effect_stacks", "particles", "easings", "shapes", "blend_modes",
          "fonts", "font_options")


def _table(name: str, tables: dict):
    if name == "transitions":
        return {k: v["doc"] for k, v in presets()[name].items()}
    t = tables[name]
    return {k: f"{v['group']}: {v['doc']}" for k, v in t.items()} if name == "effects" else t


@lru_cache(maxsize=1)
def examples() -> dict[str, dict]:
    out = {}
    for file, e in json.loads(SHOWS.read_text(encoding="utf-8")).items():
        if not e["shows"]:
            continue
        wf = json.loads((EXAMPLES / f"{file}.json").read_text(encoding="utf-8"))
        out[e["name"]] = {"shows": e["shows"], "workflow": wf, "nodes": sorted({n["class_type"] for n in wf.values()})}
    return out


def _short(e: dict) -> list[str]:
    return [n.removeprefix("C2V_") for n in e["nodes"] if n not in {*EVERY, "C2V_FormValue"} and n.startswith("C2V_")]


def _using(nid: str) -> dict[str, str]:
    using = sorted(((k, e) for k, e in examples().items() if nid in e["nodes"]), key=lambda x: len(x[1]["nodes"]))
    picked: list[tuple[str, dict]] = using[:1]
    while len(picked) < min(PER_NODE, len(using)):
        seen = {n for _, e in picked for n in e["nodes"]}
        picked.append(max((x for x in using if x not in picked), key=lambda x: len({*x[1]["nodes"]} - seen) / len(x[1]["nodes"])))
    return {k: e["shows"] for k, e in picked}


def _entry(n: dict) -> dict:
    using = {} if n["id"] in EVERY else _using(n["id"])
    return {**{k: n[k] for k in ("id", "description", "inputs", "animate", "outputs", "snippet") if k in n}, **({"examples": using} if using else {})}


def _named(name: str, tables: dict) -> list[dict]:
    out = [{"effect": name, **tables["effects"][name]}] if name in tables["effects"] else []
    if name in presets()["transitions"]:
        t = presets()["transitions"][name]
        out.append({"transition": name, "doc": t["doc"], "params": t.get("params") or {},
                    "set_in": "C2V_Sequence: transition and transition_params, or per seam transitions [{preset, duration, easing, params}]"})
    return out


def _words(n: dict) -> str:
    return json.dumps([(i["name"], i.get("doc"), i.get("options")) for i in n["inputs"]], ensure_ascii=False)


def _example(name: str, offset: int) -> dict:
    known = {k.lower(): k for k in examples()}
    if name.lower() not in known:
        raise ValueError(f"no example {name!r}{_close(name, list(known.values()))}; c2v_nodes names [\"examples\"] lists them")
    name = known[name.lower()]
    e = examples()[name]
    shown, more = films.page(list(e["workflow"].items()), offset)
    return {"example": name, "shows": e["shows"], "workflow": dict(shown), **({"next_offset": more} if more else {})}


def nodes(names: list[str] | None = None, search: str | None = None, offset: int = 0) -> dict:
    one = [n for n in names or [] if n.startswith(ONE)]
    if one:
        if len(one) > 1:
            raise ValueError(f"one example per call: names [{json.dumps(one[0], ensure_ascii=False)}], then the next")
        rest = [n for n in names if n != one[0]]
        return {**(nodes(rest) if rest else {}), **_example(one[0][len(ONE):].strip(), offset)}
    cat, tables = definitions(), preset_tables()
    if names:
        found, unknown = [], {}
        for name in dict.fromkeys(names):
            nid = next((x for x in (name, f"C2V_{name}") if x in cat), None)
            if nid:
                found.append((nid, _entry(cat[nid])))
            elif name == "presets":
                found.append((name, {t: len(tables[t]) for t in TABLES}))
            elif name == "examples":
                found.append((name, {k: {"shows": e["shows"], "nodes": _short(e)} for k, e in examples().items()}))
            elif name in TABLES:
                found.append((name, _table(name, tables)))
            elif named := _named(name, tables):
                found.append((name, named[0] if len(named) == 1 else named))
            else:
                unknown[name] = "no such node, preset table, effect or transition" + _close(
                    name, [*cat, *(k[4:] for k in cat), *TABLES, *tables["effects"], *tables["transitions"], "examples"])
        shown, more = films.page(found)
        return {"nodes": dict(shown), **({"unknown": unknown} if unknown else {}),
                **({"call_again_with_names": [k for k, _ in found[more:]]} if more else {})}
    lines = {"nodes": {k: n["purpose"] for k, n in cat.items() if k not in CORE}}
    if search and search.strip():
        fx, seams, shown = tables["effects"], presets()["transitions"], examples()
        lines |= {"effects": {k: v["doc"] for k, v in fx.items()}, "transitions": {k: v["doc"] for k, v in seams.items()},
                  "examples": {k: e["shows"] for k, e in shown.items()}}
        words = {"nodes": {k: (cat[k].get("description", ""), _words(cat[k])) for k in lines["nodes"]},
                 "effects": {k: (f"{v['group']} {v['doc']}", "") for k, v in fx.items()}, "transitions": {k: (v["doc"], "") for k, v in seams.items()},
                 "examples": {k: (f"{e['shows']} {' '.join(_short(e))}", "") for k, e in shown.items()}}
        lines = {kind: {k: lines[kind][k] for k in found} for kind, found in ranked(search, words, FOUND).items()}
    return {"nodes": lines.pop("nodes"), **{kind: found for kind, found in lines.items() if found},
            "exact_inputs": "c2v_nodes names [\"TextLayer\", ...]",
            "example_films": "c2v_nodes names [\"examples\"]: every one with the mechanism it shows; names [\"example:<name>\"]: the film itself",
            "preset_tables": f"c2v_nodes names [\"effects\"]: {', '.join(TABLES)}; the params of an effect or transition: names [\"glow\", \"clockWipe\"]"}
