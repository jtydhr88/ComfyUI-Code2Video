from __future__ import annotations

from ....kinds.core_3d import FINISH
from ..values import has_anim
from . import parts as P

COAT = ("clearcoat", "sheen", "anisotropy")
WEAR = ("edge_wear", "dust", "marks", "roughness_variation")
BEYOND = ("subsurface", "displacement", *WEAR)


def on(p: dict, keys: tuple) -> list[str]:
    return [k for k in keys if p.get(k) or has_anim(p.get(k))]


def raw(o: dict) -> dict:
    moved = {str((e.get("params") or {}).get("property")).removeprefix("params."): 1.0 for e in o.get("chain") or [] if e.get("kind") == "animate"}
    return {**(o.get("params") or {}), **moved}


def plan(o: dict) -> dict:
    return {"wear": on(raw(o), WEAR), "coat": on(raw(o), COAT), "raised": bool(on(raw(o), ("displacement",)))}


def entries(v):
    if isinstance(v, dict) and isinstance(v.get("name"), str):
        yield v
    elif isinstance(v, (dict, list)):
        for x in v.values() if isinstance(v, dict) else v:
            yield from entries(x)


def part_entries(o: dict) -> list[dict]:
    parts = (o.get("params") or {}).get("parts")
    out = [*entries(parts)]
    for e in o.get("chain") or []:
        ep = e.get("params") or {}
        head, *rest = str(ep.get("property")).removeprefix("params.").split(".")
        if e.get("kind") != "animate" or head != "parts":
            continue
        out += entries(ep.get("value"))
        if len(rest) == 2 and rest[0].isdigit() and isinstance(parts, list) and int(rest[0]) < len(parts):
            out.append({"name": parts[int(rest[0])].get("name"), rest[1]: 1.0})
    return out


def part_plans(inf: dict, o: dict, media_path, files: list) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in part_entries(o):
        maps = {k: str(media_path(v)) for k, v in (e.get("surface_maps") or {}).items()}
        found = {"wear": on(e, WEAR), "coat": on(e, COAT), "relief": maps, "raised": bool(on(e, ("displacement",)))}
        files += maps.values()
        for key, (_, hit) in P.prim_entries(inf, [e]).items() if any(found.values()) or FINISH.keys() & e.keys() else ():
            if hit:
                had = out.setdefault(key, {"wear": [], "coat": [], "relief": {}, "raised": False})
                out[key] = {"wear": sorted({*had["wear"], *found["wear"]}), "coat": sorted({*had["coat"], *found["coat"]}),
                            "relief": found["relief"] or had["relief"], "raised": had["raised"] or found["raised"]}
    return out


def used(flat: list[dict], keys: tuple) -> list[str]:
    more = (["surface of parts"] if keys == BEYOND else [])
    seen = set()
    for f in flat:
        for o in (f["o"], f["template"]):
            if o.get("kind") == "primitive":
                seen.update(on(raw(o), keys))
        if f["o"].get("kind") == "model":
            seen.update(k for e in part_entries(f["o"]) for k in (*on(e, keys), *(more if e.get("surface", "none") != "none" else [])))
    return [k for k in (*keys, *more) if k in seen]
