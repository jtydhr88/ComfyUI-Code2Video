from __future__ import annotations

import asyncio
import json
import re
from functools import lru_cache
from typing import Any

from aiohttp import web

from .fonts import bundled, installed
from .geodata import region_names
from .input_paths import _drivable, animatable_inputs
from .kinds.core_3d_checks import TRANSFORM_3D
from .kinds.lottie_shader_code import SHADER_DIR, SHADER_PRESETS
from .media import MediaError, MediaResolver
from .schema import registry
from .schema.effects import catalogue, gl_transitions
from .schema.presets import presets

UNIFORM = re.compile(r"^uniform\s+(float|int|bool|vec[234])\s+u_(\w+)\s*;[ \t]*//\s*default\s+(.+)$", re.M)
TYPES = {"float": "number", "int": "int", "bool": "bool", "vec2": "vec2", "vec3": "vec3", "vec4": "vec4"}
MIXED = ("enum", "image")
CHAINS = {"C2V_Mask": "mask", "C2V_Repeater": "repeater", "C2V_Echo": "echo"}
TRANSFORM_2D = ("x", "y", "scale", "scale_x", "scale_y", "rotation", "opacity", "anchor_x", "anchor_y", "rotation_x", "rotation_y",
                "perspective", "depth")


def _fields(params: dict | None) -> list[dict]:
    return [{"name": n, **d} for n, d in (params or {}).items()]


def shader_fields(preset: str) -> list[dict]:
    out = []
    for kind, name, text in UNIFORM.findall((SHADER_DIR / f"{preset}.frag").read_text(encoding="utf-8")):
        default = json.loads(text)
        out.append({"name": name, "type": "color" if isinstance(default, str) else TYPES[kind], "default": default})
    return out


def chain_fields(kind: str) -> list[str]:
    return [p.name for p in registry().get("chain", kind).params if _drivable(p)]


@lru_cache(maxsize=1)
def forms() -> dict[str, Any]:
    from .nodes import all_nodes
    effects = catalogue()["effects"]
    schemas = [n.define_schema() for n in all_nodes()]
    return {
        "effects": {k: _fields(v.get("params")) for k, v in effects.items()},
        "transitions": {k: _fields(v.get("params")) for k, v in gl_transitions().items()},
        "shaders": {k: shader_fields(k) for k in SHADER_PRESETS},
        "driven": {n: chain_fields(k) for n, k in CHAINS.items()},
        "effectDriven": {k: [p for p, d in (v.get("params") or {}).items() if d["type"] not in MIXED] for k, v in effects.items()},
        "particles": {k: v.get("params") or {} for k, v in presets()["particles"].items()},
        "transform": list(TRANSFORM_2D),
        "transform3d": list(TRANSFORM_3D),
        "animate": {s.node_id: found for s in schemas if (found := animatable_inputs(s.node_id, [i.id for i in s.inputs]))},
    }


def model_names(src: str) -> dict[str, list[str]]:
    from .kinds.core_3d import BLENDER_EXT
    from .render.blender.convert import converted
    from .render.native.three_d.parts import _doc
    media = MediaResolver(allow_files=False)
    path = media.resolve(src)
    if path.suffix.lower() in BLENDER_EXT:
        path = converted(path, media.cache / "blend", media)[0]
    if path.suffix.lower() not in (".glb", ".gltf"):
        return {"clips": [], "parts": []}
    d = _doc(str(path))
    named = [x.get("name") for k in ("nodes", "meshes", "materials") for x in d.get(k) or []]
    return {"clips": [a.get("name") or str(i) for i, a in enumerate(d.get("animations") or [])],
            "parts": list(dict.fromkeys(n for n in named if n))}


def file_names(kind: str, src: str, key: str) -> dict:
    if kind == "model":
        return model_names(src)
    return region_names(MediaResolver(allow_files=False).resolve(src) if src else None, key)


async def get_forms(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(forms))


async def get_fonts(request: web.Request) -> web.Response:
    return web.json_response({"bundled": [f["family"] for f in bundled()], "installed": await asyncio.to_thread(installed)})


async def get_names(request: web.Request) -> web.Response:
    q = request.query
    if q.get("kind") not in ("model", "regions"):
        return web.json_response({"error": "kind is one of model, regions"}, status=400)
    try:
        return web.json_response(await asyncio.to_thread(file_names, q["kind"], q.get("src", ""), q.get("key", "")))
    except (MediaError, OSError, ValueError) as e:
        return web.json_response({"error": str(e)}, status=404)


def add_routes(routes: web.RouteTableDef) -> None:
    routes.get("/code2video/forms")(get_forms)
    routes.get("/code2video/fonts")(get_fonts)
    routes.get("/code2video/names")(get_names)
