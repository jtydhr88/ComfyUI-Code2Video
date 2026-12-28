from __future__ import annotations

import json
from typing import Any


def _objects(obj):
    if isinstance(obj, dict):
        if isinstance(obj.get("kind"), str) and "v" in obj:
            yield obj
        for v in obj.values():
            yield from _objects(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _objects(v)


def copied(v):
    if isinstance(v, dict):
        return {k: copied(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(copied(x) for x in v)
    return v


class Tags:
    def __init__(self):
        self.by_id: dict[int, tuple[Any, str]] = {}

    def _get(self, o) -> str | None:
        e = self.by_id.get(id(o))
        return e[1] if e is not None and e[0] is o else None

    def get(self, d: dict) -> str | None:
        t = self._get(d)
        if t is None and isinstance(d.get("params"), dict):
            t = self._get(d["params"])
        return t

    def put(self, d: dict, tag: str) -> None:
        self.by_id[id(d)] = (d, tag)
        p = d.get("params")
        if isinstance(p, dict) and id(p) not in self.by_id:
            self.by_id[id(p)] = (p, tag)

    def node(self, d: dict) -> str | None:
        t = self.get(d)
        return t.split("#", 1)[0] if t else None

    def mark(self, out, nid: str, inputs, places: list | None = None) -> list:
        given = [c for c in _objects(inputs) if self.get(c)]
        names = [self.get(c) for c in given]
        if places is None:
            places = self._places(out, given, names)
        for d, (own, i) in zip(_objects(out), places):
            self.put(d, f"{nid}#{i}" if own else names[i])
        return places

    def _places(self, out, given: list, names: list) -> list:
        at = {t: i for i, t in reversed([*enumerate(names)])}
        pool: dict[bytes, list] | None = None
        made: dict[int, int] = {}
        places = []
        for d in _objects(out):
            i = at.get(self.get(d))
            if i is None and id(d) not in made:
                if pool is None:
                    pool = {}
                    for j, c in enumerate(given):
                        pool.setdefault(_content(c), []).append(j)
                hit = pool.get(_content(d))
                i = hit.pop(0) if hit else None
            places.append((True, made.setdefault(id(d), len(made) + 1)) if i is None else (False, i))
        return places


def _content(d: dict) -> bytes:
    try:
        return json.dumps(d, sort_keys=True, default=str).encode()
    except (TypeError, ValueError):
        return repr(id(d)).encode()
