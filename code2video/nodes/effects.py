from __future__ import annotations

import copy
import json

import numpy as np
from comfy_api.latest import io

from ..input_files import file_widget
from ..schema.build import layer
from ..schema.constants import EASINGS
from ..schema.effects import effect, effect_names, gl_transitions
from ..schema.presets import transition_names
from ..schema.timing import intrinsic
from ..render.motion_blur import DEFAULTS as BLUR_DEFAULTS
from .common import (CAT, Composition, Layer, NothingYet, chain_in, chain_out, easing_widget, layer_out, norm_src, number, ordered,
                     param_input, parse_json, preset_params, resolver, src_mtime, timing_inputs)
from .kindparams import drive, value_inputs

FX = f"{CAT}/Effects"


def _params_json(text: str, what: str) -> dict:
    p = parse_json(text, what, {}) or {}
    if not isinstance(p, dict):
        raise ValueError(f"{what}: write the settings as {{\"name\": value}}, separated by commas")
    return p


class Effect(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Effect", display_name="Effect", category=FX,
            description="Changes how a layer looks: blur, colours, glow, chromatic aberration, distortions, grain and many more. "
                        "Several in a row work one after the other. On an Adjustment Layer the effect applies to everything "
                        "below it.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."),
                    io.Combo.Input("effect", options=effect_names(), default="glow",
                                   tooltip="The effect. A connected Custom Effect is used in its place."),
                    io.String.Input("params", default="{}", multiline=True, optional=True,
                                    extra_dict=preset_params("effect", {k: list(effect(k).get("params") or {}) for k in effect_names()}),
                                    tooltip="Settings of the effect, e.g. {\"radius\": 0.02, \"intensity\": 1.5} for glow; those left "
                                            "out keep their usual value. A changing value goes to values. "
                                            "{\"$param\": \"name\"} takes a value of the form."),
                    io.String.Input("custom_effect", optional=True, force_input=True,
                                    tooltip="An effect of your own, from the Custom Effect node."),
                    *value_inputs(),
                    io.Image.Input("image", optional=True,
                                   tooltip="A picture the effect works with: the colour table (LUT) of the lut effect, or the "
                                           "texture or depth map of a Custom Effect."),
                    io.String.Input("image_param", default="image", optional=True, advanced=True,
                                    tooltip="Custom Effect: the name of its setting the picture goes to."),
                    io.String.Input("image_src", default="", optional=True,
                                    tooltip="The same from a file in ComfyUI's input folder: a picture or a .cube LUT.", extra_dict=file_widget("lut"))],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, effect="glow", params="{}", custom_effect=None, values=None, value_params="",
                image=None, image_param="image", image_src="") -> io.NodeOutput:
        p = _params_json(params, "Effect params")
        if image is not None:
            from .common import image_ref
            p[image_param.strip() or "image"] = image_ref(image)
        elif image_src.strip():
            p[image_param.strip() or "image"] = norm_src(image_src)
            resolver().resolve(norm_src(image_src))
        if custom_effect:
            p = {"name": "custom", "shader": parse_json(custom_effect, "custom_effect"), **p}
        else:
            p = {"name": effect, **p}
        p = drive(p, values, value_params, "Effect")
        return io.NodeOutput(chain_in(layer, "effect", p))

    @classmethod
    def fingerprint_inputs(cls, image=None, image_src="", **kw):
        return None if image is not None or not image_src.strip() else src_mtime(image_src)


SHADER_EXAMPLE = """// uv: 0-1 (v up); tex is premultiplied; u_<param>, u_time (s), u_resolution (px) are set for you
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) {
  vec2 d = vec2(sin(uv.y * 40.0 + u_time * 6.0) * u_amount, 0.0);
  return texture2D(tex, uv + d);
}"""
PARAMS_EXAMPLE = json.dumps({"amount": {"type": "number", "default": 0.01, "min": 0, "max": 0.2}})


class CustomEffect(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CustomEffect", display_name="Custom Effect", category=FX,
            description="An effect of your own for the Effect node, written in GLSL: a GLSL ES 1.00 function vec4 effect(sampler2D "
                        "tex, vec2 uv, vec2 resolution) plus its params, with the same names and helpers as the "
                        "built-in effects. Several passes: separate them with a line // @pass.",
            inputs=[io.String.Input("glsl", default=SHADER_EXAMPLE, multiline=True, extra_dict={"widgetType": "C2V_CODE"},
                                    tooltip="The program that gives every pixel its colour."),
                    io.String.Input("params", default=PARAMS_EXAMPLE, multiline=True, optional=True,
                                    tooltip="The settings of the effect: {name: {type, default, min?, max?, options?, unit?}}; types number, "
                                            "int, bool, enum, color, vec2, vec3; unit 'h' = fraction of the canvas "
                                            "height, passed to the shader in pixels."),
                    io.String.Input("pad", default="{}", optional=True, advanced=True,
                                    tooltip="More room round the layer for an effect that draws beyond its edge, as so many times a "
                                            "setting: {\"radius\": 2}; h counts in canvas heights.")],
            outputs=[io.String.Output("custom_effect")])

    @classmethod
    def execute(cls, glsl, params=PARAMS_EXAMPLE, pad="{}") -> io.NodeOutput:
        shader = {"glsl": glsl, "params": _params_json(params, "Custom Effect params")}
        pad_v = _params_json(pad, "Custom Effect pad")
        if pad_v:
            shader["pad"] = pad_v
        chain_in(layer("shape", {}), "effect", {"name": "custom", "shader": shader}, {"shader": "glsl"})
        return io.NodeOutput(json.dumps(shader))


def _mask_ref(mask) -> str:
    m = mask[0].detach().cpu().numpy() if mask.ndim == 3 else mask.detach().cpu().numpy()
    arr = np.concatenate([np.ones(m.shape + (3,), np.float32), m[..., None].astype(np.float32)], axis=-1)
    return resolver().store_image(arr)


class Mask(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n, **k: param_input("chain", "mask", n, optional=True, **k)  # noqa: E731
        return io.Schema(
            node_id="C2V_Mask", display_name="Mask", category=FX,
            description="Masks a layer by a shape in its box (rect, rounded rect, ellipse, SVG path; "
                        "feather, invert), by another layer (connect source), or by a mask picture "
                        "stretched over the layer. Connected values move or resize the shape over time.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), p("mode"), p("shape"), p("x"), p("y"), p("width"), p("height"),
                    p("rotation"), p("radius"), p("feather"), p("invert"), p("matte"),
                    p("path", advanced=True, widget={"widgetType": "C2V_PATH", "pathSpace": "mask"}),
                    Layer.Input("source", optional=True, tooltip="mode layer: the layer that cuts this one out."),
                    io.Mask.Input("mask", optional=True, tooltip="mode image: shows the layer where the mask is white."),
                    *value_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, mode="shape", source=None, mask=None, values=None, value_params="", **kw) -> io.NodeOutput:
        p = drive({"mode": mode, **kw}, values, value_params, "Mask")
        if mode == "layer":
            if source is None:
                raise NothingYet("mode layer cuts by another layer: connect one to source")
            p["source"] = copy.deepcopy(source)
        if mode == "image":
            if mask is None:
                raise NothingYet("mode image cuts by a picture: connect one to mask")
            p["src"], p["matte"] = _mask_ref(mask), "alpha"
        return io.NodeOutput(chain_out(layer, "mask", p))


class AdjustmentLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_AdjustmentLayer", display_name="Adjustment Layer", category=FX,
            description="A layer whose effects apply to every layer below it in the same composition or group, "
                        "while it is on screen. Chain Effect nodes after it, then connect it above the layers it "
                        "should change. Chain a Mask after the effects to limit them to the mask (a frosted card: "
                        "blur masked by the card's shape, or by the card layer as matte).",
            inputs=timing_inputs(),
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, start=0.0, duration=0.0) -> io.NodeOutput:
        return io.NodeOutput(layer_out("adjustment", {}, start, duration))


class MotionBlur(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_MotionBlur", display_name="Motion Blur", category=FX,
            description="Blurs what moves, as the open shutter of a film camera does. With no layer's Transform motion_blur switched on the whole frame blurs (each sample "
                        "a full render, so 8 samples take about 8 times as long); with some switched on only those "
                        "layers blur and the rest stay sharp. Samples 1 turns motion blur off.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node."),
                    io.Int.Input("samples", default=BLUR_DEFAULTS["samples"], min=1, max=64,
                                 tooltip="How many pictures are blended into each frame: more = smoother blur, slower. 1 = no motion blur."),
                    number("shutter", BLUR_DEFAULTS["shutter"], "How long the shutter is open: 180 = half a frame, the look of film; 360 = a "
                           "whole frame, a longer blur.", "deg", 0.0, optional=False),
                    number("phase", BLUR_DEFAULTS["phase"], "Where the blur lies: -90 with a shutter of 180 puts it evenly before and after "
                           "the moment of the frame, 0 after it.", "deg", advanced=True)],
            outputs=[Composition.Output("composition")])

    @classmethod
    def execute(cls, composition, samples=8, shutter=180.0, phase=-90.0) -> io.NodeOutput:
        out = dict(composition)
        out["canvas"] = {**composition["canvas"],
                         "motion_blur": {"samples": int(samples), "shutter": float(shutter), "phase": float(phase)}}
        return io.NodeOutput(out)


TRANSITION_EASINGS = ["auto", *[e for e in EASINGS if e != "step"]]


class Sequence(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Sequence", display_name="Sequence", category=f"{CAT}/Composition",
            description="Plays the layers one after another (scene0 first). Each scene needs a duration. A "
                        "transition overlaps two scenes by its duration, so the sequence is the sum of the scenes "
                        "minus the transitions. Some transitions move the scenes, others melt "
                        "one picture into the next.",
            inputs=[io.Autogrow.Input("scenes", template=io.Autogrow.TemplatePrefix(
                        Layer.Input("scene"), prefix="scene", min=1, max=100),
                        tooltip="Scenes in playing order."),
                    io.Combo.Input("transition", options=transition_names(), default="crossfade",
                                   tooltip="Transition at every seam (see transitions for one per seam)."),
                    number("transition_duration", 0.6, "Seconds the two scenes overlap.", "s", 0.0, optional=False),
                    io.Combo.Input("easing", options=TRANSITION_EASINGS, default="auto", optional=True,
                                   tooltip="How the transition speeds up and slows down; auto = as it is made.", extra_dict=easing_widget()),
                    io.String.Input("transition_params", default="{}", optional=True, advanced=True,
                                    extra_dict=preset_params("transition", {k: list(v.get("params") or {}) for k, v in gl_transitions().items()}),
                                    tooltip="Settings of the transition, e.g. {\"smoothness\": 0.5}; {} = its usual look."),
                    io.String.Input("transitions", default="", multiline=True, optional=True, advanced=True,
                                    tooltip="A transition of its own for every cut, in place of the one above: [{\"preset\": \"cut\"}, "
                                            "{\"preset\": \"circleOpen\", \"duration\": 1, \"params\": {...}}]."),
                    number("start", 0.0, "When the first scene begins, in seconds after the start of the film or Group.", "s", 0.0)],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, scenes, transition="crossfade", transition_duration=0.6, easing="auto", transition_params="{}",
                transitions="", start=0.0) -> io.NodeOutput:
        kids = [copy.deepcopy(k) for k in ordered(scenes)]
        for k in kids:
            k.pop("start", None)
        seams = parse_json(transitions, "transitions", None)
        if seams is None:
            one = {"preset": transition, "duration": float(transition_duration)}
            if easing != "auto":
                one["easing"] = easing
            tp = _params_json(transition_params, "transition_params")
            if tp:
                one["params"] = tp
            seams = [] if transition == "cut" else [dict(one) for _ in range(max(len(kids) - 1, 0))]
        if not isinstance(seams, list):
            raise ValueError("transitions must be a JSON list, one per seam")
        long = [i for i, k in enumerate(kids) if intrinsic(k) is None]
        if long:
            raise ValueError(f"scene{long[0]} has no length: give it a duration above 0, so the next scene knows when to begin")
        return io.NodeOutput(layer_out("sequence", {"transitions": seams}, start, 0.0, children=kids))


NODES = [Effect, CustomEffect, Mask, AdjustmentLayer, MotionBlur, Sequence]
