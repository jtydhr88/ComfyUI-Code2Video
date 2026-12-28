from __future__ import annotations

import numpy as np

from .finish import SOCKETS, Finish, frame, turns
from .nodes import math, node, put

DIALS = ("Base Color", "Metallic", "Roughness", "Emission Color")


class Dial:
    def __init__(self, tree, socket, base=None):
        self.tree, self.socket = tree, socket
        self.knob = None if socket.is_linked else socket
        if base is None:
            base = np.ones(np.shape(socket.default_value)) if socket.is_linked else socket.default_value
        self.base = np.array(base, np.float64)[:3] if np.ndim(base) else float(base)

    def set(self, value) -> None:
        if self.knob is None:
            if np.all(np.equal(value, 1)):
                return
            kind = "ShaderNodeVectorMath" if np.ndim(value) else "ShaderNodeMath"
            scaled = node(self.tree, kind, self.socket.links[0].from_socket, operation="MULTIPLY")
            self.tree.links.new(scaled.outputs[0], self.socket)
            self.knob = scaled.inputs[1]
        put(self.knob, value)


class Look:
    def __init__(self, mat, factors: dict | None = None, single: bool = False, plan: dict | None = None, uv: bool = False, rest: bool = False):
        if not mat.use_nodes:
            mat.use_nodes = True
            main = mat.node_tree.nodes["Principled BSDF"].inputs
            main["Base Color"].default_value = mat.diffuse_color
            main["Metallic"].default_value, main["Roughness"].default_value = mat.metallic, mat.roughness
        mat.animation_data_clear()
        self.tree, self.fade = mat.node_tree, None
        self.tree.animation_data_clear()
        main = [n.inputs for n in self.tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"]
        self.finishes = [Finish(self.tree, s, plan["wear"], plan["relief"], plan["raised"], rest) for s in main] if plan else []
        for s in main if plan and "anisotropy" in plan["coat"] else ():
            if not s["Tangent"].is_linked:
                self.tree.links.new(frame(self.tree, uv), s["Tangent"])
        if plan and plan["raised"]:
            mat.displacement_method = "BOTH"
        main = self.finishes or main
        self.coats = {k: [Dial(self.tree, s[n]) for s in main] for k, n in SOCKETS.items()} if plan else {}
        self.dials = {k: [Dial(self.tree, s[k], (factors or {}).get(k)) for s in main] for k in DIALS}
        self.strength = [(s["Emission Strength"], s["Emission Strength"].default_value) for s in main]
        if single:
            back = math(self.tree, "MULTIPLY", node(self.tree, "ShaderNodeNewGeometry").outputs["Backfacing"],
                        node(self.tree, "ShaderNodeLightPath").outputs["Is Camera Ray"])
            share = node(self.tree, "ShaderNodeMath", 1.0, math(self.tree, "SUBTRACT", 1.0, back), operation="MULTIPLY")
            self.mix(share.outputs[0])
            self.fade = share.inputs[0]

    def apply(self, st: dict, part: dict) -> None:
        tint = np.array(part.get("tint") or st["tint"] or (1, 1, 1))
        for d in self.dials["Base Color"]:
            d.set(np.array(part.get("color", d.base)) * tint)
        for d in self.dials["Metallic"]:
            d.set(part.get("metalness", min(d.base * st["metal"], 1.0)))
        for d in self.dials["Roughness"]:
            d.set(part.get("roughness", min(d.base * st["rough"], 1.0)))
        for d in self.dials["Emission Color"]:
            d.set(np.array(part.get("emissive", d.base)))
        for k, dials in self.coats.items():
            for d in dials:
                d.set(turns(k, part[k]) if k in part else d.base)
        for f in self.finishes:
            f.apply(part)
        for socket, own in self.strength:
            put(socket, own or 1.0 if "emissive" in part else own)
        self.opacity(st["op"] * part.get("op", 1.0) * part.get("vis", True))

    def rebase(self, socket) -> None:
        given = next((own for f in self.finishes for name, own in f.held.items() if f.inputs[name] == socket), socket)
        for d in [d for dials in (*self.dials.values(), *self.coats.values()) for d in dials]:
            if d.knob is not None and d.knob == given:
                d.base = np.array(socket.default_value, np.float64)[:3] if np.ndim(d.base) else float(socket.default_value)
        self.strength = [(s, s.default_value if s == socket else own) for s, own in self.strength]

    def opacity(self, a: float) -> None:
        if self.fade is None:
            if a == 1:
                return
            self.fade = self.mix(a)
        put(self.fade, a)

    def mix(self, share):
        end = self.tree.get_output_node("CYCLES").inputs["Surface"]
        clear = node(self.tree, "ShaderNodeBsdfTransparent").outputs[0]
        mixed = node(self.tree, "ShaderNodeMixShader", share, clear, end.links[0].from_socket)
        self.tree.links.new(mixed.outputs[0], end)
        return mixed.inputs[0]
