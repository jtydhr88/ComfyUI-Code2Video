from __future__ import annotations

import bpy
import numpy as np

from . import build
from .apply import LEVEL, UPRIGHT, light_path, measure, place
from .nodes import decode, node

MATRIX = "c2v_matrix"


def spread(template):
    t = bpy.data.node_groups.new("c2v", "GeometryNodeTree")
    for way in ("INPUT", "OUTPUT"):
        t.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    what = node(t, "GeometryNodeObjectInfo", template)
    what.inputs["As Instance"].default_value = True
    copies = node(t, "GeometryNodeInstanceOnPoints", node(t, "NodeGroupInput").outputs[0])
    t.links.new(what.outputs["Geometry"], copies.inputs["Instance"])
    placed = node(t, "GeometryNodeSetInstanceTransform", copies.outputs[0])
    where = node(t, "GeometryNodeInputNamedAttribute", MATRIX, data_type="FLOAT4X4")
    t.links.new(where.outputs["Attribute"], placed.inputs["Transform"])
    node(t, "NodeGroupOutput", placed.outputs[0])
    return t


def points(d: dict):
    m = np.array(UPRIGHT) @ decode(d["m"]) @ np.array(LEVEL)
    at = decode(d["regions"])
    corner, span = np.c_[at[:, 0], 1 - at[:, 3], 0 * at[:, 0]], np.c_[at[:, 2:] - at[:, :2], 0 * at[:, 0]]
    me = bpy.data.meshes.new("c2v")
    me.vertices.add(len(m))
    for name, kind, field, values in ((MATRIX, "FLOAT4X4", "value", m.swapaxes(1, 2)), (build.COLOUR, "FLOAT_VECTOR", "vector", decode(d["colours"])),
                                      (build.CORNER, "FLOAT_VECTOR", "vector", corner), (build.SPAN, "FLOAT_VECTOR", "vector", span)):
        me.attributes.new(name, kind, "POINT").data.foreach_set(field, values.astype(np.float32).ravel())
    return me


def instances(o: dict, root) -> dict:
    made = build.primitive(o, None)
    ob = bpy.data.objects.new("c2v", bpy.data.meshes.new("c2v"))
    ob.parent, ob.rotation_mode, ob.is_shadow_catcher = root, "QUATERNION", made["object"].is_shadow_catcher
    ob.modifiers.new("c2v", "NODES").node_group = spread(made["object"])
    return {"object": ob, "template": made["object"], "surface": made["surface"], "key": None}


def apply(it: dict, st: dict) -> None:
    ob = it["object"]
    place(ob, st["m"])
    ob.visible_shadow = it["template"].visible_shadow = st["cast"]
    for x in (ob, it["template"]):
        light_path(x, st)
    it["surface"].apply(st)
    it["surface"].finish.sized(*measure(it["template"], st["m"]))
    if st["inst"]["key"] != it["key"]:
        old, ob.data, it["key"] = ob.data, points(st["inst"]), st["inst"]["key"]
        bpy.data.meshes.remove(old)
