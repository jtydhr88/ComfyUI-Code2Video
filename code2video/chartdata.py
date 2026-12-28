from __future__ import annotations

import csv
import io
import json
from typing import Any

from .schema.constants import EASINGS

LABEL_KEYS = ("label", "name", "category", "x", "period", "date", "year", "time")


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("_", "").replace(" ", "").replace("\u00a0", "")
    if not s:
        return None
    if s.count(",") and s.count(".") <= 1 and all(len(p) == 3 for p in s.split(".")[0].split(",")[1:]):
        s = s.replace(",", "")
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return None


def _filled(v: Any) -> bool:
    return v is not None and str(v).strip() != ""


def _label(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _table(header: list[str] | None, rows: list[list[Any]]) -> dict:
    if not rows:
        raise ValueError("chart data: no rows")
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    first_numeric = all(_num(r[0]) is not None for r in rows if r)
    if width == 3 and header and any(_num(r[1]) is None and _filled(r[1]) for r in rows):
        return _long(rows)
    if width == 1 or (first_numeric and not header):
        start = 0
        labels = [str(i + 1) for i in range(len(rows))]
    else:
        start = 1
        labels = [_label(r[0]) for r in rows]
    names = (header[start:] if header else []) + [f"series {i + 1}" for i in range(width)]
    series = [{"name": str(names[c - start]), "values": [_num(r[c]) for r in rows]}
              for c in range(start, width)]
    return {"labels": labels, "series": series}


def _long(rows: list[list[Any]]) -> dict:
    labels: list[str] = []
    names: list[str] = []
    cells: dict[tuple[str, str], float | None] = {}
    for r in rows:
        p, n = _label(r[0]), str(r[1])
        if p not in labels:
            labels.append(p)
        if n not in names:
            names.append(n)
        cells[(p, n)] = _num(r[2])
    return {"labels": labels, "series": [{"name": n, "values": [cells.get((p, n)) for p in labels]} for n in names]}


def from_json(data: Any) -> dict:
    if isinstance(data, dict) and "series" in data:
        series = data["series"]
        if isinstance(series, list) and series and not isinstance(series[0], dict):
            series = [{"name": "series 1", "values": series}]
        labels = data.get("labels") or [str(i + 1) for i in range(max(len(s.get("values") or []) for s in series))]
        return {"labels": [_label(x) for x in labels],
                "series": [{**s, "values": [_num(v) for v in s.get("values") or []]} for s in series]}
    if isinstance(data, dict):
        return {"labels": [str(k) for k in data], "series": [{"name": "value", "values": [_num(v) for v in data.values()]}]}
    if not isinstance(data, list) or not data:
        raise ValueError("chart data: expected {labels, series}, an object, or a non-empty list")
    if all(isinstance(x, dict) for x in data):
        keys = list(dict.fromkeys(k for row in data for k in row))
        lab = next((k for k in keys if k.lower() in LABEL_KEYS), None)
        if lab is None:
            lab = next((k for k in keys if not all(_num(r.get(k)) is not None for r in data)), None)
        cols = [k for k in keys if k != lab]
        labels = [_label(r.get(lab)) for r in data] if lab else [str(i + 1) for i in range(len(data))]
        return {"labels": labels, "series": [{"name": c, "values": [_num(r.get(c)) for r in data]} for c in cols]}
    if all(isinstance(x, list) for x in data):
        header = data[0] if all(isinstance(c, str) for c in data[0]) and any(_num(c) is None for c in data[0]) else None
        return _table([str(c) for c in header] if header else None, data[1:] if header else data)
    return _table(None, [[x] for x in data])


def from_csv(text: str) -> dict:
    sample = text[:4096]
    delim = "\t" if "\t" in sample else ";" if sample.count(";") > sample.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(text.strip()), delimiter=delim) if any(c.strip() for c in r)]
    rows = [[c.strip() for c in r] for r in rows]
    header = rows[0] if rows and any(_num(c) is None for c in rows[0]) else None
    return _table(header, rows[1:] if header else rows)


def parse(text: str) -> dict:
    s = (text or "").strip()
    if not s:
        raise ValueError("chart data is empty")
    if s[0] in "[{":
        try:
            return from_json(json.loads(s))
        except json.JSONDecodeError as e:
            raise ValueError(f"chart data: not valid JSON ({e.msg} at line {e.lineno} column {e.colno})") from None
    return from_csv(s)


def parse_steps(text: str) -> list[dict]:
    s = (text or "").strip()
    if not s:
        return []
    try:
        steps = json.loads(s)
    except json.JSONDecodeError as e:
        raise ValueError(f"chart steps: not valid JSON ({e.msg} at line {e.lineno} column {e.colno})") from None
    if not isinstance(steps, list):
        raise ValueError("chart steps: expected a list [{at, data, duration?, easing?}]")
    out = []
    for i, st in enumerate(steps):
        if not isinstance(st, dict) or "data" not in st:
            raise ValueError(f"chart steps[{i}]: expected {{at, data, duration?, easing?}}")
        d = st["data"]
        out.append({**st, "data": parse(d) if isinstance(d, str) else from_json(d)})
    return out


def check_steps(steps: Any) -> list[str]:
    if not isinstance(steps, list):
        return ["steps must be a list [{at, data, duration?, easing?}]"]
    errs, last = [], -1.0
    for i, st in enumerate(steps):
        if not isinstance(st, dict):
            errs.append(f"steps[{i}] must be {{at, data, duration?, easing?}}")
            continue
        extra = set(st) - {"at", "data", "duration", "easing"}
        if extra:
            errs.append(f"steps[{i}]: unknown field(s) {', '.join(sorted(extra))}")
        at = st.get("at")
        if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
            errs.append(f"steps[{i}].at must be seconds >= 0")
        elif at < last:
            errs.append(f"steps[{i}].at {at:g} comes before steps[{i - 1}].at {last:g}: keep the steps in time order")
        else:
            last = float(at)
        du = st.get("duration", 1.0)
        if isinstance(du, bool) or not isinstance(du, (int, float)) or du < 0:
            errs.append(f"steps[{i}].duration must be seconds >= 0")
        if "easing" in st and st["easing"] not in EASINGS:
            errs.append(f"steps[{i}].easing {st['easing']!r} is not an easing ({', '.join(EASINGS[:8])}, ...)")
        errs += [f"steps[{i}].data: {e}" for e in check(st.get("data"))]
    return errs


def check(data: Any) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("series"), list) or not data["series"]:
        return ["data must be {labels: [...], series: [{name, values}]}"]
    errs = []
    extra = set(data) - {"labels", "series"}
    if extra:
        errs.append(f"unknown field(s) {', '.join(sorted(extra))}")
    labels = data.get("labels")
    if not isinstance(labels, list):
        errs.append("labels must be a list")
    for i, s in enumerate(data["series"]):
        if not isinstance(s, dict) or not isinstance(s.get("values"), list):
            errs.append(f"series[{i}] needs values")
            continue
        if set(s) - {"name", "values", "color"}:
            errs.append(f"series[{i}]: a series is {{name, values, color?}}")
        if any(v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))) for v in s["values"]):
            errs.append(f"series[{i}].values must be numbers or null")
        if isinstance(labels, list) and len(s["values"]) != len(labels):
            errs.append(f"series[{i}] has {len(s['values'])} values for {len(labels)} labels")
    return errs
