from __future__ import annotations

import asyncio
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from ..media import MediaResolver
from ..schema.timing import spans
from . import reuse, shaders
from .audio import mix
from .backend import choose as choose_backend
from .backend import fall_back
from .capture import Screenshot
from .cues import vtt
from .encode import VideoWriter, eight
from .follow import follow
from .master import with_master
from .motion_blur import average
from .motion_blur import layered
from .motion_blur import offsets as blur_offsets
from .native import thread
from .native.check import media_of
from .native.errors import NotCovered
from .page import Page
from .prepare import Prepared, prepare
from .shots import Shot

NOISE_MAX, LONE_PIXELS = 4, 4
_lock = threading.Lock()

Progress = Callable[[int, int], None]


def edge_noise(a: np.ndarray, b: np.ndarray) -> bool:
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=-1)
    ys, xs = np.nonzero(d > NOISE_MAX)
    if len(ys) > LONE_PIXELS or any(max(abs(ys[i] - ys[j]), abs(xs[i] - xs[j])) < 2
                                    for i in range(len(ys)) for j in range(i)):
        return False
    m = d > 0
    rows = m[2:] & m[1:-1] & m[:-2]
    return not (rows[:, 2:] & rows[:, 1:-1] & rows[:, :-2]).any()


class DeterminismError(RuntimeError):
    def __init__(self, report: dict):
        where = ", ".join(report.get("names") or []) or "the composition as a whole"
        super().__init__(f"frames differ when they are drawn in another order in {where} (a layer keeps state between "
                         f"frames): {report}")
        self.report = report


@dataclass
class RenderResult:
    path: str
    frames: int
    width: int
    height: int
    fps: float
    duration: float
    audio: bool
    capture: str
    page_errors: list[dict] = field(default_factory=list)
    blocked_urls: list[str] = field(default_factory=list)
    determinism: dict = field(default_factory=dict)
    chrome: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class FramesResult:
    frames: list[int]
    images: list[np.ndarray]
    contact_sheet: np.ndarray
    page_errors: list[dict] = field(default_factory=list)
    blocked_urls: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def frame_count(composition: dict) -> int:
    c = composition["canvas"]
    return round(c["duration"] * c["fps"])


def _run(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box = {}

    def target():
        try:
            box["v"] = asyncio.run(coro)
        except BaseException as e:
            box["e"] = e

    t = threading.Thread(target=copy_context().run, args=(target,))
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["v"]


def _locked(coro):
    while not _lock.acquire(timeout=0.1):
        shaders.asked("waiting for Chrome, another film is drawn in it")
    try:
        return _run(coro)
    finally:
        _lock.release()


class Session:
    def __init__(self, composition: dict | Prepared, capture: str = "png", *, transparent: bool = False,
                 values: dict | None = None):
        if isinstance(composition, Prepared):
            prep = composition
        else:
            prep = Prepared(composition, {"values": values or {}}, {}, {}, [], [])
        self.prepared = prep
        self.composition = prep.composition
        self.capture = Screenshot(capture)
        self.transparent = transparent
        self.page = Page(prep.assets, prep.files, {m.folder.name: m.draw for m in prep.drawn.values()})
        self.page.costly = lambda: shaders.costs(self.composition)
        c = self.composition["canvas"]
        self.width, self.height = int(c["width"]), int(c["height"])
        self.frames = frame_count(self.composition)
        self.blur = blur_offsets(self.composition)
        self.loaded: dict = {}
        self.deep = False

    async def __aenter__(self) -> "Session":
        await self.page.__aenter__()
        try:
            if any(s.layer.get("kind") == "code" for s in spans(self.composition)):
                self.page.limit_memory()
            await self.page.open(self.width, self.height, self.transparent)
            self.loaded = await self.page.load(self.composition, {**self.prepared.options,
                                                                  "transparent": self.transparent,
                                                                  "layered": layered(self.composition.get("layers"))})
        except BaseException:
            await self.page.close()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self.page.close()
        for made in self.prepared.drawn.values():
            await asyncio.to_thread(made.close)

    @property
    def warnings(self) -> list[str]:
        return [*self.prepared.warnings, *self.loaded.get("warnings", [])]

    async def frame(self, n: int, alpha: bool | None = None) -> np.ndarray:
        if self.blur:
            mean = average([await self._frame(n, alpha, max(n + o, 0)) for o in self.blur])
            return mean if self.deep else eight(mean)
        return await self._frame(n, alpha)

    async def _frame(self, n: int, alpha: bool | None = None, sub: float | None = None) -> np.ndarray:
        await self.page.seek(n, sub=sub)
        return (await self.capture.fetch(self.page, self.transparent if alpha is None else alpha))()

    async def check_determinism(self, samples: list[int] | None = None) -> dict:
        n = self.frames
        frames = samples or sorted({0, n // 4, n // 2, (3 * n) // 4, n - 1})
        fwd = {f: await self.frame(f) for f in frames}
        rev = {f: await self.frame(f) for f in reversed(frames)}
        bad, noise = [], []
        for f in frames:
            diff = np.abs(fwd[f].astype(np.int16) - rev[f].astype(np.int16))
            if diff.any():
                px = int((diff.max(axis=-1) > 0).sum())
                d = {"frame": f, "pixels": px, "max": int(diff.max())}
                (noise if edge_noise(fwd[f], rev[f]) else bad).append(d)
        report = {"frames": frames, "mismatches": bad, "noise": noise, "layers": []}
        if bad:
            for i in range(len(self.composition.get("layers", []))):
                await self.page.evaluate(f"c2v.solo({i})")
                a = [await self.frame(f) for f in frames]
                b = [await self.frame(f) for f in reversed(frames)][::-1]
                if not all(edge_noise(x, y) for x, y in zip(a, b)):
                    report["layers"].append(i)
            await self.page.evaluate("c2v.solo(null)")
            top = self.composition.get("layers", [])
            report["names"] = [f"layers[{i}] ({top[i].get('kind')}" + (f" {top[i]['name']!r}" if top[i].get("name") else "")
                               + ")" for i in report["layers"]]
        return report


async def _render_video(prep: Prepared, out_path, audio_data, progress, capture, determinism, crf, preset, dither,
                        transparent, master, cues):
    c = prep.composition["canvas"]
    async with Session(prep, capture, transparent=transparent) as s:
        det = {}
        if determinism:
            det = await s.check_determinism()
            if det["mismatches"]:
                raise DeterminismError(det)
        s.deep = master != "none"
        writer = VideoWriter(out_path, s.width, s.height, c["fps"], audio_data=audio_data, crf=crf, preset=preset,
                             dither=dither, transparent=transparent)
        writer = with_master(writer, master, cues, s.width, s.height, c["fps"], audio_data, transparent)
        loop = asyncio.get_running_loop()
        pool = ThreadPoolExecutor(1, thread_name_prefix="c2v-encode")
        pending = None
        try:
            for n in range(s.frames):
                if s.blur:
                    img = await s.frame(n, transparent)
                    decode = lambda img=img: img  # noqa: E731
                else:
                    await s.page.seek(n)
                    decode = await s.capture.fetch(s.page, transparent)
                if pending:
                    await pending
                pending = loop.run_in_executor(pool, lambda decode=decode: writer.write(decode()))
                if progress:
                    progress(n + 1, s.frames)
            if pending:
                await pending
            writer.close()
        except BaseException:
            if pending:
                await asyncio.gather(pending, return_exceptions=True)
            writer.abort()
            raise
        finally:
            pool.shutdown()
        return RenderResult(str(out_path), s.frames, s.width, s.height, c["fps"], s.frames / c["fps"],
                            audio_data is not None, s.capture.name, list(s.page.errors), list(s.page.blocked), det,
                            s.page.version.get("product", ""), s.warnings)


def render_video(composition: dict, out_path: str | Path, *, values: dict | None = None,
                 resolver: MediaResolver | None = None, validate: bool = True, progress: Progress | None = None,
                 capture: str = "png", determinism: bool = True, crf: int = 18, preset: str = "medium",
                 dither: bool = False, backend: str = "auto", raster: str = "auto",
                 transparent: bool = False, store: Path | None = None, held: set[str] | None = None,
                 master: str = "none", shot: Path | None = None) -> RenderResult:
    prep = prepare(composition, values=values, resolver=resolver or MediaResolver(), check=validate)
    shaders.ready(prep)
    use = choose_backend(backend, prep.composition, prep.warnings, media_of(prep))
    c = prep.composition["canvas"]
    if int(c["width"]) % 2 or int(c["height"]) % 2:
        raise ValueError(f"{'VP9' if transparent else 'H.264'} needs an even width and height, got {c['width']}x{c['height']}")
    data, cues = None, vtt(prep.composition, prep.warnings) if master != "none" else ""
    if prep.audio:
        data, info = mix(follow(prep.audio, lambda: prep), frame_count(prep.composition) / c["fps"])
        if info.get("reduction_db", 0) > 0.01:
            prep.warnings.append(f"audio: the limiter lowered peaks by up to {info['reduction_db']:.1f} dB (the sum "
                                 f"peaked at {info['peak']:.2f})")
    if use == "native":
        try:
            return thread.call(_render_video_native, prep, out_path, data, progress, determinism, crf, preset, dither,
                               raster, transparent, store, held, master, cues, shot)
        except NotCovered as e:
            fall_back(backend, e, prep.warnings)
    return _locked(_render_video(prep, out_path, data, progress, "png" if transparent or master != "none" else capture, determinism, crf,
                                 preset, dither, transparent, master, cues))


def contact_sheet(images: list[np.ndarray], labels: list[str] | None = None, cols: int | None = None,
                  thumb_width: int = 384) -> np.ndarray:
    from PIL import Image, ImageDraw
    if not images:
        return np.zeros((1, 1, 3), np.uint8)
    cols = cols or min(len(images), 4)
    h, w = images[0].shape[:2]
    tw, th = thumb_width, max(1, round(thumb_width * h / w))
    rows = (len(images) + cols - 1) // cols
    pad = 4
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + pad) + pad), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for i, img in enumerate(images):
        x, y = pad + (i % cols) * (tw + pad), pad + (i // cols) * (th + pad)
        sheet.paste(Image.fromarray(np.ascontiguousarray(img[..., :3])).resize((tw, th), Image.BILINEAR), (x, y))
        if labels:
            draw.rectangle((x, y, x + 7 * len(labels[i]) + 6, y + 14), fill=(0, 0, 0))
            draw.text((x + 3, y + 1), labels[i], fill=(255, 255, 255))
    return np.asarray(sheet)


async def _render_frames(prep, frames, labels, transparent):
    async with Session(prep, transparent=transparent) as s:
        images = []
        for n in frames:
            _interrupted()
            images.append(await s.frame(n))
        sheet = contact_sheet(images, labels) if labels is not None else None
        return FramesResult(frames, images, sheet, list(s.page.errors), list(s.page.blocked), s.warnings)


def times_to_frames(composition: dict, times: list[float]) -> list[int]:
    c = composition["canvas"]
    total = frame_count(composition)
    return [min(max(round(t * c["fps"]), 0), total - 1) for t in times]


def render_frames(composition: dict, times: list[float], *, values: dict | None = None,
                  resolver: MediaResolver | None = None, validate: bool = True, transparent: bool = False,
                  backend: str = "auto", raster: str = "auto", store: Path | None = None,
                  held: set[str] | None = None) -> FramesResult:
    prep = prepare(composition, values=values, resolver=resolver or MediaResolver(), check=validate)
    shaders.ready(prep)
    frames = times_to_frames(prep.composition, times)
    fps = prep.composition["canvas"]["fps"]
    labels = [f"{n / fps:.2f}s f{n}" for n in frames]
    if choose_backend(backend, prep.composition, prep.warnings, media_of(prep)) == "native":
        try:
            return thread.call(_native_frames, prep, frames, labels, transparent, raster, store, held)
        except NotCovered as e:
            fall_back(backend, e, prep.warnings)
    return _locked(_render_frames(prep, frames, labels, transparent))


def render_range(composition: dict, frames: list[int], *, values: dict | None = None,
                 resolver: MediaResolver | None = None, validate: bool = True, transparent: bool = True,
                 backend: str = "auto", raster: str = "auto", store: Path | None = None,
                 held: set[str] | None = None) -> FramesResult:
    prep = prepare(composition, values=values, resolver=resolver or MediaResolver(), check=validate)
    shaders.ready(prep)
    if choose_backend(backend, prep.composition, prep.warnings, media_of(prep)) == "native":
        try:
            return thread.call(_native_frames, prep, frames, None, transparent, raster, store, held)
        except NotCovered as e:
            fall_back(backend, e, prep.warnings)
    return _locked(_render_frames(prep, frames, None, transparent))


def check_determinism(composition: dict, *, samples: list[int] | None = None, values: dict | None = None,
                      resolver: MediaResolver | None = None, validate: bool = True, backend: str = "auto",
                      raster: str = "auto") -> dict:
    prep = prepare(composition, values=values, resolver=resolver or MediaResolver(), check=validate)
    shaders.ready(prep)
    if choose_backend(backend, prep.composition, prep.warnings, media_of(prep)) == "native":
        def det():
            from .native import NativeSession
            s = NativeSession(prep, raster=raster)
            try:
                return s.check_determinism(samples)
            finally:
                s.close()
        try:
            return thread.call(det)
        except NotCovered as e:
            fall_back(backend, e, prep.warnings)

    async def go():
        async with Session(prep) as s:
            return await s.check_determinism(samples)
    return _locked(go())


def _interrupted() -> None:
    comfy = sys.modules.get("comfy.model_management")
    if comfy is not None and not thread.in_urgent_job():
        comfy.throw_exception_if_processing_interrupted()


def _native_frames(prep, frames, labels, transparent, raster, store, held) -> FramesResult:
    from .native import NativeSession
    from .native.code.store import Store
    s = NativeSession(prep, transparent, raster, store and Store(store, held=held))
    s.interrupt = _interrupted
    if labels is None and frames and frames == list(range(frames[0], frames[0] + len(frames))):
        s.code.first = frames[0]
    try:
        images = []
        for n in frames:
            _interrupted()
            images.append(s.frame(n))
            thread.yield_point()
    finally:
        s.close()
    sheet = contact_sheet(images, labels) if labels is not None else None
    return FramesResult(frames, images, sheet, [], [], s.warnings)


def _render_video_native(prep: Prepared, out_path, audio_data, progress, determinism, crf, preset, dither, raster,
                         transparent, store, held, master, cues, shot) -> RenderResult:
    from .native import NativeSession
    from .native.code.store import Store
    c = prep.composition["canvas"]
    s = NativeSession(prep, transparent, raster, store and Store(store, held=held))
    s.interrupt, s.code.first = _interrupted, 0
    if shot and s.films:
        s.shot = Shot(shot, {"width": s.width, "height": s.height, "fps": s.fps, "count": s.frames, "blender": reuse.blender(prep.composition),
                             "render": reuse.digest("blender")})
    det = {}
    if determinism:
        try:
            det = s.check_determinism()
            if det["mismatches"]:
                raise DeterminismError(det)
        except BaseException:
            s.close()
            raise
    s.deep = master != "none"
    writer = VideoWriter(out_path, s.width, s.height, c["fps"], audio_data=audio_data, crf=crf, preset=preset,
                         dither=dither, transparent=transparent)
    writer = with_master(writer, master, cues, s.width, s.height, c["fps"], audio_data, transparent)
    pool = ThreadPoolExecutor(1, thread_name_prefix="c2v-encode")
    pending = None
    try:
        for n in range(s.frames):
            img = s.frame(n, transparent)
            thread.yield_point()
            if pending:
                thread.wait(pending)
            pending = pool.submit(writer.write, img)
            if progress:
                progress(n + 1, s.frames)
        if pending:
            pending.result()
        writer.close()
        if s.shot:
            s.shot.close()
    except BaseException:
        if pending:
            pending.exception()
        writer.abort()
        raise
    finally:
        pool.shutdown()
        s.close()
    return RenderResult(str(out_path), s.frames, s.width, s.height, c["fps"], s.frames / c["fps"],
                        audio_data is not None, "native-" + s.raster.kind, [], [], det, "native", s.warnings)
