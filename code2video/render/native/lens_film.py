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
FLAT = 100
FULL, KNEE = 0.5, 3.0
OWN_COLOUR = 0.25
CRISP, WIDE = 0.5, 1.5
UNLIKE, REACH, AT_ONCE = 0.02, 5, 1 << 17
AT_REST = {"exposure": 0, "glare": 0, "softness": 0, "chromatic_aberration": 0, "distortion": 0, "vignette": 0, "halation": 0, "contrast": 1,
           "shadows": 0, "highlights": 0, "grain": 0, "tone_mapping": "scene"}


def rests(p: dict) -> bool:
    return all(p[k] == v for k, v in AT_REST.items())


def decode(c):
    return torch.where(c <= 0.04045, c / 12.92, ((c.clamp_min(0) + 0.055) / 1.055) ** 2.4)


def blurred(img, sigma: float):
    if sigma < 0.2:
        return img
    h, w = img.shape[-2:]
    sigma = min(sigma, FLAT * max(h, w))
    k = 2 ** max(int(math.log2(min(max(sigma, 1.0) / 3, max(h, w)))), 0)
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
    return noise / noise.square().mean().sqrt().clamp_min(1e-6)


def reach(p: dict) -> float:
    return max(p["glare_size"] if p["glare"] > 0 else 0, 1.5 * p["halation_size"] if p["halation"] > 0 else 0, 3 * p["softness"])


def tensor(img: np.ndarray, dev):
    return torch.from_numpy(np.ascontiguousarray(img)).to(dev).float().permute(2, 0, 1)[None]


def to_light(img):
    a = img[:, 3:].clamp(0, 1)
    return torch.cat([decode(img[:, :3] / a.clamp_min(1e-6)) * a, a], 1)


def to_screen(light, how: str):
    a = light[:, 3:].clamp(0, 1)
    c = encode(tone((light[:, :3] / a.clamp_min(1e-6)).movedim(1, -1), how, 1.0)).movedim(-1, 1)
    return torch.cat([torch.where(a > 0, c * a, 0), a], 1)


def rough(shown, light, scene: str):
    off = ((shown - to_screen(light, scene)).abs().amax(1, keepdim=True) > UNLIKE).to(shown.dtype)
    return F.max_pool2d(off, 2 * REACH + 1, 1, REACH)


def filmed(light, owns: list, p: dict, height: float, frame: int, pad: int) -> list:
    h, w = light.shape[-2:]
    haze = scattered(light, p["glare_size"] * height) * p["glare"] if p["glare"] > 0 else 0
    gain = 2 ** p["exposure"] / (1 + p["vignette"] * places(h, w, pad, light.device)[2]) ** 2
    glow = 0
    if p["halation"] > 0:
        lum = ((light * (1 - p["glare"]) + haze)[:, :3] * gain).mean(1, keepdim=True)
        tint = torch.tensor(color_lin(p["halation_color"]), device=light.device, dtype=light.dtype)[None, :, None, None]
        glow = scattered(lum * lum / (1 + lum), p["halation_size"] * height) * p["halation"] * tint
    noise = 2 ** (p["grain"] * grains(h, w, p["grain_size"] * height, frame, light.device)) if p["grain"] > 0 else 1
    out = []
    for own in owns:
        own = own * (1 - p["glare"]) + haze
        c, a = own[:, :3] * gain + glow, own[:, 3:].clamp(0, 1)
        a = torch.maximum(a, c.amax(1, keepdim=True).clamp(max=1)) if p["glare"] > 0 or p["halation"] > 0 else a
        c = c / a.clamp_min(1e-6)
        if (p["contrast"], p["shadows"], p["highlights"]) != (1, 0, 0):
            c = curve(c, p["contrast"], p["shadows"], p["highlights"])
        out.append(torch.cat([c * noise * a, a], 1))
    return out


def sides(shown, light, scene: str):
    screen = to_screen(light, scene)
    alike = ((shown - screen).abs() <= UNLIKE).all(1)[0]
    level = shown[0].sum(0)
    lights, covered = [light.clone(), light.clone()], torch.ones_like(light)
    h, w = light.shape[-2:]
    step = torch.arange(-REACH, REACH + 1, device=light.device)
    dy, dx = (d.reshape(-1) for d in torch.meshgrid(step, step, indexing="ij"))
    near = torch.argsort(dy * dy + dx * dx, stable=True)
    for part in torch.nonzero(~alike).split(AT_ONCE):
        y, x = part.unbind(1)
        ys, xs = (y[:, None] + dy[near]).clamp(0, h - 1), (x[:, None] + dx[near]).clamp(0, w - 1)
        here, sure, higher = shown[0][:, y, x], alike[ys, xs], level[ys, xs] > level[y, x][:, None] + UNLIKE
        ends = []
        for into, fits in zip(lights, (sure & higher, sure & ~higher)):
            k, found = fits.int().argmax(1, keepdim=True), fits.any(1)
            at = ys.gather(1, k)[:, 0], xs.gather(1, k)[:, 0]
            into[0][:, y, x] = torch.where(found, light[0][:, at[0], at[1]], light[0][:, y, x])
            ends.append(torch.where(found, shown[0][:, at[0], at[1]], screen[0][:, y, x]))
        apart = ends[0] - ends[1]
        covered[0][:, y, x] = ((here - ends[1]) * apart / (apart * apart).clamp_min(1e-6)).clamp(0, 1)
    return lights, covered


def developed(shown: np.ndarray, light: np.ndarray, p: dict, height: float, frame: int, scene: str, display: str, pad: int = 0, dev="cpu") -> np.ndarray:
    shown, light = tensor(shown, dev), to_light(tensor(light, dev))
    edges, radius = rough(shown, light, scene), p["softness"] * height
    if p["distortion"] or p["chromatic_aberration"]:
        light, shown, edges = (through_lens(x, p["distortion"], p["chromatic_aberration"], pad) for x in (light, shown, edges.expand(-1, 4, -1, -1)))
        edges = edges.amax(1, keepdim=True).clamp(max=1)
        shown = torch.lerp(to_screen(light, scene), shown, edges)
    if radius > 0:
        light = blurred(light, radius)
        near = to_screen(blurred(to_light(shown), radius), "none")
        shown = torch.lerp(to_screen(light, scene), near, edges * min(max((WIDE - radius) / (WIDE - CRISP), 0), 1))
    owns, covered = sides(shown, light, scene)
    changes = [to_screen(after, display) - to_screen(own, scene) for own, after in zip(owns, filmed(light, owns, p, height, frame, pad))]
    out = shown + torch.lerp(changes[1], changes[0], covered)
    a = out[:, 3:].clamp(0, 1)
    return torch.cat([torch.minimum(out[:, :3].clamp_min(0), a), a], 1)[0].permute(1, 2, 0).half().cpu().numpy()
