from __future__ import annotations

import math as m

import bpy
import numpy as np
from mathutils import Matrix, Vector

from .nodes import decode, math, node, picture, put

STUDIO = "studio"
KINDS = {"directional": "SUN", "point": "POINT", "spot": "SPOT", "rectArea": "AREA"}
HORIZON = 0.25
SIDES = 64
WIDEST = 1.5
AIR = 4 * m.pi - 1


def turn(v) -> Vector:
    return Vector((v[0], -v[2], v[1]))


def aimed(at, direction) -> Matrix:
    return Matrix.Translation(turn(at)) @ turn(direction).to_track_quat("-Z", "Y").to_matrix().to_4x4()


def studio_picture(light: np.ndarray):
    h, w = light.shape
    img = bpy.data.images.new(STUDIO, w, h, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = light[::-1, :, None]
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    return img


class Sky:
    def __init__(self, scene, env: list[str] | None, studio: dict | None):
        world = scene.world = bpy.data.worlds.new("c2v")
        world.use_nodes = True
        t = world.node_tree
        way = node(t, "ShaderNodeTexCoord").outputs["Generated"]
        seen = node(t, "ShaderNodeLightPath").outputs["Is Camera Ray"]
        self.dots, self.levels = [], []
        for _ in range(3):
            dot = node(t, "ShaderNodeVectorMath", way, (0, 0, 0), operation="DOT_PRODUCT")
            side = node(t, "ShaderNodeClamp", dot.outputs["Value"], -1.0, 1.0)
            self.dots.append(dot.inputs[1])
            self.levels.append(node(t, "ShaderNodeMath", side.outputs[0], 0.0, 0.0, operation="MULTIPLY_ADD"))
        colour = node(t, "ShaderNodeCombineColor", *(x.outputs[0] for x in self.levels)).outputs[0]
        back = t.nodes["Background"]
        t.links.new(colour, back.inputs["Color"])
        t.links.new(math(t, "SUBTRACT", 1.0, seen), back.inputs["Strength"])
        self.around, self.env, self.shown, self.kept = None, env, [], {}
        if env:
            around = node(t, "ShaderNodeMapping", way, vector_type="POINT")
            self.studio = studio
            self.shown = [node(t, "ShaderNodeTexEnvironment", around.outputs[0], image=self.map(0)) for _ in env[:2]]
            seen_map = self.shown[0].outputs["Color"]
            if len(env) > 1:
                over = node(t, "ShaderNodeMix", 0.0, data_type="RGBA")
                for n, i in zip(self.shown, (6, 7)):
                    t.links.new(n.outputs["Color"], over.inputs[i])
                seen_map, self.blend = over.outputs[2], over.inputs[0]
            strength = node(t, "ShaderNodeMix", seen, None, 1.0, 1.0)
            glow = node(t, "ShaderNodeBackground", seen_map, strength.outputs[0])
            both = node(t, "ShaderNodeAddShader", back.outputs[0], glow.outputs[0])
            t.links.new(both.outputs[0], t.nodes["World Output"].inputs["Surface"])
            self.around, self.strength = around.inputs["Rotation"], strength.inputs["A"]

    def map(self, i: int):
        if i not in self.kept:
            self.kept[i] = studio_picture(decode(self.studio)) if self.env[i] == STUDIO else picture(self.env[i])
        return self.kept[i]

    def show(self, maps: list[int], blend: float) -> None:
        for n, i in zip(self.shown, maps):
            if n.image != self.map(i):
                n.image = self.map(i)
        for i in [i for i in self.kept if i not in maps]:
            bpy.data.images.remove(self.kept.pop(i))
        put(self.blend, blend)

    def apply(self, L: dict) -> None:
        for dot, level, mean, slope in zip(self.dots, self.levels, L["ambient"], np.reshape(L["hemi"], (3, 3))):
            size = float(np.linalg.norm(slope))
            put(dot, turn(slope / max(size, 1e-12) / HORIZON))
            put(level.inputs[1], size / m.pi)
            put(level.inputs[2], mean / m.pi)
        if self.around:
            put(self.around, (0.0, 0.0, -m.radians(L["env_map"]["rotation"])))
            put(self.strength, L["env_map"]["intensity"])
        if len(self.shown) > 1:
            self.show(L["env_map"]["maps"], L["env_map"]["blend"])


class Lamps:
    def __init__(self, scene):
        self.scene = scene
        self.kinds, self.lamps, self.shafts, self.beams = [], [], [], []

    def add(self, data):
        o = bpy.data.objects.new("c2v", data)
        o.rotation_mode = "QUATERNION"
        self.scene.collection.objects.link(o)
        return o

    def apply(self, L: dict, volumes: list, shapes: list) -> None:
        rects = L["rects"]
        kinds = [x["type"] for x in L["lights"]] + ["rectArea"] * len(rects)
        if kinds != self.kinds:
            bpy.data.batch_remove([x for o in self.lamps for x in (o, o.data)])
            self.lamps = [self.add(bpy.data.lights.new("c2v", KINDS[k])) for k in kinds]
            self.kinds = kinds
        for o, x in zip(self.lamps, L["lights"]):
            d = o.data
            o.matrix_world = aimed(x["position"], np.subtract(x["target"], x["position"]))
            d.color, d.use_shadow = x["color"], x["cast_shadow"]
            if x["type"] == "directional":
                d.energy, d.angle = x["intensity"], m.radians(x["radius"])
                continue
            d.energy, d.shadow_soft_size = 4 * m.pi * x["intensity"], x["radius"]
            if x["type"] == "spot":
                outer, inner = m.cos(x["angle"]), m.cos(x["angle"] * (1 - x["penumbra"]))
                d.spot_size, d.spot_blend = 2 * x["angle"], (inner - outer) / (1 - outer)
        for o, x in zip(self.lamps[len(L["lights"]):], rects):
            d, ex, ey = o.data, turn(x["ex"]), -turn(x["ey"])
            axes = Matrix((ex.normalized(), ey.normalized(), ex.cross(ey).normalized())).transposed()
            o.matrix_world = Matrix.Translation(turn(x["center"])) @ axes.to_4x4()
            d.shape, d.size, d.size_y = "RECTANGLE", 2 * ex.length, 2 * ey.length
            d.color, d.energy, d.use_shadow = x["radiance"], m.pi * d.size * d.size_y, x["cast_shadow"]
        self.apply_shafts(L["lights"], volumes)
        for o, x in zip(self.lamps, (*L["lights"], *rects)):
            o.data.cycles.is_caustics_light = x["caustics"]
            self.limit(o, x["only"], shapes)

    def limit(self, lamp, only: list | None, shapes: list) -> None:
        link = lamp.light_linking
        old, lit = link.receiver_collection, None if only is None else [*self.shafts, *(ob for i in only for ob in shapes[i])]
        if (old and [*old.objects]) == lit:
            return
        if old:
            bpy.data.collections.remove(old)
        if lit is not None:
            link.receiver_collection = bpy.data.collections.new("c2v")
            for ob in lit:
                link.receiver_collection.objects.link(ob)

    def apply_shafts(self, lights: list, volumes: list) -> None:
        if len(volumes) != len(self.shafts):
            bpy.data.batch_remove([x for o in (*self.shafts, *self.beams) for x in (o, o.data)])
            self.shafts = [self.add(shaft()) for _ in volumes]
            self.beams = [self.add(bpy.data.lights.new("c2v", "SPOT")) for _ in volumes]
            for o, beam in zip(self.shafts, self.beams):
                beam.light_linking.receiver_collection = bpy.data.collections.new("c2v")
                beam.light_linking.receiver_collection.objects.link(o)
        spots = [o for o, x in zip(self.lamps, lights) if x["type"] == "spot" and x["volume"] > 0]
        for beam, spot in zip(self.beams, spots):
            beam.matrix_world = spot.matrix_world
            for k in ("color", "use_shadow", "shadow_soft_size", "spot_size", "spot_blend"):
                setattr(beam.data, k, getattr(spot.data, k))
            beam.data.energy = AIR * spot.data.energy
        for o, x in zip(self.shafts, volumes):
            wide = x["reach"] * m.tan(min(m.acos(x["cos_outer"]), WIDEST))
            o.matrix_world = aimed(x["position"], x["direction"]) @ Matrix.Diagonal((wide, wide, x["reach"], 1))
            put(o.data.materials[0].node_tree.nodes["Volume Scatter"].inputs["Density"], x["density"])


def shaft():
    me = bpy.data.meshes.new("c2v")
    rim = [(m.cos(a), m.sin(a), -1.0) for a in np.arange(SIDES) * 2 * m.pi / SIDES]
    sides = [(0, 1 + i, 1 + (i + 1) % SIDES) for i in range(SIDES)]
    me.from_pydata([(0.0, 0.0, 0.0), *rim], [], [tuple(range(SIDES, 0, -1)), *sides])
    mat = bpy.data.materials.new("c2v")
    mat.use_nodes = True
    t = mat.node_tree
    t.nodes.remove(t.nodes["Principled BSDF"])
    t.links.new(node(t, "ShaderNodeVolumeScatter").outputs[0], t.nodes["Material Output"].inputs["Volume"])
    me.materials.append(mat)
    return me
