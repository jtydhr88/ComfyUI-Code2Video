from __future__ import annotations

import numpy as np

PIECE, FULL = 64, 3840 * 2160
WHY = "seen counts in Blender's picture. The engines pygfx and raycast draw a .blend model from its GLB, which has none of the instances its " \
      "Geometry Nodes scatter: their count would be too small. Set engine of the 3D Scene, or engine_3d of the film's Render Composition, to blender"


def measure(lay, t: float, w: int, h: int, around: list[float]) -> dict:
    if lay.params["engine"] != "blender":
        raise ValueError(f"{lay.label} is drawn by {lay.params['engine']}, and {WHY}")
    drawn, objects = lay.seen(t, w, h, around)
    hit = drawn[..., 3] > 0
    of, n = drawn[..., 3][hit].astype(np.int64), len(objects) + 1
    kinds, which = np.unique((drawn[hit][:, :2] + 0.0).copy(order="C").view(np.uint64).ravel(), return_inverse=True)
    many = max(len(kinds), 1)
    each, size = np.unique(of * many + which, return_counts=True)
    least = PIECE * w * h / FULL
    pixels, moves, pieces = (np.bincount(x, minlength=n) for x in (of, of[drawn[..., 2][hit] > 0.5], each[size >= least] // many))
    return {"engine": "blender", "size": [w, h], "smallest_piece_px": round(least, 1), "empty_px": w * h - len(of), "objects": [
        {"object": lay.flat[i]["path"], "name": name or lay.cur["params"][i].get("name") or None, "px": int(pixels[k]), "pieces": int(pieces[k]),
         "moving_px": int(moves[k])} for k, (i, name) in enumerate(objects, 1)]}
