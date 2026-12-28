import sys
from pathlib import Path

import bpy

folder, size, *only = sys.argv[sys.argv.index("--") + 1:]
folder, half = Path(folder), float(size) / 2


def painted(name, picture, x):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    image = tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(picture))
    tree.links.new(image.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x - half, 0, -half), (x + half, 0, -half), (x + half, 0, half), (x - half, 0, half)], [], [(0, 1, 2, 3)])
    me.uv_layers.new().data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    me.materials.append(mat)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new(name, me))


def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / name))
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile()


bpy.ops.wm.read_factory_settings(use_empty=True)
painted("far", folder / "far.png", 1)
save("shelf.blend")
if not only:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    painted("near", folder / "near.png", -1)
    with bpy.data.libraries.load(str(folder / "shelf.blend"), link=True, relative=True) as (there, here):
        here.objects = there.objects
    bpy.context.scene.collection.objects.link(here.objects[0])
    save("room.blend")
