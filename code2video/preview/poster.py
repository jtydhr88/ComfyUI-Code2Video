from __future__ import annotations

import hashlib
import json
import logging
from collections import OrderedDict

from ..agent.fill import detail
from ..schema.timing import spans
from . import engine as E

LOOKS = 8
ENOUGH, SETTLED = 0.8, 0.5
_seen: OrderedDict = OrderedDict()


def pick(times: list[float], details: list[float], settled: float) -> float:
    most = max(details)
    if most <= 0 or details[times.index(settled)] >= SETTLED * most:
        return settled
    return next(t for t, d in zip(times, details) if d >= ENOUGH * most)


def seen_time(c: E.Comp, settled: float) -> float:
    from ..render.native import missing, thread
    if c.uncovered or missing():
        return settled
    key = hashlib.sha1(json.dumps([c.frames, c.fps, c.width, c.height, settled, [
        [s.path, s.layer.get("kind"), s.start, s.end, s.rate] for s in spans(c.composition)]]).encode()).hexdigest()
    if key not in _seen:
        times = sorted({settled, *(round(c.frame_of((i + 0.5) * c.duration / LOOKS) / c.fps, 6) for i in range(LOOKS))})
        w, h = c.size()
        session = (c.id, w, h, False, False)
        warm = session in E._sessions
        try:
            prep = c.prepared(w, h)
            details = [detail(thread.submit(E._draw, c, prep, session, c.frame_of(t), None, urgent=True).result()) for t in times]
        except Exception as e:
            logging.warning("Code2Video: no thumbnail from the picture (%s)", e)
            return settled
        finally:
            if not warm:
                thread.submit(E.close_session, session, urgent=True).result()
        _seen[key] = pick(times, details, settled)
        while len(_seen) > 4 * E.LIMITS["max_comps"]:
            _seen.popitem(last=False)
    return _seen[key]
