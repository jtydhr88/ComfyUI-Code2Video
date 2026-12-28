from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image

AUDIO_RATE = 48000
BANDS, BAND_THREADS = 32, 4


def fps_fraction(fps: float) -> Fraction:
    return Fraction(str(fps)).limit_denominator(1001)


def eight(frame: np.ndarray) -> np.ndarray:
    return frame if frame.dtype == np.uint8 else np.clip(np.rint(frame), 0, 255).astype(np.uint8)


class _ArraySource:
    def __init__(self, data: np.ndarray):
        self.data = np.asarray(data, np.float32)
        self.pos = 0

    def read(self, n: int) -> np.ndarray:
        out = self.data[:, self.pos:self.pos + n]
        self.pos += out.shape[1]
        return out


BT709 = (np.array([[0.2126, 0.7152, 0.0722], [-0.1146, -0.3854, 0.5], [0.5, -0.4542, -0.0458]], np.float32)
         * np.array([[219], [56], [56]], np.float32) / 255)


def _dithered_yuv420(rgb: np.ndarray, noise: list[np.ndarray], pool: ThreadPoolExecutor) -> av.VideoFrame:
    h, w = rgb.shape[:2]
    frame = av.VideoFrame(w, h, "yuv420p")
    planes = [np.empty((p.height, p.line_size), np.uint8) for p in frame.planes]

    def convert(k: int) -> None:
        a, b = h // 2 * k // BANDS, h // 2 * (k + 1) // BANDS
        x = rgb[2 * a:2 * b, :, :3].astype(np.float32)
        q = x[0::2, 0::2] + x[1::2, 0::2] + x[0::2, 1::2] + x[1::2, 1::2]
        planes[0][2 * a:2 * b, :w] = np.clip(x @ BT709[0] + 16.5 + noise[0][2 * a:2 * b], 0, 255)
        for i in (1, 2):
            planes[i][a:b, :w // 2] = np.clip(q @ BT709[i] + 128.5 + noise[i][a:b], 0, 255)
    list(pool.map(convert, range(BANDS)))
    for p, buf in zip(frame.planes, planes):
        p.update(buf)
    return frame


BLEED = 16
WEBM_CRF = 6


def bled(rgba: np.ndarray, pool: ThreadPoolExecutor) -> np.ndarray:
    h, w = rgba.shape[:2]
    sh, sw = max(1, h // BLEED), max(1, w // BLEED)
    small, out = np.zeros((sh, sw, 4), np.uint8), np.zeros_like(rgba)

    def shrink(k: int) -> None:
        a, b = sh * k // BANDS, sh * (k + 1) // BANDS
        top, bottom = a * h / sh, b * h / sh
        rows = rgba[int(top):math.ceil(bottom)]
        if a < b and rows[..., 3].any():
            small[a:b] = Image.fromarray(rows).resize((sw, b - a), Image.BOX, box=(0, top - int(top), w, bottom - int(top)))

    def fill(k: int) -> None:
        a, b = h * k // BANDS, h * (k + 1) // BANDS
        top, bottom = a * sh / h, b * sh / h
        if a == b or not (rgba[a:b, :, 3].any() or small[max(0, int(top) - 1):int(bottom) + 2, :, 3].any()):
            return
        near, own = Image.fromarray(small).resize((w, b - a), Image.BILINEAR, box=(0, top, sw, bottom)), Image.fromarray(rgba[a:b])
        alpha = own.getchannel("A")
        near.paste(own, mask=alpha.point([0] + [255] * 255))
        near.putalpha(alpha)
        out[a:b] = near
    list(pool.map(shrink, range(BANDS)))
    list(pool.map(fill, range(BANDS)))
    return out


class VideoWriter:
    def __init__(self, path: str | Path, width: int, height: int, fps: float, *,
                 audio_data: np.ndarray | None = None, crf: int = 18, preset: str = "medium", dither: bool = False,
                 transparent: bool = False):
        self.path = str(path)
        self.fps = fps_fraction(fps)
        self.width, self.height = width, height
        self.transparent = transparent
        self.container = av.open(self.path, "w", format="webm") if transparent else \
            av.open(self.path, "w", format="mp4", container_options={"movflags": "+faststart"})
        self.video = self.container.add_stream("libvpx-vp9" if transparent else "libx264", rate=self.fps)
        self.video.width, self.video.height = width, height
        self.video.pix_fmt = "yuva420p" if transparent else "yuv420p"
        self.time_base = 1 / self.fps
        self.video.time_base = self.time_base
        self.video.codec_context.options = {
            "crf": str(crf), "preset": preset,
            "x264-params": "colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off",
            **({"tune": "grain"} if dither else {})}
        if transparent:
            fast, cc = preset == "veryfast", self.video.codec_context
            cc.bit_rate = 0
            cc.colorspace = cc.color_primaries = cc.color_trc = cc.color_range = 1
            cc.options = {"crf": str(crf + WEBM_CRF), "row-mt": "1", "auto-alt-ref": "0",
                          "deadline": "realtime" if fast else "good", "cpu-used": "8" if fast else "4"}
        self.noise = self.pending = None
        self.pool = ThreadPoolExecutor(BAND_THREADS, thread_name_prefix="c2v-bands")
        self.encoder = ThreadPoolExecutor(1, thread_name_prefix="c2v-encoder")
        if dither and not transparent:
            rng = np.random.default_rng(0)
            self.noise = [rng.random(s, np.float32) - rng.random(s, np.float32)
                          for s in ((height, width), (height // 2, width // 2), (height // 2, width // 2))]
        self.audio = None
        if audio_data is not None:
            self.source = _ArraySource(audio_data)
            self.audio = self.container.add_stream("libopus" if transparent else "aac", rate=AUDIO_RATE)
            self.audio.layout = "stereo"
            self.audio.bit_rate = 192000
        self.frames = 0
        self.audio_samples = 0

    def write(self, rgb: np.ndarray) -> None:
        rgb = eight(rgb)
        if self.transparent:
            frame = av.VideoFrame.from_ndarray(bled(rgb, self.pool), format="rgba")
            frame = frame.reformat(format="yuva420p", dst_colorspace="ITU709", dst_color_range="MPEG")
        elif self.noise is None:
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(rgb[..., :3]), format="rgb24")
            frame = frame.reformat(format="yuv420p", dst_colorspace="ITU709", dst_color_range="MPEG")
        else:
            frame = _dithered_yuv420(rgb, self.noise, self.pool)
        frame.pts = self.frames
        frame.time_base = self.time_base
        self.frames += 1
        self._encoded()
        self.pending = self.encoder.submit(self._encode, frame, self.frames)

    def _encode(self, frame: av.VideoFrame, frames: int) -> None:
        self.container.mux(self.video.encode(frame))
        if self.audio:
            self._audio_until(self._target_samples(frames))

    def _encoded(self) -> None:
        if self.pending:
            self.pending.result()

    def _target_samples(self, frames: int) -> int:
        return round(frames * AUDIO_RATE / self.fps)

    def _audio_until(self, target: int) -> None:
        size = self.audio.codec_context.frame_size or 1024
        while self.audio_samples < target:
            n = min(size, target - self.audio_samples)
            if target - self.audio_samples < size and n < size and not self._final:
                return
            part = self.source.read(n)
            data = np.zeros((2, n), np.float32)
            data[:, :part.shape[1]] = part
            got = av.AudioFrame.from_ndarray(data, format="fltp", layout="stereo")
            got.sample_rate = AUDIO_RATE
            got.pts = self.audio_samples
            got.time_base = Fraction(1, AUDIO_RATE)
            self.container.mux(self.audio.encode(got))
            self.audio_samples += got.samples

    _final = False

    def close(self) -> None:
        try:
            self._encoded()
            self.container.mux(self.video.encode(None))
            if self.audio:
                self._final = True
                self._audio_until(self._target_samples(self.frames))
                self.container.mux(self.audio.encode(None))
        finally:
            self._release()

    def abort(self) -> None:
        try:
            self._release()
        finally:
            Path(self.path).unlink(missing_ok=True)

    def _release(self) -> None:
        self.encoder.shutdown()
        self.pool.shutdown()
        self.container.close()
