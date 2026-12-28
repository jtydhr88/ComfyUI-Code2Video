from __future__ import annotations

import base64
import io
from typing import Callable

import numpy as np
from PIL import Image

from .page import Page

CHANNELS = {False: "RGB", True: "RGBA"}
QUALITY = {"png": {}, "jpeg": {"quality": 95}}


def _decode_image(data: bytes, alpha: bool) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert(CHANNELS[alpha]))


class Screenshot:
    def __init__(self, fmt: str = "png"):
        self.name = f"screenshot-{fmt}"
        self.params = {"format": fmt, "fromSurface": True, "captureBeyondViewport": False, "optimizeForSpeed": True,
                       **QUALITY[fmt]}

    async def fetch(self, page: Page, alpha: bool = False) -> Callable[[], np.ndarray]:
        r = await page.send("Page.captureScreenshot", self.params)
        raw = base64.b64decode(r["data"])
        return lambda: _decode_image(raw, alpha)
