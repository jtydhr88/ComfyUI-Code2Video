from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .units import UNITS

FAMILIES = ("layer", "chain", "anim", "object3d", "audio")
ENGINES = ("runtime", "python")

PARAM_TYPES = (
    "number", "int", "bool", "string", "text", "color", "fill", "enum", "media", "media_list", "easing", "scale", "vec2",
    "vec3", "json", "path", "anim", "layer", "layers", "composition", "object3d_list", "keys", "transitions",
)


@dataclass(frozen=True)
class Param:
    name: str
    type: str
    default: Any = None
    doc: str = ""
    min: float | None = None
    max: float | None = None
    options: tuple | None = None
    animatable: bool = True
    required: bool = False
    unit: str = ""

    def __post_init__(self):
        if self.type not in PARAM_TYPES:
            raise ValueError(f"param {self.name}: unknown type {self.type!r}")
        if self.type == "enum" and not self.options:
            raise ValueError(f"param {self.name}: enum needs options")
        if self.unit not in UNITS:
            raise ValueError(f"param {self.name}: unknown unit {self.unit!r}")

    def to_json(self) -> dict:
        d = {"name": self.name, "type": self.type, "default": self.default, "doc": self.doc,
             "animatable": self.animatable, "required": self.required}
        for k in ("min", "max"):
            if getattr(self, k) is not None:
                d[k] = getattr(self, k)
        if self.unit:
            d["unit"] = self.unit
        if self.options:
            d["options"] = list(self.options)
        return d


@dataclass(frozen=True)
class Kind:
    family: str
    name: str
    params: tuple[Param, ...]
    doc: str
    engine: str = "runtime"
    script: str | None = None
    children: bool = False
    targets: tuple[str, ...] = ("layer",)
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.family not in FAMILIES:
            raise ValueError(f"kind {self.name}: unknown family {self.family!r}")
        if self.engine not in ENGINES:
            raise ValueError(f"kind {self.name}: bad engine")
        names = [p.name for p in self.params]
        if len(names) != len(set(names)):
            raise ValueError(f"kind {self.name}: duplicate param names")

    def param(self, name: str) -> Param | None:
        return next((p for p in self.params if p.name == name), None)

    def defaults(self) -> dict:
        return {p.name: p.default for p in self.params if p.default is not None}

    def to_json(self) -> dict:
        return {"family": self.family, "name": self.name, "doc": self.doc,
                "engine": self.engine, "script": self.script, "children": self.children,
                "targets": list(self.targets), "params": [p.to_json() for p in self.params], **self.extra}


class Registry:
    def __init__(self):
        self._kinds: dict[str, dict[str, Kind]] = {f: {} for f in FAMILIES}

    def add(self, kind: Kind) -> Kind:
        table = self._kinds[kind.family]
        if kind.name in table:
            raise ValueError(f"{kind.family} kind {kind.name!r} registered twice")
        table[kind.name] = kind
        return kind

    def get(self, family: str, name: str) -> Kind | None:
        return self._kinds[family].get(name)

    def names(self, family: str) -> list[str]:
        return list(self._kinds[family])

    def kinds(self, family: str) -> list[Kind]:
        return list(self._kinds[family].values())

    def to_json(self) -> dict:
        return {f: {k: v.to_json() for k, v in sorted(t.items())} for f, t in self._kinds.items()}


REGISTRY = Registry()


def register(family: str, name: str, params: list[Param] | tuple[Param, ...], doc: str, **kw) -> Kind:
    return REGISTRY.add(Kind(family, name, tuple(params), doc, **kw))
