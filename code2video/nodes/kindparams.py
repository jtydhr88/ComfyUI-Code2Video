from __future__ import annotations

import json
import re
from typing import Any

from comfy_api.latest import io

from ..fonts import FONT_FILES, SYSTEM_PREFIX, font_css, font_options, input_fonts, installed
from ..input_files import file_widget
from ..schema import easing, registry
from ..schema.keyframes import anim, parse_text
from .common import AnimValue, ordered, param_input, parse_fill, parse_json, resolver

NUM = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
KEYS_PREFIX = "keys:"


def font_inputs(default: str = "Inter") -> list:
    return [io.Combo.Input("font", options=font_options() + input_fonts(), default=default, optional=True,
                           tooltip="The typeface. The first ten look the same on every computer; the system ones are those of the "
                                   "computer that renders; input: ones are font files (.ttf, .otf, .woff, .woff2) in ComfyUI's "
                                   "input folder.", extra_dict=file_widget("font")),
            io.String.Input("font_css", default="", optional=True, advanced=True,
                            tooltip="A font installed on the computer that renders, by name, with others to fall back on: "
                                    "\"Segoe UI\", Arial, sans-serif. Used in place of font when filled in.")]


class FontNode(io.ComfyNode):
    @classmethod
    def validate_inputs(cls, font=None) -> bool | str:
        if font is None or font in font_options() + input_fonts() or font.removeprefix(SYSTEM_PREFIX) in installed():
            return True
        if font.startswith("input:") and font.lower().endswith(FONT_FILES) and resolver().exists(font):
            return True
        return f"{font!r} is not a bundled font, a font installed on this machine or a font file in the input folder"


def take_font(kw: dict) -> dict:
    font, css = kw.pop("font", None), kw.pop("font_css", "")
    if font or (css and css.strip()):
        kw["font"] = font_css(font or "", css)
    return kw


def optional(kind: str, names: list[str], advanced: set[str] = frozenset()) -> list:
    return [param_input("layer", kind, n, optional=True, advanced=(n in advanced) or None) for n in names]


def convert(kind: str, kw: dict) -> dict:
    k = registry().get("layer", kind)
    out = {}
    for name, v in kw.items():
        p = k.param(name)
        if p is None:
            raise ValueError(f"{kind}: unknown input {name}")
        if p.type == "json" and isinstance(v, str):
            v = with_keyframes(parse_json(v, name, p.default))
        elif p.type == "fill":
            v = parse_fill(v)
        elif p.type == "easing" and isinstance(v, str) and easing.looks_like(v):
            v = easing.parse(v)
        elif p.type == "vec2" and isinstance(v, str):
            v = numbers(v, name, 2)
        out[name] = v
    return out


def with_keyframes(v: Any) -> Any:
    if isinstance(v, str) and v.strip().lower().startswith(KEYS_PREFIX):
        return anim(parse_text(v.strip()[len(KEYS_PREFIX):]))
    if isinstance(v, dict):
        return {k: with_keyframes(x) for k, x in v.items()}
    if isinstance(v, list):
        return [with_keyframes(x) for x in v]
    return v


def value_inputs() -> list:
    return [io.Autogrow.Input("values", optional=True, template=io.Autogrow.TemplatePrefix(
                AnimValue.Input("value"), prefix="value", min=0, max=100),
                tooltip="Changing values (Keyframes, Audio Feature, ...) for the settings named in value_params, in the same order."),
            io.String.Input("value_params", default="", optional=True,
                            tooltip="Which settings the connected values change, separated by commas, in the order they are connected: e.g. "
                                    "radius, intensity.")]


def drive(params: dict, values: dict | None, names: str, what: str) -> dict:
    vals, keys = ordered(values), [n.strip() for n in (names or "").split(",") if n.strip()]
    if len(vals) != len(keys):
        raise ValueError(f"{what}: {len(vals)} value(s) connected but value_params names {len(keys)} setting(s)")
    return {**params, **dict(zip(keys, vals))}


def numbers(text: str, what: str, n: int | None = None) -> list[float]:
    t = (text or "").strip()
    if t.startswith("["):
        v = parse_json(t, what)
    else:
        v = [float(x) for x in re.findall(NUM, t)]
    if n is not None and len(v) != n:
        raise ValueError(f"{what}: expected {n} numbers, got {text!r}")
    return v


def rows(text: str, what: str, min_numbers: int, labels: bool = False) -> list[list[Any]]:
    t = (text or "").strip()
    if not t:
        return []
    if t.startswith("[") or t.startswith("{"):
        v = parse_json(t, what)
        return v if isinstance(v, list) else [v]
    out = []
    for line in re.split(r"[\n;]", t):
        line = line.strip()
        if not line or line.startswith("# "):
            continue
        m = re.match(rf"^\s*({NUM})(?:\s*[:,\s]\s*({NUM}))*", line)
        nums = [float(x) for x in re.findall(NUM, m.group(0))] if m else []
        if len(nums) < min_numbers:
            raise ValueError(f"{what}: line {line!r} needs {min_numbers} numbers")
        row: list[Any] = nums
        rest = line[m.end():].strip(" ,:\t") if m else ""
        if labels and rest:
            row = nums[:min_numbers] + [rest]
        out.append(row)
    return out


def dumps(v: Any) -> str:
    return json.dumps(v)
