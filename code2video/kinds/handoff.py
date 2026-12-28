from __future__ import annotations

import base64
import io
import mimetypes
from pathlib import Path

import numpy as np
from PIL import Image

from ..media import extract_frames
from ..render.prepare import register_preparer
from ..schema.effects import effect
from ..schema.registry import Param as P, register
from ..schema.validate import register_check

register("chain", "videoMatte", [
    P("src", "media", None, "Matte video: its luma is the video layer's opacity (white = shown), frame i of the matte "
      "on frame i of the source.", required=True, animatable=False),
    P("invert", "bool", False, "Show where the matte is black instead.", animatable=False),
    P("fps", "number", 0.0, "Matte frame rate; 0 = its own (a MASK batch is written at the video's rate).", min=0,
      animatable=False, unit="fps"),
], "A per-frame matte on a video layer, frame-aligned with the source (trim_start, loop and time remaps "
   "apply to both).", script="kinds/matte.js")


def _check(v, obj, path, layer) -> None:
    if layer is not None and layer.get("kind") != "video":
        v.err(path, "videoMatte works on video layers only.")


def _prepare(entry: dict, ctx) -> None:
    lyr, p = ctx.span.layer, entry.get("params") or {}
    lp = lyr.get("params") or {}
    trim = float(lp.get("trim_start", 0))
    length = None if lp.get("loop") or ctx.time_remapped() else ctx.span.end - ctx.span.zero + 1.0 / ctx.fps
    w, h = int(ctx.composition["canvas"]["width"]), int(ctx.composition["canvas"]["height"])
    info = extract_frames(ctx.resolver.resolve(p["src"]), ctx.resolver.cache / "frames", trim_start=trim,
                          length=length, max_size=(w, h))
    p["frames"] = {"url": f"/vf/{Path(info['dir']).name}/{{i}}.{info['ext']}", "fps": float(p.get("fps") or info["fps"]),
                   "count": info["count"]}
    entry["params"] = p


def _cube_png(path: Path) -> bytes:
    n, rows = 0, []
    for line in path.read_text("utf-8", errors="replace").splitlines():
        w = line.split("#", 1)[0].split()
        if not w:
            continue
        if w[0] == "LUT_3D_SIZE":
            n = int(w[1])
        elif w[0] == "LUT_1D_SIZE":
            raise ValueError(f"{path.name}: a 1D LUT; the lut effect takes 3D LUTs")
        elif w[0] in ("DOMAIN_MIN", "DOMAIN_MAX") and [float(x) for x in w[1:4]] != [float(w[0] == "DOMAIN_MAX")] * 3:
            raise ValueError(f"{path.name}: {' '.join(w)}; the lut effect takes LUTs over 0-1")
        elif w[0][0] in "+-.0123456789":
            rows.append([float(x) for x in w[:3]])
    if not n or len(rows) != n ** 3:
        raise ValueError(f"{path.name}: needs LUT_3D_SIZE N and N^3 rows, got size {n} and {len(rows)} rows")
    a = np.asarray(rows).reshape(n, n, n, 3).transpose(1, 0, 2, 3).reshape(n, n * n, 3)
    buf = io.BytesIO()
    Image.fromarray(np.rint(np.clip(a, 0, 1) * 255).astype(np.uint8)).save(buf, "PNG")
    return buf.getvalue()


def _effect_images(entry: dict, ctx) -> None:
    p = entry.get("params") or {}
    decls = (p.get("shader") or {}).get("params") or {} if p.get("name") == "custom" else \
        (effect(p.get("name")) or {}).get("params") or {}
    for n, d in decls.items():
        if isinstance(d, dict) and d.get("type") == "image":
            ref = p.get(n, d.get("default"))
            if isinstance(ref, str) and ref and not ref.startswith("data:"):
                path = ctx.resolver.resolve(ref)
                if path.suffix.lower() == ".cube":
                    p[n] = "data:image/png;base64," + base64.b64encode(_cube_png(path)).decode("ascii")
                    continue
                mime = mimetypes.guess_type(path.name)[0] or "image/png"
                p[n] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


register_check("chain", "videoMatte", _check)
register_preparer("chain", "videoMatte", _prepare)
register_preparer("chain", "effect", _effect_images)
