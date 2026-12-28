from __future__ import annotations

import json

from . import films, scope
from .films import Film

FILE = "allowance.json"


def of(film: str) -> dict[str, dict]:
    return Film(film).read(FILE) or {}


def check(wf: dict, given: dict) -> None:
    for part, seconds in given.items():
        if seconds is None:
            continue
        if type(seconds) not in (int, float) or not seconds >= 0:
            raise ValueError(f"allowance {part!r}: seconds, 0 or more, or null for no limit; got {json.dumps(seconds, ensure_ascii=False)}")
        if not scope.exists(wf, part):
            raise ValueError(scope.unknown(scope.names(wf), part))


def put(film: Film, given: dict) -> None:
    with films._lock:
        known = of(films.open_film(film.name).name)
        for part, seconds in given.items():
            if seconds is None:
                known.pop(part, None)
            else:
                known[part] = {"seconds": seconds, "used": known.get(part, {}).get("used", 0)}
        film.put(FILE, known)


def charge(film: str, part: str, seconds: float) -> None:
    with films._lock:
        known = of(film)
        held = [x for path, x in known.items() if scope.inside(part, path)]
        for x in held:
            x["used"] = round(x["used"] + seconds, 2)
        if held:
            Film(film).put(FILE, known)
