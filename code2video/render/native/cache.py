from __future__ import annotations

import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

import numpy as np
import skia
from PIL import Image

MB = 1 << 20
FULL_SIZE = 0.9999


class LRU:
    def __init__(self, budget: int):
        self.budget = budget
        self.used = 0
        self._d: OrderedDict[Any, tuple[Any, int]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key, make: Callable[[], tuple[Any, int]]):
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key][0]
        value, size = make()
        with self._lock:
            if key not in self._d:
                self._d[key] = (value, size)
                self.used += size
            while self.used > self.budget and len(self._d) > 1:
                _, (_, s) = self._d.popitem(last=False)
                self.used -= s
        return value

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self.used = 0


MEDIA = LRU(512 * MB)


def _file_key(path: str | Path) -> tuple:
    st = os.stat(path)
    return (str(path), st.st_size, st.st_mtime_ns)


def image_file(path: str | Path) -> skia.Image:
    def make():
        pil = Image.open(path)
        pil = pil.convert("RGBA")
        img = skia.Image.fromarray(np.asarray(pil), colorType=skia.ColorType.kRGBA_8888_ColorType,
                                   alphaType=skia.AlphaType.kUnpremul_AlphaType)
        return img, pil.width * pil.height * 4
    return MEDIA.get(("file", *_file_key(path)), make)


def draw_picture(canvas: skia.Canvas, img: skia.Image, rect: skia.Rect, paint: skia.Paint | None = None) -> None:
    m = canvas.getTotalMatrix()
    m.preScale(rect.width() / img.width(), rect.height() / img.height())
    small = m.getMinScale() < FULL_SIZE
    if small:
        img = MEDIA.get(("mips", img.uniqueID()), lambda: (img.withDefaultMipmaps(), img.width() * img.height() * 16 // 3))
    mips = skia.MipmapMode.kLinear if small else skia.MipmapMode.kNone
    canvas.drawImageRect(img, rect, skia.SamplingOptions(skia.FilterMode.kLinear, mips), paint)
