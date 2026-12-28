from __future__ import annotations

import json
from functools import lru_cache

from .presets import RUNTIME_DIR, presets
from .registry import Param

EFFECTS_PATH = RUNTIME_DIR / "effects.json"
CATALOGUE_TYPES = ("number", "int", "bool", "enum", "color", "vec2", "vec3", "vec4", "curve", "matrix", "image")
_REGISTRY_TYPE = {"curve": "json", "matrix": "json", "vec4": "json", "image": "media"}


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads(EFFECTS_PATH.read_text(encoding="utf-8"))


def effect_names() -> list[str]:
    return list(catalogue()["effects"])


def effect(name: str) -> dict | None:
    return catalogue()["effects"].get(name)


def to_param(name: str, d: dict) -> Param:
    unit = {"h": " Fraction of the canvas height."}.get(d.get("unit"), "")
    doc = d.get("doc") or unit.strip()
    return Param(name, _REGISTRY_TYPE.get(d["type"], d["type"]), d.get("default"), doc, d.get("min"), d.get("max"),
                 tuple(d["options"]) if d.get("options") else None, animatable=d["type"] not in ("enum", "image"))


def gl_transitions() -> dict:
    return {k: v for k, v in presets()["transitions"].items() if v.get("glsl")}
