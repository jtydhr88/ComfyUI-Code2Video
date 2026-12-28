from __future__ import annotations

from io import BytesIO

import numpy as np
import pygfx as gfx
import wgpu
from PIL import Image
from pygfx.renderers.wgpu.engine.mipmapsutil import generate_texture_mipmaps
from pygfx.renderers.wgpu.engine.shared import get_shared

from .pictures import digest, shared

STRIP = 16 << 20


class FileTexture(gfx.Texture):
    def __init__(self, raw, colorspace: str, mipmaps: bool):
        with Image.open(BytesIO(raw)) as im:
            size = im.size
        super().__init__(dim=2, size=size, format="4xu1", colorspace=colorspace, generate_mipmaps=mipmaps,
                         usage=wgpu.TextureUsage.COPY_DST)
        self.raw = raw

    def _gfx_get_chunk_descriptions(self):
        if self.raw is not None:
            self.send()
            self.raw = None
        return []

    def send(self) -> None:
        queue = get_shared().device.queue
        with Image.open(BytesIO(self.raw)) as im:
            w, h = im.size
            rows = max(STRIP // (w * 4), 1)
            for y in range(0, h, rows):
                strip = np.asarray(im.crop((0, y, w, min(y + rows, h))).convert("RGBA"))
                queue.write_texture({"texture": self._wgpu_object, "origin": (0, y, 0), "mip_level": 0}, strip,
                                    {"bytes_per_row": w * 4, "rows_per_image": len(strip)}, (w, len(strip), 1))
                queue.submit([])
                queue.on_submitted_work_done_async().sync_wait()
        if self.generate_mipmaps:
            generate_texture_mipmaps(self)


class SentOnce(gfx.Texture):
    def _gfx_get_chunk_data(self, offset, size, pad_value=0.0):
        data = super()._gfx_get_chunk_data(offset, size, pad_value)
        self._data = self._view = None
        return data


def file_texture(raw, colorspace: str = "srgb", mipmaps: bool = True) -> FileTexture:
    return shared((digest(raw), colorspace, mipmaps), lambda: FileTexture(raw, colorspace, mipmaps))
