from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

UNSUPPORTED = {
    "text-path": "text on a path",
    "baseline-shift": "text baseline shift",
    "complex-text": "right-to-left or complex-script text (Hebrew, Arabic, Indic, Thai, ...)",
}
IGNORED = {
    "expressions": "expressions (neither backend runs them)",
    "motion-blur": "layer motion blur",
    "3d": "3D layers (turned without perspective natively) and cameras (lottie-web's light build draws none)",
    "external-image": "image assets in separate files (embed them as data URIs)",
}
_COMPLEX = re.compile("[\u0590-\u08ff\u0900-\u0dff\u0e00-\u0eff\u0f00-\u109f\u1780-\u17ff\ufb1d-\ufdff\ufe70-\ufeff]")


def _version(v) -> list[int]:
    out = []
    for x in str(v or "5").split(".")[:3]:
        try:
            out.append(int(x))
        except ValueError:
            out.append(0)
    return out


def _scale(v):
    return [x / 255 for x in v] if isinstance(v, list) and all(isinstance(x, (int, float)) for x in v) else v


def _fix_colors(shapes) -> None:
    for s in shapes or []:
        if not isinstance(s, dict):
            continue
        if s.get("ty") in ("fl", "st") and isinstance(s.get("c"), dict):
            k = s["c"].get("k")
            if isinstance(k, list) and k and isinstance(k[0], dict):
                for kf in k:
                    for key in ("s", "e"):
                        if key in kf:
                            kf[key] = _scale(kf[key])
            else:
                s["c"]["k"] = _scale(k)
        if s.get("ty") == "gr":
            _fix_colors(s.get("it"))


def _strip_expressions(o):
    if isinstance(o, dict):
        return {k: _strip_expressions(v) for k, v in o.items() if not (k == "x" and isinstance(v, str))}
    if isinstance(o, list):
        return [_strip_expressions(v) for v in o]
    return o


def _all_layers(data: dict):
    yield from data.get("layers") or []
    for a in data.get("assets") or []:
        if isinstance(a, dict):
            yield from a.get("layers") or []


def normalise(data: dict) -> dict:
    data = _strip_expressions(data)
    if _version(data.get("v")) < [4, 1, 9]:
        for lyr in _all_layers(data):
            if isinstance(lyr, dict) and lyr.get("ty") == 4:
                _fix_colors(lyr.get("shapes"))
    return data


def text_docs(lyr: dict) -> list[dict]:
    d = (lyr.get("t") or {}).get("d") or {}
    return [k["s"] for k in d.get("k") or [] if isinstance(k, dict) and isinstance(k.get("s"), dict)]


def font_texts(data: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for lyr in _all_layers(data):
        if isinstance(lyr, dict) and lyr.get("ty") == 5:
            for doc in text_docs(lyr):
                out[str(doc.get("f"))] = out.get(str(doc.get("f")), "") + str(doc.get("t") or "")
    return out


def _has_expression(o) -> bool:
    if isinstance(o, dict):
        return any((k == "x" and isinstance(v, str)) or _has_expression(v) for k, v in o.items())
    if isinstance(o, list):
        return any(_has_expression(v) for v in o)
    return False


def features(data: dict) -> set[str]:
    out: set[str] = set()
    if data.get("ddd") == 1:
        out.add("3d")
    for lyr in _all_layers(data):
        if not isinstance(lyr, dict):
            continue
        if lyr.get("ddd") == 1 or lyr.get("ty") == 13:
            out.add("3d")
        if lyr.get("mb"):
            out.add("motion-blur")
        t = lyr.get("t")
        if isinstance(t, dict):
            if isinstance(t.get("p"), dict) and "m" in t["p"]:
                out.add("text-path")
            for doc in text_docs(lyr):
                if doc.get("ls"):
                    out.add("baseline-shift")
                if _COMPLEX.search(str(doc.get("t") or "")):
                    out.add("complex-text")
    for a in data.get("assets") or []:
        if isinstance(a, dict) and "p" in a and "layers" not in a and not str(a.get("p", "")).startswith("data:"):
            out.add("external-image")
    if _has_expression(data):
        out.add("expressions")
    return out


@lru_cache(maxsize=64)
def _read(path: str, size: int, mtime: int) -> tuple[dict, frozenset]:
    try:
        raw = json.loads(Path(path).read_bytes())
    except ValueError as e:
        raise ValueError(f"{Path(path).name}: not a Lottie animation ({e})") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("fr"), (int, float)) or \
            not isinstance(raw.get("op"), (int, float)):
        raise ValueError(f"{Path(path).name}: not a Lottie animation (no fr / op)")
    return normalise(raw), frozenset(features(raw))


def read(path: str | os.PathLike) -> tuple[dict, frozenset]:
    st = os.stat(path)
    return _read(str(path), st.st_size, st.st_mtime_ns)


def blocking(feats) -> list[str]:
    return [UNSUPPORTED[f] for f in sorted(feats) if f in UNSUPPORTED]
