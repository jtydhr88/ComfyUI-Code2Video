from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F


def _gray(img: torch.Tensor, size: tuple[int, int]) -> torch.Tensor:
    d = img[0].float()
    d = d.mean(-1) if d.ndim == 3 else d
    if tuple(d.shape) != size:
        d = F.interpolate(d[None, None], size=size, mode="bilinear", align_corners=False)[0, 0]
    return d


def pull_push(rgb: torch.Tensor, valid: torch.Tensor) -> torch.Tensor:
    c, a = rgb * valid, valid
    levels = []
    while min(c.shape[-2:]) > 1:
        levels.append((c, a))
        c = F.avg_pool2d(c[None], 2, ceil_mode=True)[0]
        a = F.avg_pool2d(a[None], 2, ceil_mode=True)[0]
    f = c / a.clamp(min=1e-6)
    for ci, ai in reversed(levels):
        up = F.interpolate(f[None], size=ci.shape[-2:], mode="bilinear", align_corners=False)[0]
        f = ci + (1 - ai) * up
    return f


def depth_split(image: torch.Tensor, depth: torch.Tensor, k: int, near: str = "bright", softness: float = 0.03,
                split: str = "quantile", plate: torch.Tensor | None = None,
                plate_mask: torch.Tensor | None = None, edges: list[float] | None = None
                ) -> tuple[list[np.ndarray], list[float]]:
    rgb = image[0, ..., :3].float().permute(2, 0, 1)
    h, w = rgb.shape[-2:]
    if plate is not None:
        pl = F.interpolate(plate[:1, ..., :3].float().permute(0, 3, 1, 2), size=(h, w), mode="bilinear",
                           align_corners=False)[0]
        pm = torch.ones((h, w)) if plate_mask is None else _gray(plate_mask, (h, w)).clamp(0, 1)
    d = _gray(depth, (h, w))
    d = (d - d.min()) / (d.max() - d.min()).clamp(min=1e-6)
    if near == "dark":
        d = 1 - d
    if edges:
        edges = [0.0, *sorted(edges)[:k - 1], 1.0]
        if len(edges) != k + 1:
            raise ValueError(f"Depth Split: {k} layers need {k - 1} edges, got {len(edges) - 2}")
    elif split == "quantile":
        q = torch.quantile(d.flatten()[:: max(1, d.numel() // 400_000)], torch.linspace(0, 1, k + 1))
        edges = q.tolist()
    else:
        edges = [i / k for i in range(k + 1)]
    edges[0], edges[-1] = 0.0, 1.0 + 1e-6
    out, centres = [], []
    s = max(softness, 1e-4)
    for i in range(k):
        lo, hi = edges[i], edges[i + 1]
        alpha = torch.ones_like(d) if i == 0 else ((d - (lo - s)) / (2 * s)).clamp(0, 1)
        alpha = alpha * alpha * (3 - 2 * alpha)
        valid = (d < hi + s).float()[None] if i < k - 1 else torch.ones_like(d)[None]
        col = pull_push(rgb, valid) if i < k - 1 else rgb
        if plate is not None and i < k - 1:
            cover = ((d - (hi - s)) / (2 * s)).clamp(0, 1) * pm
            col = col * (1 - cover) + pl * cover
        out.append(torch.cat([col.clamp(0, 1), alpha[None]], 0).permute(1, 2, 0).numpy())
        centres.append((lo + min(hi, 1.0)) / 2)
    return out, centres
