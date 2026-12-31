import math
import sys
from pathlib import Path

import bpy
import numpy as np

OUT = Path(sys.argv[sys.argv.index("--") + 1])


def fresh(end=25):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, end
    return sc


def painted(ob, name, color=(0.8, 0.8, 0.8)):
    ob.name, mat = name, bpy.data.materials.new(name)
    mat.use_nodes = True
    ob.data.materials.append(mat)
    main = mat.node_tree.nodes["Principled BSDF"].inputs
    main["Base Color"].default_value = (*color, 1)
    return main


def box(name, x=0.0, size=1.0, color=(0.8, 0.8, 0.8)):
    bpy.ops.mesh.primitive_cube_add(size=size, location=(x, 0, 0))
    ob = bpy.context.object
    return ob, painted(ob, name, color)


def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / name))


def stretched(ob, last, name="Grow"):
    mod = ob.modifiers.new(name, "SIMPLE_DEFORM")
    mod.deform_method, mod.deform_axis = "STRETCH", "Z"
    for f, v in ((1, 0.0), (last, 1.0)):
        mod.factor = v
        mod.keyframe_insert("factor", frame=f)
    for c in ob.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
        for p in c.keyframe_points:
            p.interpolation = "LINEAR"


def values():
    fresh()
    ob, _ = box("Bar")
    stretched(ob, 25)
    _, lit = box("Lamp", 3, color=(1, 0, 0))
    for f, c in ((1, (1, 0, 0, 1)), (25, (0, 0, 1, 1))):
        lit["Base Color"].default_value = c
        lit["Base Color"].keyframe_insert("default_value", frame=f)
    mover, _ = box("Mover", -3)
    for f, z in ((1, 0.0), (25, 2.0)):
        mover.location.z = z
        mover.keyframe_insert("location", frame=f)
    save("values.blend")


def nodes():
    fresh()
    ob = bpy.data.objects.new("Row", bpy.data.meshes.new("Row"))
    bpy.context.collection.objects.link(ob)
    g = bpy.data.node_groups.new("Row", "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    time, count, line = (g.nodes.new(k) for k in ("GeometryNodeInputSceneTime", "ShaderNodeMath", "GeometryNodeMeshLine"))
    cube, on, out = (g.nodes.new(k) for k in ("GeometryNodeMeshCube", "GeometryNodeInstanceOnPoints", "NodeGroupOutput"))
    count.operation, count.inputs[1].default_value = "DIVIDE", 6
    line.inputs["Offset"].default_value = (0, 0, 1)
    cube.inputs["Size"].default_value = (0.5, 0.5, 0.5)
    for a, b in ((time.outputs["Frame"], count.inputs[0]), (count.outputs[0], line.inputs["Count"]), (line.outputs[0], on.inputs["Points"]),
                 (cube.outputs[0], on.inputs["Instance"]), (on.outputs[0], out.inputs[0])):
        g.links.new(a, b)
    ob.modifiers.new("Nodes", "NODES").node_group = g
    save("nodes.blend")


def swapped():
    fresh(6)
    ob = bpy.data.objects.new("Swap", bpy.data.meshes.new("Swap"))
    bpy.context.collection.objects.link(ob)
    g = bpy.data.node_groups.new("Swap", "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    time, odd, swap, turn, out = (g.nodes.new(k) for k in ("GeometryNodeInputSceneTime", "ShaderNodeMath", "GeometryNodeSwitch", "GeometryNodeTransform", "NodeGroupOutput"))
    odd.operation, odd.inputs[1].default_value, swap.input_type = "MODULO", 2, "GEOMETRY"
    turn.inputs["Rotation"].default_value = (math.pi / 2, 0, 0)
    for i, (x, y) in enumerate(((4, 9), (9, 4)), 1):
        grid = g.nodes.new("GeometryNodeMeshGrid")
        for socket, v in zip(grid.inputs, (2, 2, x, y)):
            socket.default_value = v
        g.links.new(grid.outputs[0], swap.inputs[i])
    for a, b in ((time.outputs["Frame"], odd.inputs[0]), (odd.outputs[0], swap.inputs[0]), (swap.outputs[0], turn.inputs[0]), (turn.outputs[0], out.inputs[0])):
        g.links.new(a, b)
    ob.modifiers.new("Nodes", "NODES").node_group = g
    bpy.ops.wm.alembic_export(filepath=str(OUT / "swap.abc"), start=1, end=6, as_background_job=False)


def soft():
    sc = fresh()
    bpy.ops.mesh.primitive_grid_add(size=2, x_subdivisions=8, y_subdivisions=8, location=(0, 0, 2))
    ob = bpy.context.object
    painted(ob, "Sheet")
    ob.modifiers.new("Cloth", "CLOTH").point_cache.frame_end = 25
    save("loose.blend")
    with bpy.context.temp_override(scene=sc, active_object=ob, object=ob, point_cache=ob.modifiers["Cloth"].point_cache):
        bpy.ops.ptcache.bake(bake=True)
    save("cloth.blend")


def scripted():
    fresh()
    ob, _ = box("Bob")
    ob.driver_add("location", 2).driver.expression = "abs(__import__('math').sin(frame))"
    text = bpy.data.texts.new("startup.py")
    text.use_module = True
    save("scripted.blend")


def exchanged():
    fresh()
    ob, _ = box("Bar")
    stretched(ob, 25)
    bpy.ops.wm.alembic_export(filepath=str(OUT / "bar.abc"), start=1, end=25, as_background_job=False)
    bpy.ops.wm.usd_export(filepath=str(OUT / "bar.usdc"), export_animation=True)
    fresh(3)
    ob, _ = box("Bar")
    ob.shape_key_add()
    tall = ob.shape_key_add(name="Tall")
    for v in tall.data:
        v.co.z *= 4
    for f, tall.value in ((1, 0.0), (3, 1.0)):
        tall.keyframe_insert("value", frame=f)
    bpy.ops.wm.alembic_export(filepath=str(OUT / "leap.abc"), start=1, end=3, as_background_job=False)
    import openvdb
    for f in range(1, 9):
        g = openvdb.FloatGrid()
        g.copyFromArray(np.full((8, 8, 4 * f), 20, np.float32))
        g.name, g.gridClass, g.transform = "density", openvdb.GridClass.FOG_VOLUME, openvdb.createLinearTransform(voxelSize=0.125)
        openvdb.write(str(OUT / f"smoke_{f:03}.vdb"), grids=[g])


def rigged():
    fresh()
    bpy.ops.object.armature_add()
    rig = bpy.context.object
    rig.name = "Rig"
    ob, _ = box("Skin")
    ob.parent = rig
    ob.vertex_groups.new(name="Bone").add(range(8), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = rig
    bone = rig.pose.bones["Bone"]
    bone.rotation_mode = "XYZ"
    for f, a in ((1, 0.0), (25, math.pi / 2)):
        bone.rotation_euler.x = a
        bone.keyframe_insert("rotation_euler", frame=f)
    save("rigged.blend")


for make in (values, nodes, swapped, soft, scripted, exchanged, rigged):
    make()
