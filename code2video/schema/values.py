from __future__ import annotations

import copy
import re
from typing import Any

from .registry import REGISTRY

PARAM_KEY = "$param"
TEMPLATE_RE = re.compile(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}")


def is_anim(v: Any) -> bool:
    return (isinstance(v, dict) and "v" in v and isinstance(v.get("kind"), str)
            and REGISTRY.get("anim", v["kind"]) is not None)


def looks_like_anim(v: Any) -> bool:
    return isinstance(v, dict) and "v" in v and isinstance(v.get("kind"), str)


def is_param_ref(v: Any) -> bool:
    return isinstance(v, dict) and len(v) == 1 and isinstance(v.get(PARAM_KEY), str)


def param_names_used(v: Any, out: set | None = None) -> set:
    out = set() if out is None else out
    if is_param_ref(v):
        out.add(v[PARAM_KEY])
    elif isinstance(v, str):
        out.update(TEMPLATE_RE.findall(v))
    elif isinstance(v, dict):
        for x in v.values():
            param_names_used(x, out)
    elif isinstance(v, list):
        for x in v:
            param_names_used(x, out)
    return out


def substitute(v: Any, values: dict, missing: set | None = None) -> Any:
    if is_param_ref(v):
        name = v[PARAM_KEY]
        if name in values:
            return copy.deepcopy(values[name])
        if missing is not None:
            missing.add(name)
        return v
    if isinstance(v, str):
        m = TEMPLATE_RE.fullmatch(v.strip())
        if m and m.group(1) in values:
            return copy.deepcopy(values[m.group(1)])

        def rep(mm):
            if mm.group(1) in values:
                return str(values[mm.group(1)])
            if missing is not None:
                missing.add(mm.group(1))
            return mm.group(0)
        return TEMPLATE_RE.sub(rep, v)
    if isinstance(v, dict):
        if v.get("kind") == "precomp":
            return _resolve_layer(v, values, set() if missing is None else missing)
        return {k: substitute(x, values, missing) for k, x in v.items()}
    if isinstance(v, list):
        return [substitute(x, values, missing) for x in v]
    return v


def param_values(comp: dict, values: dict | None = None) -> dict:
    decl = comp.get("params") or {}
    out = {k: d.get("default") for k, d in decl.items() if isinstance(d, dict)}
    out.update({k: v for k, v in (values or {}).items()})
    return out


def _resolve_layer(layer: dict, vals: dict, missing: set) -> dict:
    out = dict(layer)
    params = layer.get("params") or {}
    if layer.get("kind") == "precomp" and isinstance(params.get("composition"), dict):
        own = substitute(params.get("values") or {}, vals, missing)
        rest = {k: substitute(v, vals, missing) for k, v in params.items() if k not in ("composition", "values")}
        inner, inner_missing = resolve_composition(params["composition"], own)
        missing.update(inner_missing)
        out["params"] = {**rest, "composition": inner, "values": own}
    else:
        out["params"] = substitute(params, vals, missing)
    if "chain" in layer:
        out["chain"] = [{**e, "params": substitute(e.get("params") or {}, vals, missing)} for e in layer["chain"]]
    if "children" in layer:
        out["children"] = [_resolve_layer(c, vals, missing) for c in layer["children"]]
    return out


def resolve_composition(comp: dict, values: dict | None = None) -> tuple[dict, set]:
    vals = param_values(comp, values)
    missing: set = set()
    out = dict(comp)
    out["canvas"] = substitute(comp.get("canvas") or {}, vals, missing)
    out["layers"] = [_resolve_layer(lyr, vals, missing) for lyr in comp.get("layers") or []]
    if "audio" in comp:
        out["audio"] = [{**t, "params": substitute(t.get("params") or {}, vals, missing)} for t in comp["audio"]]
    out["params"] = {k: {**d, "default": vals.get(k, d.get("default"))} for k, d in (comp.get("params") or {}).items()}
    return out, missing
