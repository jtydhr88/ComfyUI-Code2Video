from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
import uuid
import threading
from contextvars import ContextVar
from fractions import Fraction
from functools import lru_cache, wraps
from pathlib import Path
from typing import Callable

import numpy as np

SCHEMES = ("input", "output", "temp")
VPX_ALPHA = {"vp8": "libvpx", "vp9": "libvpx-vp9"}
SEQUENCE = re.compile(r"%0?\d*d")
ANNOTATED = re.compile(r"(?!(?:input|output|temp|sha256|file):)([^\x00]+) \[(input|output|temp)\]")
reading: ContextVar[Callable[[str], None]] = ContextVar("reading", default=lambda text: None)


class MediaError(ValueError):
    pass


def _comfy_roots() -> dict[str, Path]:
    try:
        import folder_paths
    except ImportError:
        return {}
    return {"input": Path(folder_paths.get_input_directory()), "output": Path(folder_paths.get_output_directory()),
            "temp": Path(folder_paths.get_temp_directory())}


def kept(name: str) -> Path:
    try:
        import folder_paths
    except ImportError:
        return Path(tempfile.gettempdir()) / f"c2v-{name}"
    return Path(folder_paths.get_system_user_directory("code2video")) / name


def settings() -> dict:
    try:
        import folder_paths
    except ImportError:
        return {}
    file = Path(folder_paths.get_public_user_directory("default")) / "comfy.settings.json"
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}


def plain_ref(ref: str) -> str:
    m = ANNOTATED.fullmatch(ref)
    return f"{m[2]}:{m[1].replace(os.sep, '/')}" if m else ref


class MediaResolver:
    def __init__(self, roots: dict[str, str | Path] | None = None, store: str | Path | None = None,
                 allow_files: bool = True):
        self.roots = {k: Path(v).resolve() for k, v in (_comfy_roots() if roots is None else roots).items()}
        if store is None:
            store = (self.roots["temp"] / "code2video" / "media" if "temp" in self.roots
                     else Path(tempfile.gettempdir()) / "c2v-media")
        self.store = Path(store)
        self.models = kept("models") if roots is None else self.cache / "blend"
        self.allow_files = allow_files
        self.used: set[Path] = set()
        self.made: dict[str, Path] = {}

    @property
    def cache(self) -> Path:
        return self.store / "cache"

    def resolve(self, ref: str) -> Path:
        p = self._find(ref)
        self.used.add(p)
        return p

    def _find(self, ref: str) -> Path:
        ref = plain_ref(ref) if isinstance(ref, str) else ref
        if not isinstance(ref, str) or ":" not in ref:
            raise MediaError(f"not a media reference: {ref!r}")
        scheme, rest = ref.split(":", 1)
        if scheme == "sha256":
            p = self.made.get(rest) or self.store / rest
            if "/" in rest or "\\" in rest or not p.is_file():
                raise MediaError(f"media {ref} is not in the media store {self.store}")
            return p
        if scheme == "file":
            if not self.allow_files:
                raise MediaError(f"file: references are not allowed here ({ref}); copy the file into the input folder")
            p = Path(rest)
            if not p.is_absolute() or not p.is_file():
                raise MediaError(f"media file not found: {rest}")
            return p
        if scheme in self.roots:
            root = self.roots[scheme]
            p = (root / rest).resolve()
            if not p.is_relative_to(root):
                raise MediaError(f"media {ref} points outside the {scheme} folder")
            if not p.is_file():
                raise MediaError(f"the file {rest} is not in ComfyUI's {scheme} folder (media not found: {ref})")
            return p
        raise MediaError(f"unknown media scheme in {ref!r}; use input:, output:, temp:, sha256: or file:")

    def exists(self, ref: str) -> bool:
        try:
            self.resolve(ref)
            return True
        except MediaError:
            return False

    def store_bytes(self, data: bytes, ext: str) -> str:
        h = hashlib.sha256(data).hexdigest()
        name = f"{h}.{ext.lstrip('.').lower()}"
        self._keep(name, lambda part: part.write_bytes(data))
        return f"sha256:{name}"

    def _keep(self, name: str, write) -> None:
        dst = self.store / name
        if dst.is_file():
            return
        self.store.mkdir(parents=True, exist_ok=True)
        part = self.store / f"{name}.{uuid.uuid4().hex}.part"
        write(part)
        try:
            os.replace(part, dst)
        except PermissionError:
            part.unlink()
            if not dst.is_file():
                raise

    def store_file(self, path: str | Path) -> str:
        path = Path(path)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        name = f"{h.hexdigest()}{path.suffix.lower()}"
        self._keep(name, lambda part: shutil.copyfile(path, part))
        return f"sha256:{name}"

    def refer(self, path: Path) -> str:
        from .render.reuse import content
        name = f"{content(path)}{path.suffix.lower()}"
        self.made[name] = path
        return f"sha256:{name}"

    def ref_for_path(self, path: str | Path) -> str:
        p = Path(path).resolve()
        for scheme, root in self.roots.items():
            if p.is_relative_to(root) and scheme != "temp":
                return f"{scheme}:{p.relative_to(root).as_posix()}"
        if p.is_relative_to(self.store) and p.parent == self.store:
            return f"sha256:{p.name}"
        return self.store_file(p)

    def store_image(self, img: np.ndarray) -> str:
        from PIL import Image
        a = np.asarray(img)
        if a.dtype != np.uint8:
            a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(a, "RGBA" if a.shape[-1] == 4 else "RGB").save(buf, "PNG", compress_level=1)
        return self.store_bytes(buf.getvalue(), "png")


    def store_light(self, light: np.ndarray, note: str = "") -> str:
        from .render.native.three_d.radiance import encoded
        return self.store_bytes(encoded(light, note), "hdr")


@lru_cache(maxsize=1)
def clear_png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (1, 1)).save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def clear_ref() -> str:
    return f"sha256:{hashlib.sha256(clear_png()).hexdigest()}.png"


def image_size(path: str | Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def probe_video(path: str | Path) -> dict:
    import av
    with av.open(str(path)) as c:
        if not c.streams.video:
            raise MediaError(f"{path} has no video stream")
        s = c.streams.video[0]
        rate = s.average_rate or s.guessed_rate or Fraction(30)
        dur = None
        if s.duration is not None and s.time_base is not None:
            dur = float(s.duration * s.time_base)
        elif c.duration is not None:
            dur = c.duration / 1_000_000
        start = float(s.start_time * s.time_base) if s.start_time is not None and s.time_base else 0.0
        alpha = s.codec_context.name in VPX_ALPHA and s.metadata.get("alpha_mode") == "1"
        alpha = alpha or bool(s.codec_context.pix_fmt and any(
            p.is_alpha for p in av.VideoFormat(s.codec_context.pix_fmt).components))
        return {"fps": float(rate), "duration": dur or 0.0, "frames": s.frames or round((dur or 0.0) * rate), "width": s.codec_context.width,
                "height": s.codec_context.height, "start": start, "audio": bool(c.streams.audio), "alpha": alpha}


def sequence_files(resolver: MediaResolver, ref: str) -> tuple[int, list[Path]]:
    scheme, rest = ref.split(":", 1)
    if scheme not in resolver.roots:
        raise MediaError(f"image sequences are read from the input, output or temp folder, not {ref!r}")
    root = resolver.roots[scheme]
    pat = root / rest
    folder = pat.parent.resolve()
    if not folder.is_relative_to(root) or not folder.is_dir():
        raise MediaError(f"image sequence folder not found: {ref}")
    m = SEQUENCE.search(pat.name)
    rx = re.compile(re.escape(pat.name[:m.start()]) + r"(\d+)" + re.escape(pat.name[m.end():]) + "$")
    found = {int(x.group(1)): f for f in folder.iterdir() if (x := rx.match(f.name))}
    if not found:
        raise MediaError(f"no files match the image sequence {ref}")
    lo, hi = min(found), max(found)
    gap = next((i for i in range(lo, hi + 1) if i not in found), None)
    if gap is not None:
        raise MediaError(f"image sequence {ref}: frame {gap} is missing (frames {lo} to {hi})")
    return lo, [found[i] for i in range(lo, hi + 1)]


def sequence_video(resolver: MediaResolver, ref: str, fps: float, premultiplied: bool = False) -> str:
    import av
    first, files = sequence_files(resolver, ref)
    rate = Fraction(fps).limit_denominator(1001)
    fd, tmp = tempfile.mkstemp(prefix="c2v-seq-", suffix=".mov")
    os.close(fd)
    try:
        with av.open(str(files[0].parent / Path(ref).name), format="image2",
                     options={"framerate": str(rate), "start_number": str(first)}) as src, av.open(tmp, "w") as out:
            s = src.streams.video[0]
            if not premultiplied:
                o = out.add_stream_from_template(s)
                for pkt in src.demux(s):
                    if pkt.dts is not None:
                        pkt.stream = o
                        out.mux(pkt)
            else:
                o = out.add_stream("png", rate=rate)
                o.width, o.height, o.pix_fmt = s.codec_context.width, s.codec_context.height, "rgba"
                for fr in src.decode(s):
                    a = fr.to_ndarray(format="rgba").astype(np.float32)
                    al = a[..., 3:]
                    a[..., :3] = np.where(al > 0, a[..., :3] * 255 / np.maximum(al, 1), 0)
                    f = av.VideoFrame.from_ndarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), format="rgba")
                    f.pts, f.time_base = fr.pts, fr.time_base
                    for p in o.encode(f):
                        out.mux(p)
                for p in o.encode():
                    out.mux(p)
        return resolver.store_file(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


def decoded(c, s):
    if s.codec_context.name not in VPX_ALPHA or s.metadata.get("alpha_mode") != "1":
        yield from c.decode(s)
        return
    import av
    cc = av.CodecContext.create(VPX_ALPHA[s.codec_context.name], "r")
    cc.thread_type = "AUTO"
    for pkt in c.demux(s):
        if pkt.size:
            yield from cc.decode(pkt)
    yield from cc.decode(None)


def _one_at_a_time(fn):
    locks: dict[str, threading.Lock] = {}

    @wraps(fn)
    def run(path, *args, **kw):
        from .render.shaders import asked
        lock = locks.setdefault(str(path), threading.Lock())
        while not lock.acquire(timeout=0.2):
            asked(f"waiting for {Path(path).name}, another film is reading it")
        try:
            return fn(path, *args, **kw)
        finally:
            lock.release()
    return run


@_one_at_a_time
def extract_frames(path: str | Path, out_root: str | Path, *, trim_start: float = 0.0, length: float | None = None,
                   max_size: tuple[int, int] | None = None, quality: int = 95) -> dict:
    import av
    from PIL import Image
    from .render.reuse import content
    path = Path(path)
    info = probe_video(path)
    fps = info["fps"]
    w, h = info["width"], info["height"]
    if max_size:
        k = min(1.0, max(max_size[0] / w, max_size[1] / h))
        w, h = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
    src_end = info["start"] + info["duration"]
    end = src_end if length is None else min(src_end, info["start"] + trim_start + length)
    ext, fmt = ("png", "rgba") if info["alpha"] else ("jpg", "rgb24")
    key = hashlib.sha1(json.dumps([content(path), trim_start, length, w, h, quality, ext]).encode()).hexdigest()[:20]
    out = Path(out_root) / key
    done = out / "frames.json"
    if done.is_file():
        return json.loads(done.read_text())
    if out.exists():
        shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    t0 = info["start"] + trim_start
    n_total = max(1, math.ceil((end - t0) * fps - 1e-6))
    grid = [t0 + i / fps for i in range(n_total)]
    eps = 1e-4
    written = 0
    prev = None

    def emit(frame_img):
        nonlocal written
        if ext == "png":
            frame_img.save(out / f"{written}.png", "PNG", compress_level=1)
        else:
            frame_img.save(out / f"{written}.jpg", "JPEG", quality=quality)
        written += 1

    def to_img(fr):
        return Image.fromarray(fr.to_ndarray(format=fmt, width=w, height=h))

    with av.open(str(path)) as c:
        s = c.streams.video[0]
        s.thread_type = "AUTO"
        if t0 > 0.5 and s.time_base:
            c.seek(int(t0 / s.time_base), stream=s, backward=True)
        for fr in decoded(c, s):
            if fr.time is None:
                continue
            reading.get()(f"reading {path.name}, frame {written} of {n_total}")
            while written < n_total and grid[written] < fr.time - eps:
                emit(prev if prev is not None else to_img(fr))
            if written >= n_total:
                break
            prev = to_img(fr)
        while written < n_total and prev is not None:
            emit(prev)
    meta = {"fps": fps, "count": written, "t0": t0, "width": w, "height": h, "dir": str(out), "ext": ext}
    done.write_text(json.dumps(meta))
    return meta
