from __future__ import annotations

import copy
import os
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np
import torch
from comfy_api.latest import io

from ..schema.build import entry, layer
from ..schema.constants import FIT_MODES
from ..schema.effects import gl_transitions
from ..schema.presets import presets, transition_names
from ..depthsplit import depth_split
from .common import BIG, CAT, Layer, chain_in, easing_widget, image_ref, layer_out, number, parse_json, preset_params, resolver
from .effects import TRANSITION_EASINGS, _params_json

MAX_BATCH = 64
FIT = ("How the picture fits its box: cover fills it and cuts the edges off, contain shows all of it, fill stretches it, none keeps its "
       "own size.")


def mask_video(mask: torch.Tensor, fps: float, invert: bool = False) -> str:
    import av
    m = mask.detach().cpu().float()
    if m.ndim == 2:
        m = m[None]
    if invert:
        m = 1.0 - m
    n, h, w = m.shape
    h2, w2 = h + h % 2, w + w % 2
    fd, tmp = tempfile.mkstemp(prefix="c2v-matte-", suffix=".mp4")
    os.close(fd)
    try:
        with av.open(tmp, "w") as c:
            s = c.add_stream("libx264", rate=Fraction(fps).limit_denominator(1001))
            s.width, s.height, s.pix_fmt = w2, h2, "yuv420p"
            s.options = {"crf": "1", "preset": "veryfast"}
            for i in range(n):
                g = (m[i].clamp(0, 1).numpy() * 255 + 0.5).astype(np.uint8)
                if (h2, w2) != (h, w):
                    g = np.pad(g, ((0, h2 - h), (0, w2 - w)), mode="edge")
                rgb = np.repeat(g[..., None], 3, axis=-1)
                for p in s.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")):
                    c.mux(p)
            for p in s.encode():
                c.mux(p)
        return resolver().store_file(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


def matte_entry(fps: float, mask=None, mask_video_in=None, invert: bool = False) -> dict | None:
    from .common import video_ref
    if mask is not None:
        return entry("videoMatte", {"src": mask_video(mask, fps), "invert": bool(invert)})
    if mask_video_in is not None:
        return entry("videoMatte", {"src": video_ref(mask_video_in), "invert": bool(invert)})
    return None


class BatchToLayers(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_BatchToLayers", display_name="Batch To Layers", category=f"{CAT}/Composition",
            description="Many pictures at once, each as a layer of its own: a slideshow (sequence with transitions), a "
                        "stack (all at once, first at the bottom) or staggered (each starts interval later). times "
                        "sets each image's start and duration.",
            inputs=[io.Image.Input("images", tooltip="The pictures."),
                    io.Mask.Input("masks", optional=True,
                                  tooltip="See-through parts of each picture, as Load Image gives them; a single "
                                          "mask is used for all."),
                    io.Combo.Input("mode", options=["sequence", "stack", "stagger"], default="sequence",
                                   tooltip="sequence: one after the other; stack: all at once, the first at the bottom; stagger: each one joins "
                                           "interval seconds after the one before."),
                    number("image_duration", 2.0, "Seconds each picture stays.", "s", 0.01, optional=False),
                    io.Combo.Input("transition", options=transition_names(), default="crossfade", optional=True,
                                   tooltip="sequence: the transition at every seam."),
                    number("transition_duration", 0.5, "sequence: seconds two pictures overlap.", "s", 0.0),
                    number("interval", 0.3, "stagger: seconds between starts.", "s", 0.0),
                    io.String.Input("times", default="", optional=True,
                                    tooltip="Start and length of every picture in seconds: [[0, 2], [1.5, 3], ...] "
                                            "(stack, stagger); pictures without one follow mode."),
                    io.Combo.Input("fit", options=list(FIT_MODES), default="cover", optional=True, tooltip=FIT),
                    number("width", 1.0, "Width of the box each picture sits in, fraction of the canvas width.", "w", 0.0),
                    number("height", 1.0, "Height of the box each picture sits in, fraction of the canvas height.", "h", 0.0),
                    number("start", 0.0, "When the first picture appears, in seconds.", "s", 0.0),
                    io.Combo.Input("easing", options=TRANSITION_EASINGS, default="auto", optional=True,
                                   tooltip="How the transition speeds up and slows down; auto = as it is made.",
                                   extra_dict=easing_widget()),
                    io.String.Input("transition_params", default="{}", optional=True, advanced=True,
                                    extra_dict=preset_params("transition", {k: list(v.get("params") or {}) for k, v in gl_transitions().items()}),
                                    tooltip="Settings of the transition, e.g. {\"smoothness\": 0.5}; {} = its usual "
                                            "look.")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, images, mode, image_duration, masks=None, transition="crossfade", transition_duration=0.5,
                interval=0.3, times="", fit="cover", width=1.0, height=1.0, start=0.0,
                easing="auto", transition_params="{}") -> io.NodeOutput:
        n = images.shape[0]
        if n > MAX_BATCH:
            raise ValueError(f"Batch To Layers: {n} images, at most {MAX_BATCH}")
        tl = parse_json(times, "times", []) or []
        box = {"width": width, "height": height, "fit": fit}
        kids = []
        for i in range(n):
            m = None if masks is None else masks[min(i, masks.shape[0] - 1)][None]
            src = image_ref(images[i:i + 1], m)
            if mode == "sequence":
                kids.append(layer("image", {"src": src, **box}, duration=image_duration))
                continue
            s, d = (tl[i] if i < len(tl) else (i * interval if mode == "stagger" else 0.0, image_duration))
            kids.append(layer("image", {"src": src, **box}, start=float(s), duration=float(d) if d else None))
        if mode == "sequence":
            seam = {"preset": transition, "duration": float(transition_duration)}
            if easing != "auto":
                seam["easing"] = easing
            tp = _params_json(transition_params, "transition_params")
            if tp:
                seam["params"] = tp
            seams = [seam] * (n - 1) if transition != "cut" else []
            return io.NodeOutput(layer_out("sequence", {"transitions": seams}, start, 0.0, children=kids))
        return io.NodeOutput(layer("group", {}, start=start, children=kids))


class DepthSplit(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_DepthSplit", display_name="Depth Split", category=f"{CAT}/Composition",
            description="Cuts a picture into layers by distance, far to near, so that a Camera with parallax moves through it. "
                        "What a near layer hides is filled on the layers behind by stretching the colours at its edge; a "
                        "plate shows the real thing there.",
            inputs=[io.Image.Input("image", tooltip="The picture to cut up."),
                    io.Image.Input("depth", tooltip="A picture of how far away everything is, from a depth node."),
                    io.Int.Input("layers", default=4, min=2, max=8, tooltip="How many layers it is cut into."),
                    io.Combo.Input("near", options=["bright", "dark"], default="bright",
                                   tooltip="What is near in the depth picture: bright (Depth Anything, MiDaS) or "
                                           "dark."),
                    io.Combo.Input("split", options=["quantile", "even"], default="quantile",
                                   tooltip="quantile: every layer gets as much of the picture; even: every layer "
                                           "gets as much depth."),
                    number("softness", 0.03, "How softly one layer fades into the next at its cut.", "", 0.0, optional=False),
                    number("max_depth", 3.0, "How far away the farthest layer is for the Camera: 3 moves a quarter as "
                           "much as the nearest.", "times", 0.0, optional=False),
                    io.Combo.Input("fit", options=list(FIT_MODES), default="cover", optional=True, tooltip=FIT),
                    number("overscan", 1.08, "Scale of every layer, so camera moves do not show the edges.", "times", 0.0),
                    io.Image.Input("plate", optional=True,
                                   tooltip="The same picture with near subjects removed (inpainted): the layers "
                                           "behind a subject show it there instead of stretched edge colours."),
                    io.Mask.Input("plate_mask", optional=True,
                                  tooltip="Where the plate is used (1 = the inpainted area); without it, everywhere."),
                    io.String.Input("edges", default="", optional=True,
                                    tooltip="Where to cut, from far to near, as depths from 0 (far) to 1 (near): "
                                            "one number fewer than layers, e.g. 0.05, 0.2, 0.5. Used in place of "
                                            "split, so a person stays in one layer.")],
            outputs=[Layer.Output("layer"), io.Image.Output("images"), io.Mask.Output("masks")])

    @classmethod
    def execute(cls, image, depth, layers, near, split, softness, max_depth, fit="cover",
                overscan=1.08, plate=None, plate_mask=None, edges="") -> io.NodeOutput:
        cuts = [float(x) for x in edges.replace(",", " ").split()]
        parts, centres = depth_split(image, depth, layers, near, softness, split, plate, plate_mask, cuts)
        kids = []
        for i, rgba in enumerate(parts):
            dv = max_depth * (layers - 1 - i) / max(layers - 1, 1)
            src = resolver().store_image(rgba)
            kids.append(layer("image", {"src": src, "width": 1.0, "height": 1.0, "fit": fit},
                              chain=[entry("transform", {"depth": round(dv, 4), "scale": overscan})],
                              name=f"depth {i} ({centres[i]:.2f})"))
        imgs = torch.from_numpy(np.stack([p[..., :3] for p in parts]).astype(np.float32))
        masks = torch.from_numpy(np.stack([1.0 - p[..., 3] for p in parts]).astype(np.float32))
        return io.NodeOutput(layer("group", {}, children=kids), imgs, masks)


def effect_stacks() -> dict:
    return presets().get("effect_stacks", {})


def _retime(v, offset: float, scale: float):
    if isinstance(v, dict):
        if v.get("kind") == "keyframes" and isinstance((v.get("params") or {}).get("keys"), list):
            out = copy.deepcopy(v)
            for k in out["params"]["keys"]:
                k["t"] = round(k["t"] * scale + offset, 6)
            return out
        return {k: _retime(x, offset, scale) for k, x in v.items()}
    if isinstance(v, list):
        return [_retime(x, offset, scale) for x in v]
    return v


class EffectStack(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        names = list(effect_stacks())
        return io.Schema(
            node_id="C2V_EffectStack", display_name="Effect Stack", category=f"{CAT}/Effects",
            description="Ready-made looks from several effects: glitch, light leaks, film, VHS.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), io.Combo.Input("stack", options=names, default=names[0], tooltip="The look."),
                    number("time_offset", 0.0, "Seconds after the start of the layer when the look starts.", "s"),
                    number("time_scale", 1.0, "Slows the look down (2 = half as fast) or speeds it up (0.5 = twice as "
                           "fast).", "times", 0.01),
                    io.Int.Input("hold", default=0, min=0, max=int(BIG), optional=True,
                                 tooltip="Frames the look stands still before it jumps on; 0 = it changes on every "
                                         "frame.")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, stack, time_offset=0.0, time_scale=1.0, hold=0) -> io.NodeOutput:
        st = effect_stacks().get(stack)
        if st is None:
            raise ValueError(f"Effect Stack: unknown stack {stack!r}")
        out = layer
        for e in st["effects"]:
            p = {"name": e["name"], **_retime(e.get("params") or {}, time_offset, time_scale)}
            if hold:
                p["hold"] = int(hold)
            out = chain_in(out, "effect", p)
        return io.NodeOutput(out)


NODES = [BatchToLayers, DepthSplit, EffectStack]
