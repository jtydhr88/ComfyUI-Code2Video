from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from ..schema.timing import spans

LAYER_JS = r"""(() => {
  const W = innerWidth, H = innerHeight, out = [];
  const effOp = el => { let op = 1;
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      op *= parseFloat(cs.opacity);
    }
    return op; };
  for (const el of document.querySelectorAll('.c2v-layer')) {
    const op = effOp(el); if (op < 0.02) continue;
    const r = el.getBoundingClientRect();
    const x0 = Math.max(0, r.left), y0 = Math.max(0, r.top), x1 = Math.min(W, r.right), y1 = Math.min(H, r.bottom);
    if (x1 - x0 < 1 || y1 - y0 < 1) continue;
    const o = {path: el.dataset.path, kind: el.dataset.kind, op, x0, y0, x1, y1, plate: null, z: out.length,
               raw: [r.left, r.top, r.right, r.bottom]};
    // filled boxes inside the layer (not inside a nested layer): plates, bubbles, cards
    for (const d of el.querySelectorAll('*')) {
      if (d.closest('.c2v-layer') !== el || d.tagName === 'svg' || d instanceof SVGElement) continue;
      const cs = getComputedStyle(d);
      const bg = cs.backgroundImage !== 'none' || !/rgba\([^)]*,\s*0(\.0+)?\)|transparent/.test(cs.backgroundColor);
      if (!bg) continue;
      const q = d.getBoundingClientRect(), a = q.width * q.height;
      if (a < 0.002 * W * H || a > 0.4 * W * H) continue;
      const po = effOp(d); if (po < 0.3) continue;
      const p = o.plate || (o.plate = {x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9});
      p.x0 = Math.min(p.x0, q.left); p.y0 = Math.min(p.y0, q.top); p.x1 = Math.max(p.x1, q.right); p.y1 = Math.max(p.y1, q.bottom);
    }
    out.push(o);
  }
  return out;
})()"""

DT_HOLD = 1.2
VISIBLE = 0.002
MAJOR = 0.01
SCENE = 0.35
LEVEL = 12
STROKE, INK = 60, 0.02


@dataclass
class MotionFinding:
    level: str
    t: float | None
    where: str
    problem: str
    fix: str


def blocks(img: np.ndarray, rows: int = 54) -> np.ndarray:
    h, w = img.shape[:2]
    b = max(1, h // rows)
    hh, ww = h // b * b, w // b * b
    return img[:hh, :ww, :3].reshape(hh // b, b, ww // b, b, 3).mean(axis=(1, 3))


def inked(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    d = np.abs(a[..., :3].astype(np.int16) - b[..., :3].astype(np.int16)).max(axis=-1) > STROKE
    return blocks(np.repeat(d[..., None], 3, axis=-1))[..., 0] > INK


def written(ink: list, k: int) -> list[bool]:
    out = [False] * len(ink)
    for i in range(1, len(ink) - k + 1):
        run = ink[i:i + k]
        if all(m.any() for m in run) and np.logical_or.reduce(run).mean() >= MAJOR:
            out[i:i + k] = [True] * k
    return out


def changed(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs(a - b).max(axis=-1) > LEVEL


class Stream:
    def __init__(self, dt: float, W: float, H: float):
        self.k_hold = max(1, round(DT_HOLD / dt))
        self.k_scene = max(1, round(0.5 / dt))
        self.W, self.H = W, H
        self.win: deque = deque(maxlen=max(self.k_hold, self.k_scene))
        self.step: list[float] = []
        self.box: list[tuple | None] = []
        self.scene: list[float | None] = []
        self.hold: list[float | None] = []
        self.ink: list[np.ndarray | None] = []
        self.last: np.ndarray | None = None

    def add(self, img: np.ndarray) -> None:
        b = blocks(img).astype(np.float32)
        self.ink.append(None if self.last is None else inked(self.last, img))
        self.last = img[..., :3].copy()
        area = b.shape[0] * b.shape[1]
        w = self.win
        if w:
            cm = changed(b, w[-1])
            s = float(cm.sum()) / area
            self.step.append(s)
            self.box.append(_box(cm, self.W, self.H) if s >= MAJOR else None)
        else:
            self.step.append(0.0)
            self.box.append(None)
        self.scene.append(float(changed(b, w[-self.k_scene]).sum()) / area if len(w) >= self.k_scene else None)
        self.hold.append(float(changed(b, w[-self.k_hold]).sum()) / area if len(w) >= self.k_hold else None)
        w.append(b)

    def scenes(self, times: list[float]) -> list[float]:
        out: list[float] = []
        for i, m in enumerate(self.scene):
            if m is not None and m >= SCENE and (not out or times[i] - out[-1] > 1.0):
                out.append(times[i])
        return out


def _box(cm: np.ndarray, W: float, H: float) -> tuple | None:
    ys, xs = np.nonzero(cm)
    if not len(xs):
        return None
    bh, bw = H / cm.shape[0], W / cm.shape[1]
    return xs.min() * bw, (xs.max() + 1) * bw, ys.min() * bh, (ys.max() + 1) * bh, bw, bh


def filled(layer: dict) -> bool:
    p = layer.get("params") or {}
    return layer.get("kind") == "shape" and p.get("shape") not in ("line", "math") and p.get("fill") not in (None, "", "none", "transparent")


def _label(path: str, kind: str, comp_spans: dict) -> str:
    sp = comp_spans.get(path)
    name = (sp.layer.get("name") or sp.layer.get("id")) if sp else None
    return f"layers[{path}] {kind}" + (f" \"{name}\"" if name else "")


def analyse(comp: dict, times: list[float], st: Stream, layers: list[list[dict]],
            texts: list[list[dict]], whole: bool = True) -> tuple[list[MotionFinding], dict]:
    F: list[MotionFinding] = []
    c = comp["canvas"]
    W, H, D = float(c["width"]), float(c["height"]), float(c["duration"])
    sp = {s.path: s for s in spans(comp)}
    n = len(times)
    if n < 3:
        return F, {}
    dt = (times[-1] - times[0]) / (n - 1)
    step = st.step

    tracks: dict[str, list[tuple[int, dict]]] = {}
    for i, ls in enumerate(layers):
        for o in ls:
            tracks.setdefault(o["path"], []).append((i, o))

    events: list[tuple[float, str, str]] = []
    entrances: list[float] = []
    for p, tr in tracks.items():
        kind = tr[0][1]["kind"]
        if kind in ("group", "sequence", "precomp", "adjustment"):
            continue
        big = (tr[0][1]["x1"] - tr[0][1]["x0"]) * (tr[0][1]["y1"] - tr[0][1]["y0"]) > 0.9 * W * H
        i0 = tr[0][0]
        if i0 > 0 and not (kind == "background"):
            entrances.append(times[i0])
            events.append((times[i0], "enters", _label(p, kind, sp)))
        elif not big:
            o0 = tr[0][1]
            for j, o in tr[1:]:
                if times[j] > times[0] + 0.6:
                    break
                if abs(o["op"] - o0["op"]) > 0.25 or abs(o["x0"] - o0["x0"]) + abs(o["y0"] - o0["y0"]) > 0.02 * H:
                    entrances.append(0.0)
                    break
        last = tr[-1][0]
        if last < n - 1:
            events.append((times[last], "leaves", _label(p, kind, sp)))
        for (j0, a), (j1, b) in zip(tr, tr[1:]):
            if j1 != j0 + 1:
                continue
            mv = max(abs(a["x0"] - b["x0"]), abs(a["y0"] - b["y0"]), abs(a["x1"] - b["x1"]), abs(a["y1"] - b["y1"]))
            if (mv > 0.01 * H or abs(a["op"] - b["op"]) > 0.15) and step[j1] >= VISIBLE and not big:
                events.append((times[j1], "moves", _label(p, kind, sp)))

    for i in range(1, n):
        if step[i] >= MAJOR:
            events.append((times[i], "changes", _where(st.box[i], tracks, i, sp)))
    strokes = written(st.ink, max(3, st.k_hold))
    events += [(times[i], "writes", "whole frame") for i in range(n) if strokes[i]]
    scenes = st.scenes(times)
    ev_times = sorted({round(t, 3) for t, _, _ in events} | {round(t, 3) for t in scenes})

    t0, t1 = (0.0, D) if whole else (times[0], times[-1])
    marks = [t0] + [t for t in ev_times if t0 < t < t1] + [t1]
    last_ev = ev_times[-1] if ev_times else 0.0
    mass = np.array(step)
    tot = float(mass.sum())

    same = [i for i, m in enumerate(st.hold) if m is not None and m < VISIBLE and not any(strokes[i - st.k_hold + 1:i + 1])]
    runs = [(i - st.k_hold, next(j for j in range(i, n) if j + 1 not in same)) for i in same if i - 1 not in same]
    if not ev_times and (runs == [(0, n - 1)] or n <= st.k_hold):
        F.append(MotionFinding("warning", 0.0, "whole frame", "nothing enters, leaves or moves visibly after the "
                               "first frame", "no layer changes after the first frame: a video of this is a still"))

    camera = False
    for tr in tracks.values():
        a, b = tr[0][1], tr[-1][1]
        if (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) >= 0.5 * W * H:
            ds = abs((b["x1"] - b["x0"]) / max(1, a["x1"] - a["x0"]) - 1)
            dc = abs((a["x0"] + a["x1"]) - (b["x0"] + b["x1"])) / 2 / W
            camera = camera or ds >= 0.04 or dc >= 0.03

    text_vis: dict[str, float] = {}
    for i, bs in enumerate(texts):
        for b in bs:
            if b["opacity"] > 0.5:
                text_vis.setdefault(b["path"], times[i])
    plate_vis: dict[str, tuple[float, dict]] = {}
    for i, ls in enumerate(layers):
        for o in ls:
            if o.get("plate") and o["op"] > 0.3:
                plate_vis.setdefault(o["path"], (times[i], o))
    for p, (tp, o) in plate_vis.items():
        tt = text_vis.get(p)
        if tt is not None and tt - tp > 0.25:
            F.append(MotionFinding("warning", tp, _label(p, o["kind"], sp), f"its plate shows empty from {tp:.2f} s, "
                                   f"its text only from {tt:.2f} s", "the box and its words are one layer: let them come in together"))
    stats = {"events": len(ev_times), "event_times": ev_times[:60], "scenes": scenes, "last_event": last_ev,
             "max_gap": round(max(b - a for a, b in zip(marks, marks[1:])), 2),
             "early_share": round(float(mass[[i for i, t in enumerate(times) if t <= 0.3 * D]].sum()) / tot, 2)
             if tot else None,
             "entrances": sorted(round(t, 3) for t in entrances)[:60], "stills": [[round(times[a], 3), round(times[b], 3)] for a, b in runs[:60]], "camera": bool(camera)}
    return F, stats


def _where(box: tuple | None, tracks: dict, i: int, sp: dict) -> str:
    if box is None:
        return "whole frame"
    x0, x1, y0, y1, bw, bh = box
    best, ba = None, 1e18
    for p, tr in tracks.items():
        o = next((o for j, o in tr if j == i), None)
        if o is None or o["kind"] in ("group", "sequence", "precomp"):
            continue
        if o["x0"] <= x0 + bw and o["y0"] <= y0 + bh and o["x1"] >= x1 - bw and o["y1"] >= y1 - bh:
            a = (o["x1"] - o["x0"]) * (o["y1"] - o["y0"])
            if a < ba:
                best, ba = (p, o["kind"]), a
    return _label(best[0], best[1], sp) if best else f"region x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f}"
