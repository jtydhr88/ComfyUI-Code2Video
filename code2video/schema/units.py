from __future__ import annotations

import math

UNITS = {
    "w": ("canvas width", 0.01),
    "h": ("canvas height", 0.01),
    "font": ("canvas height", 0.005),
    "line": ("canvas height", 0.001),
    "wide": ("canvas width", 0.05),
    "box": ("layer", 0.01),
    "lh": ("layer height", 0.001),
    "deg": ("°", 1.0),
    "s": ("s", 0.05),
    "em": ("em", 0.01),
    "rate": ("per s", 1.0),
    "freq": ("per s", 0.05),
    "fps": ("", 1.0),
    "frames": ("frames", 1.0),
    "hz": ("Hz", 1.0),
    "db": ("dB", 0.5),
    "share": ("", 0.05),
    "times": ("", 0.05),
    "scene": ("", 0.05),
    "whole": ("", 1.0),
    "": ("", 0.01),
}
OWN_AXIS = {"w": ("x", "width"), "h": ("y", "height")}


def label(name: str, unit: str) -> str | None:
    text = UNITS[unit][0]
    if not text or name.endswith("_db"):
        return None
    if text.startswith(("canvas", "layer")):
        text = f"× {'canvas' if name.split('_')[-1] in OWN_AXIS.get(unit, ()) else text.removeprefix('canvas ')}"
    return f"{name} ({text})"


def step(unit: str, default: float | None) -> float:
    usual = UNITS[unit][1]
    if not default or abs(default) >= usual:
        return usual
    return float(f"{5 * 10 ** (math.floor(math.log10(abs(default))) - 1):.6g}")
