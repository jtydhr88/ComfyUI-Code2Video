from __future__ import annotations

import re

from . import server

NUMBER = re.compile(r"'[^']*'|\"[^\"]*\"|[^\W\d][\w.\[\]/]*|(-?\d+(?:\.\d+)?)")
PATH = re.compile(r"(?<=\)), (?:layers|audio)\[[\d/]+\]\S*")
MANY = 3
OWN = ("kind", "objects", "amount")
_told: dict[tuple[str, str], set[tuple]] = {}


def _thing(f: dict) -> str:
    return PATH.sub("", f["where"]).strip()


def _key(f: dict) -> tuple:
    return f["level"], _thing(f), f["problem"], f.get("section")


def _numbers(text: str) -> list[str]:
    return [m[1] for m in NUMBER.finditer(text) if m[1]]


def _plain(text: str) -> str:
    return NUMBER.sub(lambda m: "#" if m[1] else m[0], text)


def _kind(f: dict) -> tuple:
    said = (f["kind"], _thing(f)) if f.get("kind") else (_plain(f["problem"]), _plain(f["fix"]))
    return f["level"], f.get("section"), *said


def _who(f: dict) -> str:
    return _thing(f) if not f.get("kind") else f"{_thing(f)}: {', '.join(map(repr, f['objects']))}"


def _kinds(findings: list[dict]) -> list[list[dict]]:
    kinds: dict[tuple, list[dict]] = {}
    for f in findings:
        kinds.setdefault(_kind(f), []).append(f)
    return list(kinds.values())


def _also(first: dict, f: dict) -> str:
    at = "" if f["t"] is None else f" at {f['t']:.2f} s"
    if f.get("kind"):
        return f"{', '.join(map(repr, f['objects']))}{at}: {f['amount']:.4g}"
    own = [b for a, b in zip(_numbers(first["problem"]), _numbers(f["problem"])) if a != b]
    return _thing(f) + at + (f": {', '.join(own)}" if own else "")


def grouped(findings: list[dict]) -> list[dict]:
    out = []
    for same in _kinds(findings):
        out += [{**same[0], "count": len(same), "also": [_also(same[0], f) for f in same[1:]]}] if len(same) >= MANY else same
    return [{k: v for k, v in f.items() if k not in OWN} for f in out]


def tell(film: str, answer: dict, whole: bool = False) -> dict:
    who = server.session()
    if "findings" not in answer:
        return answer
    before = set() if whole or not who else _told.get((who, film), set())
    new = [f for f in answer["findings"] if f["level"] == "error" or _key(f) not in before]
    old = [f for f in answer["findings"] if f not in new]
    if who:
        _told[who, film] = before | {_key(f) for f in answer["findings"]}
    return {**answer, "findings": grouped(new), **({"still_there": [
        {"level": same[0]["level"], "problem": same[0]["problem"], "on": [_who(f) for f in same] if len(same) > 1 else [_thing(same[0])]} for same in _kinds(old)]} if old else {})}
