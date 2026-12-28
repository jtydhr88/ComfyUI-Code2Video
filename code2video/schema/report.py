from __future__ import annotations

import difflib
from dataclasses import dataclass, field


@dataclass
class Issue:
    level: str
    path: str
    message: str
    fix: str = ""

    def text(self) -> str:
        return f"{self.level}: {self.path or '(composition)'}: {self.message}" + (f" Fix: {self.fix}" if self.fix else "")


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def text(self) -> str:
        if not self.issues:
            return "OK: no problems found."
        head = f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)"
        return "\n".join([head, *(i.text() for i in self.issues)])

    def to_json(self) -> dict:
        return {"ok": self.ok, "issues": [i.__dict__ for i in self.issues]}


class NothingYet(ValueError):
    pass


class ValidationError(ValueError):
    def __init__(self, report: Report, text: str = ""):
        super().__init__(text or "invalid composition:\n" + "\n".join(i.text() for i in report.errors))
        self.report = report


def _suggest(name: str, known) -> str:
    known = list(known)
    plain = {k.replace("_", "").lower(): k for k in known}
    same = plain.get(name.replace("_", "").lower())
    m = [same] if same else difflib.get_close_matches(name, known, n=3, cutoff=0.5)
    return f"Did you mean {', '.join(repr(x) for x in m)}?" if m else f"Known: {', '.join(sorted(known))}."
