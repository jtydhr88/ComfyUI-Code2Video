from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from aiohttp import web

from .fonts import FONT_FILES, input_fonts
from .kinds.core_3d import MODEL_EXT
from .media import _comfy_roots

IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif")
VIDEOS = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
SOUNDS = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus")
FILES = {"image": IMAGES, "surroundings": (*IMAGES, ".hdr", ".exr"), "video": VIDEOS, "audio": SOUNDS + VIDEOS, "model": MODEL_EXT, "lottie": (".json",),
         "regions": (".geojson", ".json", ".svg"), "lut": (".cube", *IMAGES), "font": FONT_FILES, "any": ("",)}
FOLDERS = {"model": "3d", "font": "fonts"}


def file_widget(kind: str, **more) -> dict:
    return {"widgetType": "C2V_FILE", "files": kind, "accept": ",".join(FILES[kind]), "folder": FOLDERS.get(kind, ""), **more}


def input_files(kind: str) -> list[str]:
    if kind == "font":
        return input_fonts()
    root, found = _comfy_roots()["input"], []
    for at, folders, names in os.walk(root):
        folders[:] = [f for f in folders if not f.startswith(".")]
        found += [Path(at, n) for n in names if not n.startswith(".") and n.lower().endswith(FILES[kind])]
    first: dict = {}
    for p in sorted(found, reverse=True):
        first[re.sub(r"\d+(?=\.vdb$)", "", str(p), flags=re.I)] = p
    return [p.relative_to(root).as_posix() for p in sorted(first.values(), key=lambda p: (-p.stat().st_mtime, p))]


async def get_files(request: web.Request) -> web.Response:
    kind = request.query.get("kind")
    if kind not in FILES:
        return web.json_response({"error": f"kind is one of {', '.join(FILES)}"}, status=400)
    return web.json_response({"files": await asyncio.to_thread(input_files, kind)})


def add_routes(routes: web.RouteTableDef) -> None:
    routes.get("/code2video/files")(get_files)
