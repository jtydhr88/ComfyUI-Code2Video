from __future__ import annotations

import shutil
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .encode import AUDIO_RATE, BAND_THREADS, bled, eight, fps_fraction

MASTERS = ("none", "prores", "png")
SIDE = {"prores": (".mov",), "png": ("", ".wav")}
CUES = ".vtt"


def files(video: Path, master: str) -> list[Path]:
    return [p for p in (video.with_suffix(s) for s in (*SIDE[master], CUES)) if p.exists()] if master != "none" else []


PNG_STEP, SWSCALE_STEP = 257, 256


def sixteen(frame: np.ndarray, step: int = PNG_STEP) -> np.ndarray:
    if frame.dtype == np.uint8:
        return frame.astype(np.uint16) * step
    return np.rint(np.clip(frame, 0, 255) * step).astype(np.uint16)


def pcm24(sound: np.ndarray, samples: int) -> np.ndarray:
    out = np.zeros((samples, 2), np.int32)
    part = sound[:, :samples].T
    out[:len(part)] = np.rint(np.clip(part, -1, 1) * (2 ** 23 - 1))
    return out


class ProRes:
    def __init__(self, path: Path, width: int, height: int, fps: float, sound: np.ndarray | None, transparent: bool):
        self.path, self.fps, self.transparent, self.sound = path, fps_fraction(fps), transparent, None
        self.pool = ThreadPoolExecutor(BAND_THREADS, thread_name_prefix="c2v-master")
        self.container = av.open(str(path), "w", format="mov")
        self.video = self.container.add_stream("prores_ks", rate=self.fps, options={
            "profile": "4444" if transparent else "hq", "vendor": "apl0", "alpha_bits": "16"})
        self.video.width, self.video.height = width, height
        self.video.pix_fmt = "yuva444p10le" if transparent else "yuv422p10le"
        self.video.time_base = 1 / self.fps
        cc = self.video.codec_context
        cc.colorspace = cc.color_primaries = cc.color_trc = cc.color_range = 1
        if sound is not None:
            self.sound = sound
            self.audio = self.container.add_stream("pcm_s24le", rate=AUDIO_RATE)
            self.audio.layout = "stereo"
        self.frames = self.samples = 0

    def write(self, frame: np.ndarray) -> None:
        deep = sixteen(frame if self.transparent else frame[..., :3], SWSCALE_STEP)
        if self.transparent:
            deep[..., :3] = np.where(deep[..., 3:] > 0, deep[..., :3], sixteen(bled(eight(frame), self.pool)[..., :3], SWSCALE_STEP))
            deep[..., 3] = sixteen(frame[..., 3])
        got = av.VideoFrame.from_ndarray(np.ascontiguousarray(deep), format="rgba64le" if self.transparent else "rgb48le")
        got = got.reformat(format=self.video.pix_fmt, dst_colorspace="ITU709", dst_color_range="MPEG")
        got.color_primaries = got.color_trc = 1
        got.pts, got.time_base = self.frames, 1 / self.fps
        self.container.mux(self.video.encode(got))
        self.frames += 1
        if self.sound is not None:
            self._hear(round(self.frames * AUDIO_RATE / self.fps))

    def _hear(self, until: int) -> None:
        part = pcm24(self.sound[:, self.samples:until], until - self.samples) << 8
        got = av.AudioFrame.from_ndarray(part.reshape(1, -1), format="s32", layout="stereo")
        got.sample_rate, got.pts, got.time_base = AUDIO_RATE, self.samples, Fraction(1, AUDIO_RATE)
        self.container.mux(self.audio.encode(got))
        self.samples = until

    def close(self) -> None:
        try:
            self.container.mux(self.video.encode(None))
            if self.sound is not None:
                self.container.mux(self.audio.encode(None))
        finally:
            self._release()

    def abort(self) -> None:
        self._release()
        self.path.unlink(missing_ok=True)

    def _release(self) -> None:
        self.pool.shutdown()
        self.container.close()


def _png(path: Path, deep: np.ndarray) -> None:
    h, w, depth = deep.shape
    cc = av.CodecContext.create("png", "w")
    cc.width, cc.height, cc.pix_fmt, cc.time_base = w, h, "rgba64be" if depth == 4 else "rgb48be", Fraction(1, 25)
    frame = av.VideoFrame.from_ndarray(deep, format="rgba64le" if depth == 4 else "rgb48le").reformat(format=cc.pix_fmt)
    path.write_bytes(b"".join(bytes(p) for p in [*cc.encode(frame), *cc.encode(None)]))


class Pictures:
    def __init__(self, folder: Path, wav: Path, fps: float, sound: np.ndarray | None):
        self.folder, self.wav, self.fps, self.sound = folder, wav, fps_fraction(fps), sound
        self.folder.mkdir(parents=True, exist_ok=True)
        self.pool = ThreadPoolExecutor(BAND_THREADS, thread_name_prefix="c2v-master")
        self.pending: deque = deque()
        self.frames = 0

    def write(self, frame: np.ndarray) -> None:
        self.frames += 1
        while len(self.pending) >= 2 * BAND_THREADS:
            self.pending.popleft().result()
        self.pending.append(self.pool.submit(_png, self.folder / f"{self.folder.name}{self.frames:06}.png", sixteen(frame)))

    def close(self) -> None:
        while self.pending:
            self.pending.popleft().result()
        self.pool.shutdown()
        if self.sound is not None:
            data = pcm24(self.sound, round(self.frames * AUDIO_RATE / self.fps))
            with wave.open(str(self.wav), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(3)
                w.setframerate(AUDIO_RATE)
                w.writeframes(data.astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes())

    def abort(self) -> None:
        self.pool.shutdown(cancel_futures=True)
        self.wav.unlink(missing_ok=True)
        shutil.rmtree(self.folder)


class Both:
    def __init__(self, video, master, cues: str, side: Path):
        self.video, self.master, self.cues, self.side = video, master, cues, side

    def write(self, frame: np.ndarray) -> None:
        self.video.write(frame)
        self.master.write(frame)

    def close(self) -> None:
        self.video.close()
        self.master.close()
        if self.cues:
            self.side.write_text(self.cues, encoding="utf-8", newline="\n")

    def abort(self) -> None:
        self.video.abort()
        self.master.abort()


def with_master(video, master: str, cues: str, width: int, height: int, fps: float, sound: np.ndarray | None, transparent: bool):
    if master == "none":
        return video
    path = Path(video.path)
    made = ProRes(path.with_suffix(".mov"), width, height, fps, sound, transparent) if master == "prores" else \
        Pictures(path.with_suffix(""), path.with_suffix(".wav"), fps, sound)
    return Both(video, made, cues, path.with_suffix(CUES))
