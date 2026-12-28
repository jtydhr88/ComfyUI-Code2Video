from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable

from .findings import LAYER, Finding
from .schema.report import Issue

OWN = re.compile(r"\bparams\.(\w+)")
CANVAS = re.compile(r"^canvas\.(\w+)")
GIVEN_AS = {"src": "src", "latex": "text", "captions": "words", "effect": "name", "layers": "children", "scenes": "children"}
LEVELS = ("error", "warning", "info")
mistakes: ContextVar[list[Issue] | None] = ContextVar("c2v_mistakes", default=None)
NUMBERED = re.compile(r"(layers|audio)\[([\d/]+)\]")


@dataclass
class Place:
    title: str
    node: str | None = None
    input: str = ""


def input_of(path: str) -> str:
    m = OWN.search(path) or CANVAS.search(path)
    return m[1] if m else ""


def _sentence(text: str, fix: str) -> str:
    return f"{text.rstrip('.')}." + (f" {fix[:1].upper()}{fix[1:].rstrip('.')}{'' if fix.endswith('?') else '.'}" if fix else "")


def said(issue: Issue, names: dict | None = None) -> str:
    own = input_of(issue.path)
    label = (names or {}).get(own, own)
    text = issue.message if not label or issue.message.startswith(repr(label)) else f"{label}: {issue.message}"
    return _sentence(text, issue.fix)


def counted(path: str) -> str:
    m = NUMBERED.search(path)
    if not m:
        return ""
    number = ", ".join(f"{int(i) + 1}" for i in m[2].split("/"))
    return f"{'layer' if m[1] == 'layers' else 'sound'} {number}"


def nowhere(path: str) -> Place:
    return Place(counted(path), None, input_of(path))


def told(findings: list[Finding], place_at: Callable[[str], Place] = nowhere) -> list[dict]:
    out = []
    for f in findings:
        at = place_at(f.where) if LAYER.search(f.where) or f.where.startswith("canvas") else Place("")
        title = at.title or counted(f.where) or (f.where if f.where.startswith(("param_values.", "params.")) else "")
        problem = f.problem if not at.input or f.problem.startswith(repr(at.input)) else f"{at.input}: {f.problem}"
        out.append({"level": f.level, "node": at.node, "title": title, "input": at.input,
                    "text": (f"{title}: " if title else "") + _sentence(problem, f.fix)})
    return out


def report(said_: list[dict]) -> str:
    bad = [s for s in said_ if s["level"] != "info"]
    empty = sum(s["level"] == "info" and "draws nothing" in s["text"] for s in said_)
    n = lambda k, what: f"{k} {what}" + ("" if k == 1 else "s")  # noqa: E731
    head = " and ".join(n(k, what) for what, k in (("error", sum(s["level"] == "error" for s in bad)),
                                                    ("warning", sum(s["level"] == "warning" for s in bad))) if k)
    head = f"{head}." if head else f"No mistakes, but {n(empty, 'layer')} still {'draws' if empty == 1 else 'draw'} nothing." if empty else \
        "OK: no problems found."
    ranked = sorted(said_, key=lambda s: (LEVELS.index(s["level"]), "draws nothing" not in s["text"]))
    return "\n".join([head, *(f"{s['level']}: {s['text']}" for s in ranked)])


def in_words(text: str, place_at: Callable[[str], Place] = nowhere) -> str:
    def name(m):
        at = place_at(m[0])
        return (at.title or counted(m[0])) + (f", {at.input}" if at.input else "")
    return LAYER.sub(name, text)
