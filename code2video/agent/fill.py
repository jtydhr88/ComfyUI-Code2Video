from __future__ import annotations

import numpy as np

CELLS = 48
EDGE = 10
EMPTY = 0.002
MIN_RUN = 0.3
END = 1.0


def detail(img: np.ndarray) -> float:
    g = img[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    h, w = g.shape
    c = max(2, w // CELLS)
    hh, ww = h // c * c, w // c * c
    g = g[:hh, :ww]
    dx = np.zeros_like(g)
    dy = np.zeros_like(g)
    dx[:, 1:] = np.abs(np.diff(g, axis=1))
    dy[1:, :] = np.abs(np.diff(g, axis=0))
    e = np.maximum(dx, dy).reshape(hh // c, c, ww // c, c).max(axis=(1, 3))
    return float((e > EDGE).mean())


def analyse(times: list[float], fills: list[float], duration: float, bare_end: bool = False) -> tuple[list[dict], dict]:
    if len(times) < 3:
        return [], {}
    ref = float(np.percentile(fills, 80))
    dt = (times[-1] - times[0]) / (len(times) - 1)
    end = [f for t, f in zip(times, fills) if t >= duration - END - 1e-6]
    stats = {"peak_fill": round(ref, 3), "end_fill": round(float(np.mean(end)) if end else fills[-1], 3),
             "fills": [round(f, 3) for f in fills]}
    out: list[dict] = []
    low = [f < EMPTY <= max(fills) for f in fills]
    i = 0
    while i < len(low):
        if not low[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(low) and low[j + 1]:
            j += 1
        t0, t1 = times[i], times[j] + dt
        if t1 - t0 >= MIN_RUN - 1e-6 and t0 >= 0.5:
            at_end = times[j] >= duration - 0.3 - dt
            if at_end and bare_end:
                break
            out.append({"level": "warning", "t": round(t0, 2), "where": "ending" if at_end else "transition",
                        "problem": f"frames {t0:.2f}-{min(t1, duration):.2f} s hold nothing but the ground" + (", to the end" if at_end else ""),
                        "fix": "if that is not meant, keep the last layers on screen to the end; an ending that is meant to be "
                               "empty is \"bare_end\": true in the brief" if at_end else
                               "if that is not meant, let the next thing arrive before the last one has left"})
        i = j + 1
    return out, stats


def of_video(path, step: float = 0.1) -> tuple[list[dict], dict]:
    from .video import frames
    ts, fills = [], []
    it = frames(path, step=step, max_width=640)
    for t, img in it:
        ts.append(t)
        fills.append(detail(img))
    return analyse(ts, fills, it.info["duration"])
