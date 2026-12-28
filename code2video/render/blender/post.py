from __future__ import annotations

import bpy

from .nodes import math, node, put
from .sprites import LIGHT

REACH = 3.0


class Post:
    def __init__(self, scene):
        self.scene, self.made, self.group = scene, (False, False, False), None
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

    def build(self, fog: bool, bloom: bool, soft: bool) -> None:
        layer = self.scene.view_layers[0]
        self.scene.render.use_compositing = fog or bloom or soft
        layer.use_pass_mist, layer.cycles.use_pass_shadow_catcher = fog, soft
        if not self.scene.render.use_compositing:
            return
        t, end = self.tree()
        drawn = node(t, "CompositorNodeRLayers", scene=self.scene).outputs
        out, alpha = drawn["Image"], drawn["Alpha"]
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

    def mix(self, t, share, a, b, how: str = "MIX"):
        n = node(t, "ShaderNodeMix", share, data_type="RGBA", blend_type=how)
        t.links.new(a, n.inputs[6])
        t.links.new(b, n.inputs[7])
        return n.outputs[2]

    def apply(self, fog: dict | None, bloom: dict | None, shadow: float) -> None:
        want = (bool(fog), bool(bloom), shadow < 1)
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
