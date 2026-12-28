from __future__ import annotations

from comfy_api.latest import io

from ..schema import registry
from .common import Layer, chain_out, param_input
from .effects import FX
from .kindparams import drive, value_inputs

SHOWN = ("exposure", "glare", "glare_size", "softness", "chromatic_aberration", "distortion", "vignette", "halation", "halation_size", "halation_color",
         "contrast", "shadows", "highlights", "grain", "grain_size", "tone_mapping")
ADVANCED = ("glare_size", "halation_size", "halation_color", "grain_size", "distortion", "shadows", "highlights")


class LensAndFilm(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_LensAndFilm", display_name="Lens and Film", category=FX,
            description="One lens and one film stock for the whole film: glare, softness, colour fringes, distortion, vignette, halation, tone "
                        "curve and grain, worked out on the light of the scene before it becomes a picture. Connect it once after the Group or "
                        "Sequence that holds the 3D Scenes, and every shot looks taken with the same camera; changing it leaves the 3D frames "
                        "Blender has drawn as they are. On a single 3D Scene or any other layer it works on that layer.",
            inputs=[Layer.Input("layer", tooltip="The 3D Scene, Group or Sequence it works on."),
                    *[param_input("chain", "lensFilm", n, optional=True, advanced=n in ADVANCED or None) for n in SHOWN], *value_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, values=None, value_params="", **kw) -> io.NodeOutput:
        kind = registry().get("chain", "lensFilm")
        p = {k: v for k, v in kw.items() if v != kind.param(k).default}
        return io.NodeOutput(chain_out(layer, "lensFilm", drive(p, values, value_params, "Lens and Film")))


NODES = [LensAndFilm]
