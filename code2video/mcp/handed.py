from __future__ import annotations

import asyncio

from aiohttp import web

from ..preview.fields import LIMITS, in_section
from . import films

ROUTE = "/code2video/films"
KEYS = ("node", "input", "type", "label", *LIMITS)


def _plain(f: dict) -> dict:
    return {k: f[k] for k in KEYS if k in f}


def handed(body: dict) -> dict:
    name = body.get("film")
    if name and films.Film(name).exists:
        return {"film": name}
    wf = films.parsed(body["workflow"], "workflow")
    name = films.slug(body["title"])
    films.save(films.Film(name), films.with_render(wf, name), None, title=body["title"], poster=body.get("poster"),
               fields=[_plain(f) for f in body.get("fields") or []])
    return {"film": name}


def with_more(film: films.Film, wf: dict, ids: dict, known: list[dict]) -> list[dict]:
    at = {(f["node"], f["input"]) for f in known}
    out = [*known]
    for f in film.meta.get("fields") or []:
        node = ids.get(f["node"])
        value = wf[node]["inputs"].get(f["input"]) if node in wf else None
        if (node, f["input"]) not in at and value is not None and not isinstance(value, list):
            out.append({**f, "node": node, "name": f["input"], "value": value})
    part = in_section(wf, [f["node"] for f in out])
    return [f | part(f["node"]) for f in out]


def add_routes(routes) -> None:
    @routes.post(ROUTE)
    async def hand(request: web.Request) -> web.Response:
        try:
            return web.json_response(await asyncio.to_thread(handed, await request.json()))
        except (ValueError, KeyError) as e:
            return web.json_response({"error": str(e)}, status=400)
