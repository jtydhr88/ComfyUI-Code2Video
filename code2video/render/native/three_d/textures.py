from __future__ import annotations

import numpy as np
import torch
ROWS = 256


class Table:
    def __init__(self, A, raw: torch.Tensor, srgb: bool = False):
        values = torch.from_numpy(np.arange(256, dtype=np.float32) / 255).to(A.device)
        self.raw, self.values = raw, A.srgb_to_linear(values) if srgb else values

    def __getitem__(self, at):
        return self.values[self.raw[at].int()]


class Packed:
    def __init__(self, base: Table, rest: torch.Tensor):
        self.base, self.rest, self.size = base, rest, base.raw.shape[0]

    def __getitem__(self, at):
        return torch.where((at < self.size)[:, None], self.base[at.clamp(max=self.size - 1)],
                           self.rest[(at - self.size).clamp(min=0)])


class Levels:
    def __init__(self, A, raw: torch.Tensor, srgb: bool):
        self.A = A
        self.height, self.width, channels = raw.shape
        self.base = Table(A, raw.reshape(-1, channels), srgb)
        self.stored = None

    def __len__(self):
        return max(self.height, self.width).bit_length()

    def __getitem__(self, index):
        assert index == 0
        return self.base, self.height, self.width

    def half(self) -> torch.Tensor:
        rows = ROWS if self.height % 2 == 0 else self.height
        out = []
        for r in range(0, self.height, rows):
            above = self.base[slice(r * self.width, (r + rows) * self.width)].reshape(-1, self.width, 3).permute(2, 0, 1)[None]
            size = (max(above.shape[2] // 2, 1), max(self.width // 2, 1))
            out.append(torch.nn.functional.interpolate(above, size=size, mode="area")[0].permute(1, 2, 0))
        return torch.cat(out)

    def packed(self):
        if self.stored is None:
            if len(self) == 1:
                rest, starts, heights, widths = self.base[slice(None)], *(torch.zeros(0, dtype=torch.long, device=self.A.device),) * 3
            else:
                rest, starts, heights, widths = self.A.MipTextures(self.A.device).levels(self.half()).packed()
            first = lambda n, t: torch.cat([t.new_tensor([n]), t])  # noqa: E731
            self.stored = (Packed(self.base, rest), first(0, starts + self.height * self.width), first(self.height, heights),
                           first(self.width, widths))
        return self.stored


class Texture:
    def __init__(self, read, image: np.ndarray | None = None, alpha: np.ndarray | None = None, device=None):
        self.read, self.alpha, self.mips = read, alpha, {}
        self.raw = None if image is None else torch.from_numpy(image).to(device)

    def levels(self, A, srgb: bool):
        if srgb not in self.mips:
            if self.raw is None:
                self.raw = torch.from_numpy(self.read()).to(A.device)
            self.mips[srgb] = Levels(A, self.raw, srgb)
        return self.mips[srgb]


def sampler(A):
    s = A.MipTextures(A.device)
    s.levels = lambda texture, srgb=False: texture.levels(A, srgb)
    return s
