from __future__ import annotations

from ...blender.optics import growth


def blur_radius(cam: dict, engine: str, width: float, depth: float) -> float:
    dof = cam["dof"]
    off = abs(depth - dof["focus"])
    if engine == "blender":
        return 0.4 * width * growth(dof, cam["ortho"]) * off * (1 if cam["ortho"] else dof["focus"] / depth)
    return 0.4 * width * min(dof["maxblur"], dof["aperture"] * off)
