from __future__ import annotations

import numpy as np

WHITE, BLACK = 250, 10
MEANS = {"at_white": f"share of pixels with red, green and blue all at {WHITE}-255 of 255", "near_black": f"share of pixels with all three at 0-{BLACK}",
         "lit, shaded": "the object's brightest and darkest tenth in view",
         "scene": "light before tone_mapping and exposure, 1 = white", "picture": "brightness in the picture, 0 black to 1 white",
         "ratio": "lit : shaded in scene light, null when the shaded side has none", "in_frame": "share of the layer the object covers",
         "drawn": "the 3D Scene layer alone, without the layers and effects over it"}
LUMA = np.array([0.2126, 0.7152, 0.0722])


def _shares(rgb: np.ndarray) -> dict:
    return {"at_white": round(float((rgb >= WHITE).all(-1).mean()), 4), "near_black": round(float((rgb <= BLACK).all(-1).mean()), 4)}


def _shown(light: float) -> float:
    return round(float(light * 12.92 if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055), 3)


def _named(lay, names: list[str]) -> list[tuple[int, str]]:
    own = [(i, p.get("name") or f["path"]) for i, (p, f) in enumerate(zip(lay.cur["params"], lay.flat)) if f["o"]["kind"] not in (
        "camera", "lights", "emitter") and p.get("material") != "shadow" and (p.get("name") or f["parent"] < 0)]
    if unknown := [n for n in names if n not in {x for _, x in own}]:
        raise ValueError(f"no 3D object named {', '.join(map(repr, unknown))}; the scene has {', '.join(n for _, n in own) or 'no objects'}")
    return [(i, n) for i, n in own if not names or n in names]


def measure(lay, names: list[str], t: float, w: int, h: int) -> dict:
    from ..render.native.three_d.passes import held
    from ..render.native.three_d.scene import linear
    img, ids = lay.frame(t, w, h), lay.passes(t, w, h, ("object_id",))["object_id"]
    drawn, scene = img[..., 3] >= 8, lay.linear(t, w, h) @ LUMA
    rgb = np.minimum(np.rint(img[..., :3] * (255.0 / np.maximum(img[..., 3:], 1))), 255)
    picture = linear(rgb / 255) @ LUMA
    objects, hidden = [], []
    for i, name in _named(lay, names):
        at = np.isin(ids, held(lay.flat, i)) & drawn
        if not at.any():
            hidden.append(name)
            continue
        (dark, bright), (low, high) = (np.percentile(x[at], (10, 90)) for x in (scene, picture))
        objects.append({"name": name, "in_frame": round(float(at.mean()), 4), **_shares(rgb[at]),
                        "lit": {"scene": round(float(bright), 3), "picture": _shown(high)}, "shaded": {"scene": round(float(dark), 3), "picture": _shown(low)},
                        "ratio": round(float(bright / dark), 1) if dark >= 0.001 else None})
    behind = (ids < 0) & drawn
    return {"engine": lay.params["engine"], **(_shares(rgb[drawn]) if drawn.any() else {}),
            **({"behind_the_objects": {"picture": _shown(np.median(picture[behind]))}} if behind.any() else {}),
            "objects": objects, **({"not_in_view": hidden} if hidden else {})}
