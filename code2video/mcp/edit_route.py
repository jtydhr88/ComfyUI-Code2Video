from __future__ import annotations

import asyncio

from aiohttp import web

from . import canvas, changes, films
from .args import checked
from .tools import EDITS, OBJECT

ROUTE = "/code2video/edit"
BODY = {"type": "object", "properties": {"prompt": OBJECT, "edit": {"type": "object", "properties": EDITS}}, "required": ["prompt", "edit"]}


def change(body: dict) -> dict:
    a = checked(BODY, body)
    shown = films.parsed(a["prompt"], "prompt")
    wanted = films.placed(films.packed(films.edited(shown, a["edit"])))
    info = canvas.object_info(shown, wanted)
    for k, n in wanted.items():
        if n["class_type"] not in info:
            raise ValueError(f"node {k}: ComfyUI has no node {n['class_type']}")
        for name, v in n["inputs"].items():
            if changes.is_link(v) and v[0] not in wanted and v[0] not in shown:
                raise ValueError(f"node {k} input {name} links to node {v[0]}, which is not in the workflow")
    return {"prompt": wanted, "steps": changes.steps(changes.diff(shown, wanted, info), shown, info, canvas.editors_on())}


def add_routes(routes) -> None:
    @routes.post(ROUTE)
    async def edit(request: web.Request) -> web.Response:
        try:
            return web.json_response(await asyncio.to_thread(change, await request.json()))
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
