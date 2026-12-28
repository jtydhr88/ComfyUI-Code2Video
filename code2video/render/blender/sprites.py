from __future__ import annotations

import bpy
import numpy as np

from .nodes import decode, math, node

LIGHT, PLACE = "c2v_light", "c2v_place"
LAYERS = 1024
APART, DEEP = 0.618034, 0.01
CORNERS = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], np.float32)


def glow():
    mat = bpy.data.materials.new("c2v")
    mat.use_nodes = True
    t = mat.node_tree
    t.nodes.remove(t.nodes["Principled BSDF"])
    place = node(t, "ShaderNodeSeparateXYZ", node(t, "ShaderNodeAttribute", attribute_name=PLACE).outputs["Vector"]).outputs
    away = math(t, "SQRT", math(t, "ADD", math(t, "MULTIPLY", place[0], place[0]), math(t, "MULTIPLY", place[1], place[1])))
    share = node(t, "ShaderNodeMapRange", away, math(t, "SUBTRACT", 1.0, place[2]), 1.0, 1.0, 0.0, interpolation_type="SMOOTHSTEP").outputs[0]
    light = node(t, "ShaderNodeVectorMath", node(t, "ShaderNodeAttribute", attribute_name=LIGHT).outputs["Color"], operation="SCALE")
    t.links.new(share, light.inputs["Scale"])
    both = node(t, "ShaderNodeAddShader", node(t, "ShaderNodeEmission", light.outputs[0], 1.0).outputs[0],
                node(t, "ShaderNodeBsdfTransparent", (1, 1, 1, 1)).outputs[0])
    t.links.new(both.outputs[0], t.nodes["Material Output"].inputs["Surface"])
    node(t, "ShaderNodeOutputAOV", light.outputs[0], aov_name=LIGHT)
    return mat


class Sprites:
    def __init__(self, scene):
        self.mat = glow()
        self.object = bpy.data.objects.new("c2v", bpy.data.meshes.new("c2v"))
        self.object.visible_shadow = False
        scene.collection.objects.link(self.object)
        scene.cycles.transparent_max_bounces = LAYERS
        aov = scene.view_layers[0].aovs.add()
        aov.name, aov.type = LIGHT, "COLOR"

    def apply(self, particles: dict, cam: dict) -> None:
        rows = decode(particles)
        n, view = len(rows), np.reshape(cam["matrix"], (4, 4))
        right, up = (np.tile(view[:3, k], (n, 1)) for k in (0, 1))
        if cam["circle"] is not None:
            ahead = rows[:, :3] - view[:3, 3]
            right = np.cross(ahead, up)
            up = np.cross(right, ahead)
            right, up = (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9) for v in (right, up))
        out = CORNERS[None, :, :1] * right[:, None] + CORNERS[None, :, 1:] * up[:, None]
        near = np.arange(n)[:, None] * APART % 1 * DEEP * view[:3, 2]
        pos = (rows[:, None, :3] + (out + near[:, None]) * rows[:, None, 3:4]).reshape(-1, 3)[:, [0, 2, 1]] * [1, -1, 1]
        me = bpy.data.meshes.new("c2v")
        me.vertices.add(4 * n)
        me.vertices.foreach_set("co", pos.astype(np.float32).ravel())
        me.loops.add(4 * n)
        me.loops.foreach_set("vertex_index", np.arange(4 * n, dtype=np.int32))
        me.polygons.add(n)
        me.polygons.foreach_set("loop_start", np.arange(0, 4 * n, 4, dtype=np.int32))
        place = np.concatenate([np.tile(CORNERS, (n, 1)), np.repeat(np.maximum(rows[:, 7:8], 1e-3), 4, 0)], 1)
        for name, kind, field, values in ((LIGHT, "FLOAT_COLOR", "color", np.repeat(np.insert(rows[:, 4:7], 3, 1, 1), 4, 0)),
                                          (PLACE, "FLOAT_VECTOR", "vector", place)):
            me.attributes.new(name, kind, "POINT").data.foreach_set(field, values.astype(np.float32).ravel())
        me.update(calc_edges=True)
        me.materials.append(self.mat)
        old, self.object.data = self.object.data, me
        bpy.data.meshes.remove(old)
