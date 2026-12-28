from __future__ import annotations

import json
import re
from typing import Any

from . import easing
from .constants import SCHEMA_VERSION

_EASE_TAIL = re.compile(r"\s+((?:cubic-)?bezier\(\s*[^)]*\)|steps\([^)]*\)|spring\([^)]*\)|[A-Za-z]+)\s*$")
_TIME = re.compile(r"^\s*(-?\d+(?:\.\d*)?|-?\.\d+)\s*s?\s*$")


class KeyframeSyntaxError(ValueError):
    pass


def parse_easing(s: str) -> Any:
    try:
        return easing.parse(s)
    except ValueError as e:
        raise KeyframeSyntaxError(str(e)) from None


def parse_value(s: str) -> Any:
    s = s.strip()
    if not s:
        raise KeyframeSyntaxError("missing value")
    try:
        return json.loads(s)
    except ValueError:
        pass
    if re.fullmatch(r"[\w#().,%\s-]+", s):
        return s
    raise KeyframeSyntaxError(f"cannot read value {s!r}")


def _from_json(data: Any) -> list[dict]:
    if isinstance(data, dict) and data.get("kind") == "keyframes":
        data = (data.get("params") or {}).get("keys")
    if not isinstance(data, list):
        raise KeyframeSyntaxError("expected a list of keys")
    keys = []
    for k in data:
        if isinstance(k, dict):
            key = {"t": float(k["t"]), "value": k["value"]}
            if k.get("easing") is not None:
                key["easing"] = k["easing"]
        elif isinstance(k, list) and len(k) in (2, 3):
            key = {"t": float(k[0]), "value": k[1]}
            if len(k) == 3 and k[2] is not None:
                key["easing"] = k[2]
        else:
            raise KeyframeSyntaxError(f"bad key {k!r}")
        keys.append(key)
    return keys


def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#") and not re.match(r"\s*#[0-9a-fA-F]{3,8}\b", line):
        return ""
    return re.split(r"\s#\s", line, maxsplit=1)[0]


def parse_text(text: str, default_easing: Any = None) -> list[dict]:
    src = text.strip()
    if src[:1] in "[{":
        try:
            keys = _from_json(json.loads(src))
        except ValueError as e:
            if isinstance(e, KeyframeSyntaxError):
                raise
        else:
            return _finish(keys, default_easing)
    keys = []
    parts = [p for line in src.splitlines() for p in _strip_comment(line).split(";")]
    for n, part in enumerate(parts, 1):
        if not part.strip():
            continue
        if ":" not in part:
            raise KeyframeSyntaxError(f"key {n}: expected 'time: value', got {part.strip()!r}")
        t_s, rest = part.split(":", 1)
        tm = _TIME.match(t_s)
        if not tm:
            raise KeyframeSyntaxError(f"key {n}: bad time {t_s.strip()!r}")
        ease = None
        m = _EASE_TAIL.search(rest)
        if m and easing.looks_like(m.group(1)):
            head = rest[:m.start()]
            if head.strip():
                ease = parse_easing(m.group(1))
                rest = head
        try:
            value = parse_value(rest)
        except KeyframeSyntaxError as e:
            raise KeyframeSyntaxError(f"key {n}: {e}") from None
        key = {"t": float(tm.group(1)), "value": value}
        if ease is not None:
            key["easing"] = ease
        keys.append(key)
    return _finish(keys, default_easing)


def _finish(keys: list[dict], default_easing: Any) -> list[dict]:
    if not keys:
        raise KeyframeSyntaxError("no keys")
    for i in range(1, len(keys)):
        if keys[i]["t"] < keys[i - 1]["t"]:
            raise KeyframeSyntaxError(f"key times must not decrease: {keys[i - 1]['t']} then {keys[i]['t']}")
    if default_easing is not None:
        for k in keys[:-1]:
            k.setdefault("easing", default_easing)
    return keys


def anim(keys: list[dict], **params) -> dict:
    return {"v": SCHEMA_VERSION, "kind": "keyframes", "params": {"keys": keys, **params}}


def _fmt_num(x: float) -> str:
    return repr(int(x)) if float(x).is_integer() else repr(float(x))


_JSON_WORDS = ("true", "false", "null", "NaN", "Infinity")


def format_text(keys: list[dict]) -> str:
    lines = []
    for k in keys:
        v = k["value"]
        vs = v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}|[A-Za-z][\w-]*", v) and v not in _JSON_WORDS \
            else json.dumps(v)
        e = k.get("easing")
        es = "" if e is None else " " + (e if isinstance(e, str) else f"bezier({', '.join(map(_fmt_num, e))})"
                                          if isinstance(e, list) else "")
        lines.append(f"{_fmt_num(k['t'])}: {vs}{es}")
    return "\n".join(lines)
