from __future__ import annotations

import json

from ..agent.build import _close

KINDS = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _json(where: str, want: str, v):
    try:
        return json.loads(v) if isinstance(v, str) else v
    except ValueError as e:
        raise ValueError(f"{where} takes a JSON {want}, got text that is not JSON ({e})") from None


def _value(where: str, spec: dict, v):
    if "anyOf" in spec:
        v = _json(where, " or ".join(x["type"] for x in spec["anyOf"]), v)
        spec = next((x for x in spec["anyOf"] if isinstance(v, KINDS[x["type"]])), spec["anyOf"][0])
    want = spec.get("type")
    if want in ("array", "object"):
        v = _json(where, want, v)
    if want == "string" and type(v) in (int, float):
        v = f"{v:g}"
    if want == "integer" and isinstance(v, float) and v == int(v):
        v = int(v)
    if want and (not isinstance(v, KINDS[want]) or isinstance(v, bool) and want != "boolean"):
        raise ValueError(f"{where} takes {'an' if want[0] in 'aio' else 'a'} {want}, got {json.dumps(v, ensure_ascii=False)}")
    if "enum" in spec and v not in spec["enum"]:
        raise ValueError(f"{where}: {v!r} is not one of {', '.join(spec['enum'])}")
    if "minimum" in spec and v < spec["minimum"] or "maximum" in spec and v > spec["maximum"]:
        raise ValueError(f"{where} = {v:g} is outside {spec['minimum']:g}..{spec.get('maximum', float('inf')):g}")
    if want == "array" and "items" in spec:
        return [_value(f"{where}[{i}]", spec["items"], x) for i, x in enumerate(v)]
    return _known(where + ".", spec, v) if want == "object" and "properties" in spec else v


def _known(where: str, schema: dict, given: dict) -> dict:
    props = schema["properties"]
    given = {k: v for k, v in given.items() if v is not None}
    for k in given:
        if k not in props:
            raise ValueError(f"no input {where}{k}{_close(k, props)}; inputs: {', '.join(props) or 'none'}")
    for k in schema.get("required") or []:
        if k not in given:
            raise ValueError(f"{where}{k} is required")
    return {k: _value(where + k, props[k], v) for k, v in given.items()}


def checked(schema: dict, given: dict) -> dict:
    return _known("", schema, given)
