from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable

LAYER = re.compile(r"\b(?:layers|audio)\[[\d/]+\](?:\.\w+|\[[\d/]+\])*")


@dataclass
class Finding:
    level: str
    t: float | None
    where: str
    problem: str
    fix: str
    kind: str = ""
    objects: tuple = ()
    amount: float | None = None

    def line(self) -> str:
        t = f"t={self.t:.2f}s" if self.t is not None else "t=-"
        return f"{self.level}: {t} · {self.where} · {self.problem} → {self.fix}"

    def to_json(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if self.kind or k not in ("kind", "objects", "amount")}


def of_issues(issues) -> list[Finding]:
    return [Finding(i.level, None, i.path or "(composition)", i.message, i.fix) for i in issues]


def with_nodes(text: str, node_at: Callable[[str], str | None]) -> str:
    return LAYER.sub(lambda m: f"{node}, {m[0]}" if (node := node_at(m[0])) else m[0], text)


def on_nodes(findings: list[Finding], node_at: Callable[[str], str | None]) -> list[Finding]:
    def named(where: str) -> str:
        node = node_at(where) if where.startswith("canvas.") else None
        return f"{node}, {where}" if node else with_nodes(where, node_at)
    return [replace(f, where=named(f.where)) for f in findings]
