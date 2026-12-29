from __future__ import annotations

from ....kinds.core_3d import names
from .parts import matches

LIMITS = {"bounces": 12, "clamp": 10.0, "volume_bounces": 8, "noise_threshold": 0.015}


def of(p: dict) -> dict:
    return {"seen": p.get("seen_by_camera") is not False, "throws": bool(p.get("cast_caustics")), "catches": bool(p.get("receive_caustics"))}


def limits(p: dict) -> dict:
    return {k: type(v)(p.get(k, v)) for k, v in LIMITS.items()}


def named(flat: list[dict], i: int) -> list[str]:
    out = []
    while i >= 0:
        out.append((flat[i]["o"].get("params") or {}).get("name"))
        i = flat[i]["parent"]
    return out


def chosen(flat: list[dict], only) -> list[int] | None:
    if not names(only):
        return None
    return [i for i in range(len(flat)) if any(matches(n, *named(flat, i)) for n in names(only))]


def params_of(flat: list[dict]) -> list[dict]:
    return [p for f in flat for p in (f["o"].get("params") or {}, f["template"].get("params") or {})]


def lamps(flat: list[dict]) -> list[dict]:
    return [x for p in params_of(flat) if isinstance(p.get("lights"), list) for x in p["lights"] if isinstance(x, dict)]


def used(flat: list[dict], params: dict) -> list[str]:
    objects = params_of(flat)
    out = [k for k in ("caustics", "only") if any(x.get(k) for x in lamps(flat))]
    out += ["seen_by_camera"] if any(p.get("seen_by_camera") is False for p in objects) else []
    out += [k for k in ("cast_caustics", "receive_caustics") if any(p.get(k) for p in objects)]
    return out + [k for k, v in LIMITS.items() if params.get(k, v) != v]
