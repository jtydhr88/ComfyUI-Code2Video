from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "agent"
JSON_PATH = OUT_DIR / "catalogue.json"
MD_PATH = OUT_DIR / "catalogue.md"
WIDGETS = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
PANELS = {"C2V_COMPOSITION_EDITOR"}


def _comfy_on_path() -> None:
    try:
        import comfy_api  # noqa: F401
    except ImportError:
        for p in ROOT.parents:
            if (p / "main.py").exists() and (p / "comfy_api").is_dir():
                sys.path.insert(0, str(p))
                return


def _first_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return m.group(1) if m else text


def _input(name: str, spec: list, required: bool) -> dict:
    t, opts = spec[0], (spec[1] if len(spec) > 1 else {}) or {}
    if isinstance(t, list):
        opts = {**opts, "options": t}
        t = "COMBO"
    d: dict[str, Any] = {"name": name, "type": t, "required": required}
    if t == "COMFY_AUTOGROW_V3":
        tmpl = opts["template"]
        inner = next(iter((tmpl["input"].get("required") or tmpl["input"].get("optional") or {}).values()))
        d.update(type="autogrow", item_type=inner[0], prefix=tmpl["prefix"], min=tmpl.get("min", 0),
                 max=tmpl.get("max"), key=f"{name}.{tmpl['prefix']}<n>")
    else:
        for k in ("default", "min", "max", "options"):
            if k in opts:
                d[k] = opts[k]
        if t not in WIDGETS:
            d["link"] = True
    if opts.get("advanced"):
        d["advanced"] = True
    if opts.get("tooltip"):
        d["doc"] = " ".join(opts["tooltip"].split())
    return d


def _snippet(nid: str, inputs: list[dict]) -> dict:
    ins: dict[str, Any] = {}
    for i in inputs:
        if not i["required"]:
            continue
        if i["type"] == "autogrow":
            ins[f"{i['name']}.{i['prefix']}0"] = [f"<{i['item_type']} node>", 0]
        elif i.get("link"):
            ins[i["name"]] = [f"<{i['type']} node>", 0]
        else:
            ins[i["name"]] = i.get("default", "" if i["type"] == "STRING" else 0)
    return {"class_type": nid, "inputs": ins}


def node_entries() -> list[dict]:
    _comfy_on_path()
    from .input_paths import animatable_inputs
    from .nodes import all_nodes
    out = []
    for n in all_nodes():
        info = n.GET_NODE_INFO_V1()
        nid = info["name"]
        inputs = [_input(k, v, True) for k, v in (info["input"].get("required") or {}).items()]
        inputs += [_input(k, v, False) for k, v in (info["input"].get("optional") or {}).items()
                   if (v[1] if len(v) > 1 else {}).get("widgetType") not in PANELS]
        outputs = [{"name": nm, "type": t} for nm, t in zip(info["output_name"], info["output"])]
        out.append({"id": nid, "display": info["display_name"], "category": info["category"],
                    "purpose": _first_sentence(info.get("description", "")),
                    "description": " ".join((info.get("description") or "").split()),
                    "output_node": bool(info.get("output_node")),
                    "inputs": inputs, "outputs": outputs, "snippet": _snippet(nid, inputs),
                    **({"animate": [f"params.{x}" for x in moved]} if (moved := animatable_inputs(nid, [
                        i["name"] for i in inputs if i["type"] in WIDGETS])) else {})})
    return sorted(out, key=lambda e: (e["category"], e["id"]))


def preset_tables() -> dict:
    from .schema import registry
    from .schema.constants import BLEND_MODES, EASINGS, SHAPES
    from .schema.presets import presets
    from .fonts import bundled, font_options, input_fonts
    rt = ROOT / "web" / "runtime"
    p = presets()
    fx = json.loads((rt / "effects.json").read_text(encoding="utf-8"))["effects"]
    reg = registry()
    effects = {k: {"doc": v.get("doc", ""), "group": v.get("group", ""),
                   "params": {pn: {kk: pv[kk] for kk in ("type", "default", "min", "max", "options", "doc") if kk in pv}
                              for pn, pv in (v.get("params") or {}).items()}} for k, v in fx.items()}
    kinds = {}
    for fam in ("layer", "chain", "anim", "object3d", "audio"):
        kinds[fam] = {k.name: _first_sentence(k.doc) for k in reg.kinds(fam)}
    return {
        "enter_exit": {k: v.get("doc", "") if isinstance(v, dict) else "" for k, v in p["enter_exit"].items()},
        "enter_exit_defaults": p.get("defaults", {}),
        "transitions": list(p["transitions"]),
        "effects": effects,
        "effect_stacks": {k: (v.get("doc", "") if isinstance(v, dict) else "") for k, v in p["effect_stacks"].items()},
        "particles": {k: (v.get("doc", "") if isinstance(v, dict) else "") for k, v in p["particles"].items()},
        "easings": list(EASINGS),
        "shapes": [s for s in SHAPES if s != "math"],
        "blend_modes": list(BLEND_MODES),
        "fonts": [{"family": f["family"], "fallback": f.get("fallback", "")} for f in bundled()],
        "font_options": font_options() + input_fonts(),
        "kinds": kinds,
    }


def catalogue() -> dict:
    nodes = node_entries()
    transcribe = next(n for n in nodes if n["id"] == "C2V_Transcribe")
    model = next(i for i in transcribe["inputs"] if i["name"] == "model")
    del model["options"]
    model["default"] = transcribe["snippet"]["inputs"]["model"] = "base"
    presets = preset_tables()
    lists = [i for n in nodes for i in n["inputs"] if i.get("options")]
    for of, k in [(presets, "font_options"), *((i, "options") for i in lists)]:
        of[k] = [o for o in of[k] if not str(o).startswith("input:")]
    combos: dict[str, dict[str, list]] = {}
    for n in nodes:
        for i in n["inputs"]:
            if i["type"] == "COMBO" and i.get("options"):
                combos.setdefault(n["id"], {})[i["name"]] = i["options"]
    return {"generated": "python -m code2video.catalogue", "nodes": nodes, "presets": presets,
            "combos": combos}


def _fmt_default(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 40 else s[:37] + "..."


def _md_input(i: dict) -> str:
    if i["type"] == "autogrow":
        return f"`{i['key']}`: {i['item_type']} ×{i['min']}-{i['max']}"
    s = f"`{i['name']}`"
    if i.get("link"):
        s += f": {i['type']}"
    elif i["type"] == "COMBO":
        opts = i.get("options") or []
        s += ": " + ("|".join(map(str, opts)) or "a checkpoint on disk" if len(opts) <= 8 else f"one of {len(opts)} (see combos)")
        if "default" in i:
            s += f" ={i['default']}"
    else:
        s += f": {i['type'].lower()}"
        if "default" in i:
            s += f" ={_fmt_default(i['default'])}"
        if "min" in i and "max" in i and abs(i["max"]) < 1e5:
            s += f" [{i['min']:g}..{i['max']:g}]"
    if not i["required"]:
        s = s.replace("`:", "`?:", 1) if "`:" in s else s + "?"
    return s


def markdown(cat: dict) -> str:
    L = ["# Code2Video node catalogue", "",
         "Generated by `python -m code2video.catalogue` from the node definitions and the registry; do not edit. "
         "The full data (every tooltip, every option) is in `catalogue.json` next to this file.", "",
         "API prompt format: `{\"<id>\": {\"class_type\": \"<node>\", \"inputs\": {...}}}`. A link is "
         "`[\"<node id>\", <output index>]`. Autogrow inputs are flat keys: `\"layers.layer0\"`, `\"layers.layer1\"`, "
         "... in stacking order. `?` marks optional inputs; `=` the default. Lengths and sizes are fractions of the "
         "canvas unless the doc says otherwise.", ""]
    cat_name = None
    for n in cat["nodes"]:
        if n["category"] != cat_name:
            cat_name = n["category"]
            L += [f"## {cat_name}", ""]
        outs = ", ".join(f"{o['name']}: {o['type']}" for o in n["outputs"]) or "none (output node)"
        L.append(f"### {n['id']} ({n['display']})")
        L.append(n["purpose"])
        L.append("- in: " + "; ".join(_md_input(i) for i in n["inputs"] if not i.get("advanced")))
        adv = [i for i in n["inputs"] if i.get("advanced")]
        if adv:
            L.append("- advanced: " + "; ".join(_md_input(i) for i in adv))
        L.append(f"- out: {outs}")
        L.append("- `" + json.dumps(n["snippet"], ensure_ascii=False) + "`")
        L.append("")
    p = cat["presets"]
    L += ["## Preset tables", "",
          f"**Enter / Exit presets** (`C2V_Enter` / `C2V_Exit` `preset`; default duration "
          f"{p['enter_exit_defaults'].get('duration')} s, enter easing {p['enter_exit_defaults'].get('enter_easing')}, "
          f"exit easing {p['enter_exit_defaults'].get('exit_easing')}): " + ", ".join(p["enter_exit"]), "",
          "**Scene transitions** (`C2V_Sequence` transitions): " + ", ".join(p["transitions"]), "",
          "**Easings**: " + ", ".join(p["easings"]) + "; also `cubicBezier(x1,y1,x2,y2)` where the docs allow it.", "",
          "**Shapes**: " + ", ".join(p["shapes"]), "",
          "**Blend modes**: " + ", ".join(p["blend_modes"]), "",
          "**Fonts** (bundled, same on every machine): " + ", ".join(f["family"] for f in p["fonts"]) +
          ". System choices: " + ", ".join(o for o in p["font_options"] if o.startswith("system:")), "",
          "**Particle presets**: " + ", ".join(f"`{k}`" + (f" {v}" if v else "") for k, v in p["particles"].items()), "",
          "**Effect stacks** (`C2V_EffectStack`): " + ", ".join(f"`{k}`" + (f" {v}" if v else "")
                                                               for k, v in p["effect_stacks"].items()), "",
          "**Effects** (`C2V_Effect` `effect` + `params` JSON):", "",
          "| effect | group | params | what it does |", "|---|---|---|---|"]
    for k, v in p["effects"].items():
        prm = ", ".join(f"{pn}={_fmt_default(pv.get('default'))}" for pn, pv in v["params"].items())
        L.append(f"| `{k}` | {v['group']} | {prm} | {_first_sentence(v['doc'])} |")
    L += ["", "**Combo options of every node input**", ""]
    for nid, ins in cat["combos"].items():
        for name, opts in ins.items():
            if len(opts) > 8:
                L.append(f"- `{nid}.{name}`: " + ", ".join(map(str, opts)))
    L += ["", "**Kinds**", ""] + [f"- {fam}: " + ", ".join(ks) for fam, ks in p["kinds"].items()]
    return "\n".join(L) + "\n"


def render_files() -> tuple[str, str]:
    cat = catalogue()
    return json.dumps(cat, indent=1, ensure_ascii=False, default=str) + "\n", markdown(cat)


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n") if p.exists() else ""


def is_fresh() -> bool:
    j, m = render_files()
    return _read(JSON_PATH) == j and _read(MD_PATH) == m


def main() -> int:
    j, m = render_files()
    if "--check" in sys.argv:
        ok = _read(JSON_PATH) == j and _read(MD_PATH) == m
        print("catalogue is up to date" if ok else "catalogue is stale: run python -m code2video.catalogue")
        return 0 if ok else 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(j, encoding="utf-8", newline="\n")
    MD_PATH.write_text(m, encoding="utf-8", newline="\n")
    print(f"wrote {JSON_PATH} and {MD_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
