from __future__ import annotations

import re

from ..schema.timing import spans
from .motion import MotionFinding as Finding, _label

TOL = 0.25
NUM = re.compile(r"^[^\d\-]*(-?[\d,]*\.?\d+)[^\d]*$")


def _value(text: str) -> float | None:
    m = NUM.match(" ".join(text.split()))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def chart_params(comp: dict) -> list[Finding]:
    F = []
    sp = {s.path: s for s in spans(comp)}
    for p, s in sp.items():
        if s.layer.get("kind") != "chart":
            continue
        prm = s.layer.get("params") or {}
        kind, ent = prm.get("chart", "bar"), prm.get("entrance", "grow")
        dur = float(prm.get("entrance_duration", 1.0) or 0) * s.rate
        if not prm.get("values", True) or dur <= 0 or isinstance(prm.get("progress"), (int, float)):
            continue
        rising = (kind in ("bar", "hbar", "stacked") and ent in ("grow", "draw")) or \
                 (kind in ("line", "area") and ent == "grow")
        if not rising:
            continue
        F.append(Finding("warning", round(s.start, 2), _label(p, "chart", sp),
                         f"value labels show their final numbers while the {'bars' if 'bar' in kind or kind == 'stacked' else 'points'} "
                         f"rise ({s.start:.2f}-{s.start + dur:.2f} s, entrance {ent}): a label reads the full value "
                         "over a bar at a fraction of its height",
                         "entrance \"count\" (labels count up with the bars), or values off and one Counter per bar "
                         "timed with its bar, or bars from shapes each with a Counter counting over its grow time"))
    return F


def sampled(comp: dict, times: list[float], layers: list[list[dict]], texts: list[list[dict]]) -> list[Finding]:
    c = comp["canvas"]
    W, H = float(c["width"]), float(c["height"])
    sp = {s.path: s for s in spans(comp)}
    n = len(times)
    if n < 3:
        return []
    track: dict[tuple[str, str], list[tuple[int, float, float]]] = {}
    for i in range(n):
        bars = [L for L in layers[i] if L["kind"] == "shape" and L["op"] > 0.5 and
                (L["x1"] - L["x0"]) < 0.3 * W and (L["y1"] - L["y0"]) > 0.02 * H]
        base = {}
        for L in bars:
            base.setdefault(round(L["y1"] / (0.01 * H)), []).append(L)
        bars = [L for g in base.values() if len(g) >= 2 for L in g]
        for t in texts[i]:
            v = _value(t["text"])
            if v is None or t["opacity"] <= 0.5:
                continue
            cx = (t["x0"] + t["x1"]) / 2
            for L in bars:
                w = L["x1"] - L["x0"]
                if not (L["x0"] - 0.1 * w <= cx <= L["x1"] + 0.1 * w) or t["y1"] > L["y1"]:
                    continue
                track.setdefault((t["path"], L["path"]), []).append((i, v, L["y1"] - L["y0"]))
    F = []
    for (tp, bp), rows in track.items():
        if len(rows) < 3:
            continue
        v_end, hs = rows[-1][1], [h for _, _, h in rows]
        h_end = max(hs)
        if not v_end or h_end < 4 or h_end - min(hs) < 0.3 * h_end:
            continue
        bad = [(i, v / v_end, h / h_end) for i, v, h in rows if abs(v / v_end - h / h_end) > TOL
               and (h / h_end < 0.95 or v / v_end < 0.95)]
        if len(bad) < 2:
            continue
        i, rv, rh = bad[len(bad) // 2]
        txt = next((x["text"] for x in texts[i] if x["path"] == tp), "")
        lead = "ahead of" if rv > rh else "behind"
        F.append(Finding("warning", round(times[i], 2), f"{_label(tp, 'text', sp)} \"{' '.join(txt.split())}\" on "
                         f"{_label(bp, 'shape', sp)}", f"the label is {lead} its bar: it reads {rv:.0%} of its final "
                         f"value while the bar stands at {rh:.0%} of its final height ({len(bad)} samples from "
                         f"{times[bad[0][0]]:.2f} s)", "count the label over the bar's grow time (a Counter with the "
                         "bar's delay and duration), or show the final value only after the bar lands"))
    return F
