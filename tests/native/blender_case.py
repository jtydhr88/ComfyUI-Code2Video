import math
import sys

import bpy
from mathutils import Matrix

FPS = 24


def linked(name, data, **places):
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    for k, v in places.items():
        setattr(ob, k, v)
    return ob


def box(name, size, centre=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    corners = [[centre[a] + size[a] * (0.5 if i >> a & 1 else -0.5) for a in range(3)] for i in range(8)]
    me.from_pydata(corners, [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    return me


def tube(name, rows=16, around=12):
    ring = [(0.16 * math.cos(2 * math.pi * k / around), 0.16 * math.sin(2 * math.pi * k / around)) for k in range(around)]
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x, y, 1.2 * r / rows) for r in range(rows + 1) for x, y in ring], [],
                   [(r * around + k, r * around + (k + 1) % around, (r + 1) * around + (k + 1) % around, (r + 1) * around + k)
                    for r in range(rows) for k in range(around)])
    return me


def principled(name, color, **inputs):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    main = m.node_tree.nodes["Principled BSDF"]
    main.inputs["Base Color"].default_value = [*color, 1]
    for k, v in inputs.items():
        main.inputs[k].default_value = v
    return m


def marbled():
    m = principled("Paint", (0.5, 0.5, 0.5), Roughness=0.35)
    t = m.node_tree
    noise, ramp = t.nodes.new("ShaderNodeTexNoise"), t.nodes.new("ShaderNodeValToRGB")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 3.0, 6.0
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (0.02, 0.08, 0.3, 1), (0.95, 0.75, 0.3, 1)
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.42, 0.58
    t.links.new(noise.outputs[0], ramp.inputs[0])
    t.links.new(ramp.outputs[0], t.nodes["Principled BSDF"].inputs["Base Color"])
    return m


def keyed(owner, holder, path, name, keys):
    for seconds, v in keys:
        setattr(owner, path, v)
        owner.keyframe_insert(path, frame=round(seconds * FPS))
    setattr(owner, path, keys[0][1])
    holder.animation_data.action.name = name


def build():
    sc = bpy.context.scene
    sc.render.fps = FPS
    case = linked("case", box("case", (1.6, 1.0, 0.7)), location=(0, 0, 0.35), rotation_euler=(0, 0, 0.3))
    case.data.materials.append(marbled())
    cutter = linked("cutter", box("cutter", (0.5, 0.4, 0.4)), location=(0.8, -0.3, 0.7), hide_render=True, display_type="WIRE")
    notch = case.modifiers.new("notch", "BOOLEAN")
    notch.operation, notch.object = "DIFFERENCE", cutter
    bevel = case.modifiers.new("bevel", "BEVEL")
    bevel.width, bevel.segments = 0.08, 3
    lid = linked("lid", box("lid", (1.6, 1.0, 0.1), (0, 0.5, 0.05)), parent=case, location=(0, -0.5, 0.36), scale=(1, 1, 1.4))
    lid.data.materials.append(principled("Brass", (0.8, 0.5, 0.15), Metallic=1.0, Roughness=0.25))
    keyed(lid, lid, "rotation_euler", "open", [(0, (0, 0, 0)), (1, (1.2, 0, 0)), (2, (0.4, 0, 0.2))])
    arm = bpy.data.armatures.new("rig")
    rig = linked("rig", arm, location=(1.5, 0.2, 0), rotation_euler=(0, 0, 0.7), scale=(0.9, 0.9, 0.9))
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    low, high = arm.edit_bones.new("low"), arm.edit_bones.new("high")
    low.head, low.tail, low.roll = (0, 0, 0), (0, 0, 0.6), 0.5
    high.parent, high.use_connect = low, True
    high.tail, high.roll = (0.05, 0, 1.2), 1.1
    bpy.ops.object.mode_set(mode="OBJECT")
    post = linked("post", tube("post"), parent=rig, location=(0.02, 0, 0))
    post.data.materials.append(principled("Rubber", (0.7, 0.1, 0.1), Roughness=0.7))
    for name in ("low", "high"):
        g = post.vertex_groups.new(name=name)
        for v in post.data.vertices:
            up = min(max((v.co.z - 0.4) / 0.4, 0), 1)
            g.add([v.index], up if name == "high" else 1 - up, "REPLACE")
    post.modifiers.new("rig", "ARMATURE").object = rig
    bones = rig.pose.bones
    for b in bones:
        b.rotation_mode = "XYZ"
    for seconds, a, c in ((0, 0, 0), (1, 0.3, 1.1), (2, -0.2, 0.3)):
        bones["low"].rotation_euler, bones["high"].rotation_euler = (a, 0, 0.4 * a), (0.3 * c, 0, c)
        for b in bones:
            b.keyframe_insert("rotation_euler", frame=round(seconds * FPS))
    rig.animation_data.action.name = "bend"
    flag = linked("flag", box("flag", (0.3, 0.05, 0.2), (0.15, 0, 0)), parent=rig, parent_type="BONE", parent_bone="high")
    flag.matrix_parent_inverse = Matrix.Rotation(0.4, 4, "X")
    drop = linked("drop", tube("drop"), location=(-1.4, 0, 0))
    drop.shape_key_add(name="Basis")
    for name, push in (("wide", (2, 2, 1)), ("lean", None)):
        k = drop.shape_key_add(name=name)
        for v, p in zip(drop.data.vertices, k.points):
            p.co = [a * b for a, b in zip(v.co, push)] if push else (v.co.x + 0.5 * v.co.z, v.co.y, v.co.z)
        k.value = 0
    keys = drop.data.shape_keys
    for seconds, a, b in ((0, 0, 0), (1, 1, 0.2), (2, 0.3, 0.9)):
        keys.key_blocks["wide"].value, keys.key_blocks["lean"].value = a, b
        for name in ("wide", "lean"):
            keys.key_blocks[name].keyframe_insert("value", frame=round(seconds * FPS))
    keys.animation_data.action.name = "grow"
    pair = bpy.data.collections.new("pair")
    for x in (-0.15, 0.15):
        foot = bpy.data.objects.new("foot", box("foot", (0.1, 0.1, 0.1), (x, 0, 0)))
        pair.objects.link(foot)
    linked("feet", None, location=(-0.6, -0.9, 0.05), instance_type="COLLECTION", instance_collection=pair)
    linked("lamp", bpy.data.lights.new("lamp", "POINT"), location=(0, -3, 3)).data.energy = 5000


bpy.ops.wm.read_factory_settings(use_empty=True)
build()
bpy.context.scene.frame_set(0)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--") + 1])
