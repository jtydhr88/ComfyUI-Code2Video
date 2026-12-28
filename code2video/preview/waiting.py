from __future__ import annotations


def label(error: dict) -> str:
    return str((error.get("extra_info") or {}).get("input_name") or "").split(".")[-1]


def missing_links(errors: list[dict]) -> list[str]:
    names = ["a layer" if n.startswith("layer") else "a scene" if n.startswith("scene") else n for n in map(label, errors)]
    return list(dict.fromkeys(names)) if all(e.get("type") == "required_input_missing" for e in errors) else []


def refused(errors: list[dict]) -> list[str]:
    out = []
    for e in errors:
        info, name = e.get("extra_info") or {}, label(e)
        limits = (info.get("input_config") or [None, {}])[1] or {}
        given = info.get("received_value")
        out.append({"value_smaller_than_min": f"{name} is {given}, the smallest it can be is {limits.get('min')}",
                    "value_bigger_than_max": f"{name} is {given}, the largest it can be is {limits.get('max')}",
                    "value_not_in_list": f"{name}: {given!r} is not one of its choices",
                    "required_input_missing": f"{name} is not connected"}.get(
                        e.get("type"), f"{name}: " + str(e.get("details") or e.get("message")).removeprefix(f"{name} - ")))
    return out
