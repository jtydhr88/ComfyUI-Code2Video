from __future__ import annotations

import bpy
import numpy as np

from . import dense
from .finish import SOCKETS, Finish, frame, turns
from .nodes import decode, math, node, picture, put

FINE = 300
COLOUR, CORNER, SPAN = "c2v_colour", "c2v_corner", "c2v_span"


def fine(g: dict) -> dict:
    longest = float(np.linalg.norm(np.ptp(g["pos"], 0))) / FINE
    att, idx = dense.split({"POSITION": g["pos"], "nrm": g["nrm"], "uv": g["uv"]}, g["idx"].astype(np.int64), longest)
    return {"pos": att["POSITION"], "nrm": att["nrm"], "uv": att["uv"], "idx": idx}


def welded(g: dict):
    _, first, to = np.unique(np.round(g["pos"] / max(float(np.ptp(g["pos"], 0).max()), 1e-9) * 1e6), axis=0, return_index=True, return_inverse=True)
    idx = to.reshape(-1)[g["idx"]]
    keep = (idx != np.roll(idx, 1, 1)).all(1)
    return g["pos"][first], idx[keep].astype(np.int32), g["idx"][keep]


def mesh(g: dict, flat: bool, raised: bool = False):
    me = bpy.data.meshes.new("c2v")
    g = fine(g) if raised and len(g["idx"]) else g
    pos, idx, corners = welded(g) if raised and len(g["idx"]) else (g["pos"], g["idx"], g["idx"])
    pos = pos[:, [0, 2, 1]] * [1, -1, 1]
    if not len(idx):
        return me
    me.vertices.add(len(pos))
    me.vertices.foreach_set("co", pos.astype(np.float32).ravel())
    me.loops.add(idx.size)
    me.loops.foreach_set("vertex_index", idx.ravel())
    me.polygons.add(len(idx))
    me.polygons.foreach_set("loop_start", np.arange(0, idx.size, 3, dtype=np.int32))
    uv = g["uv"][corners.ravel()] * [1, -1] + [0, 1]
    me.uv_layers.new(name="UVMap").uv.foreach_set("vector", uv.astype(np.float32).ravel())
    me.update(calc_edges=True)
    if flat:
        me.shade_flat()
    else:
        me.normals_split_custom_set((g["nrm"][:, [0, 2, 1]] * [1, -1, 1])[corners.ravel()].tolist())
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
        lit = main.bl_idname == "ShaderNodeBsdfPrincipled"
        self.finish = Finish(t, main.inputs, d["wear"] if lit else [])
        colour = self.finish["Base Color"] if lit else main.inputs[0]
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
        self.lit = lit
        if lit:
            t.links.new(alpha, main.inputs["Alpha"])
            self.standard(self.finish, d)
            if pane:
                self.pane(main, alpha, end)
        elif kind == "shadow":
            t.links.new(main.outputs[0], end)
        else:
            mix = node(t, "ShaderNodeMixShader", alpha, node(t, "ShaderNodeBsdfTransparent").outputs[0], main.outputs[0])
            t.links.new(mix.outputs[0], end)

    def own(self, name: str):
        return node(self.tree, "ShaderNodeAttribute", attribute_type="INSTANCER", attribute_name=name)

    def map(self, path: str, data: bool = True, **kw):
        return node(self.tree, "ShaderNodeTexImage", self.uv, image=picture(path, data), extension=self.wrap, **kw)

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
        if "anisotropy" in d["coat"]:
            t.links.new(frame(t, True), inputs["Tangent"])
        if d["raised"] and d.get("height_map"):
            self.mat.displacement_method = "BOTH"
            self.finish.raised(self.map(d["height_map"], interpolation="Cubic").outputs["Color"])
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
        share, wear = node(t, "ShaderNodeMath", 1.0, 1.0, operation="MULTIPLY"), self.finish
        t.links.new(share.outputs[0], mix.inputs[0])
        if wear.dusty:
            t.links.new(math(t, "SUBTRACT", 1.0, wear.dusty), share.inputs[1])
        self.sockets += [("trans", share.inputs[0]), ("ior", ior.inputs[0])]
        if wear.shine:
            t.links.new(wear.shine, shine.inputs["Roughness"])
        else:
            self.sockets.append(("rough", shine.inputs["Roughness"]))
        if self.film:
            t.links.new(self.film.outputs["Color"], clear.inputs[0])
        elif self.each:
            t.links.new(self.each.outputs[0], clear.inputs[0])
        else:
            self.sockets.append(("color", clear.inputs[0]))

    def apply(self, st: dict) -> None:
        for key, socket in self.sockets:
            put(socket, st[key])
        if self.lit:
            for key, name in SOCKETS.items():
                put(self.finish[name], turns(key, st["finish"][key]))
            self.finish.apply(st["finish"])

    def show(self, path: str) -> None:
        old = self.film.image
        self.film.image = picture(path)
        bpy.data.images.remove(old)


def primitive(o: dict, root) -> dict:
    surface = Surface(o)
    me = mesh({k: decode(v) for k, v in o["geo"].items()}, o["flat"], o["raised"])
    me.materials.append(surface.mat)
    ob = bpy.data.objects.new("c2v", me)
    ob.parent, ob.rotation_mode = root, "QUATERNION"
    ob.is_shadow_catcher = o["material"] == "shadow"
    return {"object": ob, "surface": surface, "flat": o["flat"], "raised": o["raised"], "video": o.get("video"), "frame": 0}
