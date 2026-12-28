from __future__ import annotations

import copy
from typing import Any

from .constants import SCHEMA_VERSION

V = SCHEMA_VERSION


def entry(kind: str, params: dict | None = None, *, id: str | None = None) -> dict:
    out = {"v": V, "kind": kind, "params": dict(params or {})}
    if id:
        out["id"] = id
    return out


def layer(kind: str, params: dict | None = None, *, start: float = 0.0, duration: float | None = None,
          chain: list | None = None, children: list | None = None, id: str | None = None,
          name: str | None = None) -> dict:
    out: dict[str, Any] = {"v": V, "kind": kind, "params": dict(params or {}), "start": float(start)}
    if duration is not None:
        out["duration"] = float(duration)
    out["chain"] = list(chain or [])
    if children is not None:
        out["children"] = list(children)
    if id:
        out["id"] = id
    if name:
        out["name"] = name
    return out


def append(target: dict, kind: str, params: dict, *, id: str | None = None) -> dict:
    out = dict(target)
    out["chain"] = [*copy.deepcopy(target.get("chain") or []), entry(kind, params, id=id)]
    return out


def keyframes(*keys) -> dict:
    return {"v": V, "kind": "keyframes", "params": {"keys": [
        {"t": float(k[0]), "value": k[1], **({"easing": k[2]} if len(k) > 2 and k[2] is not None else {})}
        for k in keys]}}


def param_ref(name: str) -> dict:
    return {"$param": name}


def composition(layers: list, *, width: int = 1920, height: int = 1080, fps: float = 30, duration: float = 5.0,
                background: str = "#000000", params: dict | None = None, audio: list | None = None,
                name: str | None = None) -> dict:
    out = {"v": V, "kind": "composition",
           "canvas": {"width": int(width), "height": int(height), "fps": fps, "duration": float(duration),
                      "background": background},
           "params": dict(params or {}), "layers": list(layers)}
    if audio:
        out["audio"] = list(audio)
    if name:
        out["name"] = name
    return out


def audio_track(src: str, **params) -> dict:
    return entry("track", {"src": src, **params})
