from __future__ import annotations

import re
from typing import Any

from .constants import EASINGS

NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
STEPS_RE = re.compile(r"^steps\(\s*(\d+)\s*(?:,\s*(start|end)\s*)?\)$")
SPRING_RE = re.compile(rf"^spring\(\s*({NUM})\s*,\s*({NUM})\s*(?:,\s*({NUM})\s*)?\)$")
BEZIER_RE = re.compile(r"^(?:cubic-)?bezier\(([^)]*)\)$")
FORMS = ("bezier(x1, y1, x2, y2)", "steps(n[, start|end])", "spring(stiffness, damping[, mass])")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def problem(e: Any, allow_auto: bool = False) -> str | None:
    if isinstance(e, str):
        if e in EASINGS or (allow_auto and e == "auto"):
            return None
        m = STEPS_RE.match(e)
        if m:
            return None if int(m.group(1)) >= 1 else "steps needs n >= 1"
        m = SPRING_RE.match(e)
        if m:
            k, c, mass = float(m.group(1)), float(m.group(2)), float(m.group(3) or 1)
            return None if k > 0 and c >= 0 and mass > 0 else "spring needs stiffness > 0, damping >= 0, mass > 0"
        return f"unknown easing {e!r}"
    if isinstance(e, list) and len(e) == 4 and all(_num(x) for x in e):
        return None if 0 <= e[0] <= 1 and 0 <= e[2] <= 1 else "bezier x1 and x2 must be within 0-1"
    if isinstance(e, dict) and set(e) == {"lut"} and isinstance(e["lut"], list) and len(e["lut"]) >= 2 \
            and all(_num(x) for x in e["lut"]):
        return None
    return f"easing must be a name, {', '.join(FORMS)}, [x1, y1, x2, y2] or {{lut: [...]}}, got {e!r}"


def parse(text: str) -> Any:
    s = text.strip()
    m = BEZIER_RE.match(s)
    if m:
        try:
            nums = [float(x) for x in m.group(1).split(",")]
        except ValueError:
            nums = []
        if len(nums) != 4:
            raise ValueError(f"bezier needs 4 numbers: {s}")
        out: Any = nums
    elif s.startswith(("steps(", "spring(")):
        out = re.sub(r"\s+", "", s).replace(",", ", ")
    else:
        out = s
    err = problem(out)
    if err:
        raise ValueError(f"{err}; known: {', '.join(EASINGS)}, or {', '.join(FORMS)}")
    return out


def looks_like(text: str) -> bool:
    s = text.strip()
    return s in EASINGS or bool(BEZIER_RE.match(s) or STEPS_RE.match(s) or SPRING_RE.match(re.sub(r"\s+", "", s)))
