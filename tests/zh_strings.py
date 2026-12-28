from __future__ import annotations

import hashlib
import json
from pathlib import Path

from code2video import catalogue

SOURCES = Path(__file__).with_name("zh_sources.json")


def node_texts() -> dict[str, dict]:
    catalogue._comfy_on_path()
    from code2video.nodes import all_nodes
    out = {}
    for n in all_nodes():
        info = n.GET_NODE_INFO_V1()
        inputs = {k: ((v[1] if len(v) > 1 else {}) or {}).get("tooltip") or "" for part in ("required", "optional")
                  for k, v in (info["input"].get(part) or {}).items()}
        options = {str(o) for part in ("required", "optional") for v in (info["input"].get(part) or {}).values()
                   for o in (v[0] if isinstance(v[0], list) else ((v[1] if len(v) > 1 else {}) or {}).get("options") or []) if not isinstance(o, dict)}
        labels = {k: ((v[1] if len(v) > 1 else {}) or {}).get("display_name") or k for part in ("required", "optional")
                  for k, v in (info["input"].get(part) or {}).items()}
        tips = info.get("output_tooltips") or [None] * len(info["output_name"])
        out[info["name"]] = {"display": info["display_name"], "description": info["description"], "category": info["category"], "inputs": inputs,
                             "outputs": [(name, tip or "") for name, tip in zip(info["output_name"], tips)], "returns": list(info["output"]), "options": options, "labels": labels}
    return out


def sources() -> dict[str, str]:
    mark = lambda text: hashlib.sha1(text.encode()).hexdigest()[:10]
    out = {}
    for cls, d in node_texts().items():
        out[f"{cls}.display_name"], out[f"{cls}.description"] = mark(d["display"]), mark(d["description"])
        for kind, items in (("inputs", d["inputs"].items()), ("outputs", enumerate(d["outputs"]))):
            for key, v in items:
                name, tip = (d["labels"][key], v) if kind == "inputs" else v
                at = f"{cls}.{kind}.{str(key).replace('.', '_')}"
                out[f"{at}.name"] = mark(name)
                if tip:
                    out[f"{at}.tooltip"] = mark(tip)
    return out


if __name__ == "__main__":
    SOURCES.write_text(json.dumps(sources(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
