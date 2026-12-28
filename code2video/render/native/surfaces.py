from __future__ import annotations

import atexit
import sys
import threading
from contextlib import contextmanager

import numpy as np
import skia

RASTERS = ("auto", "gpu", "cpu")
SURFACE_PROPS = skia.SurfaceProps(0, skia.PixelGeometry.kUnknown_PixelGeometry)
MAX_SIDE = 8192
GPU_CACHE_BYTES = 512 << 20
EIGHT, HALF = skia.ColorType.kRGBA_8888_ColorType, skia.ColorType.kRGBA_F16_ColorType
_tls = threading.local()
_contexts: list[skia.GrDirectContext] = []


@atexit.register
def _abandon_contexts() -> None:
    for gr in _contexts:
        gr.abandonContext()


def default_raster() -> str:
    return "gpu" if sys.platform == "win32" else "cpu"


def gpu_context() -> skia.GrDirectContext:
    if getattr(_tls, "gr", None) is None:
        if getattr(_tls, "failed", None):
            raise RuntimeError(_tls.failed)
        try:
            import moderngl
            _tls.gl = moderngl.create_standalone_context()
            gr = skia.GrDirectContext.MakeGL()
            if gr is None:
                raise RuntimeError("Skia could not use the OpenGL context")
            gr.setResourceCacheLimit(GPU_CACHE_BYTES)
            _contexts.append(gr)
            _tls.gr = gr
        except Exception as e:
            _tls.failed = f"no GPU raster: {type(e).__name__}: {e}"
            if sys.platform != "win32":
                _tls.failed += " (the GPU raster is set up for Windows only; use raster 'cpu')"
            raise RuntimeError(_tls.failed) from e
    return _tls.gr


class Raster:
    def __init__(self, raster: str = "auto"):
        if raster not in RASTERS:
            raise ValueError(f"raster must be one of {RASTERS}, got {raster!r}")
        self.gr = None
        self.deep = False
        self.note = ""
        want = default_raster() if raster == "auto" else raster
        if want == "gpu":
            try:
                self.gr = gpu_context()
            except RuntimeError as e:
                if raster == "gpu":
                    raise
                self.note = f"{e}; drawing on the CPU (slow with skia-python on Windows)" if sys.platform == "win32" \
                    else str(e)
        self.kind = "gpu" if self.gr is not None else "cpu"

    @contextmanager
    def floats(self, on: bool):
        was, self.deep = self.deep, self.deep or on
        try:
            yield
        finally:
            self.deep = was

    def surface(self, w: int, h: int, color=None) -> skia.Surface:
        w, h, color = max(1, int(w)), max(1, int(h)), color or (HALF if self.deep else EIGHT)
        if max(w, h) > MAX_SIDE:
            raise ValueError(f"surface {w}x{h} is larger than {MAX_SIDE} px on a side")
        info = skia.ImageInfo.Make(w, h, color, skia.AlphaType.kPremul_AlphaType)
        if self.gr is not None:
            s = skia.Surface.MakeRenderTarget(self.gr, skia.Budgeted.kYes, info, 0, skia.kTopLeft_GrSurfaceOrigin,
                                              SURFACE_PROPS)
            if s is not None:
                return s
        return skia.Surface.MakeRaster(info, 0, SURFACE_PROPS)

    def flush(self) -> None:
        if self.gr is not None:
            self.gr.flushAndSubmit(skia.GrSyncCpu.kYes)

    def read(self, surface: skia.Surface, straight: bool = False) -> np.ndarray:
        self.flush()
        alpha = skia.AlphaType.kUnpremul_AlphaType if straight else skia.AlphaType.kPremul_AlphaType
        got = surface.makeImageSnapshot().toarray(colorType=HALF if self.deep else EIGHT, alphaType=alpha)
        return got.astype(np.float32) * 255 if self.deep else got


def image_from_array(a: np.ndarray, premultiplied: bool = True) -> skia.Image:
    a = np.ascontiguousarray(a if a.dtype == np.uint8 else a.astype(np.float16, copy=False))
    if a.ndim == 3 and a.shape[2] == 3:
        a = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], axis=2)
    return skia.Image.fromarray(a, colorType=EIGHT if a.dtype == np.uint8 else HALF,
                                alphaType=skia.AlphaType.kPremul_AlphaType if premultiplied
                                else skia.AlphaType.kUnpremul_AlphaType)


def to_array(img: skia.Image) -> np.ndarray:
    return img.toarray(colorType=HALF if img.colorType() == HALF else EIGHT, alphaType=skia.AlphaType.kPremul_AlphaType)
