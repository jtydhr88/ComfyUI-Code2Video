from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from comfy_api.latest import InputImpl, Types, io

from ..media import ANNOTATED, MediaError, MediaResolver, clear_png, plain_ref
from ..plain import mistakes, said
from ..render.blender.convert import files_of
from ..render.native.three_d.radiance import FROM_SRGB
from ..render.native.three_d.scene import linear
from ..render.reuse import content
from ..schema import NothingYet, build, registry, units  # noqa: F401
from ..schema.validate import own_problems, value_problem
from ..schema.values import PARAM_KEY, TEMPLATE_RE, param_names_used
from ..schema.constants import (TYPE_ANIM_VALUE, TYPE_AUDIO_TRACK, TYPE_COMPOSITION, TYPE_LAYER, TYPE_OBJECT3D,
                                TYPE_PARAMS)

Composition = io.Custom(TYPE_COMPOSITION)
Layer = io.Custom(TYPE_LAYER)
AnimValue = io.Custom(TYPE_ANIM_VALUE)
Object3D = io.Custom(TYPE_OBJECT3D)
AudioTrack = io.Custom(TYPE_AUDIO_TRACK)
Params = io.Custom(TYPE_PARAMS)

CAT = "Code2Video"
BIG = 1e15
KEPT = io.ControlAfterGenerate.fixed


def resolver() -> MediaResolver:
    return MediaResolver(allow_files=False)


def number(name: str, default: float, tooltip: str, unit: str = "", lo: float | None = None, hi: float | None = None, *,
           step: float | None = None, optional: bool = True, advanced: bool | None = None):
    return io.Float.Input(name, display_name=units.label(name, unit), default=default, min=-BIG if lo is None else lo,
                          max=BIG if hi is None else hi, step=step or units.step(unit, default), optional=optional, tooltip=tooltip,
                          advanced=advanced)


def seed_input(default: int, tooltip: str, optional: bool = True, advanced: bool | None = None, lo: int = 0):
    return io.Int.Input("seed", default=default, min=lo, max=2 ** 31 - 1, optional=optional, tooltip=tooltip, advanced=advanced,
                        control_after_generate=KEPT)


def param_input(family: str, kind: str, name: str, *, default: Any = ..., optional: bool = False,
                tooltip: str | None = None, advanced: bool | None = None, widget: dict | None = None):
    p = registry().get(family, kind).param(name)
    d = p.default if default is ... else default
    tip = tooltip or p.doc
    if p.type == "number":
        return number(name, d, tip, p.unit, p.min, p.max, optional=optional, advanced=advanced)
    if p.type == "int":
        if name == "seed":
            return seed_input(d, tip, optional, advanced, 1 - 2 ** 31 if p.min is None else int(p.min))
        return io.Int.Input(name, default=d, min=int(p.min) if p.min is not None else -int(BIG),
                            max=int(p.max) if p.max is not None else int(BIG), optional=optional, tooltip=tip,
                            advanced=advanced)
    if p.type == "bool":
        return io.Boolean.Input(name, default=bool(d), optional=optional, tooltip=tip, advanced=advanced)
    if p.type == "enum":
        return io.Combo.Input(name, options=list(p.options), default=d, optional=optional, tooltip=tip,
                              advanced=advanced)
    if p.type == "text":
        return io.String.Input(name, default=d or "", multiline=True, optional=optional, tooltip=tip,
                               advanced=advanced)
    if p.type == "fill":
        return io.String.Input(name, default=d if isinstance(d, str) else json.dumps(d), optional=optional,
                               tooltip=tip + " A gradient is written {\"type\": \"linear\", \"angle\": 180, \"stops\": "
                               "[[0, \"#ff0000\"], [1, \"#0000ff\"]]}; angle 180 runs top to bottom, 90 left "
                               "to right, 0 bottom to top.", advanced=advanced,
                               extra_dict={"widgetType": "C2V_FILL"})
    if widget is None:
        widget = {"color": {"widgetType": "C2V_FILL", "solid": True}, "easing": easing_widget(text=True)}.get(p.type)
    return io.String.Input(name, default="" if d is None else (d if isinstance(d, str) else json.dumps(d)),
                           optional=optional, tooltip=tip, advanced=advanced, extra_dict=widget)


def easing_widget(custom: str | None = None, text: bool = False) -> dict:
    return {"widgetType": "C2V_EASING", **({"easingCustom": custom} if custom else {}),
            **({"easingText": True} if text else {})}


def timing_inputs() -> list:
    return [
        number("start", 0.0, "When the layer appears, in seconds after the start of the film, or of the Group or Precomp it is in.", "s", 0.0),
        number("duration", 0.0, "How long the layer stays, in seconds. 0 = to the end of the film or Group; a video or a Precomp then "
                                "lasts its own length.", "s", 0.0),
    ]


def parse_json(text: str, what: str, default: Any = None) -> Any:
    text = (text or "").strip()
    if not text:
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        raise ValueError(f"{what}: not valid JSON ({e.msg} at line {e.lineno} column {e.colno})") from None


def parse_fill(text: str) -> Any:
    t = (text or "").strip()
    return parse_json(t, "fill") if t.startswith("{") and not t.startswith("{{") else t


def preset_params(source: str, params: dict[str, list[str]]) -> dict:
    return {"presetInput": source, "presetParams": params}


def norm_src(src: str) -> str:
    s = (src or "").strip()
    if TEMPLATE_RE.search(s) or PARAM_KEY in s:
        raise MediaError(f"a media file cannot take a form value ({s}): the file is read before the values are laid. Give the layer the file itself, or "
                         "connect a core Load Image, Load Video or Load Audio node, whose own file picker the user changes")
    if ANNOTATED.fullmatch(s):
        return plain_ref(s)
    if ":" in s and s.split(":", 1)[0] in ("input", "output", "temp", "sha256", "file"):
        return s
    return f"input:{s.replace(os.sep, '/')}"


def on_its_own(node: str, layer: dict, instead: str, given: dict | None = None) -> None:
    names = sorted(param_names_used(layer) - set(given or {}))
    if names:
        raise ValueError(f"{node}: this layer uses form values ({', '.join(names)}), which the Composition holds. {instead}")


def src_mtime(src: str) -> float | list | None:
    try:
        media = resolver()
        path = media.resolve(norm_src(src))
        files = files_of(path, media.cache / "blend")
        return [os.path.getmtime(path), *map(content, files)] if files else os.path.getmtime(path)
    except (MediaError, OSError):
        return None


def image_ref(image, mask=None) -> str:
    arr = image[0].detach().cpu().numpy()
    if mask is not None:
        m = mask[0].detach().cpu().numpy() if mask.ndim == 3 else mask.detach().cpu().numpy()
        if m.shape != arr.shape[:2]:
            from PIL import Image
            m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(arr.shape[1::-1])) / 255.0
        arr = np.concatenate([arr[..., :3], (1.0 - m)[..., None]], axis=-1)
    return resolver().store_image(arr)


def surroundings_refs(images, color_space: str) -> list[str]:
    r = resolver()
    arrs = [x.detach().cpu().float().numpy()[..., :3] for x in images]
    if color_space == "linear":
        return [r.store_light(a) for a in arrs]
    return [r.store_light(linear(a), FROM_SRGB) if a.max() > 1 else r.store_image(a) for a in arrs]


def empty_layer(start: float, duration: float, box: dict) -> dict:
    clear = resolver().store_bytes(clear_png(), "png")
    return layer_out("image", {"src": clear, **{k: v for k, v in box.items() if k in ("fit", "width", "height")}}, start, duration)


def video_ref(video) -> str:
    r = resolver()
    c = video.get_components() if isinstance(video, InputImpl.VideoFromComponents) else None
    if c is None and tuple(video.get_active_trim_window()) == (0, 0) and video.get_active_crop_rect() is None:
        src = video.get_stream_source()
        if isinstance(src, str) and os.path.isfile(src):
            return r.ref_for_path(src)
    alpha = c is not None and (c.alpha is not None or c.images.shape[-1] == 4)
    fd, tmp = tempfile.mkstemp(prefix="c2v-video-", suffix=".mov" if alpha else ".mp4")
    os.close(fd)
    try:
        video.save_to(tmp, format=Types.VideoContainer.MOV if alpha else Types.VideoContainer.MP4,
                      codec=Types.VideoCodec.PRORES if alpha else Types.VideoCodec.H264)
        return r.store_file(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


def complete(family: str, kind: str, params: dict) -> dict:
    k = registry().get(family, kind)
    return {**copy.deepcopy(k.defaults()), **params}


def sound(obj: dict, family: str, holder: dict | None = None, names: dict | None = None) -> dict:
    wrong = own_problems(obj, family, holder)
    kept = mistakes.get()
    if kept is not None:
        kept += wrong
    elif wrong:
        raise ValueError("\n".join(dict.fromkeys(said(i, names) for i in wrong)))
    return obj


def colour_problem(text: str) -> str:
    t = text.strip()
    return "" if not t or TEMPLATE_RE.search(t) else value_problem(t, "background", {"type": "color"})


def layer_out(kind: str, params: dict, start: float, duration: float, *, names: dict | None = None, **kw) -> dict:
    return sound(build.layer(kind, params if kind == "particles" else complete("layer", kind, params), start=start,
                             duration=duration if duration and duration > 0 else None, **kw), "layer", names=names)


def chain_in(target: dict, kind: str, params: dict, names: dict | None = None) -> dict:
    out = build.append(target, kind, params)
    sound(out["chain"][-1], "chain", out, names)
    return out


def chain_out(target: dict, kind: str, params: dict) -> dict:
    return chain_in(target, kind, complete("chain", kind, params))


def anim_out(kind: str, params: dict) -> dict:
    return sound(build.entry(kind, complete("anim", kind, params)), "anim")


def ordered(group: dict | None) -> list:
    if not group:
        return []
    def key(k):
        digits = "".join(ch for ch in k if ch.isdigit())
        return int(digits) if digits else 0
    return [group[k] for k in sorted(group, key=key) if group[k] is not None]
