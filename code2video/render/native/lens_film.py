from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn.functional as F

from .three_d.rc_post import encode, tone
from .three_d.scene import color_lin

MIDDLE = 0.18
SPREAD = ((0.125, 0.4), (0.25, 0.3), (0.5, 0.2), (1.0, 0.1))
BARREL = 0.35
FULL, KNEE = 0.5, 3.0
OWN_COLOUR = 0.25


def decode(c):
    return torch.where(c <= 0.04045, c / 12.92, ((c.clamp_min(0) + 0.055) / 1.055) ** 2.4)


def blurred(img, sigma: float):
    if sigma < 0.2:
        return img
    k = 2 ** max(int(math.log2(max(sigma, 1.0) / 3)), 0)
    h, w = img.shape[-2:]
    small = F.avg_pool2d(F.pad(img, (0, -w % k, 0, -h % k), mode="replicate"), k) if k > 1 else img
    s = sigma / k
    r = max(math.ceil(3 * s), 1)
    x = torch.arange(-r, r + 1, device=img.device, dtype=img.dtype)
    weights = torch.exp(-0.5 * (x / s) ** 2)
    weights = (weights / weights.sum()).expand(img.shape[1], 1, 1, -1)
    small = F.conv2d(F.pad(small, (r, r, 0, 0), mode="replicate"), weights, groups=img.shape[1])
    small = F.conv2d(F.pad(small, (0, 0, r, r), mode="replicate"), weights.transpose(2, 3), groups=img.shape[1])
    return F.interpolate(small, scale_factor=k, mode="bilinear", align_corners=False)[..., :h, :w] if k > 1 else small


def scattered(img, reach: float):
    return sum(blurred(img, reach * size / 2) * share for size, share in SPREAD)


def places(h: int, w: int, pad: int, dev):
    y = (torch.arange(h, device=dev) + 0.5 - pad) / (h - 2 * pad) * 2 - 1
    x = (torch.arange(w, device=dev) + 0.5 - pad) / (w - 2 * pad) * 2 - 1
    y, x = torch.meshgrid(y, x, indexing="ij")
    aspect = (w - 2 * pad) / (h - 2 * pad)
    return x, y, (x * x * aspect * aspect + y * y) / (aspect * aspect + 1), aspect


def through_lens(img, bend: float, fringe: float, pad: int):
    h, w = img.shape[-2:]
    x, y, r2, aspect = places(h, w, pad, img.device)
    k = BARREL * bend
    fit = 1 + k if k > 0 else 1 + k * min(aspect * aspect, 1) / (aspect * aspect + 1)
    apart = fringe / math.hypot(aspect, 1)
    out = []
    for channel, scale in ((0, 1 - 2 * apart), (1, 1 - apart), (2, 1.0), (3, 1 - apart)):
        zoom = (1 + k * r2) / fit * scale
        at = torch.stack([x * zoom * (w - 2 * pad) / w, y * zoom * (h - 2 * pad) / h], -1)
        out.append(F.grid_sample(img[:, channel:channel + 1], at[None], mode="bicubic", padding_mode="border", align_corners=False))
    return torch.cat(out, 1).clamp_min(0)


def curve(c, contrast: float, shadows: float, highlights: float):
    stops = torch.log2(c.clamp_min(1e-6) / MIDDLE)
    far = stops * stops / (stops * stops + KNEE * KNEE)
    return MIDDLE * 2 ** (contrast * stops + torch.where(stops < 0, shadows * far, highlights * far)) * (c > 0)


def grains(h: int, w: int, size: float, frame: int, dev):
    noise = torch.randn((1, 3, h, w), generator=torch.Generator().manual_seed(frame)).to(dev)
    noise = blurred(noise, size / 2.5)
    noise = math.sqrt(1 - OWN_COLOUR) * noise[:, :1] + math.sqrt(OWN_COLOUR) * noise
    return noise / noise.std().clamp_min(1e-6)


def reach(p: dict) -> float:
    return max(p["glare_size"] if p["glare"] > 0 else 0, 1.5 * p["halation_size"] if p["halation"] > 0 else 0, 3 * p["softness"])


def developed(img: np.ndarray, p: dict, height: float, frame: int, display: str, pad: int = 0, dev="cpu") -> np.ndarray:
    whole = torch.from_numpy(np.ascontiguousarray(img, np.float32)).to(dev)
    a = whole[..., 3:].clamp(0, 1)
    light = torch.cat([decode(whole[..., :3] / a.clamp_min(1e-6)) * a, a], -1).permute(2, 0, 1)[None]
    if p["distortion"] or p["chromatic_aberration"]:
        light = through_lens(light, p["distortion"], p["chromatic_aberration"], pad)
    light = blurred(light, p["softness"] * height)
    if p["glare"] > 0:
        light = light * (1 - p["glare"]) + scattered(light, p["glare_size"] * height) * p["glare"]
    c, a = light[:, :3], light[:, 3:].clamp(0, 1)
    c = c * 2 ** p["exposure"]
    if p["vignette"] > 0:
        c = c / (1 + p["vignette"] * places(*c.shape[-2:], pad, dev)[2]) ** 2
    if p["halation"] > 0:
        lum = c.mean(1, keepdim=True)
        glow = scattered(lum * lum / (1 + lum), p["halation_size"] * height)
        c = c + glow * p["halation"] * torch.tensor(color_lin(p["halation_color"]), device=dev, dtype=c.dtype)[None, :, None, None]
    a = torch.maximum(a, c.amax(1, keepdim=True).clamp(max=1)) if p["glare"] > 0 or p["halation"] > 0 else a
    c = c / a.clamp_min(1e-6)
    if (p["contrast"], p["shadows"], p["highlights"]) != (1, 0, 0):
        c = curve(c, p["contrast"], p["shadows"], p["highlights"])
    if p["grain"] > 0:
        c = c * 2 ** (p["grain"] * grains(*c.shape[-2:], p["grain_size"] * height, frame, dev))
    c = encode(tone(c[0].permute(1, 2, 0), display, 1.0))
    a = a[0].permute(1, 2, 0)
    return torch.cat([torch.where(a > 0, c * a, 0), a], -1).half().cpu().numpy()
