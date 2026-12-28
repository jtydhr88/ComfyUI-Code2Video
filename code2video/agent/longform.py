from __future__ import annotations

import re
from pathlib import Path

import av
import numpy as np

LONG_FILM = 300.0
OVER_TIME = ("cuts_per_min", "change_share", "still_share")
HUMAN_LONG = {
    "explainer": {"films": "L01 L02 L05 L06 L07 L08 L09 L10 L15 L22", "n": 10, "minutes": (8.5, 21),
                  "cuts_per_min": (0.05, 10.54), "change_share": (0.096, 0.981), "longest_still": 25.8,
                  "still_share": (0.013, 0.684), "wpm": (151.6, 222.7), "wpm_n": 7},
    "data": {"films": "L03 L04 L11 L12 L13 L14", "n": 6, "minutes": (6.4, 24),
             "cuts_per_min": (0.0, 5.77), "change_share": (0.148, 0.807), "longest_still": 34.6,
             "still_share": (0.113, 0.806)},
    "3d-short": {"films": "of one studio, 2006-2023", "n": 15, "minutes": (0.8, 12.3),
                 "cuts_per_min": (0.0, 15.73), "change_share": (0.698, 0.932), "longest_still": 7.9,
                 "still_share": (0.0, 0.166)},
}


def compared_from(kind: str) -> float:
    return min(LONG_FILM, HUMAN_LONG[kind]["minutes"][0] * 60)


def _graph(stream, chain: list[tuple[str, str]]):
    g = av.filter.Graph()
    nodes = [g.add_buffer(template=stream)] + [g.add(name, args) for name, args in chain] + [g.add("buffersink")]
    for a, b in zip(nodes, nodes[1:]):
        a.link_to(b)
    g.configure()
    return g


def _drain(g) -> list:
    out = []
    while True:
        try:
            out.append(g.pull())
        except (av.BlockingIOError, av.EOFError):
            return out


def measure(video: str | Path, span: tuple[float, float] | None = None) -> dict:
    t0, t1 = span or (0.0, float("inf"))
    cuts, small = [], []
    with av.open(str(video)) as c:
        vs = c.streams.video[0]
        scene = _graph(vs, [("scale", "320:-2"), ("select", "gt(scene\\,0.30)")])
        blk = _graph(vs, [("fps", "10"), ("scale", "96:54:flags=area"), ("format", "rgb24")])
        first = last = None
        for fr in c.decode(vs):
            t = float(fr.time or 0.0)
            if t < t0 - 1e-6:
                continue
            if t >= t1 - 1e-6:
                break
            first = t if first is None else first
            last = t
            scene.push(fr)
            blk.push(fr)
            cuts += [float(x.time) for x in _drain(scene)]
            small += [x.to_ndarray().astype(np.int16) for x in _drain(blk)]
        for g, dst in ((scene, None), (blk, small)):
            g.push(None)
            for x in _drain(g):
                if dst is None:
                    cuts.append(float(x.time))
                else:
                    dst.append(x.to_ndarray().astype(np.int16))
    dur = (last - first) if first is not None and last is not None else 0.0
    cuts = [t for t in cuts if t > (first or 0.0) + 1e-6]
    out = {"duration": round(dur, 2), "cuts": len(cuts), "cuts_per_min": round(len(cuts) / dur * 60, 2) if dur else 0.0}
    if len(small) >= 2:
        vis = []
        prev = small[0]
        for f in small[1:]:
            vis.append(bool((np.abs(f - prev).max(axis=-1) > 12).mean() >= 0.005))
            prev = f
        runs, cur = [], 0
        for v in vis:
            if v:
                if cur:
                    runs.append(cur)
                cur = 0
            else:
                cur += 1
        if cur:
            runs.append(cur)
        r = np.array(runs or [0]) / 10
        out |= {"change_share": round(float(np.mean(vis)), 3), "longest_still": round(float(r.max()), 1),
                "still_runs_over_3s": int((r > 3).sum()),
                "still_share": round(float(r[r > 1.5].sum() / (len(vis) / 10)), 3)}
    return out


def speech_rate(words: list[dict] | None) -> dict:
    if not words:
        return {}
    text = " ".join(str(w.get("text", "")) for w in words)
    span = float(words[-1].get("end", words[-1]["start"])) - float(words[0]["start"])
    if span <= 0:
        return {}
    cjk = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", text))
    n = len(re.findall(r"[A-Za-z0-9']+", text))
    return {"cpm": round(cjk / span * 60, 1)} if cjk > n else {"wpm": round(n / span * 60, 1)}


def notes(m: dict, kind: str, skip: dict) -> list[dict]:
    h, out = HUMAN_LONG[kind], []
    films = f"human {kind} films {h['films']} (n = {h['n']})"

    def rng(key, label, fix):
        if key not in skip and not h[key][0] <= m[key] <= h[key][1]:
            out.append({"where": "whole film", "measured": f"{label} {m[key]:g}",
                        "target": f"{films}: {h[key][0]:g}-{h[key][1]:g}", "fix": fix})
    rng("cuts_per_min", "hard cuts per minute", "change how often scenes cut (Sequence transitions, scene length)")
    rng("change_share", "share of time with a visible change", "more or less movement between holds")
    rng("still_share", "share of time in stills over 1.5 s", "break the long holds with a camera move or a new element, or hold longer")
    if "longest_still" not in skip and m["longest_still"] > h["longest_still"]:
        out.append({"where": "whole film", "measured": f"longest still {m['longest_still']:g} s",
                    "target": f"{films}: at most {h['longest_still']:g} s",
                    "fix": "give that hold a change (a camera drift, the next element), unless the brief asks for it"})
    if "wpm" not in skip and not h["wpm"][0] <= m["wpm"] <= h["wpm"][1]:
        out.append({"where": "narration", "measured": f"{m['wpm']:g} words per minute",
                    "target": f"human {kind} films with English narration (n = {h['wpm_n']}): {h['wpm'][0]}-{h['wpm'][1]}",
                    "fix": "retime the narration (TTS speed) or the word timings"})
    return out
