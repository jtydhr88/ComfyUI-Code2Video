from __future__ import annotations

from functools import partial

import numpy as np

from .nodes import math, node, picture, put

SOCKETS = {"clearcoat": "Coat Weight", "clearcoat_roughness": "Coat Roughness", "subsurface": "Subsurface Weight",
           "subsurface_radius": "Subsurface Scale", "subsurface_color": "Subsurface Radius", "sheen": "Sheen Weight",
           "sheen_roughness": "Sheen Roughness", "sheen_color": "Sheen Tint", "anisotropy": "Anisotropic", "anisotropy_rotation": "Anisotropic Rotation"}
WEAR = ("edge_wear", "dust", "marks", "roughness_variation")
RUB, SPREAD, THIN = 0.028, 0.1, 0.1
PATCHES, GRAIN = (7.0, 3.0), (80.0, 2.0)
BARE, BRIGHT, DUST = (0.52, 0.49, 0.45, 1.0), (0.95, 0.94, 0.92, 1.0), (0.4, 0.37, 0.32, 1.0)
LINES = ((3.1, 0.0, 0.0016), (5.7, 4.3, 0.0011), (9.3, 8.9, 0.0008))
PRINTS = ((5.6, 2.1), (6.7, 6.7))
SLOPE = 6 / 512
REST = "c2v_rest"


def turns(key: str, value):
    return value / 360 if key == "anisotropy_rotation" else value


def frame(tree, uv: bool):
    kind = {"direction_type": "UV_MAP"} if uv else {"direction_type": "RADIAL", "axis": "Z"}
    return node(tree, "ShaderNodeTangent", **kind).outputs[0]


class Finish:
    def __init__(self, tree, inputs, wear: list, relief: dict | None = None, raised: bool = False, rest: bool = False):
        self.tree, self.inputs, self.wear, self.held = tree, inputs, wear, {}
        self.dusty = self.shine = self.lift = None
        self.amount = {k: node(tree, "ShaderNodeValue").outputs[0] for k in wear}
        if not wear and not relief:
            return
        self.near, self.reach, self.wide, self.span, self.fine = (node(tree, "ShaderNodeValue").outputs[0] for _ in range(5))
        self.at = self.now = self.scaled(node(tree, "ShaderNodeTexCoord").outputs["Object"])
        if rest:
            self.at = self.scaled(node(tree, "ShaderNodeAttribute", attribute_name=REST).outputs["Vector"])
        rough = self.tap("Roughness", 0.0)
        if relief:
            rough = self.covered(relief, rough, raised)
        if wear:
            rough = self.worn(rough)
        tree.links.new(rough, inputs["Roughness"])
        self.shine = rough

    def scaled(self, at):
        n = node(self.tree, "ShaderNodeVectorMath", at, operation="SCALE")
        self.tree.links.new(self.near, n.inputs["Scale"])
        return n.outputs[0]

    def __getitem__(self, name: str):
        return self.held.get(name) or self.inputs[name]

    def tap(self, name: str, nothing):
        socket, t = self.inputs[name], self.tree
        kind = "ShaderNodeVectorMath" if np.ndim(nothing) else "ShaderNodeMath"
        way = node(t, kind, None, nothing, operation="ADD")
        if socket.is_linked:
            t.links.new(socket.links[0].from_socket, way.inputs[0])
        else:
            put(way.inputs[0], np.array(socket.default_value)[:3] if np.ndim(nothing) else socket.default_value)
        self.held[name] = way.inputs[0]
        return way.outputs[0]

    def noise(self, scale: float, detail: float, shift: float = 0.0):
        n = node(self.tree, "ShaderNodeTexNoise", self.moved(shift))
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, detail
        return n.outputs[0]

    def moved(self, shift: float):
        n = node(self.tree, "ShaderNodeVectorMath", self.at, operation="SCALE")
        self.tree.links.new(self.fine, n.inputs["Scale"])
        return node(self.tree, "ShaderNodeVectorMath", n.outputs[0], (shift, shift * 0.7, shift * 1.3), operation="ADD").outputs[0]

    def step(self, v, low, high):
        return node(self.tree, "ShaderNodeMapRange", v, low, high, 0.0, 1.0, interpolation_type="SMOOTHSTEP").outputs[0]

    def cells(self, scale: float, shift: float):
        t, q = self.tree, self.moved(shift)
        n = node(t, "ShaderNodeTexVoronoi", q)
        n.inputs["Scale"].default_value = scale
        away = node(t, "ShaderNodeVectorMath", q, n.outputs["Position"], operation="SUBTRACT").outputs[0]
        return away, n.outputs["Color"], math(t, "MULTIPLY", node(t, "ShaderNodeVectorMath", away, operation="LENGTH").outputs["Value"], scale)

    def lines(self):
        t, m, out = self.tree, partial(math, self.tree), None
        for scale, shift, width in LINES:
            away, colour, far = self.cells(scale, shift)
            across = node(t, "ShaderNodeVectorMath", node(t, "ShaderNodeVectorMath", colour, (0.5, 0.5, 0.5), operation="SUBTRACT").outputs[0], operation="NORMALIZE")
            off = m("ABSOLUTE", node(t, "ShaderNodeVectorMath", away, across.outputs[0], operation="DOT_PRODUCT").outputs["Value"])
            line = m("MULTIPLY", m("SUBTRACT", 1.0, self.step(off, 0.0, width)), m("SUBTRACT", 1.0, self.step(far, 0.25, 0.6)))
            out = line if out is None else m("MAXIMUM", out, line)
        return out

    def prints(self):
        t, m, out = self.tree, partial(math, self.tree), None
        for scale, shift in PRINTS:
            _, colour, far = self.cells(scale, shift)
            ridge = m("SINE", m("MULTIPLY", m("MULTIPLY_ADD", self.noise(scale * 1.6, 1.0, shift), 0.22, far), 250.0))
            some = self.step(node(t, "ShaderNodeSeparateColor", colour).outputs[0], 0.45, 0.5)
            spot = m("MULTIPLY", m("SUBTRACT", 1.0, self.step(far, 0.2, 0.34)), m("MULTIPLY", some, self.step(ridge, -0.5, 0.6)))
            out = spot if out is None else m("MAXIMUM", out, spot)
        return out

    def closed(self, inside: bool, reach):
        n = node(self.tree, "ShaderNodeAmbientOcclusion", inside=inside, only_local=True, samples=8)
        self.tree.links.new(reach, n.inputs["Distance"])
        return math(self.tree, "SUBTRACT", 1.0, n.outputs["AO"])

    def edges(self):
        t, m, hidden = self.tree, partial(math, self.tree), self.closed(True, self.reach)
        soft, own = node(t, "ShaderNodeBevel", self.reach, samples=4).outputs[0], node(t, "ShaderNodeNewGeometry").outputs["Normal"]
        turned = m("SUBTRACT", 1.0, node(t, "ShaderNodeVectorMath", soft, own, operation="DOT_PRODUCT").outputs["Value"])
        sharp = m("MULTIPLY", m("MULTIPLY", turned, 1.7), self.step(hidden, 0.05, 0.2))
        return m("MULTIPLY", m("MAXIMUM", sharp, m("MULTIPLY", hidden, self.step(turned, 0.003, 0.025))), 2.8, clamp=True)

    def lerp(self, a, b, share):
        return math(self.tree, "MULTIPLY_ADD", share, math(self.tree, "SUBTRACT", b, a), a)

    def tinted(self, colour, to, share):
        n = node(self.tree, "ShaderNodeMix", share, data_type="RGBA")
        self.tree.links.new(colour, n.inputs[6])
        n.inputs[7].default_value = to
        return n.outputs[2]

    def worn(self, rough):
        t, m, has = self.tree, partial(math, self.tree), self.amount
        colour, metal, coat = self.tap("Base Color", (0, 0, 0)), self.tap("Metallic", 0.0), self.tap("Coat Weight", 0.0)
        if "roughness_variation" in has:
            uneven = m("SUBTRACT", m("ADD", m("MULTIPLY", self.noise(2.2, 5.0, 3.0), 0.7), m("MULTIPLY", self.noise(11.0, 6.0, 5.0), 0.3)), 0.5)
            rough = m("MULTIPLY_ADD", uneven, m("MULTIPLY", has["roughness_variation"], 1.4), rough)
        if "marks" in has:
            lines, prints = self.lines(), self.prints()
            rough = m("MULTIPLY_ADD", m("ADD", m("MULTIPLY", lines, 0.35), m("MULTIPLY", prints, 0.16)), has["marks"], rough)
            colour = self.tinted(colour, BARE, m("MULTIPLY", m("MULTIPLY", lines, 0.3), m("MULTIPLY", has["marks"], m("SUBTRACT", 1.0, metal)), clamp=True))
            self.dent(lines, m("MULTIPLY", m("DIVIDE", has["marks"], self.fine), -0.0006))
        if "edge_wear" in has:
            much = has["edge_wear"]
            deep = self.closed(True, self.wide)
            spread = m("MULTIPLY", m("MULTIPLY", deep, m("SUBTRACT", 1.0, deep)), m("MULTIPLY", m("POWER", much, 4.0), 1.6))
            ragged = m("ADD", m("MULTIPLY_ADD", self.noise(*PATCHES, 7.0), 1.8, -0.9), m("MULTIPLY_ADD", self.noise(*GRAIN, 13.0), 1.0, -0.5))
            limit = m("MULTIPLY_ADD", m("POWER", much, 3.0), -0.75, 1.17)
            rub = self.step(m("ADD", m("ADD", self.edges(), spread), ragged), limit, m("ADD", limit, 0.1))
            rub = m("MULTIPLY", rub, m("MULTIPLY", much, 20.0, clamp=True))
            colour = self.tinted(colour, BARE, m("MULTIPLY", rub, m("MULTIPLY_ADD", metal, -0.8, 0.8)))
            colour = self.tinted(colour, BRIGHT, m("MULTIPLY", rub, m("MULTIPLY", metal, 0.6)))
            rough = self.lerp(rough, m("MULTIPLY_ADD", rough, 0.45, 0.12), rub)
            coat = m("MULTIPLY", coat, m("SUBTRACT", 1.0, rub))
        if "dust" in has:
            up = self.step(node(t, "ShaderNodeSeparateXYZ", node(t, "ShaderNodeNewGeometry").outputs["Normal"]).outputs[2], 0.15, 0.95)
            film = m("MULTIPLY", up, m("ADD", m("MULTIPLY", self.noise(6.0, 8.0, 11.0), 0.9), 0.25))
            corner = m("MULTIPLY", self.step(self.closed(False, m("MULTIPLY", m("DIVIDE", self.span, self.fine), 0.08)), 0.15, 0.7), 0.8)
            self.dusty = m("MULTIPLY", m("MAXIMUM", film, corner), has["dust"], clamp=True)
            colour, rough = self.tinted(colour, DUST, m("MULTIPLY", self.dusty, 0.9)), self.lerp(rough, 0.95, self.dusty)
            clean = m("SUBTRACT", 1.0, self.dusty)
            metal, coat = m("MULTIPLY", metal, clean), m("MULTIPLY", coat, clean)
            t.links.new(m("MULTIPLY", self.tap("Transmission Weight", 0.0), clean), self.inputs["Transmission Weight"])
        for name, value in (("Base Color", colour), ("Metallic", metal), ("Coat Weight", coat)):
            t.links.new(value, self.inputs[name])
        return m("MINIMUM", m("MAXIMUM", rough, 0.02), 1.0)

    def dent(self, height, depth) -> None:
        t = self.tree
        n = node(t, "ShaderNodeBump", 1.0)
        t.links.new(height, n.inputs["Height"])
        t.links.new(math(t, "MULTIPLY", depth, self.span), n.inputs["Distance"])
        below = self.inputs["Normal"]
        if below.is_linked:
            t.links.new(below.links[0].from_socket, n.inputs["Normal"])
        self.held.setdefault("Normal", n.inputs["Normal"])
        t.links.new(n.outputs[0], below)

    def covered(self, relief: dict, rough, raised: bool):
        t = self.tree
        at = node(t, "ShaderNodeVectorMath", self.now, (0.5, 0.5, 0.5), operation="MULTIPLY_ADD")
        self.tiles = node(t, "ShaderNodeCombineXYZ").inputs
        self.repeat = node(t, "ShaderNodeValue").outputs[0]
        for s in self.tiles:
            t.links.new(self.repeat, s)
        t.links.new(self.tiles[0].node.outputs[0], at.inputs[1])
        at.inputs[2].default_value = (0.5, 0.5, 0.5)
        look = lambda path, **kw: node(t, "ShaderNodeTexImage", at.outputs[0], image=picture(path, True), projection="BOX", projection_blend=0.25, **kw)  # noqa: E731
        height = look(relief["height_map"], interpolation="Cubic").outputs["Color"]
        self.strength = node(t, "ShaderNodeValue").outputs[0]
        if raised:
            self.raised(height)
        else:
            self.dent(height, math(t, "DIVIDE", self.strength, self.repeat))
        return math(t, "MULTIPLY", rough, node(t, "ShaderNodeSeparateColor", look(relief["roughness_map"]).outputs["Color"]).outputs["Green"])

    def raised(self, height) -> None:
        t = self.tree
        n = node(t, "ShaderNodeDisplacement", space="WORLD")
        t.links.new(height, n.inputs["Height"])
        n.inputs["Midlevel"].default_value = 0.5
        t.links.new(n.outputs[0], t.get_output_node("CYCLES").inputs["Displacement"])
        self.lift = n.inputs["Scale"]

    def sized(self, box: np.ndarray, scale: float) -> None:
        if not hasattr(self, "near"):
            return
        whole = float(np.linalg.norm(box)) or 1.0
        thin = min((x for x in box if x > 1e-3 * whole), default=whole)
        fine = max(whole * scale, 1) ** 0.5
        put(self.fine, fine)
        put(self.near, 1 / whole)
        put(self.span, whole * scale)
        put(self.reach, min(RUB * whole / fine, THIN * thin) * scale)
        put(self.wide, min(SPREAD * whole, 5 * THIN * thin) * scale)

    def apply(self, v: dict) -> None:
        for k, socket in self.amount.items():
            put(socket, v.get(k, 0.0))
        if self.lift:
            put(self.lift, v.get("displacement", 0.0))
        if hasattr(self, "strength"):
            put(self.strength, SLOPE * v.get("surface_strength", 1.0))
            put(self.repeat, v.get("surface_repeat", 1.0))
