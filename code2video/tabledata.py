from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from itertools import accumulate

NUMBER = re.compile(r"[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?|[-+]?\.\d+")


@dataclass
class Table:
    columns: list[str]
    rows: list[tuple[str, list[float]]]

    @property
    def total(self) -> float:
        return float(sum(sum(values) for _, values in self.rows))

    def series(self, running: bool = False) -> str:
        shown = [list(accumulate(v)) if running else v for _, v in self.rows]
        return _csv([["label", *(name for name, _ in self.rows)], *([c, *map(_plain, x)] for c, x in zip(self.columns, zip(*shown)))])

    def totals(self) -> str:
        return _csv([["name", "value"], *([name, _plain(sum(values))] for name, values in self.rows)])


def _plain(v: float) -> str:
    return f"{v:.10f}".rstrip("0").rstrip(".")


def _csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().strip()


def _cells(line: str) -> list[str]:
    for mark in ("\t", ",", "，", ";"):
        if mark in line:
            cells = next(csv.reader([line], delimiter=mark))
            break
    else:
        cells = line.split()
    cells = [c.strip() for c in cells]
    while cells and not cells[-1]:
        cells.pop()
    return cells


def read(text: str) -> Table:
    columns, rows = [], []
    for i, line in enumerate(text.splitlines(), 1):
        cells = _cells(line)
        if not cells:
            continue
        k = len(cells)
        while k > 1 and NUMBER.fullmatch(cells[k - 1]):
            k -= 1
        if k == len(cells):
            if rows or columns:
                raise ValueError(f"Table: line {i} has no numbers after the name: {line.strip()[:60]!r}")
            columns = cells[1:]
            continue
        rows.append((" ".join(cells[:k]), [float(c.replace(",", "")) for c in cells[k:]]))
        if len(rows[-1][1]) != len(rows[0][1]):
            raise ValueError(f"Table: line {i} ({rows[-1][0]}) has {len(rows[-1][1])} numbers, the lines above have {len(rows[0][1])}")
    if not rows:
        raise ValueError("Table: write one line per item, a name and its numbers: A 1 2 3")
    n = len(rows[0][1])
    return Table(columns[-n:] if len(columns) >= n else [str(k + 1) for k in range(n)], rows)
