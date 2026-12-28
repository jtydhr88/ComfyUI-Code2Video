from __future__ import annotations

import json

from code2video.catalogue import node_entries
from code2video.schema.constants import TYPE_COMPOSITION as KIND


def passes_on() -> dict[str, dict]:
    out = {"json": {"json1": {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": ["FROM", 0]}},
                    "json": {"class_type": "C2V_JSONToComposition", "inputs": {"json": ["json1", 0]}}}}
    for n in node_entries():
        links = [i["name"] for i in n["inputs"] if KIND in i["type"].split(",")]
        if links and KIND in [o["type"] for o in n["outputs"]]:
            out[n["id"]] = {n["id"]: {"class_type": n["id"], "inputs": {**n["snippet"]["inputs"], links[0]: ["FROM", 0]}}}
    return out


PASSES_ON = passes_on()


def passed(kind: str, source: str) -> dict:
    return json.loads(json.dumps(PASSES_ON[kind]).replace("FROM", source))
