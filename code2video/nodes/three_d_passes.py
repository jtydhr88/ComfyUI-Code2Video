from __future__ import annotations

import numpy as np
import torch
from comfy_api.latest import io

from ..schema.build import composition as build_comp
from ..schema.timing import content_duration
from .common import Composition, Layer, number, on_its_own, resolver
from .three_d_inputs import CAT3


class Passes3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DPasses", display_name="3D Passes", category=CAT3,
            description="Pictures of a 3D Scene for other nodes, such as a ControlNet: how far away everything is, which way it "
                        "faces, which object is where, the shading of creases and the shadows. One picture for each time.",
            inputs=[io.MultiType.Input("source", types=[Composition, Layer],
                                       tooltip="The Composition with the 3D Scene in it, or the 3D Scene itself. A "
                                               "scene that uses values of the form needs its Composition."),
                    io.String.Input("times", default="0",
                                    tooltip="Moments in seconds, separated by commas; one picture each. With a "
                                            "Composition they count from the start of the film, with a layer from "
                                            "its own start."),
                    io.String.Input("layer", default="", optional=True,
                                    tooltip="With several 3D Scenes in the Composition: which one, by its id, its "
                                            "name or its number (0 = the first); empty = the first."),
                    io.Int.Input("width", default=0, min=0, max=8192, step=2, optional=True,
                                 tooltip="Width in pixels when a layer is connected; 0 = 1024."),
                    io.Int.Input("height", default=0, min=0, max=8192, step=2, optional=True,
                                 tooltip="Height in pixels when a layer is connected; 0 = 1024."),
                    io.Combo.Input("depth", options=["normalized", "raw"], default="normalized", optional=True,
                                   tooltip="normalized: near is white, far is dark, nothing is black, as depth "
                                           "ControlNets expect; raw: the distance itself in scene units, 0 where "
                                           "there is nothing."),
                    io.Combo.Input("normal_space", options=["view", "world"], default="view", optional=True,
                                   tooltip="Directions as seen from the camera (view, for normal ControlNets) or in "
                                           "the scene (world)."),
                    io.Int.Input("object_index", default=-1, min=-1, max=999, optional=True,
                                 tooltip="Which object the mask shows, counted from 0; a 3D Group counts with "
                                         "everything in it, and its objects have the next numbers. -1 = all."),
                    io.Boolean.Input("ambient_occlusion", default=False, optional=True,
                                     tooltip="Also give the shading of creases and corners (ao); off = white."),
                    number("ao_radius", 1.0, "How far that shading reaches, scene units.", "scene", 0.001, advanced=True),
                    io.Boolean.Input("shadow", default=False, optional=True,
                                     tooltip="Also give the shadows as a mask, for every light that casts them; off "
                                             "= black.")],
            outputs=[io.Image.Output("depth"), io.Image.Output("normal"), io.Mask.Output("object_mask"),
                     io.Image.Output("object_ids"), io.Image.Output("ao"), io.Mask.Output("shadow")])

    @classmethod
    def execute(cls, source, times="0", layer="", width=0, height=0, depth="normalized", normal_space="view",
                object_index=-1, ambient_occlusion=False, ao_radius=1.0, shadow=False) -> io.NodeOutput:
        from ..render.native import install_help, missing
        gone = missing()
        if gone:
            raise RuntimeError(f"3D Passes: {install_help(gone)}")
        from ..render.native.three_d.passes import depth_image, id_image, normal_image, scene_passes
        ts = [float(x) for x in str(times).replace(";", ",").split(",") if x.strip()] or [0.0]
        if source.get("kind") == "composition":
            comp = source
        else:
            on_its_own("3D Passes", source, "Connect the Composition instead; with several 3D Scenes in it, name this one in layer.")
            dur = max(content_duration([source]) or 5.0, max(ts) + 1.0)
            comp = build_comp([source], width=width or 1024, height=height or 1024, fps=30.0, duration=dur)
            layer = ""
        names = ("depth", "normal", "object_id") + (("ao",) if ambient_occlusion else ()) + \
            (("shadow",) if shadow else ())
        out, warnings = scene_passes(comp, ts, names, layer=layer, normal_space=normal_space, ao_radius=ao_radius,
                                     object_index=object_index, resolver=resolver())
        for w in warnings:
            print(f"[Code2Video] {w}")
        ids = [o["object_id"] for o in out]
        mask = np.stack([o["object_mask"] for o in out]).astype(np.float32)
        t = lambda a: torch.from_numpy(np.ascontiguousarray(a, np.float32))  # noqa: E731
        ao = np.stack([o.get("ao", np.ones_like(o["depth"])) for o in out])
        sh = np.stack([o.get("shadow", np.zeros_like(o["depth"])) for o in out])
        return io.NodeOutput(t(depth_image([o["depth"] for o in out], depth)),
                             t(normal_image([o["normal"] for o in out])), t(mask), t(id_image(ids)),
                             t(np.repeat(ao[..., None], 3, -1)), t(sh))


NODES = [Passes3D]
