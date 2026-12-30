from __future__ import annotations

import re
from pathlib import Path

from aiohttp import web

from ..vendor.agentkit import shared_tools
from ..vendor.agentkit.mcp_server import McpServer
from . import connect, edit_route, films, handed, pages, server
from .guide import INSTRUCTIONS, PACK
from .tools import table


def register(prompt_server) -> None:
    import folder_paths
    tools = table()
    version = re.search(r'^version = "(.+)"', (PACK / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]
    mcp = McpServer(name="code2video", title="Code2Video", version=version, instructions=INSTRUCTIONS, tools=tools)

    @prompt_server.routes.post(server.ROUTE)
    async def post(request: web.Request) -> web.StreamResponse:
        token = server.came_from(f"{request.scheme}://{request.host}")
        try:
            return await mcp.respond(request)
        finally:
            server.leave(token)

    async def none(request: web.Request) -> web.Response:
        return web.Response(status=405, headers={"Allow": "POST, DELETE"})
    prompt_server.routes.get(server.ROUTE)(none)

    @prompt_server.routes.delete(server.ROUTE)
    async def end(request: web.Request) -> web.Response:
        server.ended(request.headers.get("Mcp-Session-Id", ""))
        return web.Response(status=204)
    pages.add_routes(prompt_server.routes)
    handed.add_routes(prompt_server.routes)
    edit_route.add_routes(prompt_server.routes)
    shared_tools.register("code2video", lambda: tools, lambda: INSTRUCTIONS)
    url = server.address() + "/api" + server.ROUTE
    print(f"[Code2Video] agent endpoint: {url}", flush=True)
    folder = Path(folder_paths.base_path)
    if connect.write(folder, films.user_folder() / "code2video" / "connected.json", url):
        print(f"[Code2Video] wrote {folder / '.mcp.json'}: an agent started in this folder finds the endpoint")
