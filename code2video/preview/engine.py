from __future__ import annotations

import asyncio
import copy
import io
import os
import tempfile
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..media import MediaResolver
from ..schema import validate
from .ident import comp_id

LIMITS = {
    "max_side": 3840,
    "default_max_side": 1280,
    "min_side": 16,
    "max_canvas": 8192,
    "max_thumbs": 64,
    "max_audio_range": 600.0,
    "max_comps": 32,
    "max_sessions": 4,
    "idle_seconds": 120.0,
    "frame_cache_bytes": 256 << 20,
}
FORMATS = {"jpeg": "image/jpeg", "webp": "image/webp", "png": "image/png"}
PREP = ThreadPoolExecutor(2, thread_name_prefix="c2v-preview-prep")
ENC = ThreadPoolExecutor(2, thread_name_prefix="c2v-preview-enc")
AUDIO = ThreadPoolExecutor(1, thread_name_prefix="c2v-preview-audio")


class PreviewError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def to_json(self) -> dict:
        return {"error": self.code, "message": self.message, **self.extra}


class Superseded(Exception):
    pass


def cache_dir() -> Path:
    try:
        import folder_paths
        base = Path(folder_paths.get_temp_directory())
    except ImportError:
        base = Path(tempfile.gettempdir())
    d = base / "code2video" / "preview"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Comp:
    id: str
    composition: dict
    values: dict
    width: int
    height: int
    fps: float
    frames: int
    duration: float
    uncovered: list
    warnings: list = field(default_factory=list)
    preps: OrderedDict = field(default_factory=OrderedDict)
    audio: dict = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    last: float = field(default_factory=time.monotonic)

    def frame_of(self, t: float | None = None, f: int | None = None) -> int:
        n = int(f) if f is not None else round(float(t or 0.0) * self.fps)
        return min(max(n, 0), self.frames - 1)

    def size(self, w: int | None = None, h: int | None = None, scale: float | None = None,
             max_side: int | None = None) -> tuple[int, int]:
        W, H = self.width, self.height
        k = 1.0
        if scale is not None:
            k = min(k, float(scale))
        if w:
            k = min(k, int(w) / W)
        if h:
            k = min(k, int(h) / H)
        if scale is None and not w and not h:
            k = min(k, (max_side or LIMITS["default_max_side"]) / max(W, H))
        elif max_side:
            k = min(k, int(max_side) / max(W, H))
        k = min(k, LIMITS["max_side"] / max(W, H))
        if k <= 0:
            raise PreviewError("bad_size", "size must be positive")
        return max(LIMITS["min_side"], round(W * k)), max(LIMITS["min_side"], round(H * k))

    def prepared(self, w: int, h: int):
        from ..render import shaders
        from ..render.prepare import prepare
        with self.lock:
            p = self.preps.get((w, h))
            if p is not None:
                self.preps.move_to_end((w, h))
                return p
        comp = self.composition
        if (w, h) != (self.width, self.height):
            comp = copy.deepcopy(comp)
            _scale(comp, w / self.width, h / self.height)
            comp["canvas"]["width"], comp["canvas"]["height"] = w, h
        p = prepare(comp, values=self.values, resolver=MediaResolver(allow_files=False), check=False, frame_size=(w, h),
                    full_size=(self.width, self.height))
        shaders.ready(p)
        p.options["px"] = w / self.width
        with self.lock:
            self.preps[(w, h)] = p
            while len(self.preps) > 3:
                self.preps.popitem(last=False)
        return p


def _scale(obj, kx: float, ky: float) -> None:
    if isinstance(obj, dict):
        if obj.get("kind") == "composition" and isinstance(c := obj.get("canvas"), dict):
            c["width"], c["height"] = max(1, round(c["width"] * kx)), max(1, round(c["height"] * ky))
    for v in obj.values() if isinstance(obj, dict) else obj if isinstance(obj, list) else ():
        _scale(v, kx, ky)


_comps: OrderedDict[str, Comp] = OrderedDict()
_sessions: OrderedDict[tuple, object] = OrderedDict()
_session_used: dict[tuple, float] = {}
_frames: OrderedDict[tuple, bytes] = OrderedDict()
_frames_bytes = 0
_reg_lock = threading.Lock()


def register(comp: dict, values: dict | None = None) -> Comp:
    from ..render.native.check import uncovered
    if not isinstance(comp, dict) or comp.get("kind") != "composition":
        raise PreviewError("bad_composition", "composition must be a composition object (kind: composition)")
    values = values or {}
    if not isinstance(values, dict):
        raise PreviewError("bad_values", "values must be an object {name: value}")
    r = MediaResolver(allow_files=False)
    cid = comp_id(comp, values, r)
    with _reg_lock:
        c = _comps.get(cid)
        if c is not None:
            _comps.move_to_end(cid)
            c.last = time.monotonic()
            return c
    rep = validate(comp, values=values, media_exists=r.exists)
    if not rep.ok:
        raise PreviewError("invalid", "the composition does not validate:\n" + rep.text(), 422,
                           issues=rep.to_json()["issues"])
    cv = comp["canvas"]
    W, H, fps, dur = int(cv["width"]), int(cv["height"]), float(cv["fps"]), float(cv["duration"])
    if max(W, H) > LIMITS["max_canvas"]:
        raise PreviewError("too_large", f"canvas {W}x{H} is larger than {LIMITS['max_canvas']} px on a side", 413)
    c = Comp(cid, copy.deepcopy(comp), dict(values), W, H, fps, max(1, round(dur * fps)), dur, uncovered(comp),
             [i.text() for i in rep.warnings])
    with _reg_lock:
        _comps[cid] = c
        while len(_comps) > LIMITS["max_comps"]:
            _comps.popitem(last=False)
    return c


def get(cid: str) -> Comp:
    with _reg_lock:
        c = _comps.get(cid)
        if c is not None:
            _comps.move_to_end(cid)
            c.last = time.monotonic()
    if c is None:
        raise PreviewError("unknown_composition", f"no composition {cid} here (evicted or server restarted); "
                           "POST it again to /api/code2video/preview/session", 404)
    return c


def info(c: Comp) -> dict:
    from ..render.native import missing
    from ..render.native.check import message
    return {"id": c.id, "width": c.width, "height": c.height, "fps": c.fps, "frames": c.frames,
            "duration": c.duration, "audio": has_audio(c.composition), "params": c.composition.get("params") or {},
            "native": {"available": not missing(), "covered": not c.uncovered,
                       "uncovered": c.uncovered, "message": message(c.uncovered) if c.uncovered else ""},
            "warnings": c.warnings, "limits": LIMITS}


def has_audio(comp: dict) -> bool:
    from ..render.audio import _has_audio
    return bool(_has_audio(comp))


def _draft_blur(comp: dict):
    from ..render.motion_blur import offsets
    if offsets(comp) is None:
        return None
    mb = (comp.get("canvas") or {}).get("motion_blur") or {}
    return offsets({"canvas": {"motion_blur": {**mb, "samples": min(2, int(mb.get("samples", 8)))}}})


def _session(c: Comp, prep, key: tuple):
    from ..render.native import NativeSession
    s = _sessions.get(key)
    if s is None:
        s = NativeSession(prep, transparent=key[3])
        if key[4]:
            s.blur = _draft_blur(prep.composition)
        _sessions[key] = s
        while len(_sessions) > LIMITS["max_sessions"]:
            k, old = _sessions.popitem(last=False)
            _session_used.pop(k, None)
            old.close()
    _sessions.move_to_end(key)
    _session_used[key] = time.monotonic()
    return s


def _draw(c: Comp, prep, key: tuple, n: int, solo: int | None) -> np.ndarray:
    s = _session(c, prep, key)
    if solo is not None and not 0 <= solo < len(s.roots):
        raise PreviewError("bad_solo", f"solo {solo}: the composition has {len(s.roots)} top-level layers")
    s.solo = solo
    try:
        return s.frame(n, alpha=key[3])
    finally:
        s.solo = None


def close_idle(now: float | None = None) -> int:
    now = now or time.monotonic()
    gone = [k for k, t in _session_used.items() if now - t > LIMITS["idle_seconds"]]
    for k in gone:
        close_session(k)
    return len(gone)


def close_session(key: tuple) -> None:
    s = _sessions.pop(key, None)
    _session_used.pop(key, None)
    if s is not None:
        s.close()


class Channel:
    def __init__(self):
        self.pending: Future | None = None

    def submit(self, fn, *args) -> Future:
        from ..render.native import thread
        if self.pending is not None:
            self.pending.cancel()
        f = thread.submit(fn, *args, urgent=True)
        self.pending = f
        return f


async def wait(fut: Future):
    try:
        return await asyncio.wrap_future(fut)
    except asyncio.CancelledError:
        if fut.cancelled():
            raise Superseded() from None
        raise


@dataclass
class Spec:
    n: int
    w: int
    h: int
    fmt: str = "jpeg"
    q: int = 80
    alpha: bool = False
    solo: int | None = None
    draft: bool = False

    def key(self, cid: str) -> tuple:
        return (cid, self.n, self.w, self.h, self.fmt, self.q, self.alpha, self.solo, self.draft)


def check_format(sp: Spec) -> None:
    if sp.fmt not in FORMATS:
        raise PreviewError("bad_format", f"fmt must be one of {', '.join(FORMATS)}")
    if sp.alpha and sp.fmt == "jpeg":
        raise PreviewError("bad_format", "alpha needs fmt png or webp")
    if not 1 <= sp.q <= 100:
        raise PreviewError("bad_quality", "q must be 1-100")


def check_spec(c: Comp, sp: Spec) -> None:
    check_format(sp)
    from ..render.native import install_help, missing
    gone = missing()
    if gone:
        raise PreviewError("native_missing", f"no preview: {install_help(gone)}", 503)
    if c.uncovered:
        from ..render.native.check import message
        raise PreviewError("not_covered", message(c.uncovered), 422, layers=c.uncovered)


async def frame_array(c: Comp, sp: Spec, channel: Channel | None = None) -> np.ndarray:
    check_spec(c, sp)
    loop = asyncio.get_running_loop()
    prep = await loop.run_in_executor(PREP, c.prepared, sp.w, sp.h)
    from ..render.native import thread
    args = (c, prep, (c.id, sp.w, sp.h, sp.alpha, sp.draft), sp.n, sp.solo)
    fut = channel.submit(_draw, *args) if channel else thread.submit(_draw, *args, urgent=True)
    try:
        return await wait(fut)
    except Exception as e:
        from ..render.native.errors import NotCovered
        if isinstance(e, NotCovered):
            c.uncovered = c.uncovered or e.items
            raise PreviewError("not_covered", str(e), 422, layers=e.items) from None
        raise


def encode(img: np.ndarray, fmt: str, q: int) -> bytes:
    from PIL import Image
    im = Image.fromarray(np.ascontiguousarray(img), "RGBA" if img.shape[-1] == 4 else "RGB")
    buf = io.BytesIO()
    if fmt == "jpeg":
        im.save(buf, "JPEG", quality=q)
    elif fmt == "webp":
        im.save(buf, "WEBP", quality=q, method=0)
    else:
        im.save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def cached_frame(key: tuple) -> bytes | None:
    with _reg_lock:
        b = _frames.get(key)
        if b is not None:
            _frames.move_to_end(key)
        return b


def store_frame(key: tuple, data: bytes) -> None:
    global _frames_bytes
    with _reg_lock:
        if key in _frames:
            return
        _frames[key] = data
        _frames_bytes += len(data)
        while _frames_bytes > LIMITS["frame_cache_bytes"] and _frames:
            _frames_bytes -= len(_frames.popitem(last=False)[1])


async def frame_bytes(c: Comp, sp: Spec, channel: Channel | None = None) -> bytes:
    key = sp.key(c.id)
    b = cached_frame(key)
    if b is not None:
        return b
    img = await frame_array(c, sp, channel)
    b = await asyncio.get_running_loop().run_in_executor(ENC, encode, img, sp.fmt, sp.q)
    store_frame(key, b)
    return b


def chrome_frame(c: Comp, sp: Spec) -> np.ndarray:
    from PIL import Image

    from ..render import render_frames
    r = render_frames(c.composition, [sp.n / c.fps], values=c.values, resolver=MediaResolver(allow_files=False),
                      backend="chrome", transparent=sp.alpha)
    img = r.images[0]
    if (img.shape[1], img.shape[0]) != (sp.w, sp.h):
        img = np.asarray(Image.fromarray(img).resize((sp.w, sp.h), Image.BILINEAR))
    return img


def _prepared(c: Comp):
    from ..render.prepare import prepare
    return prepare(c.composition, values=c.values, resolver=MediaResolver(allow_files=False), check=False)


def _mix(c: Comp) -> tuple[np.ndarray, int]:
    from ..render.audio import RATE, mix, plan
    from ..render.follow import follow
    from ..render.prepare import _fill_video_durations
    from ..schema.values import resolve_composition
    r = MediaResolver(allow_files=False)
    resolved, _ = resolve_composition(c.composition, c.values)
    _fill_video_durations(resolved["layers"], r)
    data, _ = mix(follow(plan(resolved, r, []), lambda: _prepared(c)), c.frames / c.fps)
    return data, RATE


def _wav_bytes(data: np.ndarray, rate: int) -> bytes:
    import wave
    pcm = (np.clip(data, -1, 1).T * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(pcm.shape[1] if pcm.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def _opus(data: np.ndarray, rate: int, path: Path) -> None:
    import av
    tmp = path.with_suffix(".part")
    with av.open(str(tmp), "w", format="ogg") as out:
        st = out.add_stream("libopus", rate=48000, layout="stereo")
        st.bit_rate = 128000
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(data.astype(np.float32)), format="fltp",
                                           layout="stereo")
        frame.sample_rate = rate
        for p in st.encode(frame):
            out.mux(p)
        for p in st.encode(None):
            out.mux(p)
    os.replace(tmp, path)


def audio_file(c: Comp, fmt: str) -> Path:
    path = cache_dir() / f"{c.id}.{'wav' if fmt == 'wav' else 'ogg'}"
    if path.is_file():
        return path
    with c.lock:
        mixed = c.audio.get("mix")
    if mixed is None:
        mixed = _mix(c)
        with c.lock:
            c.audio["mix"] = mixed
    data, rate = mixed
    if fmt == "wav":
        tmp = path.with_suffix(".part")
        tmp.write_bytes(_wav_bytes(data, rate))
        os.replace(tmp, path)
    else:
        _opus(data, rate, path)
    return path


def track_file(c: Comp, k: int) -> Path:
    from ..render.audio import RATE, track_signal
    from ..schema.values import resolve_composition
    path = cache_dir() / f"{c.id}.t{k}.wav"
    if path.is_file():
        return path
    resolved, _ = resolve_composition(c.composition, c.values)
    tracks = resolved.get("audio") or []
    if not 0 <= k < len(tracks):
        raise PreviewError("bad_param", f"track must be 0 to {len(tracks) - 1}")
    data, _ = track_signal(tracks[k], MediaResolver(allow_files=False), c.frames / c.fps, prepared=lambda: _prepared(c))
    tmp = path.with_suffix(".part")
    tmp.write_bytes(_wav_bytes(data, RATE))
    os.replace(tmp, path)
    return path


def audio_range(c: Comp, start: float, end: float) -> bytes:
    with c.lock:
        mixed = c.audio.get("mix")
    if mixed is None:
        mixed = _mix(c)
        with c.lock:
            c.audio["mix"] = mixed
    data, rate = mixed
    a, b = max(0, int(round(start * rate))), min(data.shape[1], int(round(end * rate)))
    return _wav_bytes(data[:, a:max(a, b)], rate)
