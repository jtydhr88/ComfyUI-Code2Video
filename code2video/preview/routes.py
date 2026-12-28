from __future__ import annotations

import asyncio
import json
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from aiohttp import WSMsgType, web

from . import engine as E
from .describe import describe_checked
from .prompt import DescribeError
from .timeline import timeline

PREFIX = "/code2video"
DESCRIBE = ThreadPoolExecutor(1, thread_name_prefix="c2v-describe")
EXPOSE = "X-C2V-Id, X-C2V-Frame, X-C2V-Time"
_channels: dict[str, E.Channel] = {}
_janitor: asyncio.Task | None = None


def _err(e: Exception) -> web.Response:
    if isinstance(e, (E.PreviewError, DescribeError)):
        return web.json_response(e.to_json(), status=e.status)
    if isinstance(e, E.Superseded):
        return web.json_response({"error": "superseded", "message": "a newer request on this channel replaced it"},
                                 status=409)
    return web.json_response({"error": "internal", "message": f"{type(e).__name__}: {e}"}, status=500)


def handler(fn):
    async def run(request: web.Request):
        _ensure_janitor()
        try:
            return await fn(request)
        except (E.PreviewError, DescribeError, E.Superseded) as e:
            return _err(e)
        except web.HTTPException:
            raise
        except (ConnectionResetError, asyncio.CancelledError):
            raise
        except Exception as e:
            import traceback
            traceback.print_exc()
            return _err(e)
    return run


def _ensure_janitor() -> None:
    global _janitor
    if _janitor is None or _janitor.done():
        _janitor = asyncio.get_running_loop().create_task(_janitor_loop())


async def _janitor_loop() -> None:
    from ..render.native import thread
    while True:
        await asyncio.sleep(min(15.0, E.LIMITS["idle_seconds"] / 4))
        if E._session_used:
            await asyncio.wrap_future(thread.submit(E.close_idle))


async def _json(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise E.PreviewError("bad_json", "the request body is not JSON") from None
    if not isinstance(body, dict):
        raise E.PreviewError("bad_json", "the request body must be a JSON object")
    return body


def _num(q, name, kind=float, default=None):
    v = q.get(name)
    if v is None or v == "":
        return default
    try:
        return kind(v)
    except (TypeError, ValueError):
        raise E.PreviewError("bad_param", f"{name} must be a {kind.__name__}, got {v!r}") from None


def _bool(q, name) -> bool:
    v = q.get(name)
    return v is True or str(v).lower() in ("1", "true", "yes", "on")


def _spec(c: E.Comp, q) -> E.Spec:
    f, t = _num(q, "f", int), _num(q, "t", float)
    if f is None and t is None:
        f = 0
    w, h = c.size(_num(q, "w", int), _num(q, "h", int), _num(q, "scale", float), _num(q, "max_side", int))
    solo = q.get("solo")
    if solo not in (None, ""):
        if not str(solo).isdigit():
            raise E.PreviewError("bad_solo", "solo takes the index of a top-level layer (its path, e.g. 3); a nested "
                                 "layer is shown by soloing its top-level parent")
        solo = int(solo)
    else:
        solo = None
    return E.Spec(c.frame_of(t, f), w, h, str(q.get("fmt") or "jpeg").lower(), _num(q, "q", int, 80),
                  _bool(q, "alpha"), solo, _bool(q, "draft"))


def _frame_headers(c: E.Comp, sp: E.Spec) -> dict:
    return {"X-C2V-Id": c.id, "X-C2V-Frame": str(sp.n), "X-C2V-Time": f"{sp.n / c.fps:.6f}",
            "Access-Control-Expose-Headers": EXPOSE}


def _etag(c: E.Comp, sp: E.Spec) -> str:
    return '"' + "-".join(map(str, sp.key(c.id))).replace('"', "") + '"'


async def _describe_full(body: dict) -> dict:
    return await asyncio.get_running_loop().run_in_executor(
        DESCRIBE, describe_checked, body.get("prompt"), body.get("node"), body.get("values"), body.get("canvas"))


def on_describe(fn, *args):
    if threading.current_thread().name.startswith("c2v-describe"):
        return fn(*args)
    return DESCRIBE.submit(copy_context().run, fn, *args).result()


@handler
async def post_describe(request: web.Request) -> web.Response:
    body = await _json(request)
    return web.json_response(await _describe_full(body))


@handler
async def post_session(request: web.Request) -> web.Response:
    body = await _json(request)
    if "prompt" in body:
        out = await _describe_full(body)
        if not out["valid"]:
            raise E.PreviewError("invalid", "the described composition does not validate", 422, issues=out["issues"],
                                 layers=out["layers"], stale=out["stale"])
        return web.json_response(out)
    if "composition" not in body:
        raise E.PreviewError("bad_request", "give {composition, values?} or {prompt, node?, values?}")
    c = await asyncio.get_running_loop().run_in_executor(E.PREP, E.register, body["composition"], body.get("values"))
    return web.json_response({**E.info(c), "layers": timeline(c.composition, {}, {})})


@handler
async def get_session(request: web.Request) -> web.Response:
    c = E.get(request.match_info["id"])
    return web.json_response({**E.info(c), "layers": timeline(c.composition, {}, {})})


async def _frame_response(request: web.Request, c: E.Comp, q, cacheable: bool) -> web.StreamResponse:
    sp = _spec(c, q)
    etag = _etag(c, sp)
    if cacheable and request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers={"ETag": etag})
    chrome = q.get("fallback") == "chrome" and bool(c.uncovered)
    if chrome:
        E.check_format(sp)
        img = await asyncio.get_running_loop().run_in_executor(E.PREP, E.chrome_frame, c, sp)
        data = await asyncio.get_running_loop().run_in_executor(E.ENC, E.encode, img, sp.fmt, sp.q)
    else:
        ch = None
        if q.get("channel"):
            ch = _channels.setdefault(str(q["channel"])[:64], E.Channel())
            while len(_channels) > 256:
                _channels.pop(next(iter(_channels)))
        data = await E.frame_bytes(c, sp, ch)
    h = _frame_headers(c, sp)
    if cacheable and not chrome:
        h.update({"ETag": etag, "Cache-Control": "public, max-age=31536000, immutable"})
    else:
        h["Cache-Control"] = "no-store"
    return web.Response(body=data, content_type=E.FORMATS[sp.fmt], headers=h)


@handler
async def get_frame(request: web.Request) -> web.StreamResponse:
    c = E.get(request.match_info["id"])
    return await _frame_response(request, c, request.query, True)


@handler
async def post_frame(request: web.Request) -> web.StreamResponse:
    body = await _json(request)
    if body.get("id"):
        c = E.get(str(body["id"]))
    elif "composition" in body:
        c = await asyncio.get_running_loop().run_in_executor(E.PREP, E.register, body["composition"],
                                                             body.get("values"))
    else:
        raise E.PreviewError("bad_request", "give id or composition")
    return await _frame_response(request, c, body, False)


@handler
async def get_audio(request: web.Request) -> web.StreamResponse:
    c = E.get(request.match_info["id"])
    if not E.has_audio(c.composition):
        raise E.PreviewError("no_audio", "this composition has no audio tracks and no video layer with audio", 404)
    q = request.query
    fmt = q.get("fmt", "wav")
    if fmt not in ("wav", "opus"):
        raise E.PreviewError("bad_format", "fmt must be wav or opus")
    loop = asyncio.get_running_loop()
    track = _num(q, "track", int)
    if track is not None:
        path = await loop.run_in_executor(E.AUDIO, E.track_file, c, track)
        return web.FileResponse(path, headers={"Content-Type": "audio/wav",
                                               "Cache-Control": "public, max-age=31536000, immutable"})
    start, end = _num(q, "start", float), _num(q, "end", float)
    if start is not None or end is not None:
        if fmt != "wav":
            raise E.PreviewError("bad_format", "a range (start / end) is served as wav")
        start, end = start or 0.0, end if end is not None else c.duration
        if end - start > E.LIMITS["max_audio_range"]:
            raise E.PreviewError("too_long", f"audio range longer than {E.LIMITS['max_audio_range']:g}s", 413)
        data = await loop.run_in_executor(E.AUDIO, E.audio_range, c, start, end)
        return web.Response(body=data, content_type="audio/wav", headers={"Cache-Control": "no-store"})
    path = await loop.run_in_executor(E.AUDIO, E.audio_file, c, fmt)
    return web.FileResponse(path, headers={"Content-Type": "audio/wav" if fmt == "wav" else "audio/ogg",
                                           "Cache-Control": "public, max-age=31536000, immutable"})


async def _thumbs(c: E.Comp, q, frames: list[int]):
    if len(frames) > E.LIMITS["max_thumbs"]:
        raise E.PreviewError("too_many", f"at most {E.LIMITS['max_thumbs']} frames per request")
    th = _num(q, "h", int, 90)
    w, h = c.size(h=th)
    out = []
    for n in frames:
        out.append(await E.frame_array(c, E.Spec(n, w, h, "jpeg", 80, False, None, True)))
    return out


def _frames_between(c: E.Comp, q, n_default: int) -> list[int]:
    n = max(1, _num(q, "n", int, n_default))
    if n > E.LIMITS["max_thumbs"]:
        raise E.PreviewError("too_many", f"at most {E.LIMITS['max_thumbs']} frames per request")
    a, b = c.frame_of(_num(q, "from", float, 0.0)), c.frame_of(_num(q, "to", float, c.duration))
    if n == 1:
        return [a]
    return [round(a + (b - a) * i / (n - 1)) for i in range(n)]


@handler
async def get_filmstrip(request: web.Request) -> web.Response:
    import numpy as np
    c = E.get(request.match_info["id"])
    q = request.query
    frames = _frames_between(c, q, 10)
    imgs = await _thumbs(c, q, frames)
    strip = np.concatenate([i[..., :3] for i in imgs], axis=1)
    data = await asyncio.get_running_loop().run_in_executor(E.ENC, E.encode, strip, "jpeg", _num(q, "q", int, 75))
    return web.Response(body=data, content_type="image/jpeg", headers={
        "X-C2V-Frames": json.dumps(frames), "X-C2V-Thumb": f"{imgs[0].shape[1]}x{imgs[0].shape[0]}",
        "Cache-Control": "public, max-age=31536000, immutable",
        "Access-Control-Expose-Headers": "X-C2V-Frames, X-C2V-Thumb"})


@handler
async def get_sheet(request: web.Request) -> web.Response:
    from ..render.renderer import contact_sheet
    c = E.get(request.match_info["id"])
    q = request.query
    if q.get("times"):
        try:
            frames = [c.frame_of(t=float(x)) for x in q["times"].split(",") if x.strip()]
        except ValueError:
            raise E.PreviewError("bad_param", "times: seconds separated by commas") from None
    else:
        frames = _frames_between(c, q, 8)
    imgs = await _thumbs(c, q, frames)
    loop = asyncio.get_running_loop()
    sheet = await loop.run_in_executor(E.ENC, contact_sheet, imgs, [f"{n / c.fps:.2f}s f{n}" for n in frames],
                                       _num(q, "cols", int), _num(q, "thumb", int, 320))
    data = await loop.run_in_executor(E.ENC, E.encode, sheet, "jpeg", 85)
    return web.Response(body=data, content_type="image/jpeg", headers={
        "X-C2V-Frames": json.dumps(frames), "Cache-Control": "public, max-age=31536000, immutable",
        "Access-Control-Expose-Headers": "X-C2V-Frames"})


class _Clock:
    def __init__(self, fps: float, f0: int, rate: float):
        self.fps, self.f0, self.rate, self.t0 = fps, f0, rate, time.monotonic()

    def frame(self) -> int:
        return self.f0 + int((time.monotonic() - self.t0) * self.fps * self.rate)

    def due(self, n: int) -> float:
        return self.t0 + (n - self.f0) / (self.fps * self.rate)


async def _play_frames(c: E.Comp, sp: E.Spec, f_end: int, rate: float, ahead: float, send, can_send):
    clock = _Clock(c.fps, sp.n, rate)
    n, dropped = sp.n, 0
    inflight: list = []
    try:
        return await _play_loop(c, sp, f_end, ahead, send, can_send, clock, n, dropped, inflight)
    finally:
        for _, task in inflight:
            task.cancel()


async def _play_loop(c, sp, f_end, ahead, send, can_send, clock, n, dropped, inflight):
    while True:
        while len(inflight) < 2 and n <= f_end:
            now = clock.frame()
            if n < now - 1:
                dropped += now - n
                n = now
                if n > f_end:
                    break
            wait = clock.due(n) - ahead - time.monotonic()
            if wait > 0 and inflight:
                break
            if wait > 0:
                await asyncio.sleep(wait)
            s = E.Spec(n, sp.w, sp.h, sp.fmt, sp.q, sp.alpha, sp.solo, sp.draft)
            inflight.append((n, asyncio.ensure_future(E.frame_bytes(c, s))))
            n += 1
        if not inflight:
            return dropped
        k, task = inflight.pop(0)
        data = await task
        await can_send()
        if k < clock.frame() - 1 and inflight and inflight[0][1].done():
            dropped += 1
            continue
        await send(k, data, dropped)


def pack_frame(header: dict, data: bytes) -> bytes:
    h = json.dumps(header, separators=(",", ":")).encode()
    return struct.pack(">I", len(h)) + h + data


@handler
async def ws_preview(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(max_msg_size=64 << 20, heartbeat=30)
    await ws.prepare(request)
    state = {"play": None, "acked": 0, "sent": 0, "window": 3, "seek": None}
    ack = asyncio.Event()
    wake = asyncio.Event()
    lock = asyncio.Lock()

    async def send_error(e: Exception, seq):
        body = _err(e)
        await ws.send_str(json.dumps({"type": "error", "seq": seq, **json.loads(body.body)}))

    async def seek(msg):
        seq = msg.get("seq")
        try:
            c = E.get(str(msg.get("id")))
            sp = _spec(c, msg)
            data = await E.frame_bytes(c, sp)
            async with lock:
                await ws.send_bytes(pack_frame({"type": "frame", "mode": "seek", "seq": seq, "id": c.id, "f": sp.n,
                                                "t": sp.n / c.fps, "w": sp.w, "h": sp.h, "fmt": sp.fmt}, data))
        except Exception as e:
            await send_error(e, seq)

    async def seeker():
        while True:
            await wake.wait()
            wake.clear()
            msg, state["seek"] = state["seek"], None
            if msg is not None:
                await seek(msg)

    async def play(msg):
        seq = msg.get("seq")
        try:
            c = E.get(str(msg.get("id")))
            sp = _spec(c, {**msg, "t": msg.get("from", 0), "f": msg.get("f")})
            E.check_spec(c, sp)
            f_end = c.frame_of(t=msg["to"]) if msg.get("to") is not None else c.frames - 1
            state["window"] = max(1, min(int(msg.get("window", 3)), 16))
            state["seq"] = seq

            async def can_send():
                while state["sent"] - state["acked"] >= state["window"]:
                    ack.clear()
                    await ack.wait()

            async def send(n, data, dropped):
                async with lock:
                    await ws.send_bytes(pack_frame({"type": "frame", "mode": "play", "seq": seq, "id": c.id, "f": n,
                                                    "t": n / c.fps, "w": sp.w, "h": sp.h, "fmt": sp.fmt,
                                                    "dropped": dropped}, data))
                state["sent"] += 1
            state["sent"] = state["acked"] = 0
            dropped = await _play_frames(c, sp, f_end, float(msg.get("rate", 1.0)), float(msg.get("ahead", 0.5)),
                                         send, can_send)
            await ws.send_str(json.dumps({"type": "ended", "seq": seq, "dropped": dropped}))
        except asyncio.CancelledError:
            pass
        except Exception as e:
            await send_error(e, seq)

    def stop():
        if state["play"] is not None:
            state["play"].cancel()
            state["play"] = None

    seek_task = asyncio.ensure_future(seeker())
    try:
        async for m in ws:
            if m.type != WSMsgType.TEXT:
                continue
            try:
                msg = json.loads(m.data)
            except ValueError:
                await ws.send_str(json.dumps({"type": "error", "error": "bad_json", "message": "not JSON"}))
                continue
            op = msg.get("op")
            if op == "seek":
                stop()
                state["seek"] = msg
                wake.set()
            elif op == "play":
                stop()
                state["play"] = asyncio.ensure_future(play(msg))
            elif op == "stop":
                stop()
            elif op == "ack":
                if msg.get("seq") == state.get("seq"):
                    state["acked"] += 1
                    ack.set()
            else:
                await ws.send_str(json.dumps({"type": "error", "error": "bad_op",
                                              "message": "op must be seek, play, stop or ack"}))
    finally:
        stop()
        seek_task.cancel()
    return ws


@handler
async def get_catalogue(request: web.Request) -> web.Response:
    from ..catalogue import node_entries, preset_tables
    from ..schema.presets import presets
    p = presets()
    out = {"presets": preset_tables(), "transitions": p["transitions"], "particles": p["particles"],
           "enter_exit": p["enter_exit"], "effect_stacks": p["effect_stacks"]}
    if _bool(request.query, "nodes"):
        out["nodes"] = node_entries()
    return web.json_response(out, headers={"Cache-Control": "no-cache"})


def add_routes(routes: web.RouteTableDef) -> None:
    for r in (
        web.post(f"{PREFIX}/describe", post_describe),
        web.post(f"{PREFIX}/preview/session", post_session),
        web.post(f"{PREFIX}/preview/frame", post_frame),
        web.get(f"{PREFIX}/preview/ws", ws_preview),
        web.get(f"{PREFIX}/preview/{{id}}", get_session),
        web.get(f"{PREFIX}/preview/{{id}}/frame", get_frame),
        web.get(f"{PREFIX}/preview/{{id}}/audio", get_audio),
        web.get(f"{PREFIX}/preview/{{id}}/filmstrip", get_filmstrip),
        web.get(f"{PREFIX}/preview/{{id}}/sheet", get_sheet),
        web.get(f"{PREFIX}/catalogue", get_catalogue),
    ):
        routes.route(r.method, r.path)(r.handler)
