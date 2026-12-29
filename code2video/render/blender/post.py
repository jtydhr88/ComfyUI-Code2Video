from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np

from .nodes import math, node, put
from .sprites import LIGHT

REACH = 3.0
VOLUME = "volume"


def pixels(path: Path, w: int, h: int) -> np.ndarray:
    img = bpy.data.images.load(str(path))
    out = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(out)
    bpy.data.images.remove(img)
    path.unlink()
    return out.reshape(h, w, 4)[::-1]


class Post:
    def __init__(self, scene):
        self.scene, self.made, self.group = scene, (False, False, False, False), None
        scene.render.use_compositing = False

    def tree(self):
        if hasattr(self.scene, "compositing_node_group"):
            if self.group:
                bpy.data.node_groups.remove(self.group)
            t = self.group = bpy.data.node_groups.new("c2v", "CompositorNodeTree")
            t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            self.scene.compositing_node_group = t
            return t, "NodeGroupOutput"
        self.scene.use_nodes = True
        self.scene.node_tree.nodes.clear()
        return self.scene.node_tree, "CompositorNodeComposite"

    def build(self, fog: bool, bloom: bool, soft: bool, haze: bool) -> None:
        layer = self.scene.view_layers[0]
        self.scene.render.use_compositing = fog or bloom or soft or haze
        layer.cycles.use_pass_volume_direct = layer.cycles.use_pass_volume_indirect = layer.cycles.denoising_store_passes = haze
        layer.use_pass_mist, layer.cycles.use_pass_shadow_catcher = fog, soft
        if not self.scene.render.use_compositing:
            return
        t, end = self.tree()
        drawn = node(t, "CompositorNodeRLayers", scene=self.scene).outputs
        out, alpha = drawn["Image"], drawn["Alpha"]
        if haze:
            self.keep(t, drawn)
        if soft:
            lit = math(t, "MAXIMUM", drawn["Shadow Catcher"], 1e-4)
            empty = math(t, "DIVIDE", math(t, "SUBTRACT", 1.0, alpha), lit, clamp=True)
            self.shadow = node(t, "ShaderNodeMath", math(t, "SUBTRACT", 1.0, lit), 1.0, operation="MULTIPLY", use_clamp=True)
            alpha = math(t, "SUBTRACT", 1.0, math(t, "MULTIPLY", empty, math(t, "SUBTRACT", 1.0, self.shadow.outputs[0])))
            held = node(t, "CompositorNodeSetAlpha", out, alpha)
            if "Type" in held.inputs:
                held.inputs["Type"].default_value = "Replace Alpha"
            else:
                held.mode = "REPLACE_ALPHA"
            out = held.outputs[0]
        if fog:
            hidden = math(t, "SUBTRACT", math(t, "ADD", drawn["Mist"], alpha), 1.0)
            share = math(t, "DIVIDE", hidden, alpha, clamp=True)
            self.fog = node(t, "CompositorNodeSetAlpha", None, alpha)
            sparks = drawn[LIGHT] if LIGHT in layer.aovs else None
            if sparks:
                out = self.mix(t, 1.0, out, sparks, "SUBTRACT")
            out = self.mix(t, share, out, self.fog.outputs[0])
            if sparks:
                out = self.mix(t, 1.0, out, sparks, "ADD")
        if bloom:
            self.glare = node(t, "CompositorNodeGlare", out)
            if "Type" in self.glare.inputs:
                self.glare.inputs["Type"].default_value, self.glare.inputs["Quality"].default_value = "Bloom", "High"
            else:
                self.glare.glare_type, self.glare.quality = "BLOOM", "HIGH"
            out = self.glare.outputs["Image"]
        node(t, end, out)

    def keep(self, t, drawn) -> None:
        light = self.mix(t, 1.0, drawn["Volume Direct"], drawn["Volume Indirect"], "ADD")
        clean = node(t, "CompositorNodeDenoise", light, drawn["Denoising Albedo"], drawn["Denoising Normal"])
        file = node(t, "CompositorNodeOutputFile")
        if hasattr(file, "file_output_items"):
            file.directory, file.file_name = bpy.app.tempdir, ""
            file.file_output_items.new("RGBA", VOLUME)
            file.format.media_type = "IMAGE"
        else:
            file.base_path, file.file_slots[0].path = bpy.app.tempdir, VOLUME
        file.format.file_format, file.format.color_mode, file.format.color_depth, file.format.exr_codec = "OPEN_EXR", "RGBA", "16", "NONE"
        t.links.new(clean.outputs[0], file.inputs[0])

    def volume(self, w: int, h: int) -> np.ndarray:
        path = next(Path(bpy.app.tempdir).glob(f"{VOLUME}*.exr"))
        out = pixels(path, w, h)
        out[..., 3] = 1
        return out

    def mix(self, t, share, a, b, how: str = "MIX"):
        n = node(t, "ShaderNodeMix", share, data_type="RGBA", blend_type=how)
        t.links.new(a, n.inputs[6])
        t.links.new(b, n.inputs[7])
        return n.outputs[2]

    def apply(self, fog: dict | None, bloom: dict | None, shadow: float, haze: bool) -> None:
        want = (bool(fog), bool(bloom), shadow < 1, haze)
        if want != self.made:
            self.build(*want)
            self.made = want
        if shadow < 1:
            put(self.shadow.inputs[1], shadow)
        if fog:
            mist = self.scene.world.mist_settings
            mist.start, mist.depth, mist.falloff = fog["near"], max(fog["far"] - fog["near"], 1e-5), "LINEAR"
            put(self.fog.inputs[0], fog["color"])
        if bloom:
            for name, v in (("Threshold", bloom["threshold"]), ("Strength", bloom["strength"]),
                            ("Size", min(REACH * bloom["radius"], 1.0))):
                put(self.glare.inputs[name], v)
