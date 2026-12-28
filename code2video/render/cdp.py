from __future__ import annotations

import asyncio
import itertools
import json
from collections import defaultdict
from typing import Any, Awaitable, Callable

import aiohttp

Handler = Callable[[dict, str | None], Awaitable[None] | None]


class CDPError(RuntimeError):
    pass


class CDP:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._http: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._reader: asyncio.Task | None = None

    async def connect(self) -> None:
        self._http = aiohttp.ClientSession()
        self._ws = await self._http.ws_connect(self.ws_url, max_msg_size=0, compress=0)
        self._reader = asyncio.create_task(self._read())

    async def close(self) -> None:
        if self._reader:
            self._reader.cancel()
        if self._ws:
            await self._ws.close()
        if self._http:
            await self._http.close()
        for f in self._pending.values():
            if not f.done():
                f.set_exception(CDPError("connection closed"))

    def on(self, method: str, handler: Handler) -> None:
        self._handlers[method].append(handler)

    async def send(self, method: str, params: dict | None = None, session: str | None = None,
                   timeout: float = 60) -> dict:
        msg_id = next(self._ids)
        msg: dict[str, Any] = {"id": msg_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send_str(json.dumps(msg))
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(msg_id, None)

    async def _read(self) -> None:
        try:
            async for raw in self._ws:
                if raw.type != aiohttp.WSMsgType.TEXT:
                    break
                msg = json.loads(raw.data)
                if "id" in msg:
                    fut = self._pending.get(msg["id"])
                    if fut and not fut.done():
                        if "error" in msg:
                            fut.set_exception(CDPError(f"{msg['error'].get('message')} ({msg['error'].get('code')})"))
                        else:
                            fut.set_result(msg.get("result", {}))
                    continue
                for h in self._handlers.get(msg.get("method"), ()):
                    r = h(msg.get("params", {}), msg.get("sessionId"))
                    if asyncio.iscoroutine(r):
                        asyncio.create_task(r)
        finally:
            for f in self._pending.values():
                if not f.done():
                    f.set_exception(CDPError("connection closed"))
