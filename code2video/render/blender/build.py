from __future__ import annotations

import bpy
import numpy as np

from .nodes import decode, math, node, picture, put

COLOUR, CORNER, SPAN = "c2v_colour", "c2v_corner", "c2v_span"


def mesh(g: dict, flat: bool):
    me = bpy.data.meshes.new("c2v")
    pos, idx = g["pos"][:, [0, 2, 1]] * [1, -1, 1], g["idx"]
    if not len(idx):
        return me
    me.vertices.add(len(pos))
    me.vertices.foreach_set("co", pos.astype(np.float32).ravel())
    me.loops.add(idx.size)
    me.loops.foreach_set("vertex_index", idx.ravel())
    me.polygons.add(len(idx))
    me.polygons.foreach_set("loop_start", np.arange(0, idx.size, 3, dtype=np.int32))
    uv = g["uv"][idx.ravel()] * [1, -1] + [0, 1]
    me.uv_layers.new(name="UVMap").uv.foreach_set("vector", uv.astype(np.float32).ravel())
    me.update(calc_edges=True)
    if flat:
        me.shade_flat()
    else:
        me.normals_split_custom_set_from_vertices(g["nrm"][:, [0, 2, 1]] * [1, -1, 1])
    return me


class Surface:
    def __init__(self, d: dict):
        self.mat = bpy.data.materials.new("c2v")
        self.mat.use_nodes = True
        self.tree = t = self.mat.node_tree
        self.wrap = "REPEAT" if d["wrap"] == "repeat" else "EXTEND"
        self.sockets, self.film, self.each, self.uv = [], None, None, None
        kind, video = d["material"], d.get("video")
        main, end = t.nodes["Principled BSDF"], t.nodes["Material Output"].inputs["Surface"]
        if kind in ("basic", "shadow"):
            t.nodes.remove(main)
            main = node(t, "ShaderNodeEmission" if kind == "basic" else "ShaderNodeBsdfDiffuse", (1, 1, 1, 1))
        if d.get("instances"):
            corner, span = (self.own(name).outputs["Vector"] for name in (CORNER, SPAN))
            self.uv = node(t, "ShaderNodeVectorMath", node(t, "ShaderNodeUVMap").outputs[0], span, corner, operation="MULTIPLY_ADD").outputs[0]
        colour = main.inputs[0]
        clear = None
        if kind != "shadow":
            if video or d.get("texture"):
                self.film = self.map(video["path"].format(i=0) if video else d["texture"], False)
                tint = node(t, "ShaderNodeVectorMath", self.film.outputs["Color"], operation="MULTIPLY")
                t.links.new(tint.outputs[0], colour)
                colour, clear = tint.inputs[1], self.film.outputs["Alpha"]
            if d.get("instances"):
                self.each = node(t, "ShaderNodeVectorMath", self.own(COLOUR).outputs["Color"], operation="MULTIPLY")
                t.links.new(self.each.outputs[0], colour)
                colour = self.each.inputs[1]
            self.sockets.append(("color", colour))
        alpha = node(t, "ShaderNodeMath", 1.0, 1.0 if clear is None else clear, operation="MULTIPLY")
        self.sockets.append(("op", alpha.inputs[0]))
        alpha, pane = alpha.outputs[0], d["open"] and d["glass"] and not d["refract"]
        if d["open"] and d["side"] == "front" and kind != "shadow" and not pane:
            back = math(t, "MULTIPLY", node(t, "ShaderNodeNewGeometry").outputs["Backfacing"],
                        node(t, "ShaderNodeLightPath").outputs["Is Camera Ray"])
            alpha = math(t, "MULTIPLY", alpha, math(t, "SUBTRACT", 1.0, back))
        if main.bl_idname == "ShaderNodeBsdfPrincipled":
            t.links.new(alpha, main.inputs["Alpha"])
            self.standard(main.inputs, d)
            if pane:
                self.pane(main, alpha, end)
        elif kind == "shadow":
            t.links.new(main.outputs[0], end)
        else:
            mix = node(t, "ShaderNodeMixShader", alpha, node(t, "ShaderNodeBsdfTransparent").outputs[0], main.outputs[0])
            t.links.new(mix.outputs[0], end)

    def own(self, name: str):
        return node(self.tree, "ShaderNodeAttribute", attribute_type="INSTANCER", attribute_name=name)

    def map(self, path: str, data: bool = True):
        return node(self.tree, "ShaderNodeTexImage", self.uv, image=picture(path, data), extension=self.wrap)

    def standard(self, inputs, d: dict) -> None:
        t = self.tree
        for key, name, file, channel in (("rough", "Roughness", "roughness_map", "Green"),
                                         ("metal", "Metallic", "metalness_map", "Blue")):
            socket = inputs[name]
            if d.get(file):
                part = node(t, "ShaderNodeSeparateColor", self.map(d[file]).outputs["Color"]).outputs[channel]
                scaled = node(t, "ShaderNodeMath", part, 1.0, operation="MULTIPLY")
                t.links.new(scaled.outputs[0], inputs[name])
                socket = scaled.inputs[1]
            self.sockets.append((key, socket))
        if d.get("normal_map"):
            bump = node(t, "ShaderNodeNormalMap", None, self.map(d["normal_map"]).outputs["Color"])
            t.links.new(bump.outputs[0], inputs["Normal"])
            self.sockets.append(("ns", bump.inputs["Strength"]))
        self.sockets += [("emissive", inputs["Emission Color"]), ("ei", inputs["Emission Strength"]), ("ior", inputs["IOR"]),
                         ("trans", inputs["Transmission Weight"])]

    def pane(self, main, alpha, end) -> None:
        t = self.tree
        self.sockets.pop()
        back = node(t, "ShaderNodeNewGeometry").outputs["Backfacing"]
        ior = node(t, "ShaderNodeMath", 1.5, math(t, "MULTIPLY_ADD", back, -2.0, 1.0), operation="POWER")
        clear, shine = node(t, "ShaderNodeBsdfTransparent"), node(t, "ShaderNodeBsdfGlossy", (1, 1, 1, 1))
        glass = node(t, "ShaderNodeMixShader", node(t, "ShaderNodeFresnel", ior.outputs[0]).outputs[0], clear.outputs[0], shine.outputs[0])
        mix = node(t, "ShaderNodeMixShader", 1.0, main.outputs[0], glass.outputs[0])
        faded = node(t, "ShaderNodeMixShader", alpha, node(t, "ShaderNodeBsdfTransparent").outputs[0], mix.outputs[0])
        t.links.new(faded.outputs[0], end)
        self.sockets += [("trans", mix.inputs[0]), ("ior", ior.inputs[0]), ("rough", shine.inputs["Roughness"])]
        if self.film:
            t.links.new(self.film.outputs["Color"], clear.inputs[0])
        elif self.each:
            t.links.new(self.each.outputs[0], clear.inputs[0])
        else:
            self.sockets.append(("color", clear.inputs[0]))

    def apply(self, st: dict) -> None:
        for key, socket in self.sockets:
            put(socket, st[key])

    def show(self, path: str) -> None:
        old = self.film.image
        self.film.image = picture(path)
        bpy.data.images.remove(old)


def primitive(o: dict, root) -> dict:
    surface = Surface(o)
    me = mesh({k: decode(v) for k, v in o["geo"].items()}, o["flat"])
    me.materials.append(surface.mat)
    ob = bpy.data.objects.new("c2v", me)
    ob.parent, ob.rotation_mode = root, "QUATERNION"
    ob.is_shadow_catcher = o["material"] == "shadow"
    return {"object": ob, "surface": surface, "flat": o["flat"], "video": o.get("video"), "frame": 0}
