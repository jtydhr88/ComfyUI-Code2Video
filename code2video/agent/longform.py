from __future__ import annotations

import re
from pathlib import Path

import av
import numpy as np
from PIL import Image

LONG_FILM = 300.0
OVER_TIME = ("cuts_per_min", "change_share", "still_share")
BLOCK = 16
HUE = np.array([180 / 256, 1, 1], np.float32)
AROUND = 0.25
CUT_APART = 0.3
HUMAN_LONG = {
    "explainer": {"films": "L01 L02 L05 L06 L07 L08 L09 L10 L15 L22", "n": 10, "minutes": (8.5, 21),
                  "cuts_per_min": (0.0, 10.25), "change_share": (0.096, 0.981), "longest_still": 25.8,
                  "still_share": (0.013, 0.684), "wpm": (151.6, 222.7), "wpm_n": 7},
    "data": {"films": "L03 L04 L11 L12 L13 L14", "n": 6, "minutes": (6.4, 24),
             "cuts_per_min": (0.0, 6.17), "change_share": (0.148, 0.807), "longest_still": 34.6,
             "still_share": (0.113, 0.806)},
    "3d-short": {"films": "of one studio, 2006-2023", "n": 15, "minutes": (0.8, 12.3),
                 "cuts_per_min": (0.0, 25.84), "change_share": (0.698, 0.932), "longest_still": 7.9,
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


def _blocks(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    h, w = rgb.shape[0] // BLOCK, rgb.shape[1] // BLOCK
    b = rgb[:h * BLOCK, :w * BLOCK].reshape(h, BLOCK, w, BLOCK, 3).swapaxes(1, 2).reshape(h * w, -1, 3).astype(np.float32)
    mean = b.mean(1)
    off = b - mean[:, None]
    return mean, off, (off * off).mean(1)


def _alike(a: np.ndarray, b: np.ndarray) -> float:
    (ma, da, va), (mb, db, vb) = _blocks(a), _blocks(b)
    apart, flat_a, flat_b = np.abs(ma - mb).max(1), va.max(1) < 10, vb.max(1) < 10
    flat = flat_a & flat_b
    ssim = ((2 * ma * mb + 6.5) / (ma * ma + mb * mb + 6.5) * (2 * (da * db).mean(1) + 6) / (va + vb + 6)).mean(1)
    seen = np.maximum(np.maximum(ma, mb), np.maximum(va, vb)).max(1) > 10
    if min((~flat_a).sum(), (~flat_b).sum()) >= 0.04 * len(flat):
        seen &= ~(flat & (apart < 6))
    return float(np.where(flat, 1 - np.minimum(1, apart / 20), ssim)[seen].mean()) if seen.any() else 1.0


def _moved(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    fa, fb = (np.fft.rfft2(x.mean(2) - x.mean()) for x in (a, b))
    both = fa * fb.conj()
    h, w = a.shape[:2]
    y, x = np.unravel_index(np.argmax(np.fft.irfft2(both / (np.abs(both) + 1e-6), (h, w))), (h, w))
    y, x = int(y) - h * (y > h // 2), int(x) - w * (x > w // 2)
    if (h - abs(y)) * (w - abs(x)) < 0.75 * h * w:
        return a, b
    return a[max(y, 0):h + min(y, 0), max(x, 0):w + min(x, 0)], b[max(-y, 0):h + min(-y, 0), max(-x, 0):w + min(-x, 0)]


class _Cuts:
    def __init__(self):
        self.at: list[float] = []
        self.held: list[tuple[float, np.ndarray, float]] = []
        self.next, self.hsv = 1, None

    def push(self, t: float, rgb: np.ndarray) -> None:
        hsv = np.asarray(Image.fromarray(rgb).convert("HSV"), np.int16)
        change = 0.0 if self.hsv is None else float((np.abs(hsv - self.hsv).mean((0, 1)) * HUE).mean())
        self.hsv = hsv
        self.held.append((t, rgb, change))
        while self.next + 2 < len(self.held) and self.held[self.next][0] + AROUND < t:
            self._judge()
        while self.next > 3 and self.held[0][0] < self.held[self.next][0] - AROUND - 1e-6:
            self.held.pop(0)
            self.next -= 1

    def _judge(self) -> None:
        i, held = self.next, self.held
        self.next += 1
        t, now, change = held[i]
        last = held[i - 1][1]
        before = [x for x in reversed(held[:i]) if x[0] >= t - AROUND - 1e-6]
        after = [x for x in held[i + 1:] if x[0] <= t + AROUND + 1e-6]
        near = [c for side in (before, after) for c in [c for *_, c in side if c > 0.1 * change][:2]]
        if change < 4 or near and change < 1.75 * np.mean(near) or self.at and t - self.at[-1] < CUT_APART - 1e-6:
            return
        if all(_alike(a, b) <= 0.3 for a, b in [(last, now), _moved(last, now), *((last, x) for _, x, _ in after), *((x, now) for _, x, _ in before[1:])]):
            self.at.append(t)


def measure(video: str | Path, span: tuple[float, float] | None = None) -> dict:
    t0, t1 = span or (0.0, float("inf"))
    cuts, small = _Cuts(), []
    with av.open(str(video)) as c:
        vs = c.streams.video[0]
        vs.thread_type = "AUTO"
        pic = _graph(vs, [("scale", "160:-2:flags=area"), ("format", "rgb24")])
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
            pic.push(fr)
            blk.push(fr)
            for x in _drain(pic):
                cuts.push(float(x.time), x.to_ndarray())
            small += [x.to_ndarray().astype(np.int16) for x in _drain(blk)]
        pic.push(None)
        for x in _drain(pic):
            cuts.push(float(x.time), x.to_ndarray())
        blk.push(None)
        small += [x.to_ndarray().astype(np.int16) for x in _drain(blk)]
    dur = (last - first) if first is not None and last is not None else 0.0
    n = len(cuts.at)
    out = {"duration": round(dur, 2), "cuts": n, "cuts_per_min": round(n / dur * 60, 2) if dur else 0.0}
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
