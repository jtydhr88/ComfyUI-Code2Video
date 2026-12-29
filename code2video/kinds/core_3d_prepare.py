from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from ..schema.registry import REGISTRY
from .core_3d import BLENDER_EXT, ENV_FOLDER
from .core_3d_checks import walk_objects


def _gltf_files(src_path: Path) -> list[str]:
    try:
        doc = json.loads(src_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    uris = [b.get("uri") for b in doc.get("buffers", [])] + [i.get("uri") for i in doc.get("images", [])]
    return [u for u in uris if isinstance(u, str) and not u.startswith("data:") and "://" not in u]


def _texts(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k in (v.get("params") or {}).get("keys") or []:
            if isinstance(k, dict):
                yield from _texts(k.get("value"))


def _draw_layer(op: dict, ctx, key: str) -> dict:
    from ..render.screens import LayerFrames
    from ..schema.build import composition
    layer, (w, h) = op.pop("layer"), op["size"][:2]
    k = max(ctx.frame_size) / max(w, h)
    comp = composition([layer], width=max(round(w * k), 1), height=max(round(h * k), 1), fps=ctx.fps, duration=max(ctx.content, 1 / ctx.fps),
                       background=op.pop("layer_background", None) or "#000000")
    prep = ctx.prepare(comp)
    made = ctx.drawn[key] = LayerFrames(prep, ctx.resolver.cache / "frames")
    ctx.warnings.extend(prep.warnings)
    op.update(video=f"layer:{made.folder.name}", video_loop=False)
    ctx.video_frames[key] = {"url": f"/vf/{made.folder.name}/{{i}}.png", "fps": ctx.fps, "count": made.count, "t0": 0.0}
    return prep.composition["layers"][0]


def _surroundings(ref: str, ctx) -> str:
    from ..render.native.three_d import radiance
    from ..render.reuse import content
    src = ctx.resolver.resolve(ref)
    if src.suffix.lower() != ".exr":
        return ref
    made = ctx.resolver.cache / "env" / f"{content(src)}.hdr"
    if not made.is_file():
        made.parent.mkdir(parents=True, exist_ok=True)
        part = made.with_suffix(f".{uuid.uuid4().hex}")
        part.write_bytes(radiance.encoded(radiance.load_exr(src)))
        os.replace(part, made)
    return ctx.resolver.store_file(made)


def _prepare_scene(layer: dict, ctx) -> None:
    from urllib.parse import unquote

    from ..media import extract_frames
    from .. import typeface
    from .. import surface3d
    from ..render.blender import convert, timed_file
    from ..render.native.three_d import finish
    p = layer.setdefault("params", {})
    fonts: dict[tuple[str, int], str] = {}
    for o, where in walk_objects(p.get("objects") or []):
        op = o.get("params") or {}
        if o.get("kind") == "primitive" and op.get("surface", "none") != "none":
            made = surface3d.ensure(op["surface"], float(op.get("surface_strength", 1.0)), ctx.resolver.cache / "surface")
            lifted = p.get("engine") == "blender" and finish.plan(o)["raised"]
            made.pop("normal_map" if lifted else "height_map")
            for key, f in made.items():
                if not op.get(key):
                    op[key] = ctx.resolver.store_file(f)
                    ctx.url_for(op[key])
            o["params"] = op
        if o.get("kind") == "model" and p.get("engine") == "blender":
            for e in finish.part_entries(o):
                if e.get("surface", "none") != "none":
                    made = surface3d.ensure(e["surface"], float(e.get("surface_strength", 1.0)), ctx.resolver.cache / "surface")
                    e["surface_maps"] = {k: ctx.resolver.store_file(made[k]) for k in ("roughness_map", "height_map")}
                    for ref in e["surface_maps"].values():
                        ctx.url_for(ref)
        if o.get("kind") == "model" and ctx.resolver.resolve(op["src"]).suffix.lower() in BLENDER_EXT:
            src, folder = ctx.resolver.resolve(op["src"]), ctx.resolver.cache / "blend"
            glb, blend, time = convert.converted(src, folder)
            ctx.resolver.used.update(convert.files_of(src, folder))
            made, op["made_from"] = timed_file.opened(str(time)), convert.identity(src, folder)
            ctx.warnings.extend(f"{src.name}: {text}" for text in made.notes(p.get("engine", "pygfx")))
            if made.moves:
                op["time_file"], op["animation"] = str(time), op.get("animation") or timed_file.CLIP
                if op.pop("surface", "none") != "none":
                    ctx.warnings.append(f"{src.name}: surface covers models that stand still; this one moves by itself and keeps its own materials")
            if p.get("engine") == "blender" and op.get("surface", "none") == "none":
                op["blend_file"], op["air"] = ctx.resolver.store_file(blend), made.head["air"]
                ctx.url_for(op["blend_file"])
            op["src"] = ctx.resolver.store_file(glb)
        if o.get("kind") == "model" and op.get("surface", "none") != "none":
            made = surface3d.model(ctx.resolver.resolve(op["src"]), op["surface"], float(op.get("surface_strength", 1.0)),
                                   ctx.resolver.cache / "surface")
            op["src"] = ctx.resolver.store_file(made)
            o["params"] = op
        if o.get("kind") == "lights" and op.get("env_maps"):
            op["env_maps"] = [{**k, "src": _surroundings(k["src"], ctx)} for k in op["env_maps"]]
            op.pop("env_map", None)
            for k in op["env_maps"]:
                ctx.url_for(k["src"])
        elif o.get("kind") == "lights" and op.get("env_map"):
            op["env_map"] = _surroundings(op["env_map"], ctx)
        elif o.get("kind") == "lights" and op.get("env_preset", "none") not in ("none", "studio"):
            op["env_map"] = ctx.resolver.store_file(ENV_FOLDER / f"{op['env_preset']}.hdr")
            o["params"] = op
        kind = REGISTRY.get("object3d", o.get("kind"))
        for prm in kind.params if kind else ():
            if prm.type == "media" and isinstance(op.get(prm.name), str):
                url = ctx.url_for(op[prm.name])
                if prm.name == "src" and url.lower().endswith(".gltf"):
                    path = ctx.resolver.resolve(op["src"])
                    base = url.lstrip("/").rsplit("/", 1)[0]
                    for uri in _gltf_files(path):
                        rel = unquote(uri)
                        f = (path.parent / rel).resolve()
                        if f.is_file() and f.is_relative_to(path.parent):
                            ctx.files[f"{base}/{rel}"] = f
                            ctx.resolver.used.add(f)
        if o.get("kind") == "primitive" and isinstance(op.get("layer"), dict):
            layer.setdefault("screens", []).append(_draw_layer(op, ctx, f"{ctx.span.path}#{where}"))
        elif o.get("kind") == "primitive" and isinstance(op.get("video"), str):
            src = ctx.resolver.resolve(op["video"])
            loop = op.get("video_loop", True)
            span = (ctx.span.end - ctx.span.zero) if ctx.span else ctx.duration
            length = None if loop or ctx.time_remapped() else span * float(op.get("video_speed", 1)) + 1.0 / ctx.fps
            info = extract_frames(src, ctx.resolver.cache / "frames", trim_start=float(op.get("video_trim_start", 0)),
                                  length=length, max_size=ctx.frame_size)
            ctx.video_frames[f"{ctx.span.path if ctx.span else ''}#{where}"] = {
                "url": f"/vf/{Path(info['dir']).name}/{{i}}.{info['ext']}", "fps": info["fps"], "count": info["count"],
                "t0": info["t0"]}
        if o.get("kind") == "primitive" and op.get("shape") == "text":
            key = (op.get("font", "Inter"), int(op.get("weight", 400)))
            fonts[key] = fonts.get(key, "") + "".join(_texts(op.get("text", "")))
            for e in o.get("chain") or []:
                ep = e.get("params") or {}
                if e.get("kind") == "animate" and str(ep.get("property")) in ("text", "params.text"):
                    fonts[key] += "".join(_texts(ep.get("value")))
    for (family, weight), chars in fonts.items():
        made = typeface.ensure(family, weight, chars, ctx.resolver.cache / "typeface", ctx.resolver)
        if made is not None:
            ref = ctx.resolver.store_file(made)
            ctx.url_for(ref)
            p["typefaces"] = {**(p.get("typefaces") or {}), f"{family}:{weight}": ref}


def _register_preparer():
    from ..render.prepare import register_preparer
    register_preparer("layer", "scene3d", _prepare_scene)


_register_preparer()
