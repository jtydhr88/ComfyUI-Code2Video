from __future__ import annotations

import math
from functools import lru_cache

from .pass_wgsl import BOKEH_LEAST, BOKEH_MOST, BOKEH_TAP


# ---- tone mapping (three's tonemapping_pars_fragment, as the pygfx worker's TONE_WGSL) --------------------------------

def _m(rows, dev):
    import torch
    return torch.tensor(rows, dtype=torch.float32, device=dev)


def tone(c, mode: str, e: float):
    import torch
    dev = c.device
    if mode == "open":
        return c * e
    if mode == "linear":
        return (c * e).clamp(0, 1)
    if mode == "reinhard":
        c = c * e
        return (c / (1 + c)).clamp(0, 1)
    if mode == "cineon":
        c = (c * e - 0.004).clamp_min(0)
        return ((c * (6.2 * c + 0.5)) / (c * (6.2 * c + 1.7) + 0.06)) ** 2.2
    if mode == "aces":
        i = _m([[0.59719, 0.35458, 0.04823], [0.07600, 0.90834, 0.01566], [0.02840, 0.13383, 0.83777]], dev)
        o = _m([[1.60475, -0.53108, -0.07367], [-0.10208, 1.10813, -0.00605], [-0.00327, -0.07276, 1.07602]], dev)
        c = (c * e / 0.6) @ i.T
        c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081)
        return (c @ o.T).clamp(0, 1)
    if mode == "neutral":
        c = c * e
        x = c.amin(-1, keepdim=True)
        c = c - torch.where(x < 0.08, x - 6.25 * x * x, torch.full_like(x, 0.04))
        peak = c.amax(-1, keepdim=True)
        d = 0.24
        npk = 1 - d * d / (peak + d - 0.76)
        g = 1 - 1 / (0.15 * (peak - npk) + 1)
        comp = c * (npk / peak.clamp_min(1e-9))
        comp = comp + (npk - comp) * g
        return torch.where(peak < 0.76, c, comp)
    if mode == "agx":
        to2020 = _m([[0.6274, 0.3293, 0.0433], [0.0691, 0.9195, 0.0113], [0.0164, 0.0880, 0.8956]], dev)
        from2020 = _m([[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]], dev)
        inset = _m([[0.856627153315983, 0.0951212405381588, 0.0482516061458583],
                    [0.137318972929847, 0.761241990602591, 0.101439036467562],
                    [0.11189821299995, 0.0767994186031903, 0.811302368396859]], dev)
        outset = _m([[1.1271005818144368, -0.11060664309660323, -0.016493938717834573],
                     [-0.1413297634984383, 1.157823702216272, -0.016493938717834257],
                     [-0.14132976349843826, -0.11060664309660294, 1.2519364065950405]], dev)
        c = (c * e) @ to2020.T @ inset.T
        c = ((torch.log2(c.clamp_min(1e-10)) + 12.47393) / 16.5).clamp(0, 1)
        x2 = c * c
        x4 = x2 * x2
        c = 15.5 * x4 * x2 - 40.14 * x4 * c + 31.96 * x4 - 6.868 * x2 * c + 0.4298 * x2 + 0.1191 * c - 0.00232
        c = (c @ outset.T).clamp_min(0) ** 2.2
        return (c @ from2020.T).clamp(0, 1)
    return c


def encode(c, top: float = 1.0):
    import torch
    c = c.clamp(0, top)
    return torch.where(c <= 0.0031308, c * 12.92, 1.055 * c.clamp_min(1e-8) ** (1 / 2.4) - 0.055)


@lru_cache(maxsize=64)
def untoned(shown: tuple, mode: str) -> list[float]:
    import torch
    from scipy.optimize import least_squares
    given = torch.tensor(shown, dtype=torch.float64)
    if mode in ("none", "linear"):
        return encode(given).tolist()
    want = encode(given.clamp(1e-6, 0.985)).numpy()

    def off(y):
        return encode(tone(torch.tensor(y).exp().float(), mode, 1.0).double()).numpy() - want
    starts = (given.clamp(1e-4, 0.8) * k for k in (1, 3, 12))
    found = min((least_squares(off, s.log().numpy(), bounds=(-16, 7), diff_step=1e-3) for s in starts), key=lambda r: r.cost)
    return encode(torch.tensor(found.x).exp(), math.inf).tolist()


def blur_ao(occ, depth, radius: float):
    import torch
    po = torch.nn.functional.pad(occ[None, None], (2, 2, 2, 2))[0, 0]
    pz = torch.nn.functional.pad(depth[None, None], (2, 2, 2, 2), value=float("inf"))[0, 0]
    H, W = occ.shape
    s, w = torch.zeros_like(occ), torch.zeros_like(occ)
    for dy in range(5):
        for dx in range(5):
            z = pz[dy:dy + H, dx:dx + W]
            k = (torch.isfinite(z) & ((z - depth).abs() <= 0.02 * depth.abs() + 0.1 * radius)).float()
            s += po[dy:dy + H, dx:dx + W] * k
            w += k
    return torch.where(torch.isfinite(depth), s / w.clamp_min(1), torch.zeros_like(occ))


def bokeh(img, depth, dof: dict, cam: dict):
    """three's BokehPass (BokehShader, MIT) on a premultiplied k x k buffer, an even disc of taps as wide as the blur of
    each pixel's depth, as the pygfx worker's: a tap nearer than the pixel counts only as far as its own blur reaches it,
    so a sharp subject does not bleed into the blurred background behind it; empty pixels sit at the far plane."""
    import torch
    H, W = depth.shape
    dev = img.device
    vz = -torch.where(torch.isinf(depth), torch.full_like(depth, cam["far"]), depth)
    blur_of = lambda z: ((dof["focus"] + z) * dof["aperture"]).clamp(-dof["maxblur"], dof["maxblur"])  # noqa: E731
    blur = blur_of(vz).abs()
    ys, xs = torch.meshgrid(torch.arange(H, device=dev), torch.arange(W, device=dev), indexing="ij")
    uv = torch.stack([(xs + 0.5) / W, (ys + 0.5) / H], -1)
    src = img.permute(2, 0, 1)[None]
    zsrc = vz[None, None]
    aspect = float(cam["aspect"])
    count = (math.pi * (0.4 * blur * W) ** 2 / BOKEH_TAP).ceil().clamp(BOKEH_LEAST, BOKEH_MOST)
    phi = torch.frac(52.9829189 * torch.frac(xs * 0.06711056 + ys * 0.00583715)) * 2 * math.pi
    acc = img.clone()
    wsum = torch.ones_like(depth)
    for i in range(1, int(count.max())):
        r = ((i + 0.5) / count).sqrt()
        th = phi + i * 2.39996323
        off = torch.stack([torch.cos(th), torch.sin(th) * aspect], -1) * (0.4 * blur * r)[..., None]
        g = ((uv + off) * 2 - 1)[None]
        zi = torch.nn.functional.grid_sample(zsrc, g, mode="nearest", padding_mode="border", align_corners=False)[0, 0]
        w = torch.where(zi <= vz + 1e-4, torch.ones_like(zi), (blur_of(zi).abs() / (blur * r).clamp_min(1e-6)).clamp(0, 1))
        w = w * (i < count)
        acc = acc + torch.nn.functional.grid_sample(src, g, mode="bilinear", padding_mode="border",
                                                    align_corners=False)[0].permute(1, 2, 0) * w[..., None]
        wsum = wsum + w
    return acc / wsum[..., None]
