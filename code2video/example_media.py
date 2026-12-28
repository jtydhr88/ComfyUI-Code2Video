from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import folder_paths
from aiohttp import web

MEDIA = Path(__file__).resolve().parents[1] / "examples" / "media"


def give_for(wf: dict) -> list[str]:
    return give(re.findall(r"c2v_[\w.-]+\.\w+", json.dumps(wf, ensure_ascii=False)))


def give(names: list) -> list[str]:
    known = {p.name for p in MEDIA.iterdir()}
    root = Path(folder_paths.get_input_directory())
    copied = [n for n in dict.fromkeys(names) if isinstance(n, str) and n in known and not (root / n).exists()]
    for n in copied:
        shutil.copyfile(MEDIA / n, root / n)
    return copied


async def post_example_media(request: web.Request) -> web.Response:
    return web.json_response({"copied": give(await request.json())})


def add_routes(routes: web.RouteTableDef) -> None:
    routes.post("/code2video/example_media")(post_example_media)
