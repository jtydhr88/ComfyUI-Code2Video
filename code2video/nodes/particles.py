from __future__ import annotations

import re

from comfy_api.latest import io

from ..schema import registry
from ..schema.presets import presets
from .common import CAT, Layer, NothingYet, image_ref, layer_out, param_input, parse_json, timing_inputs
from .kindparams import convert, optional, rows

PART_OPT = ["emitter_layer", "emitter_width", "emitter_height", "emitter_angle", "emit_start", "emit_end", "prewarm", "lifetime",
            "lifetime_var", "speed", "speed_var", "direction", "spread", "radial", "gravity", "drag", "turbulence",
            "turbulence_scale", "turbulence_speed", "size", "size_end", "size_var", "opacity", "opacity_end", "fade_in",
            "fade_out", "color_mode", "sprite", "softness", "softness_var", "streak_length", "aspect", "rotation",
            "rotation_var", "spin", "spin_var", "flip", "twinkle", "twinkle_speed", "blend", "max_particles", "opacity_scale"]
PART_ADV = {"emitter_angle", "emit_start", "emit_end", "lifetime_var", "speed_var", "turbulence_scale", "turbulence_speed",
            "size_var", "opacity_end", "fade_in", "fade_out", "color_mode", "softness_var", "streak_length", "aspect",
            "rotation", "rotation_var", "spin_var", "flip", "twinkle_speed", "max_particles", "opacity_scale"}


def colors(text: str) -> list[str]:
    t = (text or "").strip()
    if t.startswith("["):
        return parse_json(t, "colors")
    return [c.strip() for c in re.split(r"[\n;]|,(?![^(]*\))", t) if c.strip()]


def without_untouched(preset: str, params: dict) -> dict:
    k = registry().get("layer", "particles")
    usual = {n: k.param(n).default for n in params}
    own = {n: v for n, v in (presets()["particles"].get(preset) or {}).get("params", {}).items() if n not in ("bursts", "colors") and v != k.param(n).default}
    if not own or not own.keys() <= params.keys() or sum(params[n] == usual[n] for n in own) < sum(params[n] == v for n, v in own.items()):
        return params
    return {n: v for n, v in params.items() if v != usual[n]}


class ParticlesLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_ParticlesLayer", display_name="Particles Layer", category=f"{CAT}/Layers",
            description="Particles: confetti, snow, dust, sparks, bokeh, embers, stars or your own. Where they are born, how "
                        "many, how they fly, how long they live, how they look. The fields are what is drawn; an input left "
                        "out of an API prompt takes the preset's value. The layer covers the canvas.",
            inputs=[param_input("layer", "particles", "preset"), param_input("layer", "particles", "seed"),
                    param_input("layer", "particles", "emitter", optional=True),
                    param_input("layer", "particles", "x", optional=True),
                    param_input("layer", "particles", "y", optional=True),
                    param_input("layer", "particles", "rate", optional=True),
                    io.String.Input("bursts", default="", optional=True,
                                    tooltip="Many particles at once, one burst per line: 'seconds: count'. Empty = the preset's."),
                    io.String.Input("colors", default="", optional=True,
                                    tooltip="Colours of the particles, separated by commas; empty = the preset's (without a preset white)."),
                    *optional("particles", PART_OPT, PART_ADV),
                    io.Image.Input("emitter_image", optional=True,
                                   tooltip="The particles are born on the solid parts of this picture, whatever emitter says; Join "
                                           "Image with Alpha gives a picture see-through parts."),
                    io.Image.Input("sprite_image", optional=True,
                                   tooltip="Every particle is this picture, whatever sprite says."),
                    io.Mask.Input("sprite_mask", optional=True, tooltip="The see-through parts of sprite_image, as Load Image gives them."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, preset, seed, bursts="", colors="", emitter_image=None, sprite_image=None, sprite_mask=None,
                start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        params = without_untouched(preset, convert("particles", kw))
        params.update(preset=preset, seed=seed)
        if bursts.strip():
            params["bursts"] = [list(r[:2]) if isinstance(r, list) else r for r in rows(bursts, "bursts", 2)]
        if colors.strip():
            params["colors"] = globals()["colors"](colors)
        if emitter_image is not None:
            params["emitter_image"] = image_ref(emitter_image)
            params["emitter"] = "image"
        elif params.get("emitter") == "image":
            raise NothingYet("emitter image needs a picture: connect one to emitter_image")
        if params.get("emitter") == "layer" and not params.get("emitter_layer"):
            raise NothingYet("emitter layer needs a layer: write the id of a Shape Layer (Layer ID node) into emitter_layer")
        if sprite_image is not None:
            params["sprite_image"] = image_ref(sprite_image, sprite_mask)
            params["sprite"] = "image"
        elif params.get("sprite") == "image":
            raise NothingYet("sprite image needs a picture: connect one to sprite_image")
        return io.NodeOutput(layer_out("particles", params, start, duration))


NODES = [ParticlesLayer]
