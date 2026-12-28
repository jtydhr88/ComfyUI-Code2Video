from __future__ import annotations

import numpy as np

DEFAULTS = {"samples": 8, "shutter": 180.0, "phase": -90.0}


def switched(chain) -> bool:
    return any(isinstance(e, dict) and e.get("kind") == "transform" and
               (e.get("params") or {}).get("motion_blur") is True for e in chain or [])


def layered(layers) -> bool:
    for layer in layers or []:
        if not isinstance(layer, dict):
            continue
        comp = (layer.get("params") or {}).get("composition") if layer.get("kind") == "precomp" else None
        if switched(layer.get("chain")) or layered(layer.get("children")) or \
                (isinstance(comp, dict) and layered(comp.get("layers"))):
            return True
    return False


def offsets(composition: dict) -> list[float] | None:
    mb = (composition.get("canvas") or {}).get("motion_blur")
    if not isinstance(mb, dict):
        if not layered(composition.get("layers")):
            return None
        mb = {}
    p = {**DEFAULTS, **mb}
    n, shutter = int(p["samples"]), float(p["shutter"])
    if n < 2 or shutter <= 0:
        return None
    return [(float(p["phase"]) + (k + 0.5) / n * shutter) / 360.0 for k in range(n)]


def average(images: list[np.ndarray]) -> np.ndarray:
    acc = np.zeros(images[0].shape, np.float32)
    for img in images:
        acc += img
    return np.clip(np.rint(acc / len(images)), 0, 255).astype(np.uint8)
