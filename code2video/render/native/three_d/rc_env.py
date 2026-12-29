from __future__ import annotations

import math

import numpy as np

from .environment import env_irradiance, load_env

ROWS = 256


class Between:
    def __init__(self, a: EnvMap, b: EnvMap, blend: float):
        self.a, self.b, self.blend, self.levels = a, b, blend, a.levels
        self.finer = math.log2(b.levels[0].shape[-1] / a.levels[0].shape[-1])

    def irradiance(self, n):
        return self.a.irradiance(n).lerp(self.b.irradiance(n), self.blend)

    def sample(self, d, lod=None):
        return self.a.sample(d, lod).lerp(self.b.sample(d, None if lod is None else lod + self.finer), self.blend)


class EnvMap:
    def __init__(self, path: str, rotation: float, dev):
        import torch
        rgba = load_env(path)
        lin = torch.empty((*rgba.shape[:2], 3), device=dev)
        for r in range(0, len(rgba), ROWS):
            img = torch.from_numpy(rgba[r:r + ROWS, :, :3].astype(np.float32) / 255).to(dev)
            lin[r:r + ROWS] = torch.where(img <= 0.04045, img / 12.92, ((img + 0.055) / 1.055) ** 2.4)
        self.levels = [lin.permute(2, 0, 1)[None]]
        while min(self.levels[-1].shape[-2:]) > 1:
            self.levels.append(torch.nn.functional.avg_pool2d(self.levels[-1], 2))
        self.rotation = math.radians(rotation)
        irr = env_irradiance(rgba, rotation).astype(np.float32)
        self.a = torch.from_numpy(irr[:, 0].copy()).to(dev)
        self.M = torch.from_numpy(irr[:, 1:].copy()).to(dev)

    def irradiance(self, n):
        return (self.a + n @ self.M.T).clamp_min(0)

    def sample(self, d, lod=None):
        import torch
        c, s = math.cos(self.rotation), math.sin(self.rotation)
        dx = d[:, 0] * c - d[:, 2] * s
        dz = d[:, 0] * s + d[:, 2] * c
        u = torch.atan2(dz, dx) / (2 * math.pi) + 0.5
        v = torch.asin(d[:, 1].clamp(-1, 1)) / math.pi + 0.5
        grid = torch.stack([u * 2 - 1, (1 - v) * 2 - 1], -1).view(1, 1, -1, 2)

        def at(i):
            return torch.nn.functional.grid_sample(self.levels[i], grid, mode="bilinear", padding_mode="border",
                                                   align_corners=False)[0, :, 0].t()
        if lod is None:
            return at(0)
        lod = lod.clamp(0, len(self.levels) - 1)
        out = torch.zeros((d.shape[0], 3), device=d.device)
        lo = lod.floor().long()
        fr = (lod - lo)[:, None]
        for i in range(len(self.levels)):
            m0, m1 = lo == i, lo + 1 == i
            if bool(m0.any() | m1.any()):
                col = at(i)
                out = out + torch.where(m0[:, None], col * (1 - fr), 0) + torch.where(m1[:, None], col * fr, 0)
        return out
