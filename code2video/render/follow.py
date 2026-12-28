from __future__ import annotations

import json
import math
from dataclasses import replace
from typing import Any, Callable

import numpy as np

from ..schema.values import looks_like_anim
from .native import missing, thread
from .native.errors import NotCovered

RATE = 200


def refs(v: Any) -> list[dict]:
    if looks_like_anim(v) and v["kind"] == "ref":
        return [v]
    return [r for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()) for r in refs(x)]


def _swapped(v: Any, made) -> Any:
    if looks_like_anim(v) and v["kind"] == "ref":
        return next(made)
    if isinstance(v, dict):
        return {k: _swapped(x, made) for k, x in v.items()}
    return [_swapped(x, made) for x in v] if isinstance(v, list) else v


def _everyone(placements: list) -> list:
    return [x for p in placements for x in (p, *(m for _, mains in p.ducks for m in _everyone(mains)))]


def _in_native(prep, frames: range, asked: Callable[[int], list]) -> list[list[float]]:
    from .native import NativeSession
    from .native.kinds.refs import read_at
    from .native.tree import walk
    s = NativeSession(replace(prep, drawn={}))
    try:
        at = {n.path: n for n in walk(s.roots)}
        out = []
        for n in frames:
            out.append(read_at(s, n, [(at.get(path), ref, t) for path, ref, t in asked(n)]))
            thread.yield_point()
        return out
    finally:
        s.close()


async def _in_chrome(prep, frames: range, asked: Callable[[int], list]) -> list[list[float]]:
    from .renderer import Session
    out = []
    async with Session(prep) as s:
        for n in frames:
            await s.page.seek(n)
            out.append(await s.page.evaluate(f"c2v.read({json.dumps(asked(n))})"))
    return out


def follow(placements: list, prepared: Callable[[], Any]) -> list:
    following = [p for p in _everyone(placements) if refs([p.gain, p.pan])]
    if not following:
        return placements
    prep = prepared()
    c = prep.composition["canvas"]
    fps, last = float(c["fps"]), round(c["duration"] * c["fps"]) - 1
    first, end = math.floor(min(p.lo for p in following) * fps), math.ceil(max(p.hi for p in following) * fps)
    frames = range(min(max(first, 0), last), min(end, last) + 1)
    each = [(p, ref) for p in following for ref in refs([p.gain, p.pan])]

    def asked(n: int) -> list:
        return [(p.inside, ref, p.tau_a + p.tau_b * n / fps) for p, ref in each]
    try:
        if gone := missing():
            raise NotCovered(", ".join(gone), [])
        read = thread.call(_in_native, prep, frames, asked)
    except NotCovered:
        from .renderer import _locked
        read = _locked(_in_chrome(prep, frames, asked))
    values = np.array(read, np.float64).reshape(len(frames), len(each)).T
    made = iter([_track_value(p, frames, fps, v) for (p, _), v in zip(each, values)])
    for p in following:
        p.gain, p.pan = _swapped([p.gain, p.pan], made)
    return placements


def _track_value(p, frames: range, fps: float, values: np.ndarray) -> dict:
    t = p.tau_a + p.tau_b * np.arange(frames.start, frames.stop) / fps
    order = np.argsort(t)
    grid = np.arange(t.min(), t.max() + 1 / RATE, 1 / RATE)
    return {"v": 1, "kind": "audio", "params": {"values": np.interp(grid, t[order], values[order]).tolist(), "rate": float(RATE),
                                                "start": float(grid[0]) + p.track_start, "rest": None}}
