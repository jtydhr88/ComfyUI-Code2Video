from __future__ import annotations

FULL_BLUR = 2.0


def growth(dof: dict, ortho: float | None) -> float:
    return min(dof["aperture"], dof["maxblur"] / dof["focus"] * (1 if ortho else FULL_BLUR))
