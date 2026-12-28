from __future__ import annotations

import asyncio
import time

from aiohttp import web

from ..vendor.agentkit.command_relay import CommandRelay

ROUTE = "/code2video/page"
WAIT = 20
OPEN_WAIT = 90
_focus: dict[str, float] = {}


def _server():
    from server import PromptServer
    return PromptServer.instance


RELAY = CommandRelay("code2video-page", lambda event, data, sid: _server().send_sync(event, data, sid))


def announce(sid: str, focused: bool) -> None:
    _focus[sid] = time.monotonic() if focused else _focus.get(sid, 0.0)


def live() -> list[str]:
    return sorted((sid for sid in list(_focus) if sid in _server().sockets), key=_focus.__getitem__, reverse=True)


def ask(sid: str, op: str, wait: float = WAIT, **message) -> dict | None:
    try:
        return asyncio.run_coroutine_threadsafe(RELAY.submit({"op": op, **message}, sid=sid, timeout=wait),
                                                _server().loop).result()
    except asyncio.TimeoutError:
        return None


def add_routes(routes) -> None:
    @routes.post(ROUTE)
    async def page(request: web.Request) -> web.Response:
        body = await request.json()
        announce(str(body["sid"]), body["focused"] is True)
        return web.json_response({"ok": True})

    @routes.post(ROUTE + "/answer")
    async def answer(request: web.Request) -> web.Response:
        body, status = RELAY.resolve(await request.json(), "the page could not do it")
        return web.json_response(body, status=status)
