from __future__ import annotations

import re

from ..schema.effects import CATALOGUE_TYPES, effect, effect_names, gl_transitions, to_param
from ..schema.registry import Param, register
from ..schema.report import _suggest
from ..schema.validate import register_check

register("layer", "adjustment", [], "Applies its effect chain to every layer below it in the same composition or "
         "group while it is on screen. Add effects to it with the Effect node.", script="kinds/effects.js")

CUSTOM_KEYS = {"glsl", "params", "pad"}
DECL_KEYS = {"type", "default", "min", "max", "options", "unit", "doc", "flip_y"}
NAME_RE = re.compile(r"^[A-Za-z_]\w*$")
EFFECT_ENTRY = {"name", "shader", "hold"}


def _points(v, p: Param, path: str, val, lo: int, hi: int) -> None:
    if not (isinstance(v, list) and lo <= len(v) <= hi and all(isinstance(q, list) and len(q) == 2 for q in v)):
        return val.err(path, f"{p.name!r} must be {lo}-{hi} points [[x, y], ...], got {v!r}")
    for i, q in enumerate(v):
        for j, x in enumerate(q):
            val.value(x, Param(f"{p.name}[{i}][{j}]", "number"), f"{path}[{i}][{j}]")


def check_values(val, params: dict, decls: dict, path: str, skip=()) -> None:
    for k, v in params.items():
        if k in skip:
            continue
        d = decls.get(k)
        if d is None:
            val.err(f"{path}.{k}", f"unknown param {k!r}.", _suggest(k, decls) if decls else "this one takes no params")
            continue
        p = to_param(k, d)
        if d["type"] == "curve":
            _points(v, p, f"{path}.{k}", val, 2, 8)
        elif d["type"] in ("matrix", "vec4"):
            size = 20 if d["type"] == "matrix" else 4
            if not (isinstance(v, list) and len(v) == size):
                val.err(f"{path}.{k}", f"{k!r} must be a list of {size} numbers, got {v!r}")
            else:
                for i, x in enumerate(v):
                    val.value(x, Param(f"{k}[{i}]", "number"), f"{path}.{k}[{i}]")
        else:
            val.value(v, p, f"{path}.{k}")


def check_decls(val, decls, path: str) -> None:
    if not isinstance(decls, dict):
        return val.err(path, "params must be {name: {type, default, min?, max?, options?}}")
    for n, d in decls.items():
        dp = f"{path}.{n}"
        if not NAME_RE.match(n):
            val.err(dp, f"param name {n!r} must be a GLSL identifier")
        if not isinstance(d, dict):
            val.err(dp, "a param declaration is {type, default, ...}")
            continue
        for k in d:
            if k not in DECL_KEYS:
                val.err(f"{dp}.{k}", f"unknown field {k!r}.", _suggest(k, DECL_KEYS))
        if d.get("type") not in CATALOGUE_TYPES:
            val.err(f"{dp}.type", f"type must be one of {', '.join(CATALOGUE_TYPES)}, got {d.get('type')!r}")
        elif d["type"] == "enum" and not (isinstance(d.get("options"), list) and d["options"]):
            val.err(f"{dp}.options", "an enum needs options")
        elif "default" in d:
            check_values(val, {n: d["default"]}, {n: d}, path)


def check_effect(val, obj, path, layer) -> None:
    params = obj.get("params") or {}
    name = params.get("name")
    pp = f"{path}.params"
    if name == "custom":
        shader = params.get("shader")
        if not isinstance(shader, dict) or not isinstance(shader.get("glsl"), str) or "effect(" not in shader["glsl"]:
            return val.err(f"{pp}.shader", "a custom effect needs shader {glsl, params}: GLSL that defines "
                           "vec4 effect(sampler2D tex, vec2 uv, vec2 resolution)",
                           "connect a Custom Effect node to the Effect node")
        for k in shader:
            if k not in CUSTOM_KEYS:
                val.err(f"{pp}.shader.{k}", f"unknown field {k!r}.", _suggest(k, CUSTOM_KEYS))
        decls = shader.get("params") or {}
        check_decls(val, decls, f"{pp}.shader.params")
        if isinstance(decls, dict):
            check_values(val, params, decls, pp, EFFECT_ENTRY)
        return
    d = effect(name) if isinstance(name, str) else None
    if d is None:
        return
    if "shader" in params:
        val.err(f"{pp}.shader", "shader is only used with name 'custom'.")
    check_values(val, params, d["params"], pp, EFFECT_ENTRY)


def check_mask(val, obj, path, layer) -> None:
    p = obj.get("params") or {}
    mode = p.get("mode", "shape")
    pp = f"{path}.params"
    if mode == "layer" and not isinstance(p.get("source"), dict):
        val.err(f"{pp}.source", "mode layer needs a source layer (the matte).")
    if mode == "image" and not isinstance(p.get("src"), str):
        val.err(f"{pp}.src", "mode image needs src (a picture).")
    if mode != "layer" and "source" in p:
        val.warn(f"{pp}.source", f"source is only used in mode layer, not {mode!r}.")
    if p.get("shape") == "path" and mode == "shape" and not p.get("path"):
        val.err(f"{pp}.path", "shape path needs path (SVG path data in a 0-1 box).")


def check_adjustment(val, obj, path, layer) -> None:
    for i, e in enumerate(obj.get("chain") or []):
        if isinstance(e, dict) and e.get("kind") not in ("effect", "mask", "animate"):
            val.err(f"{path}.chain[{i}]", f"an adjustment layer takes effects and masks only, not {e.get('kind')!r}.")
    if obj.get("children"):
        val.err(f"{path}.children", "an adjustment layer has no children.")


def check_transition_params(val, t, path, layer) -> None:
    params = t.get("params")
    tr = gl_transitions().get(t.get("preset"))
    if not isinstance(params, dict):
        return val.err(f"{path}.params", "params must be an object {name: value}")
    if tr is None:
        if params:
            val.err(f"{path}.params", f"transition {t.get('preset')!r} takes no params.")
        return
    own = tr.get("params") or {}
    if strange := [k for k in params if k not in own]:
        return val.err(f"{path}.params", f"transition {t.get('preset')!r} has no param {', '.join(map(repr, strange))}.",
                       f"it takes {', '.join(own) or 'none'}: write these into transition_params, or {{}}")
    check_values(val, params, own, f"{path}.params")


register_check("chain", "effect", check_effect)
register_check("chain", "mask", check_mask)
register_check("layer", "adjustment", check_adjustment)
register_check("transition", "params", check_transition_params)

__all__ = ["effect_names", "check_values", "check_decls"]
