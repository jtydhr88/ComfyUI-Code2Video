import sys

import bpy

path, columns, rows, gap = sys.argv[sys.argv.index("--") + 1:]
columns, rows, gap = int(columns), int(rows), float(gap)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 24


def linked(name, data, **places):
    ob = bpy.data.objects.new(name, data)
    sc.collection.objects.link(ob)
    for k, v in places.items():
        setattr(ob, k, v)
    return ob


def slab(name, x, y, z):
    me = bpy.data.meshes.new(name)
    me.from_pydata([[(i & 1) * x - x / 2, (i >> 1 & 1) * y - y / 2, (i >> 2) * z] for i in range(8)], [],
                   [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    return me


def painted(ob, colour):
    m = bpy.data.materials.new(ob.name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = [*colour, 1]
    ob.data.materials.append(m)
    return ob


def scattered(name, source, points):
    me = bpy.data.meshes.new(name)
    me.from_pydata(points, [], [])
    t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for way in ("INPUT", "OUTPUT"):
        t.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    start, end = t.nodes.new("NodeGroupInput"), t.nodes.new("NodeGroupOutput")
    what, copies = t.nodes.new("GeometryNodeObjectInfo"), t.nodes.new("GeometryNodeInstanceOnPoints")
    what.inputs["Object"].default_value, what.inputs["As Instance"].default_value = source, True
    t.links.new(start.outputs[0], copies.inputs["Points"])
    t.links.new(what.outputs["Geometry"], copies.inputs["Instance"])
    t.links.new(copies.outputs[0], end.inputs[0])
    linked(name, me).modifiers.new(name, "NODES").node_group = t


tile = painted(linked("tiles_one", slab("tiles_one", gap * 0.6, gap * 0.6, gap * 0.2), hide_render=True), (0.7, 0.3, 0.15))
scattered("tiles_all", tile, [((c - (columns - 1) / 2) * gap, (r - (rows - 1) / 2) * gap, 0) for c in range(columns) for r in range(rows)])
t = bpy.data.node_groups.new("mast_made", "GeometryNodeTree")
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
cube, end = t.nodes.new("GeometryNodeMeshCube"), t.nodes.new("NodeGroupOutput")
cube.inputs["Size"].default_value = (0.5, 0.5, 2)
t.links.new(cube.outputs[0], end.inputs[0])
linked("mast_made", bpy.data.meshes.new("mast_made"), location=(0, 2.4, 0)).modifiers.new("mast_made", "NODES").node_group = t
vane = painted(linked("vane_arm", slab("vane_arm", 1.4, 0.2, 0.1), location=(0, 0, 1)), (0.1, 0.5, 0.6))
for seconds, turn in ((0, 0), (2, 1.5)):
    vane.rotation_euler = (0, 0, turn)
    vane.keyframe_insert("rotation_euler", frame=seconds * 24)
vane.animation_data.action.name = "swing"
bpy.ops.wm.save_as_mainfile(filepath=path)
