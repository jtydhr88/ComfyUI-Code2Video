from __future__ import annotations

import math
import re
from typing import Callable

import numpy as np

from ..schema.timing import spans
from .motion import MotionFinding as Finding, _label, filled

STRUCTURAL = {"group", "sequence", "precomp", "adjustment", "background", "camera", "audio"}
LOOK, NEAR = 0.1, 1.5


def _inter(a: dict, b: dict) -> float:
    return max(0.0, min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])) * max(0.0, min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]))


def _area(a: dict) -> float:
    return max(0.0, a["x1"] - a["x0"]) * max(0.0, a["y1"] - a["y0"])


def _related(p: str, q: str) -> bool:
    return p == q or p.startswith(q + "/") or q.startswith(p + "/")


def _runs(idx: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for i in sorted(idx):
        if out and i == out[-1][-1] + 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _quote(t: str) -> str:
    t = " ".join(t.split())
    return f"\"{t[:40]}\""


def edges(texts: list[dict], layers: list[dict], W: float, H: float):
    for t in texts:
        if t["opacity"] <= 0.5 or _area(t) < 4:
            continue
        for L in layers:
            if L["kind"] not in ("shape", "image", "video", "device", "chart") or L["op"] < 0.5:
                continue
            if L.get("z", -1) >= t.get("z", -1) or _related(t["path"], L["path"]) or _area(L) > 0.6 * W * H:
                continue
            if 0.12 <= _inter(t, L) / _area(t) <= 0.8:
                yield t, L


def _bar_through(t: dict, L: dict) -> bool:
    return t["x0"] < L["x0"] and L["x1"] < t["x1"] and 2 <= L["x1"] - L["x0"] < 0.12 * (t["x1"] - t["x0"]) \
        and min(t["y1"], L["y1"]) - max(t["y0"], L["y0"]) > 0.7 * (t["y1"] - t["y0"])


def edge_contrast(img: np.ndarray, texts: list[dict], layers: list[dict], W: float, H: float) -> dict:
    return {(t["path"], L["path"]): _split_contrast(img, t, L) for t, L in edges(texts, layers, W, H)}


def analyse(comp: dict, times: list[float], layers: list[list[dict]],
            texts: list[list[dict]], hidden: dict, frames: list[int], edge: dict,
            without: Callable[[int, set], np.ndarray] | None = None, words: list[dict] | None = None,
            texts_at: Callable[[list[float]], list[list[dict]]] | None = None) -> list[Finding]:
    F: list[Finding] = []
    c = comp["canvas"]
    W, H = float(c["width"]), float(c["height"])
    sp = {s.path: s for s in spans(comp)}
    n = len(times)
    if n < 2:
        return F
    dt = (times[-1] - times[0]) / (n - 1)
    lab = lambda p, k: _label(p, k, sp)
    drawn: dict = {}

    def shot(i: int, paths: set) -> np.ndarray:
        if drawn.get("frame") != i:
            drawn.clear()
            drawn["frame"] = i
        k = frozenset(paths)
        if k not in drawn:
            drawn[k] = without(frames[i], paths)
        return drawn[k]

    def pixel_change(i: int, paths: set, box: dict) -> float | None:
        if without is None:
            return None
        x0, y0 = int(max(0, box["x0"])), int(max(0, box["y0"]))
        x1, y1 = int(min(W, box["x1"])), int(min(H, box["y1"]))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return 0.0
        a = shot(i, set())[y0:y1, x0:x1].astype(np.int16)
        b = shot(i, paths)[y0:y1, x0:x1].astype(np.int16)
        return float((np.abs(a - b).max(axis=-1) > 24).mean())

    over: dict[tuple[str, str], list[int]] = {}
    for i in range(n):
        for t in texts[i]:
            if t["opacity"] <= 0.5 or _area(t) < 4:
                continue
            for L in layers[i]:
                if L["kind"] in STRUCTURAL or L["kind"] == "text" or L["op"] < 0.5 or L.get("z", -1) <= t.get("z", -1):
                    continue
                if _related(t["path"], L["path"]):
                    continue
                if _inter(t, L) >= 0.15 * _area(t):
                    over.setdefault((t["path"], L["path"]), []).append(i)
    runs = {k: run for k, idx in over.items() if len(run := max(_runs(idx), key=len)) > 1}
    at: dict[int, set] = {}
    for (_, lp), run in runs.items():
        at.setdefault(run[len(run) // 2], set()).add(lp)
    for (tp, lp), run in sorted(runs.items(), key=lambda x: x[1][len(x[1]) // 2]):
        i = run[len(run) // 2]
        t = next(x for x in texts[i] if x["path"] == tp)
        L = next(x for x in layers[i] if x["path"] == lp)
        full = _area(L) > 0.6 * W * H
        frac = pixel_change(i, at[i], t)
        if len(at[i]) > 1 and frac is not None and frac >= 0.04:
            frac = pixel_change(i, {lp}, t)
        if frac is None and (full or L["kind"] == "shape" and not filled(sp[lp].layer)):
            continue
        if frac is not None and frac < 0.04:
            continue
        what = "image / video" if L["kind"] in ("image", "video", "device") else L["kind"]
        F.append(Finding("warning", times[i], f"{lab(lp, L['kind'])} over {lab(tp, t['kind'])} {_quote(t['text'])}",
                         f"the {what} is drawn over the text for {len(run) * dt:.2f} s" +
                         (f" ({frac:.0%} of the text box changes when it is left out)" if frac is not None else ""),
                         "move it off the text, put it below the text in the stack, or time it so it leaves before "
                         "the text arrives"))

    plated: dict[tuple[str, str], list[int]] = {}
    for i in range(n):
        said = {b["path"]: " ".join(b["text"].split()) for b in texts[i]}
        for t in texts[i]:
            if t["opacity"] <= 0.5 or _area(t) < 4:
                continue
            for L in layers[i]:
                P = L.get("plate")
                if not P or L["op"] < 0.5 or L.get("z", -1) <= t.get("z", -1) or _related(t["path"], L["path"]):
                    continue
                if said.get(L["path"]) == said[t["path"]]:
                    continue
                if min(t["x1"], P["x1"]) - max(t["x0"], P["x0"]) >= 2 and min(t["y1"], P["y1"]) - max(t["y0"], P["y0"]) >= 2:
                    plated.setdefault((t["path"], L["path"]), []).append(i)
    for (tp, lp), idx in plated.items():
        run = max(_runs(idx), key=len)
        if len(run) < 2:
            continue
        i = run[len(run) // 2]
        t = next(x for x in texts[i] if x["path"] == tp)
        L = next(x for x in layers[i] if x["path"] == lp)
        P = L["plate"]
        box = {"x0": max(t["x0"], P["x0"]), "y0": max(t["y0"], P["y0"]), "x1": min(t["x1"], P["x1"]),
               "y1": min(t["y1"], P["y1"])}
        frac = pixel_change(i, {lp}, box)
        if frac is not None and frac < 0.04:
            continue
        F.append(Finding("warning", times[i], f"{lab(lp, L['kind'])} over {lab(tp, t['kind'])} {_quote(t['text'])}",
                         f"its plate covers {box['x1'] - box['x0']:.0f} x {box['y1'] - box['y0']:.0f} px of the text "
                         f"for {len(run) * dt:.2f} s", "move them apart (a gap between the plates) or shorten the text"))

    pairs: dict[tuple[str, str], list[int]] = {}
    for i in range(n):
        for t, L in edges(texts[i], layers[i], W, H):
            pairs.setdefault((t["path"], L["path"]), []).append(i)
    for (tp, lp), idx in pairs.items():
        run = max(_runs(idx), key=len)
        if len(run) < 2:
            continue
        i = run[len(run) // 2]
        t = next(x for x in texts[i] if x["path"] == tp)
        L = next(x for x in layers[i] if x["path"] == lp)
        f_h, at, _, img = hidden.get(tp, (None, None, None, None))
        if img is not None and f_h == frames[i]:
            ok = _split_contrast(img, t, L, *at) < 1.4
        else:
            ok = edge[i][(tp, lp)] < 1.4
        if ok:
            continue
        F.append(Finding("warning", times[i], f"{lab(tp, t['kind'])} {_quote(t['text'])} on the edge of "
                         f"{lab(lp, L['kind'])}", f"the text sits across the edge of the {L['kind']} "
                         f"({_inter(t, L) / _area(t):.0%} of it on the {L['kind']}) for {len(run) * dt:.2f} s",
                         "put it fully on the shape or fully off it"))

    crossed: dict[tuple[str, str], list[int]] = {}
    for i in range(n):
        for t in texts[i]:
            for L in layers[i]:
                if t["opacity"] > 0.5 and L["kind"] == "shape" and L["op"] >= 0.5 and L.get("z", -1) < t.get("z", -1) \
                        and not _related(t["path"], L["path"]) and _bar_through(t, L):
                    crossed.setdefault((t["path"], L["path"]), []).append(i)
    for (tp, lp), idx in crossed.items():
        f_h, at, shot, img = hidden.get(tp, (None, None, None, None))
        i = next((i for i in idx if frames[i] == f_h), None)
        if i is None or len(max(_runs(idx), key=len)) < 2:
            continue
        t = next(x for x in texts[i] if x["path"] == tp)
        L = next(x for x in layers[i] if x["path"] == lp)
        y0, y1 = max(0, int(t["y0"]) - at[1]), int(t["y1"]) - at[1]
        x0, x1 = max(0, int(L["x0"]) - at[0]), int(np.ceil(L["x1"])) - at[0]
        ink = np.abs(shot[y0:y1, x0:x1].astype(np.int16) - img[y0:y1, x0:x1].astype(np.int16)).max(axis=-1) > 24
        if ink.size == 0 or ink.mean() < 0.03 or _split_contrast(img, t, L, *at) < 1.4:
            continue
        F.append(Finding("warning", times[i], f"{lab(tp, t['kind'])} {_quote(t['text'])} on {lab(lp, L['kind'])}",
                         f"a bar runs through the letters for {len(idx) * dt:.2f} s",
                         "move the text beside the bar: with anchor_x 0 on its Transform, x is the text's left edge"))

    if words:
        tokens = lambda s: set(re.findall(r"[\w']+", re.sub(r"([\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])", r" \1 ",
                                                                s.lower())))
        gaps, seen = [], None
        for i, t in enumerate(times):
            said = [w for w in words if w["start"] <= t <= w["end"]]
            want = set().union(*(tokens(w["text"]) for w in said + [w for w in words if t < w["start"] <= t + 0.2]))
            shown = set().union(*(tokens(b["text"]) for b in texts[i] if b["opacity"] > 0.5))
            if want & shown:
                if gaps:
                    gaps[-1]["until"] = min(gaps[-1]["until"], t)
                seen = t
            elif said and t >= said[-1]["start"] + 0.1:
                if not gaps or gaps[-1]["until"] < t or said[0]["start"] - gaps[-1]["words"][-1]["end"] > 0.35:
                    gaps.append({"from": max(said[0]["start"], seen or 0.0), "until": math.inf, "words": []})
                gaps[-1]["words"] += [w for w in said if w not in gaps[-1]["words"]]
        for g in gaps:
            start, end = g["from"], min(g["words"][-1]["end"], g["until"])
            if end - start < 0.24:
                continue
            if texts_at:
                at = [start + k * LOOK for k in range(math.ceil((end - start) / LOOK - 1e-6))]
                heard = [set().union(*(tokens(w["text"]) for w in words if w["start"] <= t + NEAR and w["end"] >= t - NEAR)) for t in at]
                empty = _runs([k for k, (near, boxes) in enumerate(zip(heard, texts_at(at))) if not any(
                    b["opacity"] > 0.5 and near & tokens(b.get("full", b["text"])) for b in boxes)])
                if not empty:
                    continue
                run = max(empty, key=len)
                start, end = at[run[0]], end if run[-1] == len(at) - 1 else at[run[-1] + 1]
                if end - start < 0.24:
                    continue
            spoken = " ".join(w["text"] for w in words if start <= w["start"] < end or w in g["words"])
            F.append(Finding("warning", round(start, 3), "captions", f"no caption on screen from {start:.2f} s to "
                             f"{end:.2f} s while words are spoken ({_quote(spoken)})",
                             "keep the caption of the current phrase up until the next one replaces it"))

    return F


def _lum(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def _split_contrast(img: np.ndarray, t: dict, L: dict, ox: int = 0, oy: int = 0) -> float:
    h, w = img.shape[:2]
    x0, y0 = int(max(0, t["x0"] - ox)), int(max(0, t["y0"] - oy))
    x1, y1 = int(min(w, t["x1"] - ox)), int(min(h, t["y1"] - oy))
    if x1 - x0 < 3 or y1 - y0 < 3:
        return 1.0
    ys, xs = np.mgrid[y0:y1, x0:x1]
    xs, ys = xs + ox, ys + oy
    inside = (xs >= L["x0"]) & (xs < L["x1"]) & (ys >= L["y0"]) & (ys < L["y1"])
    if inside.all() or not inside.any():
        return 1.0
    lum = _lum(img[y0:y1, x0:x1])
    a, b = float(np.median(lum[inside])), float(np.median(lum[~inside]))
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)
